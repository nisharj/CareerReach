import http.client
import ipaddress
import re
import socket
import ssl
import time
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

MAX_URL_LENGTH = 2048
MAX_RESPONSE_BYTES = 1_000_000
MAX_REDIRECTS = 5
REQUEST_TIMEOUT_SECONDS = 10
REDIRECT_STATUS = {301, 302, 303, 307, 308}
BLOCKED_HOST_SUFFIXES = (".internal", ".localhost", ".local")


class PublicFetchError(Exception):
    MESSAGES = {
        "invalid_url": "The URL is invalid or uses an unsupported scheme.",
        "blocked_host": "The URL resolves to a non-public or restricted host.",
        "dns": "The public host could not be resolved.",
        "timeout": "The public source request timed out.",
        "network": "The public source could not be fetched.",
        "redirect": "The public source redirected too many times or to an unsafe URL.",
        "downgrade": "HTTPS redirects to HTTP are not allowed.",
        "http_status": "The public source returned an unsuccessful status.",
        "too_large": "The public source exceeds the download size limit.",
        "content_encoding": "The public source used an unsupported content encoding.",
        "invalid_response": "The public source returned an invalid response.",
    }

    def __init__(self, code: str):
        self.code = code
        super().__init__(self.MESSAGES.get(code, "The public source request failed."))


@dataclass(frozen=True)
class FetchedPage:
    url: str
    status_code: int
    content_type: str | None
    body: bytes


@dataclass(frozen=True)
class _Target:
    url: str
    scheme: str
    host: str
    port: int
    authority: str
    request_path: str


def _target(value: str) -> _Target:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > MAX_URL_LENGTH
        or "\\" in value
        or any(char.isspace() or ord(char) == 127 for char in value)
    ):
        raise PublicFetchError("invalid_url")
    try:
        parts = urlsplit(value)
        scheme = parts.scheme.lower()
        if scheme not in {"http", "https"} or not parts.netloc or "@" in parts.netloc:
            raise PublicFetchError("invalid_url")
        host = parts.hostname
        port = parts.port
    except ValueError:
        raise PublicFetchError("invalid_url") from None
    if not host or "%" in host:
        raise PublicFetchError("invalid_url")

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        host = host.rstrip(".")
        try:
            host = host.encode("idna").decode("ascii").lower()
        except UnicodeError:
            raise PublicFetchError("invalid_url") from None
        labels = host.split(".")
        if (
            len(host) > 253
            or len(labels) < 2
            or any(
                not label
                or len(label) > 63
                or label.startswith("-")
                or label.endswith("-")
                or not re.fullmatch(r"[a-z0-9-]+", label)
                for label in labels
            )
        ):
            raise PublicFetchError("blocked_host")
        if host == "localhost" or host.endswith(BLOCKED_HOST_SUFFIXES):
            raise PublicFetchError("blocked_host")
    else:
        host = address.compressed

    default_port = 80 if scheme == "http" else 443
    if port not in (None, default_port):
        raise PublicFetchError("blocked_host")
    port = default_port
    authority = f"[{host}]" if ":" in host else host
    request_path = urlunsplit(("", "", parts.path or "/", parts.query, ""))
    try:
        request_path.encode("ascii")
    except UnicodeEncodeError:
        request_path = quote(request_path, safe="/%?:@!$&'()*+,;=-._~")
    normalized_url = urlunsplit((scheme, authority, parts.path or "/", parts.query, ""))
    return _Target(normalized_url, scheme, host, port, authority, request_path)


def _is_public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return address.ipv4_mapped.is_global
        if address.sixtofour is not None or address.teredo is not None:
            return False
    return address.is_global and not address.is_multicast and not address.is_unspecified


def _resolve_public(target: _Target) -> str:
    try:
        try:
            literal = ipaddress.ip_address(target.host)
            resolved = [literal]
        except ValueError:
            records = socket.getaddrinfo(target.host, target.port, type=socket.SOCK_STREAM)
            resolved = [
                ipaddress.ip_address(record[4][0].split("%", 1)[0])
                for record in records
                if record[4]
            ]
    except (OSError, ValueError):
        raise PublicFetchError("dns") from None
    if not resolved:
        raise PublicFetchError("dns")
    if any(not _is_public(address) for address in resolved):
        raise PublicFetchError("blocked_host")
    return resolved[0].compressed


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, address: str, timeout: float):
        super().__init__(host, port, timeout=timeout)
        self.address = address

    def connect(self):
        self.sock = socket.create_connection(
            (self.address, self.port), self.timeout, self.source_address
        )


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, address: str, timeout: float):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        sock = socket.create_connection((self.address, self.port), self.timeout, self.source_address)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def _request_once(
    target: _Target, address: str, deadline: float
) -> tuple[int, str | None, str | None, bytes]:
    timeout = min(REQUEST_TIMEOUT_SECONDS, deadline - time.monotonic())
    if timeout <= 0:
        raise PublicFetchError("timeout")
    connection_type = _PinnedHTTPSConnection if target.scheme == "https" else _PinnedHTTPConnection
    connection = connection_type(target.host, target.port, address, timeout)
    try:
        connection.putrequest(
            "GET",
            target.request_path,
            skip_host=True,
            skip_accept_encoding=True,
        )
        for name, value in {
            "Host": target.authority,
            "User-Agent": "CareerReach/0.1",
            "Accept": "text/html,application/json,text/plain;q=0.9,*/*;q=0.1",
            "Accept-Encoding": "identity",
            "Connection": "close",
        }.items():
            connection.putheader(name, value)
        connection.endheaders()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise PublicFetchError("timeout")
        if connection.sock:
            connection.sock.settimeout(remaining)
        response = connection.getresponse()
        if response.status in REDIRECT_STATUS:
            return response.status, response.getheader("Location"), None, b""
        if not 200 <= response.status < 300:
            raise PublicFetchError("http_status")
        if response.getheader("Content-Encoding", "identity").strip().lower() != "identity":
            raise PublicFetchError("content_encoding")
        content_length = response.getheader("Content-Length")
        if content_length is not None:
            try:
                content_length = int(content_length)
                if content_length < 0:
                    raise PublicFetchError("invalid_response")
                if content_length > MAX_RESPONSE_BYTES:
                    raise PublicFetchError("too_large")
            except ValueError:
                raise PublicFetchError("invalid_response") from None

        body = bytearray()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise PublicFetchError("timeout")
            if connection.sock:
                connection.sock.settimeout(remaining)
            chunk = response.read(min(64 * 1024, MAX_RESPONSE_BYTES + 1 - len(body)))
            if not chunk:
                break
            body.extend(chunk)
            if len(body) > MAX_RESPONSE_BYTES:
                raise PublicFetchError("too_large")
        return response.status, None, response.getheader("Content-Type"), bytes(body)
    except PublicFetchError:
        raise
    except TimeoutError:
        raise PublicFetchError("timeout") from None
    except (OSError, ssl.SSLError, http.client.HTTPException):
        raise PublicFetchError("network") from None
    finally:
        connection.close()


def fetch_public_url(url: str) -> FetchedPage:
    deadline = time.monotonic() + REQUEST_TIMEOUT_SECONDS
    current = url
    visited = set()
    previous_scheme = None

    for redirect_count in range(MAX_REDIRECTS + 1):
        target = _target(current)
        if target.url in visited:
            raise PublicFetchError("redirect")
        visited.add(target.url)
        if previous_scheme == "https" and target.scheme != "https":
            raise PublicFetchError("downgrade")
        address = _resolve_public(target)
        if time.monotonic() >= deadline:
            raise PublicFetchError("timeout")
        status, location, content_type, body = _request_once(target, address, deadline)
        if status not in REDIRECT_STATUS:
            if len(body) > MAX_RESPONSE_BYTES:
                raise PublicFetchError("too_large")
            return FetchedPage(target.url, status, content_type, body)
        if not location or redirect_count == MAX_REDIRECTS:
            raise PublicFetchError("redirect")
        previous_scheme = target.scheme
        try:
            current = urljoin(target.url, location)
        except ValueError:
            raise PublicFetchError("redirect") from None

    raise PublicFetchError("redirect")

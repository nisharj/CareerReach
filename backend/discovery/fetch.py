import errno
import http.client
import io
import ipaddress
import re
import select
import socket
import ssl
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

MAX_URL_LENGTH = 2048
MAX_RESPONSE_BYTES = 1_000_000
MAX_REDIRECTS = 5
REQUEST_TIMEOUT_SECONDS = 10
DNS_TIMEOUT_SECONDS = 2
MAX_HEADER_BYTES = 32 * 1024
MAX_HEADER_FIELDS = 64
POLL_SECONDS = 0.05
_FETCH_SLOTS = threading.BoundedSemaphore(2)
_DNS_SLOTS = threading.BoundedSemaphore(4)
REDIRECT_STATUS = {301, 302, 303, 307, 308}
BLOCKED_HOST_SUFFIXES = (".internal", ".localhost", ".local")
_IPV6_UNICAST = ipaddress.IPv6Network("2000::/3")
_IPV6_RESTRICTED = tuple(map(ipaddress.IPv6Network, ("2001::/23", "2002::/16", "3fff::/20")))
_NAT64 = ipaddress.IPv6Network("64:ff9b::/96")
_IPV4_RESTRICTED = tuple(map(ipaddress.IPv4Network, ("192.0.0.0/24", "192.88.99.0/24")))
_CONTENT_TYPES = {
    "application/atom+xml",
    "application/json",
    "application/rss+xml",
    "application/xhtml+xml",
    "application/xml",
    "text/html",
    "text/plain",
    "text/xml",
}
_PENDING_CONNECT = {errno.EINPROGRESS, errno.EWOULDBLOCK, errno.EALREADY, 10035, 10036, 10037}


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
        "content_type": "The public source did not return a supported document type.",
        "headers_too_large": "The public source exceeded the response header limit.",
        "invalid_response": "The public source returned an invalid response.",
        "cancelled": "The public source request was cancelled.",
        "busy": "The public research request limit has been reached.",
        "robots": "The source's crawl policy disallows or does not permit checking this URL.",
        "rate_limited": "The source asked us to slow down or its request window has not reopened.",
        "request_limit": "The research task has reached its network request limit.",
    }

    def __init__(self, code: str, *, status: int | None = None, retry_after: str | None = None):
        self.code = code
        self.status = status
        self.retry_after = retry_after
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


def _valid_url_chars(value: str) -> bool:
    return (
        bool(value)
        and len(value) <= MAX_URL_LENGTH
        and "\\" not in value
        and not any(char.isspace() or ord(char) < 32 or 127 <= ord(char) <= 159 for char in value)
        and not re.search(r"%(?:0[0-9a-f]|1[0-9a-f]|7f)", value, re.I)
    )


def _target(value: str) -> _Target:
    if not isinstance(value, str) or not _valid_url_chars(value):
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
    if parts.netloc.startswith("[") and not re.fullmatch(
        r"\[[0-9a-fA-F:.]+\](?::[0-9]+)?", parts.netloc
    ):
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
            return _is_public(address.ipv4_mapped)
        if address not in _IPV6_UNICAST or any(address in network for network in _IPV6_RESTRICTED):
            return False
    elif any(address in network for network in _IPV4_RESTRICTED):
        return False
    return address.is_global and not (
        address.is_multicast or address.is_unspecified or address.is_reserved
    )


@dataclass(frozen=True)
class _Budget:
    deadline: float
    cancel: threading.Event | None = None

    def remaining(self) -> float:
        if self.cancel is not None and self.cancel.is_set():
            raise PublicFetchError("cancelled")
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise PublicFetchError("timeout")
        return remaining

    def wait_socket(self, sock, *, read=False, write=False):
        while True:
            timeout = self.remaining()
            # A request with a cancellation signal must wake even if the socket is idle.
            if self.cancel is not None:
                timeout = min(timeout, POLL_SECONDS)
            readable, writable, exceptional = select.select(
                [sock] if read else [],
                [sock] if write else [],
                [sock],
                timeout,
            )
            if readable or writable or exceptional:
                self.remaining()
                return


def _lookup(target: _Target, budget: _Budget):
    budget.remaining()
    if not _DNS_SLOTS.acquire(blocking=False):
        raise PublicFetchError("busy")
    completed = threading.Event()
    result = []

    def resolve():
        try:
            result.extend(socket.getaddrinfo(target.host, target.port, type=socket.SOCK_STREAM))
        except OSError:
            pass
        finally:
            _DNS_SLOTS.release()
            completed.set()

    try:
        threading.Thread(target=resolve, name="careerreach-dns", daemon=True).start()
    except RuntimeError:
        _DNS_SLOTS.release()
        raise PublicFetchError("dns") from None
    # getaddrinfo cannot be interrupted portably. A stalled resolver retains its slot until it exits.
    lookup_deadline = min(budget.deadline, time.monotonic() + DNS_TIMEOUT_SECONDS)
    lookup_budget = _Budget(lookup_deadline, budget.cancel)
    while not completed.wait(min(POLL_SECONDS, lookup_budget.remaining())):
        pass
    lookup_budget.remaining()
    return result


def _resolve_public(target: _Target, budget: _Budget) -> str:
    try:
        try:
            literal = ipaddress.ip_address(target.host)
            resolved = [literal]
        except ValueError:
            records = _lookup(target, budget)
            resolved = [
                ipaddress.ip_address(record[4][0].split("%", 1)[0])
                for record in records
                if record[4]
            ]
            # Some system resolvers return a synthesized NAT64 duplicate beside an A answer.
            # Discard only exact public duplicates. Never dial a translation address.
            native_ipv4 = {
                address
                for address in resolved
                if isinstance(address, ipaddress.IPv4Address) and _is_public(address)
            }
            resolved = [
                address
                for address in resolved
                if not (
                    address in _NAT64
                    and ipaddress.IPv4Address(int(address) & 0xFFFFFFFF) in native_ipv4
                )
            ]
    except (OSError, ValueError):
        raise PublicFetchError("dns") from None
    if not resolved:
        raise PublicFetchError("dns")
    if any(not _is_public(address) for address in resolved):
        raise PublicFetchError("blocked_host")
    return resolved[0].compressed


def _dial(address: str, port: int, budget: _Budget):
    budget.remaining()
    ipv6 = ":" in address
    sock = socket.socket(socket.AF_INET6 if ipv6 else socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setblocking(False)
        endpoint = (address, port, 0, 0) if ipv6 else (address, port)
        result = sock.connect_ex(endpoint)
        if result in _PENDING_CONNECT:
            budget.wait_socket(sock, write=True)
            result = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
        if result:
            raise OSError(result, "Connection failed")
        return sock
    except BaseException:
        sock.close()
        raise


class _Wire(io.RawIOBase):
    """Enforce the absolute budget on each network read, including buffered HTTP framing."""

    def __init__(self, sock, budget: _Budget):
        self.socket = sock
        self.budget = budget

    def readable(self):
        return True

    def call(self, operation, *, write=False):
        while True:
            self.budget.remaining()
            try:
                return operation()
            except ssl.SSLWantReadError:
                self.budget.wait_socket(self.socket, read=True)
            except ssl.SSLWantWriteError:
                self.budget.wait_socket(self.socket, write=True)
            except BlockingIOError:
                self.budget.wait_socket(self.socket, read=not write, write=write)

    def readinto(self, buffer):
        return self.call(lambda: self.socket.recv_into(buffer))

    def sendall(self, payload):
        view = memoryview(payload)
        while view:
            sent = self.call(lambda: self.socket.send(view), write=True)
            if not sent:
                raise OSError("Socket closed while writing")
            view = view[sent:]

    def makefile(self, _mode):
        return _HeaderReader(self)

    def close(self):
        try:
            self.socket.close()
        finally:
            super().close()


class _HeaderReader(io.BufferedReader):
    headers_remaining = MAX_HEADER_BYTES

    def readline(self, size=-1):
        if self.headers_remaining is None:
            return super().readline(size)
        allowance = self.headers_remaining + 1
        line = super().readline(allowance if size < 0 else min(size, allowance))
        self.headers_remaining -= len(line)
        if self.headers_remaining < 0:
            raise PublicFetchError("headers_too_large")
        return line


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, address: str, budget: _Budget):
        super().__init__(host, port)
        self.address = address
        self.budget = budget

    def connect(self):
        self.sock = _Wire(_dial(self.address, self.port, self.budget), self.budget)

    def getresponse(self):
        # Keep ownership of the socket until the body or redirect has been handled.
        response = self.response_class(self.sock, method="GET")
        try:
            response.begin()
            if len(response.getheaders()) > MAX_HEADER_FIELDS:
                raise PublicFetchError("headers_too_large")
            response.fp.headers_remaining = None
            return response
        except BaseException:
            response.close()
            raise


class _PinnedHTTPSConnection(_PinnedHTTPConnection):
    def connect(self):
        context = ssl.create_default_context()
        raw = _dial(self.address, self.port, self.budget)
        try:
            wrapped = context.wrap_socket(
                raw, server_hostname=self.host, do_handshake_on_connect=False
            )
        except BaseException:
            raw.close()
            raise
        wire = _Wire(wrapped, self.budget)
        try:
            wire.call(wrapped.do_handshake)
        except BaseException:
            wire.close()
            raise
        self.sock = wire


def _request_once(
    target: _Target, address: str, budget: _Budget
) -> tuple[int, str | None, str | None, bytes]:
    budget.remaining()
    connection_type = _PinnedHTTPSConnection if target.scheme == "https" else _PinnedHTTPConnection
    connection = connection_type(target.host, target.port, address, budget)
    response = None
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
            "Accept": "text/html,application/json,text/plain,application/rss+xml,application/atom+xml",
            "Accept-Encoding": "identity",
            "Connection": "close",
        }.items():
            connection.putheader(name, value)
        connection.endheaders()
        response = connection.getresponse()
        if response.status in REDIRECT_STATUS:
            return response.status, response.getheader("Location"), None, b""
        if not 200 <= response.status < 300:
            retry_after = response.getheader("Retry-After")
            raise PublicFetchError(
                "http_status",
                status=response.status,
                retry_after=retry_after if retry_after and len(retry_after) <= 80 else None,
            )
        if response.getheader("Content-Encoding", "identity").strip().lower() != "identity":
            raise PublicFetchError("content_encoding")
        content_type = response.getheader("Content-Type", "")
        if content_type.split(";", 1)[0].strip().lower() not in _CONTENT_TYPES:
            raise PublicFetchError("content_type")
        content_length = response.getheader("Content-Length")
        transfer = response.getheader("Transfer-Encoding")
        if transfer is not None and (transfer.lower() != "chunked" or content_length is not None):
            raise PublicFetchError("invalid_response")
        if content_length is not None:
            if not re.fullmatch(r"[0-9]{1,16}", content_length):
                raise PublicFetchError("invalid_response")
            if int(content_length) > MAX_RESPONSE_BYTES:
                raise PublicFetchError("too_large")

        body = bytearray()
        while True:
            budget.remaining()
            chunk = response.read(min(64 * 1024, MAX_RESPONSE_BYTES + 1 - len(body)))
            if not chunk:
                break
            body.extend(chunk)
            if len(body) > MAX_RESPONSE_BYTES:
                raise PublicFetchError("too_large")
        if content_length is not None and len(body) != int(content_length):
            raise PublicFetchError("invalid_response")
        budget.remaining()
        return response.status, None, content_type, bytes(body)
    except PublicFetchError:
        raise
    except TimeoutError:
        raise PublicFetchError("timeout") from None
    except http.client.HTTPException:
        raise PublicFetchError("invalid_response") from None
    except OSError:
        raise PublicFetchError("network") from None
    finally:
        try:
            if response is not None:
                response.close()
        finally:
            connection.close()


def fetch_public_url(
    url: str,
    *,
    cancel: threading.Event | None = None,
    timeout: float | None = None,
    allow_url: Callable[[str], bool] | None = None,
) -> FetchedPage:
    duration = (
        min(timeout, REQUEST_TIMEOUT_SECONDS) if timeout is not None else REQUEST_TIMEOUT_SECONDS
    )
    budget = _Budget(time.monotonic() + duration, cancel)
    budget.remaining()
    if not _FETCH_SLOTS.acquire(blocking=False):
        raise PublicFetchError("busy")
    try:
        return _fetch(url, budget, allow_url)
    finally:
        _FETCH_SLOTS.release()


def _fetch(url: str, budget: _Budget, allow_url: Callable[[str], bool] | None) -> FetchedPage:
    current = url
    visited = set()
    previous_scheme = None

    for redirect_count in range(MAX_REDIRECTS + 1):
        budget.remaining()
        target = _target(current)
        if allow_url is not None and not allow_url(target.url):
            raise PublicFetchError("redirect")
        if target.url in visited:
            raise PublicFetchError("redirect")
        visited.add(target.url)
        if previous_scheme == "https" and target.scheme != "https":
            raise PublicFetchError("downgrade")
        address = _resolve_public(target, budget)
        status, location, content_type, body = _request_once(target, address, budget)
        budget.remaining()
        if status not in REDIRECT_STATUS:
            if len(body) > MAX_RESPONSE_BYTES:
                raise PublicFetchError("too_large")
            return FetchedPage(target.url, status, content_type, body)
        if not location or not _valid_url_chars(location) or redirect_count == MAX_REDIRECTS:
            raise PublicFetchError("redirect")
        previous_scheme = target.scheme
        try:
            current = urljoin(target.url, location)
        except ValueError:
            raise PublicFetchError("redirect") from None

    raise PublicFetchError("redirect")

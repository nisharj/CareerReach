import socket
import ssl
import threading
import time

import pytest

from backend.discovery import fetch as discovery
from backend.discovery.fetch import PublicFetchError, fetch_public_url


def records(*addresses):
    return [
        (
            socket.AF_INET6 if ":" in address else socket.AF_INET,
            socket.SOCK_STREAM,
            6,
            "",
            (address, 0),
        )
        for address in addresses
    ]


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/",
        "https://example.com/path with spaces",
        "http://user:pass@example.com/",
        "http://localhost/",
        "http://service.internal/",
        "http://127.0.0.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.1.2.3/",
        "http://[::1]/",
        "http://[fd00::1]/",
        "http://example.com:8080/",
        "https://example.com/a\x00b",
        "https://example.com/a%0db",
        "https://example.com/a\x9fb",
        "https://[::1]junk/",
        "http://[64:ff9b::7f00:1]/",
        "http://[64:ff9b:1::a00:1]/",
        "http://[::ffff:224.0.0.1]/",
        "http://[::ffff:100.64.0.1]/",
        "http://[2002:7f00:1::1]/",
        "http://[2001:0::1]/",
        "http://[3fff::1]/",
    ],
)
def test_rejects_invalid_and_restricted_targets_before_connecting(url, monkeypatch):
    monkeypatch.setattr(
        discovery, "_request_once", lambda *_args: pytest.fail("restricted target was connected")
    )
    with pytest.raises(PublicFetchError):
        fetch_public_url(url)


def test_rejects_mixed_public_and_private_dns_answers(monkeypatch):
    monkeypatch.setattr(
        discovery.socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: records("93.184.216.34", "10.0.0.4"),
    )
    monkeypatch.setattr(
        discovery, "_request_once", lambda *_args: pytest.fail("mixed DNS result was connected")
    )
    with pytest.raises(PublicFetchError) as caught:
        fetch_public_url("https://jobs.example.com/")
    assert caught.value.code == "blocked_host"


def test_pins_public_dns_answer_to_request_and_revalidates_redirects(monkeypatch):
    hosts = []
    requests = []

    def resolve(host, _port, **_kwargs):
        hosts.append(host)
        return records("93.184.216.34" if host == "jobs.example.com" else "127.0.0.1")

    def request(target, address, _deadline):
        requests.append((target.host, address))
        return 302, "https://redirect.example.net/private", None, b""

    monkeypatch.setattr(discovery.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(discovery, "_request_once", request)
    with pytest.raises(PublicFetchError) as caught:
        fetch_public_url("https://jobs.example.com/")

    assert caught.value.code == "blocked_host"
    assert hosts == ["jobs.example.com", "redirect.example.net"]
    assert requests == [("jobs.example.com", "93.184.216.34")]


def test_https_redirect_cannot_downgrade_to_http(monkeypatch):
    requests = []
    monkeypatch.setattr(
        discovery.socket, "getaddrinfo", lambda *_args, **_kwargs: records("93.184.216.34")
    )
    monkeypatch.setattr(
        discovery,
        "_request_once",
        lambda target, _address, _deadline: (
            requests.append(target.url) or (302, "http://other.example.net/careers", None, b"")
        ),
    )
    with pytest.raises(PublicFetchError) as caught:
        fetch_public_url("https://jobs.example.com/")

    assert caught.value.code == "downgrade"
    assert requests == ["https://jobs.example.com/"]


def test_redirect_loop_is_rejected(monkeypatch):
    requests = []
    monkeypatch.setattr(
        discovery.socket, "getaddrinfo", lambda *_args, **_kwargs: records("93.184.216.34")
    )
    monkeypatch.setattr(
        discovery,
        "_request_once",
        lambda target, _address, _deadline: (
            requests.append(target.url) or (302, "/next", None, b"")
        ),
    )

    with pytest.raises(PublicFetchError) as caught:
        fetch_public_url("https://jobs.example.com/")

    assert caught.value.code == "redirect"
    assert requests == ["https://jobs.example.com/", "https://jobs.example.com/next"]


@pytest.mark.parametrize("scheme", ["http", "https"])
def test_connection_uses_the_validated_ip_without_resolving_host_again(monkeypatch, scheme):
    calls = []

    class StubSocket:
        def close(self):
            pass

        def do_handshake(self):
            pass

    class StubContext:
        verify_mode = ssl.CERT_REQUIRED
        check_hostname = True
        post_handshake_auth = None

        def wrap_socket(self, sock, *, server_hostname, do_handshake_on_connect):
            calls.append(("sni", server_hostname))
            assert do_handshake_on_connect is False
            return sock

        def set_alpn_protocols(self, _protocols):
            pass

    monkeypatch.setattr(
        discovery,
        "_dial",
        lambda address, port, _budget: calls.append(("connect", (address, port))) or StubSocket(),
    )
    monkeypatch.setattr(discovery.ssl, "create_default_context", lambda: StubContext())
    connection_type = (
        discovery._PinnedHTTPSConnection if scheme == "https" else discovery._PinnedHTTPConnection
    )
    connection = connection_type(
        "jobs.example.com",
        443 if scheme == "https" else 80,
        "93.184.216.34",
        discovery._Budget(time.monotonic() + 1),
    )
    connection.connect()
    connection.close()

    assert calls[0] == ("connect", ("93.184.216.34", 443 if scheme == "https" else 80))
    if scheme == "https":
        assert calls[1] == ("sni", "jobs.example.com")


def test_fetches_bounded_content_from_a_pinned_public_address(monkeypatch):
    requests = []
    monkeypatch.setattr(
        discovery.socket, "getaddrinfo", lambda *_args, **_kwargs: records("93.184.216.34")
    )

    def request(target, address, _deadline):
        requests.append((target.host, address, target.request_path))
        return 200, None, "text/html; charset=utf-8", b"<title>Jobs</title>"

    monkeypatch.setattr(discovery, "_request_once", request)
    result = fetch_public_url("https://jobs.example.com/careers?q=python")

    assert result.url == "https://jobs.example.com/careers?q=python"
    assert result.status_code == 200
    assert result.content_type == "text/html; charset=utf-8"
    assert result.body == b"<title>Jobs</title>"
    assert requests == [("jobs.example.com", "93.184.216.34", "/careers?q=python")]


def test_rejects_oversized_response_even_if_transport_returns_it(monkeypatch):
    monkeypatch.setattr(
        discovery.socket, "getaddrinfo", lambda *_args, **_kwargs: records("93.184.216.34")
    )
    monkeypatch.setattr(
        discovery,
        "_request_once",
        lambda *_args: (200, None, "text/html", b"x" * (discovery.MAX_RESPONSE_BYTES + 1)),
    )

    with pytest.raises(PublicFetchError) as caught:
        fetch_public_url("https://jobs.example.com/")
    assert caught.value.code == "too_large"


def test_http_request_uses_public_host_header_and_enforces_stream_size(monkeypatch):
    calls = []

    class Response:
        status = 200

        def __init__(self):
            self.body = b"12345"

        def getheader(self, name, default=None):
            return {"Content-Encoding": "identity", "Content-Type": "text/plain"}.get(name, default)

        def read(self, size):
            chunk, self.body = self.body[:size], self.body[size:]
            return chunk

        def close(self):
            calls.append(("response_closed",))

    class Connection:
        sock = None

        def __init__(self, host, port, address, timeout):
            calls.append(("connect", host, port, address, timeout))

        def putrequest(self, method, path, *, skip_host, skip_accept_encoding):
            calls.append(("request", method, path, skip_host, skip_accept_encoding))

        def putheader(self, name, value):
            calls.append(("header", name, value))

        def endheaders(self):
            pass

        def getresponse(self):
            return Response()

        def close(self):
            pass

    monkeypatch.setattr(discovery, "MAX_RESPONSE_BYTES", 4)
    monkeypatch.setattr(discovery, "_PinnedHTTPConnection", Connection)
    target = discovery._target("http://jobs.example.com/careers")

    with pytest.raises(PublicFetchError) as caught:
        discovery._request_once(target, "93.184.216.34", discovery._Budget(time.monotonic() + 2))

    assert caught.value.code == "too_large"
    assert calls[0][:4] == ("connect", "jobs.example.com", 80, "93.184.216.34")
    assert calls[1] == ("request", "GET", "/careers", True, True)
    assert ("header", "Host", "jobs.example.com") in calls
    assert ("header", "Accept-Encoding", "identity") in calls
    assert sum(call[1] == "Host" for call in calls if call[0] == "header") == 1
    assert ("response_closed",) in calls


@pytest.fixture
def wire(monkeypatch):
    client, server = socket.socketpair()
    client.setblocking(False)
    monkeypatch.setattr(discovery, "_dial", lambda *_: client)
    try:
        yield client, server
    finally:
        client.close()
        server.close()


@pytest.mark.parametrize("phase", ["headers", "body"])
def test_absolute_deadline_covers_trickling_response(wire, monkeypatch, phase):
    _, server = wire
    monkeypatch.setattr(discovery, "REQUEST_TIMEOUT_SECONDS", 0.18)
    headers = b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 40\r\n\r\n"

    def trickle():
        pieces = (
            list(map(bytes, ([value] for value in headers)))
            if phase == "headers"
            else [headers] + [b"x"] * 40
        )
        try:
            for part in pieces:
                server.sendall(part)
                time.sleep(0.02)
        except OSError:
            pass

    sender = threading.Thread(target=trickle, daemon=True)
    sender.start()
    started = time.monotonic()
    with pytest.raises(PublicFetchError, match="timed out"):
        fetch_public_url("http://93.184.216.34/")
    assert time.monotonic() - started < 0.55
    assert wire[0].fileno() == -1


def test_aggregate_headers_content_type_and_success_cleanup(wire, monkeypatch):
    server = wire[1]
    monkeypatch.setattr(discovery._HeaderReader, "headers_remaining", 150)
    server.sendall(
        b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nX-Long: " + b"x" * 400 + b"\r\n\r\n"
    )
    with pytest.raises(PublicFetchError) as caught:
        fetch_public_url("http://93.184.216.34/")
    assert caught.value.code == "headers_too_large"
    assert wire[0].fileno() == -1


@pytest.mark.parametrize(
    ("media", "allowed"), [("application/pdf", False), ("application/json", True)]
)
def test_media_type_validation_and_socket_cleanup(wire, media, allowed):
    wire[1].sendall(
        f"HTTP/1.1 200 OK\r\nContent-Type: {media}\r\nContent-Length: 2\r\n\r\n{{}}".encode()
    )
    if allowed:
        assert fetch_public_url("http://93.184.216.34/").body == b"{}"
    else:
        with pytest.raises(PublicFetchError) as caught:
            fetch_public_url("http://93.184.216.34/")
        assert caught.value.code == "content_type"
    assert wire[0].fileno() == -1


@pytest.mark.parametrize("phase", ["wrap", "handshake"])
def test_tls_failure_closes_socket(wire, monkeypatch, phase):
    client = wire[0]

    class Context:
        def wrap_socket(self, sock, **_kwargs):
            if phase == "wrap":
                raise ssl.SSLError("synthetic")
            return self

        def do_handshake(self):
            raise ssl.SSLError("synthetic")

        def close(self):
            client.close()

    monkeypatch.setattr(discovery.ssl, "create_default_context", Context)
    with pytest.raises(PublicFetchError, match="could not be fetched"):
        fetch_public_url("https://93.184.216.34/")
    assert client.fileno() == -1


def test_dns_is_bounded_without_unlimited_pending_resolution(monkeypatch):
    release, entered = threading.Event(), threading.Event()

    def resolve(*_args, **_kwargs):
        entered.set()
        release.wait(2)
        return records("93.184.216.34")

    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(discovery, "_DNS_SLOTS", slots)
    monkeypatch.setattr(discovery, "DNS_TIMEOUT_SECONDS", 0.15)
    monkeypatch.setattr(discovery.socket, "getaddrinfo", resolve)
    try:
        with pytest.raises(PublicFetchError, match="timed out"):
            fetch_public_url("http://jobs.example.com/")
        assert entered.is_set()
        with pytest.raises(PublicFetchError) as caught:
            fetch_public_url("http://other.example.com/")
        assert caught.value.code == "busy"
    finally:
        release.set()
    assert slots.acquire(timeout=1)
    slots.release()


def test_cancel_idle_socket_and_bound_fetch_concurrency(wire, monkeypatch):
    cancel = threading.Event()
    monkeypatch.setattr(discovery, "_FETCH_SLOTS", threading.BoundedSemaphore(1))
    errors = []

    def call():
        try:
            fetch_public_url("http://93.184.216.34/", cancel=cancel)
        except PublicFetchError as exc:
            errors.append(exc.code)

    worker = threading.Thread(target=call, daemon=True)
    worker.start()
    wire[1].settimeout(1)
    assert wire[1].recv(4096).startswith(b"GET ")
    with pytest.raises(PublicFetchError) as caught:
        fetch_public_url("http://93.184.216.34/")
    assert caught.value.code == "busy"
    cancel.set()
    worker.join(0.6)
    assert errors == ["cancelled"]
    assert wire[0].fileno() == -1


@pytest.mark.parametrize(
    ("translated", "expected"),
    [
        ("64:ff9b::5db8:d822", "93.184.216.34"),
        ("64:ff9b::7f00:1", None),
        ("64:ff9b::101:101", None),
    ],
)
def test_nat64_never_dials_translation_and_rejects_unmatched_answers(
    monkeypatch, translated, expected
):
    monkeypatch.setattr(
        discovery.socket, "getaddrinfo", lambda *_a, **_k: records(translated, "93.184.216.34")
    )
    target = discovery._target("https://public.example/")
    budget = discovery._Budget(time.monotonic() + 2)
    if expected is None:
        with pytest.raises(PublicFetchError) as caught:
            discovery._resolve_public(target, budget)
        assert caught.value.code == "blocked_host"
    else:
        assert discovery._resolve_public(target, budget) == expected

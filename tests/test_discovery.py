import socket
import ssl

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
        lambda target, _address, _deadline: requests.append(target.url)
        or (302, "http://other.example.net/careers", None, b""),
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
        lambda target, _address, _deadline: requests.append(target.url)
        or (302, "/next", None, b""),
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

    class StubContext:
        verify_mode = ssl.CERT_REQUIRED
        check_hostname = True
        post_handshake_auth = None

        def wrap_socket(self, sock, *, server_hostname):
            calls.append(("sni", server_hostname))
            return sock

        def set_alpn_protocols(self, _protocols):
            pass

    monkeypatch.setattr(
        discovery.socket,
        "create_connection",
        lambda address, *_args: calls.append(("connect", address)) or StubSocket(),
    )
    monkeypatch.setattr(discovery.ssl, "create_default_context", lambda: StubContext())
    connection_type = (
        discovery._PinnedHTTPSConnection if scheme == "https" else discovery._PinnedHTTPConnection
    )
    connection = connection_type(
        "jobs.example.com", 443 if scheme == "https" else 80, "93.184.216.34", 1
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
            return {"Content-Encoding": "identity"}.get(name, default)

        def read(self, size):
            chunk, self.body = self.body[:size], self.body[size:]
            return chunk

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
        discovery._request_once(target, "93.184.216.34", discovery.time.monotonic() + 2)

    assert caught.value.code == "too_large"
    assert calls[0][:4] == ("connect", "jobs.example.com", 80, "93.184.216.34")
    assert calls[1] == ("request", "GET", "/careers", True, True)
    assert ("header", "Host", "jobs.example.com") in calls
    assert ("header", "Accept-Encoding", "identity") in calls
    assert sum(call[1] == "Host" for call in calls if call[0] == "header") == 1

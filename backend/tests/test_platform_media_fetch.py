import io
import socket
import time

import pytest

from app import platform_media_fetch as fetch


def _address(ip):
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    sockaddr = (ip, 443, 0, 0) if family == socket.AF_INET6 else (ip, 443)
    return family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", sockaddr


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.1.2.3", "169.254.169.254", "100.64.0.1", "::1", "::ffff:127.0.0.1", "2002:0a00:0001::"])
def test_dns_rejects_private_and_tunneled_addresses(monkeypatch, ip):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args: [_address(ip)])
    with pytest.raises(fetch.MediaFetchError, match="不可访问"):
        fetch._resolve("example.test", time.monotonic() + 5)


def test_dns_rejects_mixed_public_private_and_preserves_pinned_address(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args: [_address("8.8.8.8"), _address("127.0.0.1")])
    with pytest.raises(fetch.MediaFetchError):
        fetch._resolve("example.test", time.monotonic() + 5)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args: [_address("8.8.8.8")])
    assert fetch._resolve("example.test", time.monotonic() + 5)[0][3] == ("8.8.8.8", 443)


@pytest.mark.parametrize("url", ["http://example.test/a", "https://user:secret@example.test/a",
                                  "https://example.test:8443/a", "https://example.test/a#fragment",
                                  "https://example.test/a\r\nInjected: x"])
def test_invalid_target_never_exposes_url(url):
    with pytest.raises(fetch.MediaFetchError) as error:
        fetch._target(url)
    assert url not in str(error.value)


def test_connect_uses_verified_socket_address_and_original_tls_hostname(monkeypatch):
    calls = []

    class RawSocket:
        def settimeout(self, timeout): calls.append(("timeout", timeout))
        def connect(self, address): calls.append(("connect", address))
        def close(self): calls.append(("close",))

    class Context:
        def wrap_socket(self, raw, server_hostname):
            calls.append(("tls", server_hostname))
            return raw

    monkeypatch.setattr(socket, "socket", lambda *args: RawSocket())
    monkeypatch.setattr(fetch.ssl, "create_default_context", lambda: Context())
    connection = fetch._PinnedConnection("media.example", (socket.AF_INET, socket.SOCK_STREAM,
                                        socket.IPPROTO_TCP, ("8.8.8.8", 443)), time.monotonic() + 5)
    connection.connect()
    assert ("connect", ("8.8.8.8", 443)) in calls
    assert ("tls", "media.example") in calls


class FakeResponse:
    def __init__(self, status=200, headers=None, body=b"media"):
        self.status = status
        self.headers = headers or {"Content-Type": "video/mp4"}
        self.body = io.BytesIO(body)

    def getheader(self, name):
        return self.headers.get(name)

    def read1(self, size):
        return self.body.read(size)


def test_redirect_is_rechecked_and_media_is_bounded(monkeypatch):
    hosts = []
    responses = iter([FakeResponse(302, {"Location": "https://second.test/file?secret=abc"}),
                      FakeResponse(200, {"Content-Type": "video/mp4", "Content-Length": "5"}, b"media")])
    monkeypatch.setattr(fetch, "_resolve", lambda host, deadline: hosts.append(host) or ["pinned"])

    class FakeConnection:
        sock = None
        def __init__(self, host, address, deadline): pass
        def request(self, *args, **kwargs): pass
        def getresponse(self): return next(responses)
        def close(self): pass

    monkeypatch.setattr(fetch, "_PinnedConnection", FakeConnection)
    result = io.BytesIO()
    assert fetch.fetch_media("https://first.test/file", result, max_bytes=10) == 5
    assert result.getvalue() == b"media"
    assert hosts == ["first.test", "second.test"]


def test_redirect_to_private_address_is_rejected_before_connecting(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *args: [
        _address("8.8.8.8" if host == "public.test" else "127.0.0.1")
    ])
    connections = []

    class FakeConnection:
        sock = None
        def __init__(self, host, address, deadline): connections.append(host)
        def request(self, *args, **kwargs): pass
        def getresponse(self): return FakeResponse(302, {"Location": "https://127.0.0.1/private"})
        def close(self): pass

    monkeypatch.setattr(fetch, "_PinnedConnection", FakeConnection)
    with pytest.raises(fetch.MediaFetchError, match="不可访问"):
        fetch.fetch_media("https://public.test/video", io.BytesIO())
    assert connections == ["public.test"]


def test_output_host_allowlist_applies_to_each_redirect(monkeypatch):
    monkeypatch.setattr(fetch, "_resolve", lambda host, deadline: ["pinned"])
    connections = []

    class FakeConnection:
        sock = None
        def __init__(self, host, address, deadline): connections.append(host)
        def request(self, *args, **kwargs): pass
        def getresponse(self): return FakeResponse(302, {"Location": "https://other.test/file"})
        def close(self): pass

    monkeypatch.setattr(fetch, "_PinnedConnection", FakeConnection)
    with pytest.raises(fetch.MediaFetchError, match="允许列表"):
        fetch.fetch_media("https://allowed.test/file", io.BytesIO(), allowed_hosts=frozenset({"allowed.test"}))
    assert connections == ["allowed.test"]


def test_provider_output_host_wildcard_is_label_bounded_and_rechecked(monkeypatch):
    monkeypatch.setattr(fetch, "_resolve", lambda host, deadline: ["pinned"])
    connections = []

    class FakeConnection:
        sock = None
        def __init__(self, host, address, deadline): connections.append(host)
        def request(self, *args, **kwargs): pass
        def getresponse(self): return FakeResponse(302, {"Location": "https://cdn.elsewhere.test/file"})
        def close(self): pass

    monkeypatch.setattr(fetch, "_PinnedConnection", FakeConnection)
    with pytest.raises(fetch.MediaFetchError, match="允许列表"):
        fetch.fetch_media("https://arkdocs.tos-cn-beijing.volces.com/result.mp4", io.BytesIO(),
                          allowed_hosts=frozenset({"*.volces.com"}))
    assert connections == ["arkdocs.tos-cn-beijing.volces.com"]
    assert not fetch._host_allowed("volces.com", frozenset({"*.volces.com"}))
    assert not fetch._host_allowed("examplevolces.com", frozenset({"*.volces.com"}))


@pytest.mark.parametrize("headers,body", [
    ({"Content-Type": "text/html"}, b"hello"),
    ({"Content-Type": "video/mp4", "Content-Length": "11"}, b"media"),
    ({"Content-Type": "video/mp4", "Content-Encoding": "gzip"}, b"media"),
    ({"Content-Type": "video/mp4", "Content-Length": "9"}, b"media"),
    ({"Content-Type": "video/mp4"}, b"a" * 11),
])
def test_invalid_response_fails_without_guessing_length(monkeypatch, headers, body):
    monkeypatch.setattr(fetch, "_resolve", lambda host, deadline: ["pinned"])

    class FakeConnection:
        sock = None
        def __init__(self, host, address, deadline): pass
        def request(self, *args, **kwargs): pass
        def getresponse(self): return FakeResponse(200, headers, body)
        def close(self): pass

    monkeypatch.setattr(fetch, "_PinnedConnection", FakeConnection)
    with pytest.raises(fetch.MediaFetchError):
        fetch.fetch_media("https://example.test/result?secret=abc", io.BytesIO(), max_bytes=10)


def test_open_media_stream_returns_bounded_image_chunks(monkeypatch):
    monkeypatch.setattr(fetch, "_resolve", lambda host, deadline: ["pinned"])

    class FakeConnection:
        sock = None
        def __init__(self, host, address, deadline): pass
        def request(self, *args, **kwargs): pass
        def getresponse(self):
            return FakeResponse(200, {"Content-Type": "image/png", "Content-Length": "4"}, b"png!")
        def close(self): pass

    monkeypatch.setattr(fetch, "_PinnedConnection", FakeConnection)
    stream = fetch.open_media_stream(
        "https://aigc-image.cos.myqcloud.com/result.png",
        allowed_hosts=frozenset({"aigc-image.cos.myqcloud.com"}),
    )
    try:
        assert stream.content_type == "image/png"
        assert stream.content_length == 4
        assert b"".join(stream.iter_chunks()) == b"png!"
    finally:
        stream.close()


def test_open_media_stream_rechecks_redirect_allowlist(monkeypatch):
    monkeypatch.setattr(fetch, "_resolve", lambda host, deadline: ["pinned"])
    responses = iter([
        FakeResponse(302, {"Location": "https://other.example/result.png"}),
    ])
    connections = []

    class FakeConnection:
        sock = None
        def __init__(self, host, address, deadline): connections.append(host)
        def request(self, *args, **kwargs): pass
        def getresponse(self): return next(responses)
        def close(self): pass

    monkeypatch.setattr(fetch, "_PinnedConnection", FakeConnection)
    with pytest.raises(fetch.MediaFetchError, match="允许列表"):
        fetch.open_media_stream(
            "https://aigc-image.cos.myqcloud.com/result.png",
            allowed_hosts=frozenset({"aigc-image.cos.myqcloud.com"}),
        )
    assert connections == ["aigc-image.cos.myqcloud.com"]

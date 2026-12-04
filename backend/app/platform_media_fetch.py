"""Bounded HTTPS media reads for platform metering.

Addresses are checked and pinned before connecting; redirects are revalidated.
This module is not a general-purpose proxy and never accepts credentials.
"""

import concurrent.futures
import http.client
import ipaddress
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from typing import BinaryIO
from urllib.parse import quote, urljoin, urlsplit


class MediaFetchError(ValueError):
    """A remote media source cannot be read safely."""


@dataclass
class MediaStream:
    """An already validated upstream media response with bounded streaming."""

    connection: http.client.HTTPSConnection
    response: http.client.HTTPResponse
    content_type: str
    content_length: int | None
    deadline: float
    max_bytes: int
    first_chunk: bytes

    def iter_chunks(self):
        total = 0
        pending = self.first_chunk
        while True:
            remaining = _remaining(self.deadline)
            if self.connection.sock is not None:
                self.connection.sock.settimeout(remaining)
            chunk, pending = pending, b""
            if not chunk:
                chunk = self.response.read1(min(65536, self.max_bytes - total + 1))
            if not chunk:
                break
            total += len(chunk)
            if total > self.max_bytes:
                raise MediaFetchError("媒体大小超出限制")
            yield chunk
        if total == 0 or (self.content_length is not None and total != self.content_length):
            raise MediaFetchError("媒体内容不完整")

    def close(self) -> None:
        self.connection.close()


def open_media_stream(
    url: str,
    *,
    allowed_hosts: frozenset[str],
    max_bytes: int = 256 * 1024 * 1024,
    timeout_seconds: float = 30,
    max_redirects: int = 3,
) -> MediaStream:
    """Open a bounded image/audio/video stream after validating every hop."""
    if max_bytes <= 0 or timeout_seconds <= 0 or max_redirects < 0 or not allowed_hosts:
        raise MediaFetchError("媒体读取参数无效")
    deadline = time.monotonic() + timeout_seconds
    current = url
    for redirect in range(max_redirects + 1):
        host, path = _target(current)
        if not _host_allowed(host, allowed_hosts):
            raise MediaFetchError("媒体来源不在允许列表中")
        addresses = _resolve(host, deadline)
        redirect_target = None
        for address in addresses:
            connection = _PinnedConnection(host, address, deadline)
            keep_open = False
            try:
                connection.request(
                    "GET", path,
                    headers={
                        "Accept": "image/*,audio/*,video/*,application/octet-stream",
                        "Accept-Encoding": "identity",
                        "Connection": "close",
                    },
                )
                response = connection.getresponse()
                if response.status in _REDIRECTS:
                    location = response.getheader("Location")
                    if not location or redirect == max_redirects:
                        raise MediaFetchError("媒体重定向无效")
                    redirect_target = urljoin(current, location)
                    break
                if response.status != 200:
                    raise MediaFetchError("媒体来源不可用")
                content_type = (response.getheader("Content-Type") or "").split(";", 1)[0].strip().lower()
                if not (content_type.startswith(("image/", "audio/", "video/"))
                        or content_type == "application/octet-stream"):
                    raise MediaFetchError("媒体类型不受支持")
                if (response.getheader("Content-Encoding") or "identity").lower().strip() != "identity":
                    raise MediaFetchError("媒体编码不受支持")
                raw_length = response.getheader("Content-Length")
                if raw_length is not None and (
                    not raw_length.isdecimal() or int(raw_length) <= 0 or int(raw_length) > max_bytes
                ):
                    raise MediaFetchError("媒体大小超出限制")
                if connection.sock is not None:
                    connection.sock.settimeout(_remaining(deadline))
                first_chunk = response.read1(min(65536, max_bytes + 1))
                if not first_chunk:
                    raise MediaFetchError("媒体内容不完整")
                if len(first_chunk) > max_bytes:
                    raise MediaFetchError("媒体大小超出限制")
                keep_open = True
                return MediaStream(
                    connection=connection,
                    response=response,
                    content_type=content_type,
                    content_length=int(raw_length) if raw_length is not None else None,
                    deadline=deadline,
                    max_bytes=max_bytes,
                    first_chunk=first_chunk,
                )
            except (OSError, ssl.SSLError, http.client.HTTPException):
                continue
            finally:
                if not keep_open:
                    connection.close()
        if redirect_target is not None:
            current = redirect_target
            continue
        raise MediaFetchError("媒体连接失败") from None


_DNS_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="media-dns")
_DNS_SLOTS = threading.BoundedSemaphore(4)
_REDIRECTS = {301, 302, 303, 307, 308}


def _host_allowed(host: str, allowed_hosts: frozenset[str]) -> bool:
    normalized = host.lower().rstrip(".")
    for entry in allowed_hosts:
        rule = entry.lower().rstrip(".")
        if rule.startswith("*."):
            suffix = rule[1:]
            if normalized.endswith(suffix) and normalized != suffix[1:]:
                return True
        elif normalized == rule:
            return True
    return False


def _remaining(deadline: float) -> float:
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise MediaFetchError("媒体读取超时")
    return seconds


def _target(url: str) -> tuple[str, str]:
    try:
        if not isinstance(url, str) or not 1 <= len(url) <= 8192:
            raise MediaFetchError("媒体地址无效")
        parsed = urlsplit(url)
        host = parsed.hostname
        if (parsed.scheme.lower() != "https" or not host or parsed.username is not None
                or parsed.password is not None or parsed.port not in (None, 443) or parsed.fragment
                or any(ord(char) < 32 for char in url)):
            raise MediaFetchError("媒体地址无效")
        host = host.encode("idna").decode("ascii")
        if "%" in host or not host or len(host) > 253:
            raise MediaFetchError("媒体地址无效")
        path = quote(parsed.path or "/", safe="/%:@!$&'()*+,;=-._~")
        if parsed.query:
            path += "?" + quote(parsed.query, safe="/%:@!$&'()*+,;=?-._~")
        return host, path
    except (UnicodeError, ValueError) as error:
        if isinstance(error, MediaFetchError):
            raise
        raise MediaFetchError("媒体地址无效") from error


def _resolve(host: str, deadline: float) -> list[tuple]:
    if not _DNS_SLOTS.acquire(blocking=False):
        raise MediaFetchError("媒体地址解析繁忙")
    try:
        future = _DNS_POOL.submit(socket.getaddrinfo, host, 443, 0, socket.SOCK_STREAM)
    except Exception:
        _DNS_SLOTS.release()
        raise MediaFetchError("媒体地址解析失败") from None
    future.add_done_callback(lambda _: _DNS_SLOTS.release())
    try:
        results = future.result(timeout=_remaining(deadline))
    except (OSError, concurrent.futures.TimeoutError):
        raise MediaFetchError("媒体地址解析失败") from None
    if not results:
        raise MediaFetchError("媒体地址解析失败")
    addresses = []
    for family, socktype, protocol, _, sockaddr in results:
        try:
            address = ipaddress.ip_address(sockaddr[0])
        except ValueError:
            raise MediaFetchError("媒体地址解析结果无效") from None
        if (not address.is_global or address.is_multicast or address.is_reserved
                or address.is_loopback or address.is_link_local or address.is_unspecified):
            raise MediaFetchError("媒体地址不可访问")
        if isinstance(address, ipaddress.IPv6Address):
            if address.sixtofour is not None or address.teredo is not None:
                raise MediaFetchError("媒体地址不可访问")
            if address.ipv4_mapped is not None and not address.ipv4_mapped.is_global:
                raise MediaFetchError("媒体地址不可访问")
        if family not in (socket.AF_INET, socket.AF_INET6) or socktype != socket.SOCK_STREAM:
            raise MediaFetchError("媒体地址解析结果无效")
        addresses.append((family, socktype, protocol, sockaddr))
    return addresses


class _PinnedConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, address: tuple, deadline: float):
        super().__init__(host, 443, timeout=_remaining(deadline), context=ssl.create_default_context())
        self._pinned = address
        self._deadline = deadline

    def connect(self) -> None:
        family, socktype, protocol, sockaddr = self._pinned
        raw = socket.socket(family, socktype, protocol)
        try:
            raw.settimeout(_remaining(self._deadline))
            raw.connect(sockaddr)
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def fetch_media(url: str, destination: BinaryIO, *, max_bytes: int = 100 * 1024 * 1024,
                timeout_seconds: float = 30, max_redirects: int = 3,
                allowed_hosts: frozenset[str] | None = None,
                response_metadata: dict[str, str] | None = None) -> int:
    """Write a bounded media response to a caller-owned temporary file."""
    if max_bytes <= 0 or timeout_seconds <= 0 or max_redirects < 0:
        raise MediaFetchError("媒体读取参数无效")
    deadline = time.monotonic() + timeout_seconds
    current = url
    for redirect in range(max_redirects + 1):
        host, path = _target(current)
        if allowed_hosts is not None and not _host_allowed(host, allowed_hosts):
            raise MediaFetchError("媒体来源不在允许列表中")
        addresses = _resolve(host, deadline)
        for address in addresses:
            connection = _PinnedConnection(host, address, deadline)
            count = 0
            try:
                connection.request("GET", path, headers={"Accept": "audio/*,video/*,application/octet-stream", "Accept-Encoding": "identity", "Connection": "close"})
                response = connection.getresponse()
                if response.status in _REDIRECTS:
                    location = response.getheader("Location")
                    if not location or redirect == max_redirects:
                        raise MediaFetchError("媒体重定向无效")
                    current = urljoin(current, location)
                    break
                if response.status != 200:
                    raise MediaFetchError("媒体来源不可用")
                content_type = (response.getheader("Content-Type") or "").split(";", 1)[0].strip().lower()
                if not (content_type.startswith(("audio/", "video/")) or content_type == "application/octet-stream"):
                    raise MediaFetchError("媒体类型不受支持")
                if response_metadata is not None:
                    response_metadata["content_type"] = content_type
                encoding = (response.getheader("Content-Encoding") or "identity").lower().strip()
                if encoding != "identity":
                    raise MediaFetchError("媒体编码不受支持")
                length = response.getheader("Content-Length")
                if length is not None and (not length.isdecimal() or int(length) <= 0 or int(length) > max_bytes):
                    raise MediaFetchError("媒体大小超出限制")
                while True:
                    remaining = _remaining(deadline)
                    if connection.sock is not None:
                        connection.sock.settimeout(remaining)
                    chunk = response.read1(min(65536, max_bytes - count + 1))
                    if not chunk:
                        break
                    count += len(chunk)
                    if count > max_bytes:
                        raise MediaFetchError("媒体大小超出限制")
                    destination.write(chunk)
                if count == 0 or (length is not None and count != int(length)):
                    raise MediaFetchError("媒体内容不完整")
                return count
            except (OSError, ssl.SSLError, http.client.HTTPException):
                if count:
                    raise MediaFetchError("媒体读取中断") from None
            finally:
                connection.close()
        else:
            raise MediaFetchError("媒体连接失败") from None

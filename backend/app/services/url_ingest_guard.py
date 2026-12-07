"""SSRF-hardened URL fetcher for admin textbook/document ingestion (Phase 5 — T5.2).

Defends against:
- non-HTTP(S) schemes (file://, ftp://, gopher://, data://, javascript:)
- embedded credentials (user:pass@host)
- non-standard ports (only 80 and 443 are permitted)
- loopback, private RFC1918/ULA, link-local (incl. 169.254.169.254 cloud metadata),
  multicast, reserved, unspecified, and IPv4-mapped IPv6 addresses
- localhost / *.local / *.internal / *.localhost hostnames
- SSRF bypass via HTTP redirects (re-validates every hop up to max_redirects)
- unbounded response bodies (streams with strict byte cap + timeout)
"""

from __future__ import annotations

import ipaddress
import socket
from typing import Callable
from urllib.parse import urljoin, urlparse

import httpx

from app.core.config import get_settings

ALLOWED_SCHEMES = frozenset({"http", "https"})
ALLOWED_PORTS = frozenset({80, 443})
BLOCKED_HOST_SUFFIXES = (".local", ".internal", ".localhost", ".localdomain", ".home.arpa")
BLOCKED_HOSTNAMES = frozenset({"localhost", "metadata.google.internal", "metadata"})

DnsResolver = Callable[[str, int], list[str]]


class UnsafeUrlError(ValueError):
    """Raised when a URL fails SSRF validation or download safety checks."""


def _is_blocked_ip(raw_ip: str) -> bool:
    try:
        ip = ipaddress.ip_address(raw_ip.split("%", 1)[0])
    except ValueError:
        return True
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or (isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.ip_network("100.64.0.0/10"))
    )


def _default_resolve(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for _family, _type, _proto, _canon, sockaddr in infos:
        addr = str(sockaddr[0])
        if addr not in ips:
            ips.append(addr)
    return ips


def validate_safe_ingest_url(
    url: str,
    *,
    resolve_dns: DnsResolver | None = None,
) -> tuple[str, list[str]]:
    """Validate an ingestion URL and return ``(normalized_url, resolved_public_ips)``."""
    cleaned = (url or "").strip()
    if not cleaned or len(cleaned) > 2048:
        raise UnsafeUrlError("نشانی URL نامعتبر یا بیش از حد طولانی است.")

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ALLOWED_SCHEMES:
        raise UnsafeUrlError("فقط پروتکل‌های http و https برای دریافت منبع مجاز هستند.")
    if parsed.username or parsed.password:
        raise UnsafeUrlError("وجود نام کاربری یا رمز عبور داخل URL مجاز نیست.")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise UnsafeUrlError("نام میزبان (hostname) در URL مشخص نیست.")
    if host in BLOCKED_HOSTNAMES or any(host.endswith(suf) for suf in BLOCKED_HOST_SUFFIXES):
        raise UnsafeUrlError("دسترسی به میزبان‌های محلی یا داخلی مجاز نیست (محافظ SSRF).")

    try:
        port = parsed.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise UnsafeUrlError("پورت URL نامعتبر است.") from exc
    if port not in ALLOWED_PORTS:
        raise UnsafeUrlError("فقط پورت‌های استاندارد ۸۰ و ۴۴۳ مجاز هستند (محافظ SSRF).")

    # Literal IP check.  NOTE: UnsafeUrlError subclasses ValueError, so the block
    # must never raise inside the `try` (Phase 14 audit finding: the swallowed
    # error let literal private IPs fall through to DNS resolution).
    try:
        ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        pass
    else:
        if _is_blocked_ip(host):
            raise UnsafeUrlError("دسترسی به نشانی IP خصوصی، داخلی یا metadata مجاز نیست (محافظ SSRF).")
        return cleaned, [host]

    resolver = resolve_dns or _default_resolve
    try:
        resolved_ips = resolver(host, port)
    except (socket.gaierror, OSError) as exc:
        raise UnsafeUrlError(f"تفکیک DNS برای میزبان «{host}» ناموفق بود.") from exc

    if not resolved_ips:
        raise UnsafeUrlError(f"هیچ نشانی IP معتبری برای «{host}» یافت نشد.")
    for ip_str in resolved_ips:
        if _is_blocked_ip(ip_str):
            raise UnsafeUrlError(
                "نشانی IP مقصد در بازهٔ خصوصی/داخلی/metadata قرار دارد و مسدود شد (محافظ SSRF)."
            )
    return cleaned, resolved_ips


async def fetch_safe_url_bytes(
    url: str,
    *,
    max_bytes: int | None = None,
    timeout_seconds: float | None = None,
    max_redirects: int = 3,
    resolve_dns: DnsResolver | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[bytes, str, str]:
    """Download a public HTTP(S) document with per-hop SSRF validation and byte cap.

    Returns ``(raw_bytes, final_url, content_type)``.
    """
    settings = get_settings()
    limit_bytes = (
        int(getattr(settings, "url_ingest_max_bytes", 20 * 1024 * 1024))
        if max_bytes is None
        else max(1024, int(max_bytes))
    )
    timeout = (
        float(getattr(settings, "url_ingest_timeout_seconds", 15.0))
        if timeout_seconds is None
        else max(1.0, float(timeout_seconds))
    )

    current_url, _ips = validate_safe_ingest_url(url, resolve_dns=resolve_dns)
    client_kwargs: dict[str, object] = {
        "follow_redirects": False,
        "timeout": httpx.Timeout(timeout),
        "headers": {"User-Agent": "Darsyar-SafeIngest/1.0"},
    }
    if transport is not None:
        client_kwargs["transport"] = transport

    async with httpx.AsyncClient(**client_kwargs) as client:  # type: ignore[arg-type]
        for hop in range(max_redirects + 1):
            async with client.stream("GET", current_url) as resp:
                if resp.status_code in {301, 302, 303, 307, 308}:
                    if hop >= max_redirects:
                        raise UnsafeUrlError("تعداد تغییرمسیرهای (redirect) URL بیش از حد مجاز است.")
                    location = resp.headers.get("location")
                    if not location:
                        raise UnsafeUrlError("پاسخ تغییرمسیر فاقد هدر Location است.")
                    next_url = urljoin(current_url, location)
                    current_url, _ips = validate_safe_ingest_url(next_url, resolve_dns=resolve_dns)
                    continue

                if resp.status_code >= 400:
                    raise UnsafeUrlError(f"دریافت نشانی با خطای HTTP {resp.status_code} مواجه شد.")

                declared_len = resp.headers.get("content-length")
                if declared_len and declared_len.isdigit() and int(declared_len) > limit_bytes:
                    raise UnsafeUrlError("حجم فایل در نشانی مقصد از سقف مجاز بیشتر است.")

                buf = bytearray()
                async for chunk in resp.aiter_bytes(65536):
                    buf.extend(chunk)
                    if len(buf) > limit_bytes:
                        raise UnsafeUrlError("حجم دریافت‌شده از نشانی مقصد از سقف مجاز فراتر رفت.")
                if not buf:
                    raise UnsafeUrlError("محتوای دریافت‌شده از نشانی مقصد خالی است.")
                content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
                return bytes(buf), current_url, content_type

    raise UnsafeUrlError("دریافت نشانی ناموفق بود.")

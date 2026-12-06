"""Pluggable async object storage layer (Phase 2 — T2.2).

Supports two backends with zero extra third-party packages:
  * ``LocalStorageBackend`` — default for local development/single-node setups;
    confines every path under ``root`` via ``is_relative_to`` and writes atomically.
  * ``S3StorageBackend`` — pure-stdlib AWS Signature Version 4 (``AWS4-HMAC-SHA256``)
    over the existing ``httpx`` async client; compatible with MinIO, ArvanCloud,
    AWS S3, and Cloudflare R2.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import hmac
import os
import time
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx

DEFAULT_LOCAL_STORAGE_ROOT = Path(__file__).resolve().parents[2] / "storage"
_EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


class StorageError(RuntimeError):
    """Base error for storage backend failures."""


class StorageObjectNotFound(StorageError):
    """Raised when an object does not exist in the storage backend."""


class InvalidStorageKeyError(ValueError):
    """Raised when a storage key attempts path traversal or contains forbidden characters."""


@dataclass(frozen=True, slots=True)
class StoredObject:
    backend: str  # "local" | "s3"
    key: str
    uri: str
    size_bytes: int
    content_type: str


def normalize_storage_key(key: str) -> str:
    """Validate and normalize a slash-delimited object key (blocks path traversal)."""
    raw = (key or "").strip()
    if not raw or "\x00" in raw or "\\" in raw:
        raise InvalidStorageKeyError("کلید ذخیره‌سازی نامعتبر است.")
    stripped = raw.lstrip("/")
    parts = [part for part in stripped.split("/") if part]
    if not parts or any(part in {".", ".."} for part in parts):
        raise InvalidStorageKeyError("کلید ذخیره‌سازی مجاز به پیمایش مسیر (..) نیست.")
    normalized = "/".join(parts)
    if len(normalized) > 900:
        raise InvalidStorageKeyError("طول کلید ذخیره‌سازی بیش از حد مجاز است.")
    return normalized


def validate_s3_endpoint_url(endpoint_url: str | None) -> str:
    cleaned = (endpoint_url or "").strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("آدرس S3 Endpoint باید با http:// یا https:// و نام میزبان معتبر شروع شود.")
    return cleaned


def _redact(text: str, *secrets: str | None) -> str:
    out = text
    for sec in secrets:
        if sec and len(sec) >= 4:
            out = out.replace(sec, "***")
    return out[:280]


def _sign_hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sigv4_headers(
    *,
    method: str,
    url: str,
    region: str,
    access_key: str,
    secret_key: str,
    payload_sha256: str,
    content_type: str | None = None,
    now: dt.datetime | None = None,
) -> dict[str, str]:
    """Compute AWS Signature Version 4 headers for an S3 HTTP request."""
    ts = (now or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc)
    amz_date = ts.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = ts.strftime("%Y%m%d")

    parsed = urlparse(url)
    host = parsed.netloc
    # Canonical URI preserves '/' separators while percent-encoding all other unsafe bytes.
    canonical_uri = quote(parsed.path or "/", safe="/-_.~")
    canonical_query = ""
    if parsed.query:
        pairs = []
        for item in parsed.query.split("&"):
            k, _, v = item.partition("=")
            pairs.append((quote(k, safe="-_.~"), quote(v, safe="-_.~")))
        pairs.sort()
        canonical_query = "&".join(f"{k}={v}" for k, v in pairs)

    headers_to_sign: dict[str, str] = {
        "host": host,
        "x-amz-content-sha256": payload_sha256,
        "x-amz-date": amz_date,
    }
    if content_type:
        headers_to_sign["content-type"] = content_type

    sorted_keys = sorted(headers_to_sign.keys())
    canonical_headers = "".join(f"{k}:{headers_to_sign[k].strip()}\n" for k in sorted_keys)
    signed_headers = ";".join(sorted_keys)

    canonical_request = "\n".join(
        [
            method.upper(),
            canonical_uri,
            canonical_query,
            canonical_headers,
            signed_headers,
            payload_sha256,
        ]
    )
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )

    k_date = _sign_hmac(f"AWS4{secret_key}".encode("utf-8"), date_stamp)
    k_region = _sign_hmac(k_date, region)
    k_service = _sign_hmac(k_region, "s3")
    k_signing = _sign_hmac(k_service, "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    authorization = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    out = {
        "x-amz-date": amz_date,
        "x-amz-content-sha256": payload_sha256,
        "Authorization": authorization,
    }
    if content_type:
        out["Content-Type"] = content_type
    return out


class StorageBackend(ABC):
    name: str

    @abstractmethod
    async def put_bytes(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> StoredObject: ...

    @abstractmethod
    async def get_bytes(self, key: str) -> bytes: ...

    @abstractmethod
    def open_stream(self, key: str, *, chunk_size: int = 65536) -> AsyncIterator[bytes]: ...

    @abstractmethod
    async def delete(self, key: str) -> bool: ...

    @abstractmethod
    async def exists(self, key: str) -> bool: ...

    @abstractmethod
    async def health_check(self) -> dict[str, Any]: ...


class LocalStorageBackend(StorageBackend):
    name = "local"

    def __init__(self, root: Path | str | None = None) -> None:
        base = Path(root) if root else DEFAULT_LOCAL_STORAGE_ROOT
        self.root = base.resolve()

    def resolve_path(self, key: str) -> Path:
        norm = normalize_storage_key(key)
        candidate = (self.root / norm).resolve()
        if not candidate.is_relative_to(self.root):
            raise InvalidStorageKeyError("مسیر فایل خارج از ریشهٔ ذخیره‌سازی است.")
        return candidate

    async def put_bytes(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> StoredObject:
        norm = normalize_storage_key(key)
        dest = self.resolve_path(norm)

        def _write() -> None:
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(f".{dest.name}.{os.getpid()}.tmp")
            try:
                tmp.write_bytes(data)
                os.replace(tmp, dest)
            finally:
                if tmp.exists():
                    tmp.unlink(missing_ok=True)

        await asyncio.to_thread(_write)
        return StoredObject(
            backend=self.name,
            key=norm,
            uri=str(dest),
            size_bytes=len(data),
            content_type=content_type,
        )

    async def get_bytes(self, key: str) -> bytes:
        path = self.resolve_path(key)
        if not path.is_file():
            raise StorageObjectNotFound(f"Local object not found: {key}")
        return await asyncio.to_thread(path.read_bytes)

    async def open_stream(self, key: str, *, chunk_size: int = 65536) -> AsyncIterator[bytes]:
        path = self.resolve_path(key)
        if not path.is_file():
            raise StorageObjectNotFound(f"Local object not found: {key}")
        with path.open("rb") as fh:
            while True:
                chunk = await asyncio.to_thread(fh.read, chunk_size)
                if not chunk:
                    break
                yield chunk

    async def delete(self, key: str) -> bool:
        path = self.resolve_path(key)
        if not path.is_file():
            return False
        await asyncio.to_thread(path.unlink, missing_ok=True)
        return True

    async def exists(self, key: str) -> bool:
        path = self.resolve_path(key)
        return await asyncio.to_thread(path.is_file)

    async def health_check(self) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            def _probe() -> None:
                self.root.mkdir(parents=True, exist_ok=True)
                probe = self.root / f".healthcheck-{os.getpid()}.tmp"
                probe.write_bytes(b"ok")
                probe.unlink(missing_ok=True)

            await asyncio.to_thread(_probe)
            latency_ms = round((time.perf_counter() - started) * 1000, 1)
            return {
                "ok": True,
                "backend": "local",
                "root": str(self.root),
                "latency_ms": latency_ms,
                "detail": "ذخیره‌سازی محلی در دسترس و قابل‌نوشتن است.",
            }
        except OSError as exc:
            return {
                "ok": False,
                "backend": "local",
                "root": str(self.root),
                "detail": f"خطا در دسترسی به پوشهٔ ذخیره‌سازی محلی: {exc}",
            }


class S3StorageBackend(StorageBackend):
    name = "s3"

    def __init__(
        self,
        *,
        endpoint_url: str,
        bucket: str,
        access_key_id: str,
        secret_access_key: str,
        region: str = "us-east-1",
        key_prefix: str = "",
        force_path_style: bool = True,
        timeout_seconds: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.endpoint_url = validate_s3_endpoint_url(endpoint_url)
        cleaned_bucket = (bucket or "").strip().strip("/")
        if not cleaned_bucket:
            raise ValueError("نام سطل (S3 Bucket) الزامی است.")
        if not (access_key_id or "").strip() or not (secret_access_key or "").strip():
            raise ValueError("کلیدهای دسترسی S3 (Access Key و Secret Key) الزامی هستند.")
        self.bucket = cleaned_bucket
        self.access_key_id = access_key_id.strip()
        self.secret_access_key = secret_access_key.strip()
        self.region = (region or "us-east-1").strip()
        self.key_prefix = (key_prefix or "").strip().strip("/")
        self.force_path_style = bool(force_path_style)
        self.timeout_seconds = float(timeout_seconds)
        self._transport = transport

    def full_key(self, key: str) -> str:
        norm = normalize_storage_key(key)
        if self.key_prefix and not norm.startswith(f"{self.key_prefix}/"):
            return f"{self.key_prefix}/{norm}"
        return norm

    def _bucket_url(self) -> str:
        if self.force_path_style:
            return f"{self.endpoint_url}/{self.bucket}"
        parsed = urlparse(self.endpoint_url)
        return f"{parsed.scheme}://{self.bucket}.{parsed.netloc}{parsed.path.rstrip('/')}"

    def _object_url(self, full_key: str) -> str:
        encoded = quote(full_key, safe="/-_.~")
        return f"{self._bucket_url()}/{encoded}"

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=self.timeout_seconds,
            transport=self._transport,
            follow_redirects=False,
        )

    async def put_bytes(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> StoredObject:
        norm = normalize_storage_key(key)
        fk = self.full_key(norm)
        url = self._object_url(fk)
        payload_hash = hashlib.sha256(data).hexdigest()
        headers = _sigv4_headers(
            method="PUT",
            url=url,
            region=self.region,
            access_key=self.access_key_id,
            secret_key=self.secret_access_key,
            payload_sha256=payload_hash,
            content_type=content_type,
        )
        async with self._client() as client:
            resp = await client.put(url, content=data, headers=headers)
        if resp.status_code not in {200, 201, 204}:
            raise StorageError(
                _redact(
                    f"S3 PUT failed ({resp.status_code}) for key={fk}: {resp.text[:160]}",
                    self.secret_access_key,
                )
            )
        return StoredObject(
            backend=self.name,
            key=norm,
            uri=f"s3://{self.bucket}/{fk}",
            size_bytes=len(data),
            content_type=content_type,
        )

    async def get_bytes(self, key: str) -> bytes:
        fk = self.full_key(key)
        url = self._object_url(fk)
        headers = _sigv4_headers(
            method="GET",
            url=url,
            region=self.region,
            access_key=self.access_key_id,
            secret_key=self.secret_access_key,
            payload_sha256=_EMPTY_SHA256,
        )
        async with self._client() as client:
            resp = await client.get(url, headers=headers)
        if resp.status_code == 404:
            raise StorageObjectNotFound(f"S3 object not found: {fk}")
        if resp.status_code != 200:
            raise StorageError(
                _redact(f"S3 GET failed ({resp.status_code}) for key={fk}", self.secret_access_key)
            )
        return resp.content

    async def open_stream(self, key: str, *, chunk_size: int = 65536) -> AsyncIterator[bytes]:
        fk = self.full_key(key)
        url = self._object_url(fk)
        headers = _sigv4_headers(
            method="GET",
            url=url,
            region=self.region,
            access_key=self.access_key_id,
            secret_key=self.secret_access_key,
            payload_sha256=_EMPTY_SHA256,
        )
        async with self._client() as client:
            async with client.stream("GET", url, headers=headers) as resp:
                if resp.status_code == 404:
                    raise StorageObjectNotFound(f"S3 object not found: {fk}")
                if resp.status_code != 200:
                    raise StorageError(
                        _redact(
                            f"S3 stream GET failed ({resp.status_code}) for key={fk}",
                            self.secret_access_key,
                        )
                    )
                async for chunk in resp.aiter_bytes(chunk_size=chunk_size):
                    if chunk:
                        yield chunk

    async def delete(self, key: str) -> bool:
        fk = self.full_key(key)
        url = self._object_url(fk)
        headers = _sigv4_headers(
            method="DELETE",
            url=url,
            region=self.region,
            access_key=self.access_key_id,
            secret_key=self.secret_access_key,
            payload_sha256=_EMPTY_SHA256,
        )
        async with self._client() as client:
            resp = await client.delete(url, headers=headers)
        if resp.status_code == 404:
            return False
        if resp.status_code not in {200, 202, 204}:
            raise StorageError(
                _redact(f"S3 DELETE failed ({resp.status_code}) for key={fk}", self.secret_access_key)
            )
        return True

    async def exists(self, key: str) -> bool:
        fk = self.full_key(key)
        url = self._object_url(fk)
        headers = _sigv4_headers(
            method="HEAD",
            url=url,
            region=self.region,
            access_key=self.access_key_id,
            secret_key=self.secret_access_key,
            payload_sha256=_EMPTY_SHA256,
        )
        async with self._client() as client:
            resp = await client.head(url, headers=headers)
        if resp.status_code == 200:
            return True
        if resp.status_code == 404:
            return False
        raise StorageError(
            _redact(f"S3 HEAD failed ({resp.status_code}) for key={fk}", self.secret_access_key)
        )

    async def health_check(self) -> dict[str, Any]:
        started = time.perf_counter()
        url = self._bucket_url()
        headers = _sigv4_headers(
            method="HEAD",
            url=url,
            region=self.region,
            access_key=self.access_key_id,
            secret_key=self.secret_access_key,
            payload_sha256=_EMPTY_SHA256,
        )
        try:
            async with self._client() as client:
                resp = await client.head(url, headers=headers)
            latency_ms = round((time.perf_counter() - started) * 1000, 1)
            if resp.status_code in {200, 204}:
                return {
                    "ok": True,
                    "backend": "s3",
                    "endpoint_url": self.endpoint_url,
                    "bucket": self.bucket,
                    "region": self.region,
                    "key_prefix": self.key_prefix,
                    "latency_ms": latency_ms,
                    "detail": f"اتصال به سطل S3 «{self.bucket}» برقرار است ({latency_ms}ms).",
                }
            return {
                "ok": False,
                "backend": "s3",
                "endpoint_url": self.endpoint_url,
                "bucket": self.bucket,
                "status_code": resp.status_code,
                "latency_ms": latency_ms,
                "detail": f"پاسخ ناموفق از سرور S3 (کد HTTP {resp.status_code}).",
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "backend": "s3",
                "endpoint_url": self.endpoint_url,
                "bucket": self.bucket,
                "detail": f"خطا در اتصال به S3: {_redact(str(exc), self.secret_access_key)}",
            }


def get_storage_backend(settings: Any | None = None) -> StorageBackend:
    """Instantiate the configured storage backend (``local`` default, or ``s3``)."""
    if settings is None:
        from app.core.config import get_settings

        settings = get_settings()

    backend_kind = str(getattr(settings, "storage_backend", "local") or "local").strip().lower()
    if backend_kind == "s3":
        return S3StorageBackend(
            endpoint_url=getattr(settings, "s3_endpoint_url", "") or "",
            bucket=getattr(settings, "s3_bucket", "") or "",
            access_key_id=getattr(settings, "s3_access_key_id", "") or "",
            secret_access_key=getattr(settings, "s3_secret_access_key", "") or "",
            region=getattr(settings, "s3_region", "us-east-1") or "us-east-1",
            key_prefix=getattr(settings, "s3_key_prefix", "") or "",
            force_path_style=bool(getattr(settings, "s3_force_path_style", True)),
            timeout_seconds=float(getattr(settings, "s3_timeout_seconds", 30.0) or 30.0),
        )
    local_root = (getattr(settings, "storage_local_root", "") or "").strip() or None
    return LocalStorageBackend(root=local_root)


def summarize_storage_config(settings: Any) -> dict[str, Any]:
    """Safe, non-secret status summary for the admin integrations UI."""
    kind = str(getattr(settings, "storage_backend", "local") or "local").strip().lower()
    local_root = (getattr(settings, "storage_local_root", "") or "").strip() or str(
        DEFAULT_LOCAL_STORAGE_ROOT
    )
    endpoint = (getattr(settings, "s3_endpoint_url", None) or "").strip() or None
    bucket = (getattr(settings, "s3_bucket", None) or "").strip() or None
    has_creds = bool(
        (getattr(settings, "s3_access_key_id", None) or "").strip()
        and (getattr(settings, "s3_secret_access_key", None) or "").strip()
    )
    return {
        "backend": kind,
        "local_root": local_root,
        "s3_endpoint_url": endpoint,
        "s3_bucket": bucket,
        "s3_region": getattr(settings, "s3_region", "us-east-1"),
        "s3_key_prefix": getattr(settings, "s3_key_prefix", "darsyar"),
        "s3_force_path_style": bool(getattr(settings, "s3_force_path_style", True)),
        "s3_configured": bool(endpoint and bucket and has_creds),
        "has_s3_credentials": has_creds,
    }

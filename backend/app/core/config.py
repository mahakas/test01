"""Application settings, loaded only from environment / `backend/.env`."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.runtime_config import get_runtime_overrides

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Typed settings. Provider URL, key and model names have no defaults on purpose."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Deployment environment. `production` turns weak secrets into a startup error
    # (see app.core.production_guard). Reads APP_ENV, falling back to ENVIRONMENT.
    app_env: str = Field(default="local", validation_alias=AliasChoices("APP_ENV", "ENVIRONMENT"))

    demo_mode: bool = False
    llm_base_url: str = Field(min_length=1)
    llm_api_key: str = Field(min_length=1)

    # Compare-mode only (test_ingest.py): A/B
    vision_model_a: str = Field(min_length=1)
    vision_model_b: str = Field(min_length=1)

    # Production ingestion: primary + optional escalation
    vision_model_primary: str = Field(min_length=1)
    vision_model_escalation: str | None = None
    tutor_model: str | None = None
    speech_to_text_model: str | None = None
    speech_synthesis_model: str | None = None
    speech_default_voice: str | None = None
    audio_base_url: str | None = None
    audio_api_key: str | None = None
    escalate_figures: bool = False
    # Human QA publishing gate: flag pages containing diagrams/images, markdown tables,
    # or display math formulas (`$$...$$` / `\[...\]`) as `needs_review` after extraction.
    require_qa_for_visuals: bool = True

    llm_timeout: float = Field(default=120, gt=0)
    max_concurrency: int = Field(default=3, ge=1)

    database_url: str = Field(min_length=1)

    # Optional legacy shared-password login. Unset by default; RBAC sessions are separate.
    admin_username: str = Field(default="admin", min_length=1)
    admin_password: str | None = None
    admin_session_ttl_seconds: int = Field(default=43200, gt=0)

    # Phase 1: master key material for the encrypted AI-provider vault (Fernet).
    # Never returned by any API. Falls back to a derived value in non-production.
    secret_key: str | None = None

    # Phase 1: quota / rate-limit engine. Redis is optional; without it the limiter
    # degrades to an in-process sliding window (single-worker only).
    redis_url: str | None = None
    rate_limit_enabled: bool = True
    # Behaviour when Redis is configured but unreachable. "fail_closed" refuses
    # sensitive auth requests (HTTP 503) instead of silently per-process limiting,
    # so a Redis outage cannot multiply every worker's budget in production.
    rate_limit_failure_mode: Literal["fail_open", "fail_closed"] = "fail_closed"

    # Comma-separated hosts the API is served on (TrustedHostMiddleware). "*" keeps
    # the legacy accept-any behaviour for development; production requires an
    # explicit list (see app.core.production_guard) so a forged Host header cannot
    # pass the CSRF same-origin comparison.
    allowed_hosts: str = "*"

    # Phase 6: Student SMS OTP authentication, plans, and payment providers
    auth_secret: str | None = None
    # Number of reverse proxies in front of the API (0 = ignore X-Forwarded-For).
    trusted_proxy_hops: int = Field(default=0, ge=0, le=10)
    user_session_ttl_seconds: int = Field(default=2592000, gt=0)
    # Production textbook access fails closed until an administrator assigns
    # the learner's current grade. Demo environments can still use unprofiled users.
    require_student_grade_profile: bool = True
    otp_ttl_seconds: int = Field(default=180, gt=0)
    otp_resend_seconds: int = Field(default=60, ge=0)
    otp_max_attempts: int = Field(default=5, ge=1)

    # Phone + password authentication (hotfix 2026-11-22).
    # Minimum password length for user-set passwords. The dev seed may opt in to a weaker
    # value through DEV_SEED_PASSWORD, which is refused in production by the guard.
    password_min_length: int = Field(default=8, ge=4, le=64)
    # Rate limits for password login and OTP flows (per IP and per normalized phone).
    login_ip_limit: int = Field(default=20, ge=1)
    login_ip_window_seconds: int = Field(default=900, gt=0)
    login_phone_limit: int = Field(default=8, ge=1)
    login_phone_window_seconds: int = Field(default=900, gt=0)
    otp_phone_limit: int = Field(default=5, ge=1)
    otp_phone_window_seconds: int = Field(default=3600, gt=0)
    # Short-lived handshake token issued after OTP verification for registration/recovery.
    auth_handshake_ttl_seconds: int = Field(default=900, gt=0)
    # Lifetime of the "re-authenticate before a sensitive admin action" grant.
    reauth_ttl_seconds: int = Field(default=300, gt=0)

    # Persistent development test account (Phase 4). Never enabled in production.
    dev_seed_enabled: bool = False
    dev_seed_apply_env: Literal["local", "development", "dev", "test", ""] = "local"
    dev_seed_name: str = ""
    dev_seed_phone: str = ""
    dev_seed_password: str = ""
    dev_seed_role: str = "user"
    # Only for the documented local test account (password "123"); never in production.
    dev_seed_allow_weak_password: bool = False

    # CSRF enforcement for cookie-authenticated mutations: "on" (origin check),
    # "strict" (origin check + double-submit token), or "off" (unsafe; tooling only).
    csrf_enforcement: Literal["on", "strict", "off"] = "on"
    # Exact public browser origins (comma-separated scheme://host[:port]). Empty
    # means compare against the request Host; never derive trust from X-Forwarded-Host.
    csrf_allowed_origins: str = ""

    sms_provider: Literal["demo", "kavenegar", "sms_ir", "webhook"] = "demo"
    sms_api_key: str | None = None
    sms_sender: str | None = None
    sms_template: str | None = None
    sms_webhook_url: str | None = None

    # ---- Phase 14 (T14.4) — observability, alerting & backup/restore ----
    # Prometheus /metrics access token (X-Metrics-Token). Required in production;
    # when unset outside production the endpoint stays open for local scraping.
    metrics_token: str | None = None
    # Optional webhook (Slack/Telegram/generic) receiving threshold alerts as JSON.
    alert_webhook_url: str | None = None
    alert_error_rate_threshold: float = 0.05
    alert_p95_ms_threshold: int = 300
    alert_min_sample: int = 20
    # Local backup directory (DB dumps + storage tree + manifests). Keep it outside
    # the web root; sync to S3-compatible storage with `backup_s3_prefix` configured.
    backup_dir: str = "backups"
    backup_keep: int = 7
    backup_s3_prefix: str | None = None
    payment_provider: Literal["demo", "zarinpal"] = "demo"
    zarinpal_merchant_id: str | None = None
    zarinpal_sandbox: bool = False
    public_app_url: str | None = None

    # Phase 2: textbook vector search. Use "pgvector" for Supabase PostgreSQL,
    # or "qdrant" for a Qdrant server.
    vector_backend: Literal["qdrant", "pgvector"] = "qdrant"
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_collection: str = "iran_textbooks_bge_m3"
    embedding_base_url: str | None = None
    embedding_api_key: str | None = None
    # Local BGE-M3 is deliberately the default. The provider option exists only for
    # compatibility with deployments that explicitly opt out of local embeddings.
    embedding_backend: Literal["local_bge_m3", "provider"] = "local_bge_m3"
    embedding_model: str = "BAAI/bge-m3"
    embedding_dimension: int = Field(default=1024, gt=0)
    local_embedding_model_path: str | None = None
    local_embedding_python: str | None = None

    # Phase 10 (ADR-PHASE-10): dual-read policy for the normalized chat messages.
    # "json" = legacy behaviour (JSON blob is the only read source); "dual" = read
    # the relational mirror after verifying checksum parity, with automatic JSON
    # fallback on any conflict. The Contract step (JSON removal) is out of scope.
    chat_message_read_mode: Literal["json", "dual"] = "json"

    # Recycle Bin retention. A soft-deleted chat stays restorable for this many
    # days; listing the bin purges anything older, so the promise in the settings
    # UI ("permanently deleted after N days") is enforced by the API itself.
    recycle_bin_retention_days: int = Field(default=30, ge=1, le=365)

    # Phase 2 (T2.2): Object storage abstraction ("local" dev default or S3-compatible
    # MinIO / ArvanCloud / AWS S3 using SigV4 over httpx).
    storage_backend: Literal["local", "s3"] = "local"
    storage_local_root: str = ""
    s3_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    s3_bucket: str | None = None
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_key_prefix: str = "darsyar"
    s3_force_path_style: bool = True
    s3_timeout_seconds: float = Field(default=30.0, gt=0, le=300)

    # Phase 2 (T2.3): Optional ClamAV malware scanning via clamd INSTREAM protocol.
    # "off" = disabled (local dev default), "warn" = block infected / log scanner errors,
    # "strict" = block infected AND fail-closed (503) if clamd is unreachable (prod recommended).
    clamav_mode: Literal["off", "warn", "strict"] = "off"
    clamav_host: str = "127.0.0.1"
    clamav_port: int = Field(default=3310, ge=1, le=65535)
    clamav_socket_path: str | None = None
    clamav_timeout_seconds: float = Field(default=5.0, gt=0, le=120)
    clamav_max_stream_bytes: int = Field(default=104_857_600, gt=0)

    # Phase 4 (T4.1): AI Gateway per-provider circuit breaker (Redis with in-process fallback).
    ai_circuit_breaker_enabled: bool = True
    ai_circuit_breaker_failure_threshold: int = Field(default=3, ge=1, le=50)
    ai_circuit_breaker_cooldown_seconds: float = Field(default=60.0, gt=0, le=3600)
    ai_circuit_breaker_half_open_max_calls: int = Field(default=1, ge=1, le=10)

    # Phase 5 (T5.1 / T5.2): Isolated PDF decode subprocess limits & safe URL ingestion.
    pdf_isolation_enabled: bool = True
    pdf_isolation_timeout_seconds: float = Field(default=30.0, gt=0.5, le=600)
    pdf_isolation_max_memory_mb: int = Field(default=1024, ge=128, le=16384)
    pdf_isolation_max_cpu_seconds: int = Field(default=25, ge=1, le=600)
    url_ingest_timeout_seconds: float = Field(default=15.0, gt=1.0, le=120)
    url_ingest_max_bytes: int = Field(default=20_971_520, ge=1024, le=104_857_600)

    # Phase 6 (T6.1–T6.4): Sub-page Parent-Child RAG chunking, optional reranker,
    # and official vs supplementary textbook source weighting.
    rag_chunk_max_chars: int = Field(default=900, ge=200, le=4000)
    rag_chunk_overlap_chars: int = Field(default=120, ge=0, le=800)
    rag_reranker_mode: Literal["off", "lexical_cross", "llm", "http"] = "lexical_cross"
    rag_reranker_url: str | None = None
    rag_reranker_api_key: str | None = None
    rag_reranker_model: str = "BAAI/bge-reranker-v2-m3"
    rag_reranker_timeout_seconds: float = Field(default=8.0, gt=0.5, le=120)
    rag_official_weight: float = Field(default=1.0, gt=0.0, le=5.0)
    rag_supplement_weight: float = Field(default=0.72, gt=0.0, le=5.0)

    # Phase 9 (T9.1–T9.3): Learning sciences — FSRS spaced repetition, BKT mastery,
    # and multi-type descriptive exam AI grading.
    flashcard_scheduler: Literal["sm2", "fsrs"] = "sm2"
    fsrs_desired_retention: float = Field(default=0.9, gt=0.5, lt=0.99)
    fsrs_maximum_interval_days: int = Field(default=36500, ge=30, le=36500)
    bkt_mastery_mode: Literal["off", "shadow", "blend", "bkt_only"] = "shadow"
    bkt_blend_weight: float = Field(default=0.5, ge=0.0, le=1.0)
    exam_enable_llm_grader: bool = False


@lru_cache
def _get_base_settings() -> Settings:
    """Return cached settings loaded purely from environment / .env."""
    return Settings()  # type: ignore[call-arg]


def get_base_settings() -> Settings:
    """Return un-overridden base settings from environment / .env."""
    return _get_base_settings()


def get_settings() -> Settings:
    """Return effective settings (base .env settings overlaid with admin runtime overrides)."""
    base = _get_base_settings()
    overrides = get_runtime_overrides()
    valid_updates = {k: v for k, v in overrides.items() if k in Settings.model_fields}
    effective = base.model_copy(update=valid_updates) if valid_updates else base
    if effective.embedding_backend == "local_bge_m3":
        # Prevent an old .env or DB runtime override from silently mixing 1536-D
        # provider vectors into the BGE-M3 namespace. Existing collections/tables
        # are not migrated or overwritten by this profile.
        effective = effective.model_copy(
            update={
                "embedding_model": "BAAI/bge-m3",
                "embedding_dimension": 1024,
                "qdrant_collection": "iran_textbooks_bge_m3",
            }
        )
    return effective


get_settings.cache_clear = _get_base_settings.cache_clear  # type: ignore[attr-defined]

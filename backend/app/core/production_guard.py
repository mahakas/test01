"""Startup guard for production deployments.

In `APP_ENV=production` (or `ENVIRONMENT=production`) the app refuses to start when
secrets still have their development values:

* A configured `ADMIN_PASSWORD` is a known-weak value, shorter than 12 characters, or a placeholder.
* `SECRET_KEY` is missing, shorter than 32 characters, or a placeholder.
* `AUTH_SECRET`, when set, is weak (it overrides SECRET_KEY as the session root).
* `DEMO_MODE` is enabled. Demo mode returns the SMS OTP code in API responses.
* `SMS_PROVIDER` or `PAYMENT_PROVIDER` is `demo`; demo gateways cannot authenticate
  real users or confirm real payments.
* `DEV_SEED_ENABLED` / `DEV_SEED_ALLOW_WEAK_PASSWORD` are enabled. Those create and keep
  the documented weak development test account.
* `CSRF_ENFORCEMENT` is "off", `RATE_LIMIT_ENABLED` is false, or `ALLOWED_HOSTS` is a
  wildcard — none of which a browser-facing production deployment may start with.
* `REDIS_URL` is missing, because the per-process rate limiter cannot enforce shared
  limits across workers.

The legacy shared-password route is always disabled in production. `ADMIN_PASSWORD` is
optional there; if an operator configures it anyway, it must be strong. Outside production
the admin password is optional and an unset value disables legacy login.
"""

from __future__ import annotations

from typing import Any

PRODUCTION_ENVS = frozenset({"production", "prod"})
WEAK_ADMIN_PASSWORDS = frozenset({"", "123", "admin", "password", "change_me", "changeme"})
MIN_ADMIN_PASSWORD_LEN = 12
MIN_SECRET_KEY_LEN = 32
PLACEHOLDER_PREFIXES = ("change_me", "replace_with")


def is_production(settings: Any) -> bool:
    return str(getattr(settings, "app_env", "") or "").strip().lower() in PRODUCTION_ENVS


def is_weak_admin_password(value: str | None) -> bool:
    cleaned = (value or "").strip()
    lowered = cleaned.lower()
    return (
        lowered in WEAK_ADMIN_PASSWORDS
        or len(cleaned) < MIN_ADMIN_PASSWORD_LEN
        or lowered.startswith(PLACEHOLDER_PREFIXES)
    )


def is_weak_secret_key(value: str | None) -> bool:
    cleaned = (value or "").strip()
    return len(cleaned) < MIN_SECRET_KEY_LEN or cleaned.lower().startswith(PLACEHOLDER_PREFIXES)


def production_violations(settings: Any) -> list[str]:
    problems: list[str] = []
    if bool(getattr(settings, "dev_seed_enabled", False)):
        problems.append(
            "DEV_SEED_ENABLED must be false in production (it creates a known test account)"
        )
    if bool(getattr(settings, "dev_seed_allow_weak_password", False)):
        problems.append("DEV_SEED_ALLOW_WEAK_PASSWORD must be false in production")
    if bool(getattr(settings, "demo_mode", False)):
        problems.append("DEMO_MODE must be false in production (it exposes OTP codes in API responses)")
    if str(getattr(settings, "sms_provider", "") or "").strip().lower() == "demo":
        problems.append("SMS_PROVIDER must not be 'demo' in production (configure a real SMS provider)")
    if str(getattr(settings, "payment_provider", "") or "").strip().lower() == "demo":
        problems.append("PAYMENT_PROVIDER must not be 'demo' in production (configure a real payment provider)")
    admin_password = getattr(settings, "admin_password", None)
    if admin_password is not None and str(admin_password).strip() and is_weak_admin_password(str(admin_password)):
        problems.append(
            f"Configured ADMIN_PASSWORD is weak or a placeholder (must be at least {MIN_ADMIN_PASSWORD_LEN} characters)"
        )
    if is_weak_secret_key(getattr(settings, "secret_key", None)):
        problems.append(
            f"SECRET_KEY is missing, a placeholder, or shorter than {MIN_SECRET_KEY_LEN} characters"
        )
    # AUTH_SECRET is preferred by app.core.signing over SECRET_KEY: when it is set it
    # becomes the session root, so it must satisfy the same strength rules.
    if (getattr(settings, "auth_secret", None) or "").strip() and is_weak_secret_key(
        getattr(settings, "auth_secret", None)
    ):
        problems.append(
            f"AUTH_SECRET is weak or a placeholder (must be at least {MIN_SECRET_KEY_LEN} characters)"
        )
    if str(getattr(settings, "csrf_enforcement", "on") or "").strip().lower() == "off":
        problems.append("CSRF_ENFORCEMENT must not be 'off' in production")
    if not bool(getattr(settings, "rate_limit_enabled", True)):
        problems.append("RATE_LIMIT_ENABLED must be true in production")
    rate_limit_failure_mode = str(
        getattr(settings, "rate_limit_failure_mode", "fail_closed") or "fail_closed"
    ).strip().lower()
    if rate_limit_failure_mode != "fail_closed":
        problems.append("RATE_LIMIT_FAILURE_MODE must be 'fail_closed' in production")
    if not (getattr(settings, "redis_url", None) or "").strip():
        problems.append(
            "REDIS_URL is required in production (the per-process rate limiter cannot "
            "enforce shared limits across workers)"
        )
    allowed_hosts = [
        item.strip() for item in str(getattr(settings, "allowed_hosts", "*") or "*").split(",") if item.strip()
    ]
    if not allowed_hosts or "*" in allowed_hosts:
        problems.append(
            "ALLOWED_HOSTS must list the production hosts (a wildcard lets a forged "
            "Host header pass the CSRF same-origin check)"
        )
    return problems


def production_warnings(settings: Any) -> list[str]:
    """Recommended-but-nonfatal production hardening warnings (logged at startup)."""
    warnings: list[str] = []
    if str(getattr(settings, "storage_backend", "local") or "local").strip().lower() == "local":
        warnings.append(
            "STORAGE_BACKEND is 'local'; configure 's3' (MinIO/Arvan/AWS) for multi-node or ephemeral containers"
        )
    if str(getattr(settings, "clamav_mode", "off") or "off").strip().lower() == "off":
        warnings.append(
            "CLAMAV_MODE is 'off'; set CLAMAV_MODE=strict with a reachable clamd daemon to scan uploads"
        )
    if is_production(settings):
        # Phase 14 (T14.4) — observability / alerting / backup readiness.
        if not str(getattr(settings, "metrics_token", "") or "").strip():
            warnings.append(
                "METRICS_TOKEN is unset; /metrics is disabled in production until a scrape token is configured"
            )
        if not str(getattr(settings, "alert_webhook_url", "") or "").strip():
            warnings.append(
                "ALERT_WEBHOOK_URL is unset; threshold alerts are evaluated but not delivered anywhere"
            )
        if not str(getattr(settings, "backup_dir", "") or "").strip():
            warnings.append("BACKUP_DIR is unset; scheduled backups have nowhere to write")
    return warnings


def enforce_production_settings(settings: Any) -> None:
    """Raise RuntimeError in production when a development secret is still in use."""
    if not is_production(settings):
        return
    problems = production_violations(settings)
    if problems:
        raise RuntimeError(
            "Refusing to start in production with insecure settings: " + "; ".join(problems)
        )
    import logging

    _log = logging.getLogger("app.security.production_guard")
    for note in production_warnings(settings):
        _log.warning("production_hardening_warning: %s", note)

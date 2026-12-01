"""Create (or promote) an administrator account for the local/demo deployment.

The demo ships with **no** administrator: the legacy shared-password console
(`ADMIN_USERNAME` / `ADMIN_PASSWORD`) is off by default, and the demo seed only
creates students. `/api/v1/admin/*` therefore only accepts a real user session
whose role is ``admin`` or ``super_admin`` — so the first administrator has to be
minted from the command line. This is that command line.

Usage
-----
    cd backend

    # Create a super admin with a generated password (printed once):
    .venv/bin/python scripts/create_admin.py --phone 09350000001

    # Choose the password yourself:
    .venv/bin/python scripts/create_admin.py --phone 09350000001 --password '...'

    # Promote an existing student and reset its password:
    .venv/bin/python scripts/create_admin.py --phone 09392406947 \
        --password '...' --role admin --reset-password

Behaviour
---------
* Idempotent: an existing account is promoted in place; its password is only
  rewritten with ``--reset-password`` (or when it has no password at all).
* Stores an Argon2id digest — the plaintext is never written to the database.
* Refuses weak/short passwords using the same policy as the signup form.
* Refuses to run when ``APP_ENV=production`` unless ``--allow-production`` is
  given, so a stray shell history cannot mint a production administrator by
  accident.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.passwords import (  # noqa: E402
    generate_temporary_password,
    hash_password,
    password_policy_error,
)
from app.core.production_guard import is_production  # noqa: E402
from app.db.session import async_session_factory  # noqa: E402
from app.models.auth import User  # noqa: E402
from app.services.auth_billing_service import (  # noqa: E402
    apply_plan_to_user,
    get_or_init_billing_settings,
    normalize_iranian_phone,
)
from app.services.permissions import normalize_role  # noqa: E402

ADMIN_ROLES = ("admin", "super_admin")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create or promote an administrator account (local/demo).",
    )
    parser.add_argument("--phone", required=True, help="Iranian mobile number, e.g. 09350000001")
    parser.add_argument("--password", default=None, help="Password; generated when omitted")
    parser.add_argument("--name", default="مدیر سامانه", help="Display name for a new account")
    parser.add_argument(
        "--role",
        default="super_admin",
        choices=ADMIN_ROLES,
        help="Role to grant (default: super_admin)",
    )
    parser.add_argument(
        "--reset-password",
        action="store_true",
        help="Overwrite the password of an existing account",
    )
    parser.add_argument(
        "--allow-production",
        action="store_true",
        help="Permit running with APP_ENV=production (first-admin bootstrap)",
    )
    return parser.parse_args(argv)


async def ensure_admin(
    session: AsyncSession,
    *,
    phone: str,
    password: str | None,
    role: str,
    name: str,
    reset_password: bool,
) -> tuple[User, str | None, bool]:
    """Return ``(user, plaintext_password_if_set, created)``."""
    settings = get_settings()
    normalized = normalize_iranian_phone(phone)
    target_role = normalize_role(role, default="student")
    if target_role not in ADMIN_ROLES:
        raise ValueError(f"role must be one of {ADMIN_ROLES}")

    plaintext = password if password is not None else generate_temporary_password(16)

    problem = password_policy_error(plaintext, min_length=settings.password_min_length)
    if problem:
        raise ValueError(problem)

    now = datetime.now(timezone.utc)
    user = await session.scalar(select(User).where(User.phone_number == normalized))
    created = user is None

    if user is not None and user.deleted_at is not None:
        raise ValueError("this account is soft-deleted; restore it from /admin first")

    if created:
        billing = await get_or_init_billing_settings(session)
        user = User(
            phone_number=normalized,
            full_name=name.strip()[:120] or None,
            role=target_role,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        apply_plan_to_user(
            user,
            plan_code="trial",
            plan_name="هدیه ثبت‌نام",
            tokens_granted=max(1, int(getattr(billing, "starter_tokens", 15_000))),
            duration_days=max(1, int(getattr(billing, "starter_duration_days", 7))),
            carry_over_valid=False,
            now=now,
        )
        session.add(user)
    else:
        user.role = target_role
        user.is_active = True
        user.updated_at = now
        if not user.full_name and name.strip():
            user.full_name = name.strip()[:120]

    password_written = False
    if reset_password or created or not user.password_hash:
        user.password_hash = hash_password(plaintext)
        user.last_password_change_at = now
        user.phone_verified_at = user.phone_verified_at or now
        password_written = True

    await session.commit()
    await session.refresh(user)
    return user, (plaintext if password_written else None), created


async def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    settings = get_settings()

    if is_production(settings) and not args.allow_production:
        print(
            "Refused: APP_ENV=production. Pass --allow-production to bootstrap the first "
            "administrator of a production deployment.",
            file=sys.stderr,
        )
        return 2

    try:
        async with async_session_factory() as session:
            user, plaintext, created = await ensure_admin(
                session,
                phone=args.phone,
                password=args.password,
                role=args.role,
                name=args.name,
                reset_password=args.reset_password,
            )
    except ValueError as error:
        print(f"خطا: {error}", file=sys.stderr)
        return 1

    print("پنل مدیریت: /admin")
    print(f"شماره موبایل : {user.phone_number}")
    print(f"نقش         : {user.role}")
    if plaintext:
        print(f"رمز عبور     : {plaintext}")
        print("(این رمز فقط همین یک‌بار نمایش داده می‌شود؛ آن را در جای امن نگه دار.)")
    else:
        print("رمز عبور     : بدون تغییر (با --reset-password عوض کن)")
    print("type        :", "created" if created else "promoted")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

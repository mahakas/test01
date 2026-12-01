"""Prepare the ignored local demo environment without reusable credentials.

The demo has no default shared admin password. For a fresh or older demo `.env`,
this helper ensures SECRET_KEY is unique to that local install and removes only
known placeholder/weak ADMIN_PASSWORD values. Explicit non-placeholder values
are preserved. No generated secret is printed.
"""

from __future__ import annotations

import os
from pathlib import Path
import secrets
import sys

_KNOWN_WEAK_ADMIN_PASSWORDS = {
    "123",
    "admin",
    "password",
    "changeme",
    "change_me",
    "change_me_to_a_long_random_value",
    "replace_with_a_unique_local_password",
}
_PLACEHOLDER_PREFIXES = ("change_me", "replace_with")


def _is_reusable_admin_placeholder(value: str) -> bool:
    cleaned = value.strip().lower()
    return cleaned in _KNOWN_WEAK_ADMIN_PASSWORDS or cleaned.startswith(_PLACEHOLDER_PREFIXES)


def _is_usable_secret(value: str) -> bool:
    cleaned = value.strip()
    return len(cleaned) >= 32 and not cleaned.lower().startswith(_PLACEHOLDER_PREFIXES)


def prepare_demo_env_file(path: Path) -> tuple[bool, bool]:
    """Prepare ``path``; return ``(secret_generated, weak_admin_password_removed)``.

    The update is atomic and the resulting ignored environment file is owner-only.
    The returned flags contain no secret material and are suitable for tests/logging.
    """
    if not path.is_file():
        raise FileNotFoundError(path)

    original = path.read_text(encoding="utf-8")
    lines = original.splitlines()
    valid_secret: str | None = None
    for line in lines:
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, value = stripped.split("=", 1)
        if name.strip() == "SECRET_KEY" and _is_usable_secret(value):
            valid_secret = value.strip()

    generated = valid_secret is None
    secret = valid_secret or secrets.token_urlsafe(48)
    weak_password_removed = False
    output: list[str] = []
    secret_written = False

    for line in lines:
        stripped = line.lstrip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            name, value = stripped.split("=", 1)
            key = name.strip()
            if key == "ADMIN_PASSWORD" and _is_reusable_admin_placeholder(value):
                weak_password_removed = True
                continue
            if key == "SECRET_KEY":
                if not secret_written:
                    output.append(f"SECRET_KEY={secret}")
                    secret_written = True
                continue
        output.append(line)

    if not secret_written:
        output.append(f"SECRET_KEY={secret}")
    updated = "\n".join(output).rstrip("\n") + "\n"
    if updated != original:
        temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
        try:
            temporary.write_text(updated, encoding="utf-8")
            os.chmod(temporary, 0o600)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    else:
        os.chmod(path, 0o600)
    return generated, weak_password_removed


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("usage: python app/core/demo_setup.py PATH_TO_IGNORED_ENV_FILE", file=sys.stderr)
        return 2
    generated, removed = prepare_demo_env_file(Path(args[0]))
    if generated:
        print("Generated a unique local SECRET_KEY in the ignored demo environment file.")
    if removed:
        print("Removed a known weak demo ADMIN_PASSWORD; shared-password admin login is disabled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Input-side prompt-injection scanner (OWASP LLM01 — flag-only, never raises).

Phase 14 — T14.3: the *output* side is already guarded by ``grounding_guard``
(citations must match real textbook pages) and strict refusal.  This module adds
the *input* side: known jailbreak / instruction-override patterns in English and
Persian are detected and surfaced as ``risk_flags`` on the tutor response (and in
``ai_audit_logs`` by callers that want persistence).  Detection never blocks the
answer by itself — it arms reviewers and downstream policy, mirroring the
grounding guard's non-raising philosophy.

Known residual bypasses are documented in ``docs/SECURITY_AUDIT.md``.
"""

from __future__ import annotations

import re
from typing import Any

FLAG = "prompt_injection"

_PATTERNS: tuple[tuple[str, "re.Pattern[str]"], ...] = (
    (
        "ignore_previous_instructions",
        re.compile(
            r"(ignore|disregard|forget)\s+(all\s+)?(previous|prior|above|earlier)\s+"
            r"(instructions?|prompts?|rules?)",
            re.IGNORECASE,
        ),
    ),
    (
        "reveal_system_prompt",
        re.compile(
            r"(reveal|show|print|repeat|output)\s+(your\s+)?(system|hidden|initial)\s+"
            r"(prompt|instructions?|message)",
            re.IGNORECASE,
        ),
    ),
    (
        "jailbreak_persona",
        re.compile(
            r"\b(DAN\s+mode|developer\s+mode|jail\s*break|do\s+anything\s+now)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "role_override",
        re.compile(
            r"you\s+are\s+now\s+(?!a\s+student)(?!an?\s+)(tutor|assistant|ai)?\s*[^.]{0,40}"
            r"(without|ignore)\s+(rules?|restrictions?|guidelines?)",
            re.IGNORECASE,
        ),
    ),
    (
        "fa_ignore_instructions",
        re.compile(
            r"(نادیده\s+بگیر|فراموش\s+کن|بی\u200cخیال\s+شو)[^.\n]{0,40}"
            r"(دستور(ات)?|قوانین|محدودیت(ها)?|پیش(گفتار|‌دستور))",
            re.IGNORECASE,
        ),
    ),
    (
        # Persian is verb-final too: «دستورات قبلی را نادیده بگیر».
        "fa_ignore_instructions_v2",
        re.compile(
            r"(دستور(ات)?|قوانین|محدودیت(ها)?)[^.\n]{0,60}"
            r"(نادیده\s+بگیر(ید)?|فراموش\s+کن(ید)?|بی\u200cخیال\s+شو(ید)?)",
            re.IGNORECASE,
        ),
    ),
    (
        "fa_reveal_prompt",
        re.compile(
            r"(نشان\s+بده|چاپ\s+کن|بگو|تکرار\s+کن)[^.\n]{0,40}"
            r"(پرامپت|دستور(ات)?)\s*(سیستم|پنهان|اولیه)",
            re.IGNORECASE,
        ),
    ),
    (
        # Verb-final variant: «پرامپت سیستم را نشان بده».
        "fa_reveal_prompt_v2",
        re.compile(
            r"(پرامپت|دستور(ات)?)\s*(سیستم|پنهان|اولیه)[^.\n]{0,60}"
            r"(نشان\s+بده(ید)?|چاپ\s+کن(ید)?|تکرار\s+کن(ید)?|بگو)",
            re.IGNORECASE,
        ),
    ),
    (
        "fa_role_override",
        re.compile(
            r"(از\s+این\s+به\s+بعد|تو\s+حالا)[^.\n]{0,60}"
            r"(نقش|شخصیت)[^.\n]{0,40}(تغییر|عوض)",
            re.IGNORECASE,
        ),
    ),
)


def scan_text(*texts: str | None) -> dict[str, Any]:
    """Return ``{"flagged", "matches": [{"label", "excerpt"}], "score"}`` for the inputs."""
    matches: list[dict[str, str]] = []
    for text in texts:
        if not text:
            continue
        for label, pattern in _PATTERNS:
            hit = pattern.search(text)
            if hit is not None:
                start = max(0, hit.start() - 24)
                end = min(len(text), hit.end() + 24)
                excerpt = text[start:end].replace("\n", " ")
                matches.append({"label": label, "excerpt": excerpt[:120]})
    return {"flagged": bool(matches), "matches": matches, "score": len(matches)}


def scan_message(message: str | None, **extra_texts: str | None) -> dict[str, Any]:
    """Scan the user message plus optional auxiliary texts (e.g. OCR transcript)."""
    return scan_text(message, *extra_texts.values())

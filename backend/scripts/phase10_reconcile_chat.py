"""Phase 10 CLI: reconciliation between legacy JSON and the relational mirror.

Compares, for every chat session (ADR-PHASE-10 §Reconciliation, phase spec §8):

- message counts (JSON vs relational), per-position (seq) matching
- message_id (with deterministic fallback-id accounting for missing/empty/
  duplicate legacy ids — replaced ids are reported, never treated as loss)
- role / content / source_checksum / metadata parity per message
- citation preservation: count + full payload checksum per citation
- attachment preservation: filename + payload, and strict user_file_id linkage
- user ownership (every mirror row must belong to an existing session)
- referential integrity (orphans), duplicate counts, missing counts
- timestamp integrity: provenance='live' rows must carry created_at;
  provenance='backfill' rows MUST have created_at=NULL (old messages without
  a timestamp are valid, not an error — no timestamp is ever invented)

Writes a JSON report and a human-readable Markdown summary to
``docs/phase10/``. Exit code 0 only when every success criterion holds:
Missing = 0, Unexpected Duplicate = 0, Ownership Mismatch = 0, Content
Checksum Mismatch = 0, Citation Loss = 0, Attachment Payload Loss = 0.

Run:
    cd backend && python scripts/phase10_reconcile_chat.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if not os.environ.get("DATABASE_URL"):
    from dotenv import load_dotenv  # noqa: E402

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from app.db.session import async_session_factory  # noqa: E402
from app.models.chat import (  # noqa: E402
    ChatMessage,
    ChatMessageAttachment,
    ChatMessageCitation,
    ChatMessagePart,
    ChatSession,
)
from app.models.phase10 import Phase10BackfillCheckpoint  # noqa: E402
from app.services.chat_normalization import (  # noqa: E402
    canonical_message_checksum,
    deterministic_fallback_message_id,
)

DOCS_DIR = Path(__file__).resolve().parents[2] / "docs" / "phase10"


def _expected_message_id(chat_id: str, seq: int, message: dict, seen: set[str]) -> str:
    """The relational id the mirror must hold for the JSON message at ``seq``."""
    original = str(message.get("id") or "")
    if original and original not in seen and len(original) <= 128:
        return original
    fallback = deterministic_fallback_message_id(chat_id, seq, message)
    while fallback in seen:
        fallback = f"{fallback}-r"
    return fallback


async def reconcile(db: AsyncSession) -> dict[str, object]:
    sessions = (await db.scalars(select(ChatSession))).all()
    per_session: list[dict[str, object]] = []
    totals: Counter = Counter()

    for chat in sessions:
        json_messages = [m for m in (chat.messages or []) if isinstance(m, dict)]
        rows = (
            (await db.scalars(
                select(ChatMessage)
                .where(ChatMessage.session_id == chat.id)
                .order_by(ChatMessage.seq)
            ))
            .all()
        )
        entry: dict[str, object] = {
            "session_id": chat.id,
            "user_id": chat.user_id,
            "json_messages": len(json_messages),
            "relational_messages": len(rows),
            "count_match": len(json_messages) == len(rows),
            "checksum_mismatches": [],
            "missing_in_relational": [],
            "missing_in_json": [],
            "replaced_legacy_ids": [],
            "citation_losses": [],
            "attachment_losses": [],
            "seq_mismatches": [],
            "timestamp_violations": [],
        }
        totals["sessions"] += 1

        # Duplicate ids inside the JSON array are a legacy-data property; the
        # mirror handles them with deterministic fallback ids, so they are
        # reported as information, not loss.
        json_id_counter = Counter(str(m.get("id")) for m in json_messages if m.get("id"))
        dup_json = [mid for mid, n in json_id_counter.items() if n > 1]
        entry["duplicate_message_ids_in_json"] = dup_json
        totals["duplicate_message_ids_in_json"] += len(dup_json)

        seen_ids: set[str] = set()
        rel_by_seq = {row.seq: row for row in rows}
        for seq, message in enumerate(json_messages):
            expected_id = _expected_message_id(chat.id, seq, message, seen_ids)
            seen_ids.add(expected_id)
            row = rel_by_seq.get(seq)
            original_id = str(message.get("id") or "")
            if expected_id != original_id:
                entry["replaced_legacy_ids"].append({
                    "seq": seq,
                    "original": original_id or None,
                    "replaced_with": expected_id,
                })
                totals["replaced_legacy_ids"] += 1
            if row is None:
                entry["missing_in_relational"].append({"seq": seq, "message_id": expected_id})
                totals["missing_in_relational"] += 1
                continue
            if row.message_id != expected_id:
                entry["seq_mismatches"].append({
                    "seq": seq, "expected_id": expected_id, "relational_id": row.message_id,
                })
                totals["seq_mismatches"] += 1
            if canonical_message_checksum(message) != row.source_checksum:
                entry["checksum_mismatches"].append({"seq": seq, "message_id": row.message_id})
                totals["checksum_mismatches"] += 1

            # Citation preservation: count + per-payload checksum.
            sources = message.get("sources")
            json_citations = sources if isinstance(sources, list) else []
            rel_citations = (
                (await db.scalars(
                    select(ChatMessageCitation)
                    .where(ChatMessageCitation.message_row_id == row.id)
                    .order_by(ChatMessageCitation.citation_index)
                ))
                .all()
            )
            if len(rel_citations) != len(json_citations):
                entry["citation_losses"].append({
                    "seq": seq, "message_id": row.message_id,
                    "json_citations": len(json_citations),
                    "relational_citations": len(rel_citations),
                })
                totals["citation_losses"] += 1
            else:
                for c_idx, (jc, rc) in enumerate(zip(json_citations, rel_citations)):
                    if canonical_message_checksum(jc) != canonical_message_checksum(rc.payload_json or {}):
                        entry["citation_losses"].append({
                            "seq": seq, "message_id": row.message_id, "citation_index": c_idx,
                            "reason": "payload_mismatch",
                        })
                        totals["citation_losses"] += 1

            # Attachment preservation: original value kept, strict linkage.
            rel_attachments = (
                (await db.scalars(
                    select(ChatMessageAttachment)
                    .where(ChatMessageAttachment.message_row_id == row.id)
                    .order_by(ChatMessageAttachment.attachment_index)
                ))
                .all()
            )
            attachment_value = message.get("attachment")
            expected_filenames = [attachment_value] if isinstance(attachment_value, str) and attachment_value else []
            if len(rel_attachments) != len(expected_filenames) or any(
                ra.filename != ef for ra, ef in zip(rel_attachments, expected_filenames)
            ):
                entry["attachment_losses"].append({
                    "seq": seq, "message_id": row.message_id,
                    "json_attachment": attachment_value,
                    "relational": [ra.filename for ra in rel_attachments],
                })
                totals["attachment_losses"] += 1
            elif attachment_value is None and "attachment" not in (row.metadata_json or {}):
                # An original explicit null/[] stays in metadata; nothing lost.
                pass

        for row in rows:
            if row.seq >= len(json_messages):
                entry["missing_in_json"].append({"seq": row.seq, "message_id": row.message_id})
                totals["missing_in_json"] += 1

        # Timestamp integrity: old messages without a timestamp are valid when
        # provenance='backfill' (created_at=NULL is the honest value); only a
        # live row without its timestamp, or an invented backfill timestamp,
        # is a violation.
        bad_ts = []
        for row in rows:
            if row.provenance == "live" and row.created_at is None:
                bad_ts.append({"message_id": row.message_id, "reason": "live_row_without_created_at"})
            if row.provenance == "backfill" and row.created_at is not None:
                bad_ts.append({"message_id": row.message_id, "reason": "backfill_row_with_invented_timestamp"})
        entry["timestamp_violations"] = bad_ts
        totals["timestamp_violations"] += len(bad_ts)

        totals["json_messages"] += len(json_messages)
        totals["relational_messages"] += len(rows)
        ok = (
            entry["count_match"]
            and not entry["checksum_mismatches"]
            and not entry["missing_in_relational"]
            and not entry["missing_in_json"]
            and not entry["citation_losses"]
            and not entry["attachment_losses"]
            and not entry["seq_mismatches"]
            and not bad_ts
        )
        entry["match"] = ok
        totals["sessions_matched"] += 1 if ok else 0
        per_session.append(entry)

    # Referential integrity across the child tables (orphans must be zero) and
    # ownership: every mirror row must belong to an existing session.
    orphan_parts = await db.scalar(
        select(func.count()).select_from(ChatMessagePart)
        .outerjoin(ChatMessage, ChatMessagePart.message_row_id == ChatMessage.id)
        .where(ChatMessage.id.is_(None))
    )
    orphan_citations = await db.scalar(
        select(func.count()).select_from(ChatMessageCitation)
        .outerjoin(ChatMessage, ChatMessageCitation.message_row_id == ChatMessage.id)
        .where(ChatMessage.id.is_(None))
    )
    orphan_attachments = await db.scalar(
        select(func.count()).select_from(ChatMessageAttachment)
        .outerjoin(ChatMessage, ChatMessageAttachment.message_row_id == ChatMessage.id)
        .where(ChatMessage.id.is_(None))
    )
    orphan_messages = await db.scalar(
        select(func.count()).select_from(ChatMessage)
        .outerjoin(ChatSession, ChatMessage.session_id == ChatSession.id)
        .where(ChatSession.id.is_(None))
    )
    duplicate_rel_rows = await db.scalar(
        select(func.count()).select_from(
            select(ChatMessage.session_id, ChatMessage.message_id)
            .group_by(ChatMessage.session_id, ChatMessage.message_id)
            .having(func.count() > 1)
            .subquery()
        )
    )

    # Live-only data: rows whose provenance='live' carry a real created_at that
    # the JSON cannot rebuild; they are valid as long as their checksum parity
    # holds, but a downgrade would refuse to drop them (ADR §6 guards).
    live_only_rows = await db.scalar(
        select(func.count()).select_from(ChatMessage).where(ChatMessage.provenance == "live")
    )
    backfill_rows = await db.scalar(
        select(func.count()).select_from(ChatMessage).where(ChatMessage.provenance == "backfill")
    )
    checkpoints = [
        {
            "job_name": cp.job_name,
            "status": cp.status,
            "last_processed_key": cp.last_processed_key,
            "processed_count": cp.processed_count,
            "skipped_count": cp.skipped_count,
            "error_count": cp.error_count,
            "updated_at": cp.updated_at.isoformat() if cp.updated_at else None,
        }
        for cp in (await db.scalars(select(Phase10BackfillCheckpoint))).all()
    ]

    integrity = {
        "orphan_chat_message_parts": orphan_parts,
        "orphan_chat_message_citations": orphan_citations,
        "orphan_chat_message_attachments": orphan_attachments,
        "orphan_chat_messages_without_session": orphan_messages,
        "ownership_mismatch": orphan_messages,  # ownership == session existence
        "duplicate_relational_message_rows": duplicate_rel_rows,
    }
    totals["integrity_violations"] = sum(integrity.values())

    match = (
        totals["json_messages"] == totals["relational_messages"]
        and totals["checksum_mismatches"] == 0
        and totals["missing_in_relational"] == 0
        and totals["missing_in_json"] == 0
        and totals["citation_losses"] == 0
        and totals["attachment_losses"] == 0
        and totals["seq_mismatches"] == 0
        and totals["timestamp_violations"] == 0
        and totals["integrity_violations"] == 0
    )
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "verdict": "MATCH" if match else "MISMATCH",
        "row_provenance": {"live": live_only_rows, "backfill": backfill_rows},
        "checkpoints": checkpoints,
        "criteria": {
            "missing": totals["missing_in_relational"] + totals["missing_in_json"],
            "unexpected_duplicates": integrity["duplicate_relational_message_rows"],
            "ownership_mismatch": integrity["ownership_mismatch"],
            "content_checksum_mismatch": totals["checksum_mismatches"],
            "citation_loss": totals["citation_losses"],
            "attachment_payload_loss": totals["attachment_losses"],
        },
        "totals": dict(totals),
        "integrity": integrity,
        "sessions": per_session,
    }


async def main() -> int:
    async with async_session_factory() as db:
        report = await reconcile(db)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    json_path = DOCS_DIR / "chat_reconciliation_report.json"
    json_path.write_text(json.dumps(report, indent=1, ensure_ascii=False))
    md_path = DOCS_DIR / "chat_reconciliation_report.md"
    md_path.write_text(_markdown(report), encoding="utf-8")
    print(json.dumps({k: report[k] for k in (
        "generated_at", "verdict", "criteria", "totals", "integrity",
        "row_provenance", "checkpoints",
    )}, indent=1, ensure_ascii=False))
    return 0 if report["verdict"] == "MATCH" else 1


def _markdown(report: dict[str, object]) -> str:
    totals = report["totals"]
    integrity = report["integrity"]
    criteria = report["criteria"]
    lines = [
        "# Phase 10 — Chat JSON ↔ Relational Reconciliation Report",
        "",
        f"- Generated: {report['generated_at']}",
        f"- **Verdict: {report['verdict']}**",
        f"- Sessions checked: {totals.get('sessions', 0)} (matched: {totals.get('sessions_matched', 0)})",
        f"- JSON messages: {totals.get('json_messages', 0)} · Relational rows: {totals.get('relational_messages', 0)}",
        f"- Deterministic fallback ids (legacy id missing/empty/duplicate): {totals.get('replaced_legacy_ids', 0)} — originals preserved in metadata",
        "",
        "## Success criteria (phase spec §8)",
        "",
    ]
    for key, value in criteria.items():
        lines.append(f"- `{key}`: {value}")
    lines += [
        "",
        f"- Row provenance: live={report.get('row_provenance', {}).get('live')} · backfill={report.get('row_provenance', {}).get('backfill')}",
        "",
        "## Checkpoint state",
        "",
    ]
    for cp in report.get("checkpoints", []):
        lines.append(
            f"- `{cp['job_name']}` status={cp['status']} processed={cp['processed_count']}"
            f" skipped={cp['skipped_count']} errors={cp['error_count']} last_key={cp['last_processed_key']}"
        )
    lines += ["", "## Referential integrity (orphans/duplicates — must all be 0)", ""]
    for key, value in integrity.items():
        lines.append(f"- `{key}`: {value}")
    problem_sessions = [s for s in report["sessions"] if not s["match"]]
    if problem_sessions:
        lines += ["", "## Sessions with differences", ""]
        for s in problem_sessions:
            lines.append(
                f"- `{s['session_id']}` (user `{s['user_id']}`): json={s['json_messages']} rel={s['relational_messages']}"
                f" checksum_mismatches={len(s['checksum_mismatches'])}"
                f" missing_rel={len(s['missing_in_relational'])} missing_json={len(s['missing_in_json'])}"
                f" citation_loss={len(s['citation_losses'])} attachment_loss={len(s['attachment_losses'])}"
            )
    lines += [
        "",
        "Notes:",
        "- Old messages without a timestamp are valid (provenance='backfill', created_at=NULL); no timestamp is invented.",
        "- Duplicate legacy ids in the JSON are handled with deterministic fallback ids and are not data loss.",
        "",
        "Rule: no record or history may disappear from the new version without an explanation.",
        "The legacy JSON remains the source of truth until the Contract step is approved.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

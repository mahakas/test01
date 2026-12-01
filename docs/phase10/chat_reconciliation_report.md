# Phase 10 — Chat JSON ↔ Relational Reconciliation Report

- Generated: 2026-11-25T00:38:35.481472+00:00
- **Verdict: MATCH**
- Sessions checked: 6 (matched: 6)
- JSON messages: 22 · Relational rows: 22
- Deterministic fallback ids (legacy id missing/empty/duplicate): 0 — originals preserved in metadata

## Success criteria (phase spec §8)

- `missing`: 0
- `unexpected_duplicates`: 0
- `ownership_mismatch`: 0
- `content_checksum_mismatch`: 0
- `citation_loss`: 0
- `attachment_payload_loss`: 0

- Row provenance: live=1 · backfill=21

## Checkpoint state

- `chat_messages_backfill` status=completed processed=21 skipped=0 errors=0 last_key=pg-sess-5

## Referential integrity (orphans/duplicates — must all be 0)

- `orphan_chat_message_parts`: 0
- `orphan_chat_message_citations`: 0
- `orphan_chat_message_attachments`: 0
- `orphan_chat_messages_without_session`: 0
- `ownership_mismatch`: 0
- `duplicate_relational_message_rows`: 0

Notes:
- Old messages without a timestamp are valid (provenance='backfill', created_at=NULL); no timestamp is invented.
- Duplicate legacy ids in the JSON are handled with deterministic fallback ids and are not data loss.

Rule: no record or history may disappear from the new version without an explanation.
The legacy JSON remains the source of truth until the Contract step is approved.

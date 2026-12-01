BEGIN;

-- Running downgrade a7b6c5d4e3f2 -> d9e0f1a2b3c4

DROP TABLE phase10_backfill_checkpoints;

DROP INDEX ix_learning_events_user_time;

DROP INDEX ix_learning_events_type_time;

DROP INDEX ix_learning_events_user_id;

DROP INDEX ix_learning_events_event_type;

DROP TABLE learning_events;

DROP INDEX ix_chat_message_attachments_message_row_id;

DROP TABLE chat_message_attachments;

DROP INDEX ix_chat_message_citations_book_id;

DROP INDEX ix_chat_message_citations_message_row_id;

DROP TABLE chat_message_citations;

DROP INDEX ix_chat_message_parts_message_row_id;

DROP TABLE chat_message_parts;

DROP INDEX ix_chat_messages_session_seq;

DROP INDEX ix_chat_messages_session_id;

DROP TABLE chat_messages;

UPDATE alembic_version SET version_num='d9e0f1a2b3c4' WHERE alembic_version.version_num = 'a7b6c5d4e3f2';

COMMIT;


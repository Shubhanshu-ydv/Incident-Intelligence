-- Nullable so existing usage rows and older app instances remain valid.
alter table usage_log add column if not exists groq_window jsonb;

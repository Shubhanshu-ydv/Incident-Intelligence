-- Additive upgrade. Existing conversations retain their original answers.
alter table messages add column if not exists presentation jsonb not null default '{}'::jsonb;

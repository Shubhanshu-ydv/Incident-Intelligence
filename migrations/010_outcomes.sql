alter table ii_history_release drop constraint if exists ii_history_release_edition_check;
alter table ii_history_release add constraint ii_history_release_edition_check check (edition in ('CU-2.1','CU-4.0','CU-5.0'));
alter table ii_history_release add column if not exists digest5 text;
alter table ii_history_context add column if not exists disposition text;
alter table ii_history_context add column if not exists summary text;
alter table ii_history_context add column if not exists interim text;
create index if not exists ii_disposition on ii_history_context(disposition);

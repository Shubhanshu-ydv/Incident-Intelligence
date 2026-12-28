-- Immutable supplemental synthetic case editions. Does not change operational totals.
create table if not exists ii_case_editions(
 edition text primary key, digest text not null, enabled boolean not null default false,
 count integer not null check(count>0), installed_at timestamptz not null default now());
create unique index if not exists ii_one_active_edition on ii_case_editions(enabled) where enabled;
create table if not exists ii_case_events(
 edition text references ii_case_editions, event_id text not null,
 service text not null, branch text not null, record jsonb not null,
 document text not null, model text not null, embedding extensions.vector(384) not null,
 primary key(edition,event_id),
 check(record->>'id'=event_id and record->>'service'=service and record->>'branch'=branch and record->>'is_synthetic'='true'));
create index if not exists ii_case_service on ii_case_events(edition, service,branch);
create index if not exists ii_case_words on ii_case_events using gin(to_tsvector('english',document));
alter table ii_case_events enable row level security;
alter table ii_case_editions enable row level security;
revoke all on ii_case_events,ii_case_editions from public,anon,authenticated,ii_api;
grant select on ii_case_events,ii_case_editions to ii_api;
do $$begin
if not exists(select from pg_policies where schemaname='public' and tablename='ii_case_editions' and policyname='case_release') then
create policy case_release on ii_case_editions for select to ii_api using(enabled);
create policy case_events on ii_case_events for select to ii_api using(exists(select 1 from ii_case_editions e where e.enabled and e.edition=ii_case_events.edition));
end if;
end$$;

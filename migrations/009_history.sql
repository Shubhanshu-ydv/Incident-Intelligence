create table if not exists ii_history_release(
 singleton boolean primary key default true check(singleton),
 edition text not null check(edition in ('CU-2.1','CU-4.0')), digest text);
insert into ii_history_release(edition) values ('CU-2.1') on conflict do nothing;
alter table incidents add column if not exists history_edition text;
create index if not exists history_edition_idx on incidents(history_edition);
create table if not exists ii_history_context(
 incident_id text primary key references incidents,
 episode text not null, role text not null,language text not null,
 incomplete boolean not null,reopened boolean not null,partial boolean not null,misdiagnosis boolean not null);
create index if not exists history_episode_idx on ii_history_context(episode);
alter table ii_history_context enable row level security;
alter table ii_history_release enable row level security;
revoke all on ii_history_context,ii_history_release from public,anon,authenticated,ii_api;
grant select on ii_history_context,ii_history_release to ii_api;
do $$begin
if not exists(select from pg_policies where schemaname='public' and tablename='incidents' and policyname='current_history') then
 create policy release_read on ii_history_release for select to ii_api using(true);
 create policy current_history on incidents as restrictive for all to ii_api using(
 history_edition is null or history_edition=(select edition from ii_history_release));
 create policy history_details on ii_history_context for select to ii_api using(exists(select from incidents i where i.incident_id=ii_history_context.incident_id));
end if;
end$$;

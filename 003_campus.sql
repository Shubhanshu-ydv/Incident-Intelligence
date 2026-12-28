create table if not exists campus_spaces(
 location text not null,department text not null,room text not null,
 primary key(location,department,room));
alter table campus_spaces enable row level security;
revoke all on campus_spaces from public,anon,authenticated;
grant select on campus_spaces to ii_api;
do $$ begin
 if not exists(select from pg_policies where schemaname='public' and tablename='campus_spaces' and policyname='read_spaces') then
  create policy read_spaces on campus_spaces for select to ii_api using(true);
 end if;
end $$;
alter table incidents add column if not exists room text;
do $$ begin
 if not exists(select from pg_constraint where conname='incident_campus_space' and conrelid='incidents'::regclass) then
  alter table incidents add constraint incident_campus_space foreign key(location,department,room) references campus_spaces;
 end if;
end $$;
create index if not exists campus_inventory on incidents(location,department,room,status);

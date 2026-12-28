-- Additive. Existing incident and resolution rows remain untouched.
create table if not exists ii_knowledge(
 key text primary key default 'KB-'||upper(substr(gen_random_uuid()::text,1,8)),
 service text not null, symptom text not null, finding text not null, action text not null,
 outcome text not null check(outcome in ('resolved','partial','failed','unknown')),
 synthetic boolean not null default false, published boolean not null default false,
 created_at timestamptz default now());
create table if not exists ii_sources(
 key text primary key references ii_knowledge on delete cascade,
 source text not null references incidents on delete cascade, author uuid not null, unique(source));
create table if not exists ii_revisions(
 sop_id text not null, revision text not null, record jsonb not null, archived_at timestamptz default now(),
 primary key(sop_id,revision));
create table if not exists ii_signals(
 fingerprint text primary key, decision text not null check(decision in ('confirmed','dismissed')),
 reviewer uuid default auth.uid() not null, reviewed_at timestamptz default now(), note text not null);
do $$declare t text;begin
foreach t in array array['ii_knowledge','ii_sources','ii_revisions','ii_signals'] loop
 execute format('alter table %I enable row level security',t);
 execute format('revoke all on %I from public,anon,authenticated',t);
 execute format('grant select,insert on %I to ii_api',t);
end loop;
if not exists(select from pg_policies where schemaname='public' and tablename='ii_knowledge' and policyname='kb_read') then
 create policy kb_read on ii_knowledge for select to ii_api using(published or ii_role() in ('Admin','Analyst'));
 create policy kb_submit on ii_knowledge for insert to ii_api with check(ii_role() in ('Admin','Analyst') and not published and not synthetic);
 create policy kb_review on ii_knowledge for update to ii_api using(ii_role()='Admin');
 create policy kb_trace on ii_sources to ii_api using(ii_role() in ('Admin','Analyst')) with check(author=auth.uid() and ii_role() in ('Admin','Analyst'));
 create policy kb_versions on ii_revisions to ii_api using(ii_role()='Admin');
 create policy kb_signals on ii_signals to ii_api using(ii_role() in ('Admin','Analyst')) with check(reviewer=auth.uid() and ii_role() in ('Admin','Analyst'));
end if;
end$$;
grant update(published) on ii_knowledge to ii_api;
create index if not exists ii_jobs_text on jobs using gin(to_tsvector('english',content));
create index if not exists ii_knowledge_service on ii_knowledge(service);

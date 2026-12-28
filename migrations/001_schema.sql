create extension if not exists vector with schema extensions;
set local search_path=public,extensions;
create role ii_api nologin;
grant ii_api to postgres;
grant usage on schema public,extensions,auth to ii_api;
create table roles(role text primary key,permissions text[] not null);
insert into roles values ('User','{report,comment,read_own}'),('Analyst','{report,comment,read_all,update_assigned}'),('Admin','{manage_all}');
create table ii_profiles(id uuid primary key references auth.users on delete cascade, email text unique, role text not null default 'User' references roles,created_at timestamptz default now());
create function register_ii() returns trigger language plpgsql security definer set search_path='' as $$
begin insert into public.ii_profiles(id,email) values(new.id,new.email);return new;end $$;
create trigger ii_signup after insert on auth.users for each row execute function register_ii();
create function ii_role() returns text stable language sql security definer set search_path='' as $$
select role from public.ii_profiles where id=auth.uid() $$;
create table categories(category text primary key,is_synthetic boolean default false);
create table incidents(
 incident_id text primary key default 'INC-'||upper(substr(gen_random_uuid()::text,1,8)),
 title text not null check(length(title) between 1 and 250),description text not null,category text not null references categories,
 severity text not null check(severity in ('Low','Medium','High','Critical')),
 status text not null default 'Open' check(status in ('Open','Investigating','Resolved')),
 location text not null,affected_system text,symptoms text[] default '{}',impact text,
 reported_at timestamptz not null default now(),resolved_at timestamptz,
 reporter uuid default auth.uid() references ii_profiles,assigned uuid references ii_profiles,
 is_synthetic boolean not null default false,
 check((status='Resolved')=(resolved_at is not null)),check(resolved_at>=reported_at));
create index incident_time on incidents(reported_at desc);
create index incident_owner on incidents(reporter,assigned);
create index incident_filter on incidents(status,severity,category,location);
create table resolutions(
 resolution_id text primary key default gen_random_uuid()::text,incident_id text unique not null references incidents on delete cascade,
 root_cause text not null,diagnostic_steps text[] not null,resolution_steps text[] not null,failed_attempts text[] default '{}',prevention_steps text[] not null,
 resolution_time_minutes int not null check(resolution_time_minutes>=0),outcome text not null,verified boolean not null default false,
 verification_basis text,is_synthetic boolean default false,created_at timestamptz default now());
create table sops(sop_id text primary key default 'SOP-'||upper(substr(gen_random_uuid()::text,1,8)),category text references categories,title text not null,applicability text,diagnostic_steps text[],recommended_actions text[],verification text,escalation text,version text default '1',is_synthetic boolean default false,created_at timestamptz default now());
create table timeline(id uuid primary key default gen_random_uuid(),incident_id text references incidents on delete cascade,actor uuid default auth.uid(),kind text check(kind in ('comment','assignment','status','resolution')),body text not null,created_at timestamptz default now());
create index timeline_parent on timeline(incident_id,created_at);
create table jobs(source text primary key,kind text not null,content text not null,version uuid default gen_random_uuid(),model text,embedding vector(384),attempts int default 0,due timestamptz default now());
create index pending on jobs(due) where embedding is null;
create function sync_job() returns trigger language plpgsql security definer set search_path=public,extensions,pg_temp as $$
declare k text; doc text;
begin
 if tg_op='DELETE' then delete from jobs where source=coalesce(to_jsonb(old)->>'incident_id',to_jsonb(old)->>'sop_id');return old;end if;
 if tg_table_name='incidents' then k=new.incident_id;doc=concat_ws('. ',new.title,array_to_string(new.symptoms,'. '),new.description);
 else k=new.sop_id;doc=concat_ws('. ',new.title,new.applicability);end if;
 insert into jobs(source,kind,content) values(k,tg_table_name,doc) on conflict(source) do update set content=excluded.content,version=gen_random_uuid(),embedding=null,model=null,attempts=0,due=now() where jobs.content is distinct from excluded.content;
 return new;
end $$;
create trigger tickets after insert or update or delete on incidents for each row execute function sync_job();
create trigger procedures after insert or update or delete on sops for each row execute function sync_job();
create table sessions(id uuid primary key default gen_random_uuid(),owner uuid default auth.uid() not null,title text,active text references incidents on delete set null,created_at timestamptz default now());
create table messages(id uuid primary key default gen_random_uuid(),owner uuid default auth.uid() not null,session_id uuid references sessions on delete cascade,question text,answer text,sources text[],route text,provider text,created_at timestamptz default clock_timestamp());
create index conversation on messages(owner,session_id,created_at);
create table feedback(owner uuid default auth.uid(),message_id uuid references messages on delete cascade,helpful boolean,created_at timestamptz default now(),primary key(owner,message_id));
create table usage_log(id uuid primary key default gen_random_uuid(),actor uuid default auth.uid(),provider text,status int,tokens int,created_at timestamptz default now());
create table audit(id uuid primary key default gen_random_uuid(),actor uuid default auth.uid(),action text,target text,created_at timestamptz default now());
do $$ declare t text;begin
foreach t in array array['roles','categories','ii_profiles','incidents','resolutions','sops','timeline','sessions','messages','feedback','jobs','usage_log','audit'] loop
 execute format('alter table %I enable row level security',t);
 execute format('revoke all on %I from public,anon,authenticated',t);
 execute format('grant select,insert,update,delete on %I to ii_api',t);
end loop;
foreach t in array array['sessions','messages','feedback'] loop
 execute format('create policy own on %I to ii_api using(owner=auth.uid())',t);
end loop;
end $$;
create policy profiles on ii_profiles for select to ii_api using(id=auth.uid() or ii_role()='Admin');
create policy manage on ii_profiles for update to ii_api using(ii_role()='Admin');
create policy cats on categories for select to ii_api using(true);
create policy staff on incidents for select to ii_api using(ii_role() in ('Admin','Analyst') or reporter=auth.uid() or is_synthetic);
create policy report on incidents for insert to ii_api with check(reporter=auth.uid() and assigned is null and not is_synthetic);
create policy edit on incidents for update to ii_api using(ii_role()='Admin' or (ii_role()='Analyst' and assigned=auth.uid()));
create policy remove on incidents for delete to ii_api using(ii_role()='Admin');
create policy events on timeline for select to ii_api using(exists(select from incidents i where i.incident_id=timeline.incident_id));
create policy post on timeline for insert to ii_api with check(actor=auth.uid() and exists(select from incidents i where i.incident_id=timeline.incident_id));
create policy read_sop on sops for select to ii_api using(true);
create policy manage_sop on sops to ii_api using(ii_role()='Admin');
create policy cases on resolutions for select to ii_api using((verified or ii_role()<>'User') and exists(select from incidents i where i.incident_id=resolutions.incident_id and i.status='Resolved'));
create policy submit on resolutions for insert to ii_api with check(not verified and ii_role()='Analyst' and exists(select from incidents i where i.incident_id=resolutions.incident_id and i.assigned=auth.uid() and i.status='Resolved'));
create policy review on resolutions to ii_api using(ii_role()='Admin');
create policy vectors on jobs for select to ii_api using(kind='sops' or exists(select from incidents i where i.incident_id=source));
create policy record on usage_log for insert to ii_api with check(actor=auth.uid());
create policy monitor on usage_log for select to ii_api using(ii_role()='Admin');
create policy logs on audit for select to ii_api using(ii_role()='Admin');
create policy log_change on audit for insert to ii_api with check(actor=auth.uid());

alter table public.incidents add column if not exists department text;
create index if not exists incidents_department on public.incidents(department);

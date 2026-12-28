-- Safe to reapply inside a transaction. No row rewrites or corpus switches.
set local lock_timeout = '3s';
set local statement_timeout = '20s';

do $$
begin
  if not exists (
      select from pg_constraint where conrelid='public.resolutions'::regclass
      and conname='ii_verified_evidence_required'
  ) then
      alter table public.resolutions add constraint ii_verified_evidence_required
      check (not verified or (
          btrim(root_cause) <> '' and btrim(outcome) <> ''
          and coalesce(btrim(verification_basis),'') <> ''
          and coalesce(btrim(resolution_steps[1]),'') <> ''
          and coalesce(btrim(diagnostic_steps[1]),'') <> ''
          and coalesce(btrim(prevention_steps[1]),'') <> ''
      )) not valid;
  end if;
end $$;
alter table public.resolutions validate constraint ii_verified_evidence_required;

create index if not exists ii_sessions_by_owner
    on public.sessions(owner,created_at desc,id);
create index if not exists ii_confirmed_cause
    on public.resolutions using hash(root_cause) where verified;
create index if not exists ii_episode_members
    on public.ii_history_context(episode,incident_id);
create index if not exists ii_visible_service_history
    on public.incidents(affected_system,history_edition,is_synthetic,reported_at desc,incident_id)
    where status='Resolved';
create index if not exists ii_service_procedures
    on public.sops(split_part(title,' · ',1),category,is_synthetic,created_at desc,sop_id)
    where btrim(applicability) <> '';

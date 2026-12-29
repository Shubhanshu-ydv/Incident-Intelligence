-- Supabase browser roles never invoke these helpers directly.
-- The existing signup and indexing triggers remain in place.
revoke execute on function public.register_ii(), public.sync_job(), public.ii_role()
    from public, anon, authenticated, ii_api;
grant execute on function public.ii_role() to ii_api;

-- Some Supabase projects install an RLS event trigger in public.
-- Do not touch a same-named application function or change the trigger.
do $$
begin
    if exists (
        select 1 from pg_proc p join pg_event_trigger e on e.evtfoid = p.oid
        where p.oid = to_regprocedure('public.rls_auto_enable()')
          and p.prorettype = 'event_trigger'::regtype
          and p.proowner = current_user::regrole
    ) then
        revoke execute on function public.rls_auto_enable() from public, anon, authenticated;
    end if;
end $$;

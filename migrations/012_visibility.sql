-- Evaluate session identity once per statement, preserving owner, staff and seed visibility.
-- The restrictive current_history policy continues to enforce the selected corpus.
alter policy staff on public.incidents using (
    (select public.ii_role()) in ('Admin', 'Analyst')
    or reporter = (select auth.uid())
    or is_synthetic
);

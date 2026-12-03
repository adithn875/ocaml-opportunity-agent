-- Restrict job report moderation updates to administrators.
-- Candidates can still submit and read their own reports.

revoke update on table public.job_reports from authenticated;

-- Column-level permission is combined with the existing admin-only
-- UPDATE policy from migration 007.
grant update (status, reviewed_at)
on table public.job_reports
to authenticated;

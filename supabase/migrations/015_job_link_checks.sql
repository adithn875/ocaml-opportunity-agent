-- `closed_at` is set when a job's page was gone twice, at least a day apart.
-- `link_ok_at` is when the page last loaded. It does not mean the job is open.

alter table public.jobs
    add column if not exists closed_at timestamptz,
    add column if not exists link_ok_at timestamptz;

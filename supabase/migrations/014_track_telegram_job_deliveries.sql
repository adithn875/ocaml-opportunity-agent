-- Durable per-job Telegram delivery records prevent repeat alerts after a
-- successful send. Failed sends create no record and remain eligible later.

CREATE TABLE IF NOT EXISTS public.telegram_job_deliveries (
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    job_id bigint NOT NULL REFERENCES public.jobs(id) ON DELETE CASCADE,
    delivered_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, job_id)
);

ALTER TABLE public.telegram_job_deliveries ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.telegram_job_deliveries
FROM PUBLIC, anon, authenticated, service_role;

GRANT SELECT, INSERT, UPDATE, DELETE
ON TABLE public.telegram_job_deliveries
TO service_role;

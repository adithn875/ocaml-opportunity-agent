-- Restore the two missing tables from migration 001.
-- Do not recreate or modify the existing jobs table.

CREATE TABLE IF NOT EXISTS public.saved_jobs (
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    job_id bigint NOT NULL REFERENCES public.jobs(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, job_id)
);

CREATE TABLE IF NOT EXISTS public.alert_preferences (
    user_id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    minimum_score numeric NOT NULL DEFAULT 0
        CHECK (minimum_score BETWEEN 0 AND 100),
    frequency text NOT NULL DEFAULT 'daily'
        CHECK (frequency IN ('daily', 'weekly')),
    updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.saved_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.alert_preferences ENABLE ROW LEVEL SECURITY;

GRANT USAGE ON SCHEMA public TO authenticated;

GRANT SELECT, INSERT, DELETE
ON public.saved_jobs TO authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE
ON public.alert_preferences TO authenticated;

DROP POLICY IF EXISTS "users manage their saved jobs"
ON public.saved_jobs;

CREATE POLICY "users manage their saved jobs"
ON public.saved_jobs
FOR ALL
USING (auth.uid() = user_id)
WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS "users manage their alert preferences"
ON public.alert_preferences;

CREATE POLICY "users manage their alert preferences"
ON public.alert_preferences
FOR ALL
USING (auth.uid() = user_id)
WITH CHECK (auth.uid() = user_id);

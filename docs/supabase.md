# Supabase setup

This project uses Supabase's free PostgreSQL database, Data API, and Auth for
the Phase 2 web application.

1. Create a free Supabase project.
2. In the SQL Editor, apply the released migrations in filename order, from
   `supabase/migrations/001_phase_2.sql` through
   `supabase/migrations/015_job_link_checks.sql`. Do not apply an
   unreviewed or uncommitted migration as part of this release.
3. Copy the project URL and publishable (or legacy anon) key into
   `web/config.js`. Those values are safe to expose in the browser because the
   migration enables Row Level Security.
4. Keep the service-role key private. Add `SUPABASE_URL` and
   `SUPABASE_SERVICE_ROLE_KEY` as GitHub Actions secrets. The collection
   workflow then runs `PYTHONPATH=src python -m ocaml_agent.supabase_sync`
   after ranking. The workflow skips synchronization until both secrets exist.
5. Deploy the `web/` directory to Cloudflare Pages by following
   `docs/cloudflare-pages.md`. In Supabase Auth settings, add the resulting
   `pages.dev` URL as a redirect URL before enabling email confirmation.

The `jobs` table is publicly readable. Profiles, saved jobs, feedback,
application tracking, and alert preferences are restricted to the signed-in
user by Row Level Security policies. Anyone can suggest a job without an
account. Suggestions cannot be read publicly, and stay pending until an
administrator approves them on `admin.html`. The next daily run then adds them.

Before every sync, the collector checks that all required `jobs` and
`source_runs` columns are available through the Supabase Data API. Temporary
network and 5xx failures are retried up to three times; schema failures name the
missing columns and stop before any partial upload.

## Free Telegram alerts

Set `TELEGRAM_BOT_USERNAME` as a GitHub repository variable (the bot username
without `@`). Signed-in users can then choose **Connect Telegram**, which opens
the bot with a 24-hour linking token. The scheduled workflow confirms the
`/start` command and sends newly matched jobs at each user's daily or weekly
preference. Telegram chat IDs remain server-side and are never exposed in the
browser.

## In-app inbox and browser notifications

The in-app inbox is the primary delivery channel: every matched role is stored
in `user_notifications` before any external delivery is attempted. Browser
notifications are optional. To enable them, generate a VAPID key pair, add the
public key as `VAPID_PUBLIC_KEY` and `mailto:you@example.com` as
`VAPID_SUBJECT` in GitHub repository Variables, then add the private key as
the `VAPID_PRIVATE_KEY` repository secret. Users explicitly opt in through the
site; expired browser subscriptions are removed automatically.

To enable the in-app admin dashboard, first sign in, find your UUID in
`auth.users` in the Supabase SQL Editor, then run:

```sql
insert into public.app_admins (user_id) values ('your-user-uuid');
```

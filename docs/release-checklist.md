# Production Release Checklist

Use this checklist for a production release. It is intentionally procedural:
complete the checks in order, record the GitHub Actions run URLs, and stop if
any required check fails.

## 1. Prepare the release

- [ ] Confirm the intended commit and review `git status --short`. Do not
  release unrelated local changes.
- [ ] Review the database changes to be deployed. For the current release,
  migrations are applied in numeric order from
  `supabase/migrations/001_phase_2.sql` through
  `supabase/migrations/013_secure_in_app_notifications.sql`. Do not include
  unreviewed or uncommitted migration files.
- [ ] Confirm that only browser-safe values are GitHub repository variables:
  `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `TELEGRAM_BOT_USERNAME`,
  `VAPID_PUBLIC_KEY`, and `VAPID_SUBJECT`.
- [ ] Confirm that credentials are GitHub repository secrets, never committed
  files or variables: `SUPABASE_SERVICE_ROLE_KEY`, `TELEGRAM_BOT_TOKEN`,
  `VAPID_PRIVATE_KEY`, `GROQ_API_KEY`, `OCAML_AGENT_STATE_PAT`,
  `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, and `SENTRY_DSN`.

## 2. Validate locally

Run these commands from the repository root:

```bash
PYTHONPATH=src ./.venv/bin/python -m pytest tests/ -q
(cd ocaml-scoring/ocaml_scoring && dune test)
```

For a Supabase upload smoke test, load server-side credentials in your shell
and use dry-run mode. It verifies the remote schema without writing jobs:

```bash
PYTHONPATH=src ./.venv/bin/python -m ocaml_agent.supabase_sync --dry-run
```

- [ ] Python tests pass.
- [ ] OCaml scoring tests pass.
- [ ] Supabase dry-run succeeds.

## 3. Apply and verify database changes

- [ ] Apply only the reviewed, committed migrations for this release in the
  Supabase SQL Editor, in filename order.
- [ ] Verify RLS remains enabled on all user-owned tables.
- [ ] As an authenticated non-admin test user, verify the user can access only
  their own profile, saved jobs, reports, alert preferences, subscriptions, and
  notifications.
- [ ] Verify anonymous users can read only the intended public job feed.
- [ ] Confirm the `jobs` and `source_runs` schema check succeeds in the next
  agent workflow run.

## 4. Deploy and validate the web app

- [ ] Run **Deploy web app to Cloudflare Pages** or merge the reviewed release
  to `main`.
- [ ] Confirm the Cloudflare Pages workflow succeeds and opens the expected
  production URL.
- [ ] Test sign-in and sign-out, saved jobs, reports, profile preferences, and
  the in-app notification inbox in a normal browser session.
- [ ] Confirm browser push permission can be enabled and a test notification
  is received by an opted-in browser.
- [ ] Confirm the privacy-policy link works.

## 5. Verify scheduled delivery

- [ ] Trigger **OCaml Opportunity Agent** manually from GitHub Actions and
  record its run URL.
- [ ] Confirm collection, scoring, ranking, Supabase sync, web push, and
  Telegram-link processing complete as expected.
- [ ] Verify a linked Telegram account with the standalone command below only
  after the server-side credentials are available locally:

```bash
PYTHONPATH=src ./.venv/bin/python -m ocaml_agent.user_alerts --send-test-message
```

  The command sends no message unless exactly one enabled Telegram subscription
  exists, and it does not update alert timestamps.
- [ ] Confirm the private state-repository update succeeds.

## 6. Monitor and roll back

- [ ] Confirm the private state-repository backup has a known-good recent
  snapshot; follow `docs/backup-and-recovery.md` if recovery is needed.
- [ ] Check GitHub Actions logs after the first scheduled run and investigate
  failures before the next release.
- [ ] Record the deployed commit, migration set, Pages URL, and workflow run
  URLs in the release note or issue.
- [ ] If the web release fails, redeploy the prior known-good commit through
  Cloudflare Pages.
- [ ] If a database migration causes an issue, stop the affected workflow and
  use a reviewed forward-fix migration. Do not edit or delete an already
  applied production migration.

# Phase 0 — Production Readiness Checklist

## 1. Remove generated backup artifacts
- [x] Remove `.bak` files from repository
- [x] Add `.gitignore` rules for backup artifacts
- [x] Remove generated state files

## 2. Test suite
- [x] Python tests pass (86 tests)
- [x] OCaml scorer tests pass

## 3. Supabase migrations & RLS
- [x] All migrations exist (001-008)
- [x] RLS enabled on all 15 tables (verified 1:1)
- [x] Verify anonymous production RLS boundaries: public jobs are readable; profiles and saved jobs return no rows; Telegram subscriptions, inbox notifications, and source health reject access (verified 04/12/2026)
- [x] Apply migrations to production Supabase (migrations 009–013 confirmed applied)

## 4. Production secrets
- [x] Configure Supabase URL and keys (production sync succeeded)
- [x] Configure VAPID keys for web push (public key is deployed; delivery was previously exercised)
- [x] Configure Telegram bot token (linked-subscription workflow succeeded)
- [x] Verify standalone linked-account Telegram test delivery (isolated workflow succeeded on 04/12/2026)
- [x] Configure LLM provider (Groq) (production scoring step succeeded)
- [x] Configure GitHub Actions secrets (latest agent workflow completed successfully)
- [ ] Configure optional Sentry DSN (required only to activate external Sentry reporting)

## 5. Deploy web app
- [x] Cloudflare Pages workflow configured
- [x] Deploy to Cloudflare Pages (latest deployment completed successfully on 03/12/2026)
- [ ] Configure custom domain (optional)
- [x] Privacy policy page (`web/privacy.html`, linked from `index.html`)
## 6. Error tracking & monitoring
- [x] Add optional Sentry worker error tracking (configure `SENTRY_DSN` as a GitHub Actions secret to activate it)
- [x] Collector run logs (per-source health is stored in `source_runs`, synced to Supabase, and shown in the admin dashboard)
- [x] Backup strategy (`docs/backup-and-recovery.md` documents state snapshots, recovery, and Supabase precautions)
- [x] Release checklist (`docs/release-checklist.md`)

## 7. Additional Phase 1 items
- [x] Email magic-link onboarding (`signInWithOtp` in `web/app.js`)
- [x] Transactional notification fallback (inbox records created before push; `notifications.py`)
- [x] Freshness/error dashboards (admin source health panel + freshness on job cards)

## Notes
- The `is_admin()` function in `003_phase_4.sql` is `security definer` — reviewed: runs with `set search_path = public`, gates admin policies, `app_admins` has default-deny RLS with no policies. No data leak path.
- The `supabase_sync.py` script handles schema validation before sync
- All migrations are idempotent and safe to re-run

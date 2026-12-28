# Backup and Recovery

## What is backed up

The scheduled GitHub Actions workflow restores `data/agent.db` from the private
`ocaml-opportunity-agent-state` repository before collection, then commits the
updated database back to that repository after a successful run. Git history
therefore provides versioned SQLite snapshots of the agent's collected state.

Application code, workflows, and Supabase migrations are protected by this
repository's Git history. Supabase-managed data is separate from the SQLite
state database and must be exported from Supabase before a destructive data or
schema operation.

## Operational checks

After the first successful run and after any change to the state workflow:

1. Open the **OCaml Opportunity Agent** GitHub Actions run.
2. Confirm **Restore agent database** and **Update private state repo** both
   succeeded.
3. In the private state repository, confirm a new commit exists when the
   database changed. A run with no database changes does not create a commit.
4. Keep the state repository private and restrict the
   `OCAML_AGENT_STATE_PAT` secret to the minimum repository access needed.

The workflow is scheduled daily at 17:47 UTC, but GitHub often starts it hours late. A manual GitHub Actions run
creates an additional recovery point whenever it changes `agent.db`.

## Recover a previous SQLite state

Do this only after identifying the desired commit and while the scheduled
workflow is not running.

```bash
git clone git@github.com:adithn875/ocaml-opportunity-agent-state.git state-recovery
cd state-recovery
git log --oneline -- agent.db
git show <known-good-commit>:agent.db > recovered-agent.db
sqlite3 recovered-agent.db 'PRAGMA integrity_check;'
```

`PRAGMA integrity_check` must report `ok` before the recovered file is used.
Review the file with the application in a local test environment first. To
make it the workflow's next starting state, replace `agent.db` in the private
state repository only after preserving the current version in Git history and
creating a clearly labelled recovery commit. Do not force-push or rewrite the
state repository history.

## Recover application code or configuration

Use the public repository's normal Git history to deploy a known-good commit.
For a faulty production database migration, stop the affected workflow and add
a reviewed forward-fix migration; never modify or delete a migration already
applied to production.

## Supabase data precautions

Before bulk deletion, a data migration, or a schema change outside the
repository migrations:

1. Export the affected tables through the Supabase dashboard or an approved
   database backup procedure.
2. Record the export date, responsible person, and the release or migration it
   protects.
3. Store exports in restricted-access storage, never in this public repository.
4. Verify the restore procedure in a non-production environment when the
   change is high risk.

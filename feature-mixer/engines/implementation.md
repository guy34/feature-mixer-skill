# Implementation engine

Phase 6 (and phase 8, deployment, only when the user asks). Build the
approved architecture into a working application, one tested slice at a
time. The goal is a running app, not documents. The rules for running,
installing and changing anything are in `engines/security.md`; this file
says how to build.

## 1. Set up safely

- **Where.** Build in `project.json` → `target.path` (default `app/`, next
  to `mixer/`). If the user wants it inside an existing repository, work on
  a new branch (`feature-mixer/<name>`).
- **Sources stay untouched.** Never write to a source app's folder or repo.
  Code taken under `reuse` or `adapt` is copied into the target, with its
  licence notice added to `THIRD_PARTY_NOTICES.md`.
- **Approvals before acting.** Installing dependencies, running anything,
  migrations and destructive changes each need an approval in
  `project.json` → `approvals` first (`engines/security.md` section 5).
  Install with lock files and without install scripts where the package
  manager allows (`npm ci --ignore-scripts`, `pip install --no-deps` after
  review), inside the isolation `check_environment.py` found.
- **Version control** is optional. Never `git init`, commit or tag in a
  folder without the user's agreement; `scripts/checkpoint.py` works without
  git. Never overwrite existing files without saying which and getting a yes.
- **Checkpoints.** After each phase and each slice, run
  `python3 scripts/checkpoint.py mixer/ --phase implementation --include-target --note "V1 done"`.
  If the target is your own git repository and the user wants commits, you
  may also commit and tag `mixer-cp<n>-<slice>` there, with their approval.

## 1b. The implementation plan (3.3)

Before any code, write `mixer/implementation-plan.json` from
`templates/implementation-plan.json` (schema:
`schemas/implementation-plan.schema.json`). It turns the approved
architecture into units of work, `IU001`, `IU002`..., in build order. Each
unit lists:

- the unified features it builds (`U01`...) and its slice (`V1`...);
- the units it depends on;
- the files it will create, modify or remove, relative to the target folder
  (a path ending in `/` covers everything under it);
- the behaviour a test can check, and the tests that will show it;
- any source files it reuses or adapts (only where `code_reuse` allows);
- a migration, with its risk and rollback, if it moves data;
- the approvals it will ask for when it is carried out (`apply-patch`,
  `run-tests`, `install-dependencies`, `migration`, `destructive`...).

`fm.py complete implementation-plan` checks it (every unified feature in a
unit, dependencies known and acyclic, files and tests listed, `destructive`
for removals, `migration` with risk and rollback for data moves, no template
placeholders left) and writes `mixer/implementation-plan.md`. Show that file
to the user: nothing has run yet. After their yes:

```bash
python3 scripts/approvals.py approve-plan --mixer mixer/ --granted-by "<name>" --user-confirmed
```

The approval is bound to the plan's fingerprint. Progress fields (`status`,
`done`, `patches`) can be updated freely; any other change puts the plan back
to waiting for approval, and every patch stops until the user approves it
again. In a format 6 workspace `validate_project.py --phase implementation`
fails without an approved plan, and `patches.py` refuses a patch that has no
unit (`--unit IU001`) or touches a file its unit does not list. A workspace
migrated from 3.2 after its implementation had started is exempt: its plan
step is "not applicable (built before 3.3)".

## 2. Generate the project

From `architecture.json` and `architecture.md`:

1. The folder structure, one folder (or package) per module.
2. The development environment: dependency manifest with exact versions,
   the config module, `.env.example`, scripts to run, test, lint and
   migrate, and a README with setup steps.
3. The database schema as migrations that run from empty.
4. The shared pieces every slice uses: config, errors and the error format,
   the permission check, logging without personal data, the design system's
   tokens and base components.

## 3. Build slice by slice

For each slice in roadmap order:

1. Set the slice to `in-progress` in `architecture.json`.
2. Implement every layer the slice needs: migrations and models, services
   with the business rules, API routes, and screens or clients.
3. For merged features, build the one combined module the architecture
   describes (for example one notification engine with channel adapters),
   not a copy of each source's version. Keep each source's essential
   behaviour, drop duplicated logic, use the unified data model and
   interfaces, and apply the unified permissions.
4. For `reuse` or `adapt`, take only the code the kept features need, adapt
   it to the unified model, names and error format, and record where it
   came from. Never paste whole modules blindly.
5. For `rebuild`, write fresh code from the source report's behaviour and
   business logic. For closed sources, no copied text, images, icons or
   identifiers.
6. Handle errors and edge cases the reports list: empty, invalid and very
   long input, duplicates and double submits, missing records, permission
   denied, expired sessions, concurrent edits, time zones, and failures of
   external services (with retries where it is safe).
7. Write the slice's tests (see `engines/validation.md`), tag each with the
   menu features and acceptance criteria it proves, and run them through
   `scripts/run_tests.py` (with the approval id), then the whole suite. Fix
   until they pass. Never report a result you did not get from a run. Unit
   tests passing is not the workflow working: each slice that completes a
   user journey adds a `level: journey` test of it end to end (v2.2
   workspaces require at least one passing journey test).
8. Set the slice to `done`, commit, tag, add the checkpoint, and log one
   line: features done, tests passed, anything harder than planned.

Do not start the next slice while the current one has failing tests.

**Long sessions.** Before each slice, re-anchor on the files, not on memory:
read `project.json` (approvals, phase decisions), `merge-plan.json`, the
slice in `architecture.json` and the last lines of `mixer-log.md`, and run
`validate_project.py`. If what you remember disagrees with those files, the
files win. A decision that is not in them was not made.

**When the user changes the requirements mid-build.** Stop the slice at a
checkpoint. Update the menu (or the decision) the user changed, re-run the
checks of every phase it affects (`check_menu.py`, `check_compatibility.py`,
the design), show the user what changes as a result (slices to redo, tests
that no longer apply, migrations), and record their approval of the change
with `approvals.py approve-phase`. Until then `validate_project.py` reports
the phase as changed after approval. Log the change in `mixer-log.md`.
Never fold a new requirement into code quietly.

## 3b. Change plans, patches and rollback (3.0)

Make every change to the app through a change plan, slice by slice:

```bash
python3 scripts/patches.py new      --mixer mixer/ --target app --id P01 --title "V1: sign-in" --unit IU001
python3 scripts/patches.py stage    --mixer mixer/ --id P01 --path auth.py --from <draft> \
    --reason "<why>" --features U01 --risk "<what could regress>"
python3 scripts/patches.py build    --mixer mixer/ --id P01      # diff, base fingerprints, regression surface
python3 scripts/patches.py validate --mixer mixer/ --id P01      # independent checks; fix every error
python3 scripts/patches.py scope    --mixer mixer/ --id P01      # show the user; grant only after their yes
python3 scripts/patches.py apply    --mixer mixer/ --id P01 --approval A0n
```

In a format 6 workspace each patch carries out one unit of the approved
implementation plan (`--unit`), and `validate` refuses a file the unit does
not list under the right action (create, modify, remove) or a feature the
unit does not build. If a unit turns out to need another file, change the
plan and ask the user to approve it again; never stretch a unit.

`--path` is relative to the target folder (`auth.py`, not `app/auth.py`); `scope` lists every file with
its full path from the project folder, so the user sees exactly where each one is written.
Show the user `patch.diff`, the reasons and the regression surface (files and
tests that import a changed file) before asking. A file not in the plan is
never written; a file that changed since `build` is refused (drift). If the
slice's tests fail, roll back with its own approval (`scope --rollback`, then
`rollback`): the script refuses when files changed after apply and checks that
every restored file matches its original fingerprint. `patches.py history
--verify` checks the hash-chained change history. The first scaffold can be
one patch with many added files.

After each slice, and before integration:

```bash
python3 scripts/verify_build.py --mixer mixer/ --cwd app --plan          # what would run, and the approval
python3 scripts/verify_build.py --mixer mixer/ --cwd app --approval A0n --write
```

In-process checks need no approval: syntax, import resolution, dependency
declarations, configuration, security audit, and whether the verified test
run still matches the code. External tools (node --check, tsc, ruff, mypy, go
vet / build, bandit) run only under a `run-checks` approval for the exact
plan, and only when installed; a missing tool is reported as
`skipped-unavailable`, never as passed. Overall is `passed` only when every
applicable check ran and passed.

## 4. Data and secrets

- **Migrations** run forwards from empty and, where possible, backwards.
  Anything with a high data-loss risk on real data (dropping, re-keying,
  narrowing a type) needs the explicit approval recorded in phase 4, the
  steps in `design/migration-plan.md`, a backup, and a dry run on a copy
  first. Never run a migration against real data without that approval.
- **An existing database with valuable data.** Before anything touches it:
  a backup that has been restored once to prove it works, row counts per
  table, and the migration rehearsed on the restored copy. Compare counts
  and spot-check rows after the rehearsal; show the user the comparison.
- **A migration that fails part-way.** Stop. Do not run it again and do not
  "fix forward" on live data. Record which steps completed (each step logs
  its own line), restore from the backup or apply the step's recorded
  rollback, verify the counts match the pre-migration numbers, then tell the
  user what happened and what you propose. Prefer migrations that run inside
  one transaction; where the database cannot (some schema changes), split
  them into steps that are each safe to re-run.
- **Proprietary external services** (a payment gateway, a vendor API that
  needs an account). Build behind an adapter with a fake for tests; the user
  creates the account and keys. Tests against the fake prove the app's side
  only: list the real service under "not testable here" in the integration
  report, and never call it verified against the real service. If the
  session has no `external_api` capability, say so.
- **API responses.** Do not build on what you think a response looks like.
  Record a real sample (from the docs, an approved call, or the user),
  redacted, as evidence; write a contract test that parses that sample; and
  mark any field whose meaning you inferred as `inferred` in the source
  report. When a live response disagrees with the sample, the response wins:
  update the sample, the evidence and the code.
- **Secrets and accounts** follow `engines/security.md` section 6: the user
  creates accounts and keys; test modes until they say otherwise.

## 4b. Generated regression tests (3.2)

After a slice, scan the app and generate route tests, then add them through a change plan like any file:

```bash
python3 scripts/code_intel.py scan app --out mixer/build/app-intel.json
python3 scripts/gen_tests.py --intel mixer/build/app-intel.json --out drafts/tests/test_fm_routes.py \
    --app blogmix:create_app --factory
```

Each route gets a surface test (it still exists for its method: asked of Flask's `url_map` or Starlette's
router, so a missing record is not mistaken for a missing route) and, where code_intel found a login
boundary, an auth test (anonymous requests are refused or sent to a login page; public GETs do not ask for
one). `--mode http` works for any stack against a running server (`BASE_URL`); there a 404 on a path with
parameters is skipped, not passed. Edit the generated `fm_setup.py` to build the app for tests (a test
secret, a throw-away database). These are characterization tests: they do not show a feature works, so
every feature still needs its own behaviour tests, and a journey test of the core loop.

## 5. When something fails

- Fix the cause, rerun the slice's tests, then the full suite.
- After three failed attempts at the same problem, stop. Set `implementation`
  to `failed` in `project.json`, log what was tried, and tell the user the
  options: a different approach, dropping or deferring the feature, or
  rolling back.
- To roll back, create a new branch from the last good checkpoint tag (or
  restore the snapshot into a new folder). Never `reset --hard`, force-push or
  delete work without the user's approval. Set the phase to `rolled-back`,
  then `in-progress` when the next attempt starts.

When every slice is `done`:

```bash
python3 scripts/validate_project.py mixer/ --phase implementation
```

## 6. Deployment (phase 8)

Only when the user asks to deploy, and only after this preflight:

- `validate_project.py mixer/ --phase integration` passes, with verified
  test evidence (`verify_tests.py`, ideally `--rerun`)
- the full test suite passes on a clean checkout
- production configuration is set by the user; no development secrets
- database backups are on, and migrations were dry-run against a copy
- the code, text and assets contain nothing taken from a closed source:
  search for each closed source's name, domain and distinctive copy
- licence notices are present for any reused code

Show the user exactly what will be deployed where and how to undo it. Deploy
only after an explicit yes, recorded as an approval with action `deployment`
and as `deployment.approved: true` in `project.json`. Passing checks do not
make an app production-ready; say what has and has not been tested for real
use (load, security review, real data, real integrations).

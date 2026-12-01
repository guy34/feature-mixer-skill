# Engineering report: Feature Mixer 3.3.0

Date: 14 Nov 2026. Scope: the `/feature-mixer` commands and the work left in the 3.3.0-wip snapshot
(`REMAINING-WORK-3.3.md`, items 1 to 8).

## What 3.3 is

One workflow core, `feature-mixer/scripts/fm.py`, behind ten step commands and a plain-words mode. Each step
checks the steps before it, runs its own checks, records what it was built on, and writes a report. A change to
an earlier step's results makes every later step stale. Nothing is built without an implementation plan the user
approved, and each change plan stays inside one unit of that plan.

## The remaining work, item by item

| # | item | state | how it was checked |
| --- | --- | --- | --- |
| 1 | Fix the two defects of the trial run | done | regression tests; the Flask workspace (`benchmarks/e2e/blogmix`) migrated and all ten reports rendered from it |
| 2 | Validator gate: no implementation without an approved plan | done (`validate_project.check_v33`) | `PlanTest.test_validator_gate`, `test_the_gate_runs_inside_validate_project`, the demo run |
| 3 | Command router in `SKILL.md` | done ("Commands": parsing, the table, the per-step routine, the rules, plain-words mode with its six stop points) | `CommandParsingTest`; `test_artifacts` (frontmatter, every referenced file exists) |
| 4 | Implementation-plan template and schema | done | the template parses and is refused until filled in; ten plan-problem cases |
| 5 | Tests for the commands | done: `tests/test_commands.py`, 72 tests | below |
| 6 | Engine docs, `docs/COMMANDS.md`, README, version 3.3.0 | done (all seven engines touched; plugin, marketplace, CHANGELOG 3.3.0) | `release_check.py` (versions, references, install docs) |
| 7 | Demo run using only the commands | done: `benchmarks/e2e-commands` | kept as a benchmark; `DemoRunTest` keeps it valid |
| 8 | Release 3.3.0 | packaged; zips unpacked and checked | below |

### The two defects

1. `fm.py report compatibility-analysis` crashed: `resolve_conflicts.options()` returns a dict with a
   `strategies` list, and the report sliced the dict. The report now uses the ranked options the matrix already
   stores on each conflict (`options`, `safest_option`, `why`) and calls `options()` correctly only for older
   matrices. It also reads decisions from `compat/resolutions.json`.
2. A migrated 3.2 workspace showed "implementation: done" while "implementation-plan: pending", which blocked
   `security-audit`. The rule chosen (the one suggested in the note): when the implementation had started before
   migration, the plan step is recorded as `not-applicable` with the reason "built before 3.3". It counts as
   satisfied for prerequisites, the validator gate does not apply, and `patches.py` accepts change plans without a
   unit there. A workspace migrated before implementation goes through the plan step. `migrate` also writes stage
   records with fingerprints for every finished step, so later changes are detected.

Rendering the other reports on real data then found more faults, all fixed: languages and traceability printed
as Python dicts, the risk level read from a field the matrix calls `band`, selection reports blank for
workspaces that chose through menu picks, and the plan report empty for a not-applicable step.

### The decision on report templates

The note asked whether the ten reports stay in code or move to `templates/reports/*.md`. They stay in code: it
was the simpler option and nothing in this release needed restyling. This is recorded in `docs/LIMITATIONS.md`;
moving them later does not change the workspace format.

## What the demo run found

`benchmarks/e2e-commands`: Jotter (notes) + Labeller (labels) into TagNotes, through every command, with
every command and its output in `commands.md`. It passed every gate only after these fixes, each now tested:

| defect | effect |
| --- | --- |
| `complete` treated validator warnings as problems | a step with only warnings could not finish |
| the selection fingerprint included menu notes | editing a note made compatibility and architecture stale |
| `status` said verification was blocked by the audit | contradicted `begin`, which allows it |
| local sources keyed by absolute path | the duplicate check failed after the project moved |
| plan file paths compared with the target folder in front | plans written as the template says could never match |
| the audit step compared file modification times | wrong after a copy or a clone; now the app's tree fingerprint |
| the audit gate counted findings in test code | contradicted the documented rule |
| no way to name the project or record a source's licence | `fm.py init` and `source set` added |
| final report: "every step is done" as the only limitation | deferred features, partial evidence, source unknowns and capability limits now listed |

The run also showed an ordering point the docs now cover: a destructive migration becomes visible only once the
architecture exists, so `architecture-design` can send the user back to approve a compatibility decision.

## Tests and checks

| check | result |
| --- | --- |
| `python -m unittest discover -s tests` (Python 3.13) | 507 tests, OK (435 before, 72 new) |
| the same under Python 3.8.20 and 3.11 | OK (2 and 1 environment skips, as before) |
| `release_check.py --clean --lint --bench --probes` | every check passed: versions 3.3.0, 43 referenced files, 36 scripts, plugin CLI validate, secrets, ruff, vermin, probes 35 of 35, engine benchmark 19 of 19 |
| `mypy feature-mixer/scripts` | no issues in 37 files |
| demo workspace, stored | `validate_project.py`: complete and valid; `verify_tests.py`: 11 passed, 6 of 6 features verified; `patches.py history --verify`: intact |
| zips, unpacked | see the release section |

`tests/test_commands.py` covers each item of the 3.3 testing list: command parsing (7 tests), prerequisites (8),
feature ids never reused (6), selection warnings and rules (7), confirmed vs hypothetical conflicts (4), decision
records citing conflicts (6), plan approval, unit scope and the validator gate (13), stale steps (5), no
unexecuted test shown as passed (3); plus sources (4), migration (4), the audit step (2) and the demo run (3).

## Not done, or not checked

- The CI workflow has not run on GitHub: it runs on the first push. Windows and macOS are untested.
- The Go and Java end-to-end runs remain paused.
- No real `git clone` ran: `source fetch` is tested for its refusal without approval and for its command.
- All three end-to-end runs had approvals given by an operator standing in for a user.

## Publishing

From a checkout of branch `upgrade/v3.0` (at `addd84d` or later), with `feature-mixer-skill-3.3.0.zip` next to it:

```bash
cd feature-mixer-skill
git switch upgrade/v3.0
unzip -o ../feature-mixer-skill-3.3.0.zip -d /tmp/fm33
rsync -a --delete --exclude .git /tmp/fm33/feature-mixer-skill/ ./     # or copy the folder over by hand
python3 -m unittest discover -s tests
python3 tools/release_check.py --clean
git add -A
git commit -m "Feature Mixer 3.3.0: /feature-mixer commands, approved implementation plan, demo run"
git push -u origin upgrade/v3.0          # CI runs here: check Linux, Windows and macOS before merging
# after CI is green:
git switch main && git merge --ff-only upgrade/v3.0 && git push origin main
git tag -a v3.3.0 -m "Feature Mixer 3.3.0" && git push origin v3.3.0
gh release create v3.3.0 --title "Feature Mixer 3.3.0" --notes-file docs/ENGINEERING-REPORT-3.3.md \
    ../feature-mixer-skill-3.3.0.zip#feature-mixer-skill.zip \
    ../feature-mixer-claude-ai-3.3.0.zip#feature-mixer-claude-ai.zip
```

The README's download links expect the release assets named `feature-mixer-skill.zip` and
`feature-mixer-claude-ai.zip`; upload the files under those names (or rename them first). `--ff-only` fails if
`main` moved since the branch was made: merge or rebase in that case and run the tests again.

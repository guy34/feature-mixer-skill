# Feature Mixer commands (3.5)

Invoke the skill once with the task; after that, ask for anything in plain words, without the slash command:

```
/feature-mixer mix ~/code/taskboard and https://github.com/acme/approvals into one team tool
compare their authentication systems
show me the unresolved conflicts
keep A-F001 and A-F002, defer B-F003
implement the dashboard
change the database from PostgreSQL to SQLite
what's next?
```

Each message goes through `fm.py ask`, which reads it as one of thirteen capabilities (or the whole workflow, a
change, status or help), plans only the prerequisites that are missing or out of date, reuses everything that is
current, and says which approvals are ahead. The ten step commands of 3.3 below still work exactly as before.
Everything goes through the same workflow core, `feature-mixer/scripts/fm.py`, so every way of asking writes the
same workspace and is held to the same order, approvals and checks.

## Plain words (3.5)

```bash
python3 feature-mixer/scripts/fm.py ask -- "compare their authentication systems"
Understood: compare the sources (about authentication).
Already done and reused: Study the source apps, List every feature.
What happens:
  1. Compare the sources is computed from the current reports (nothing else changes) — asked for; it reads the
     current reports and changes nothing else
Nothing here needs your approval.
```

`--json` gives Claude the reading (`understood`), the plan (`plan.steps` with `action`, `who`, `why` and the exact
`commands`), what is reused, what goes out of date, the approvals ahead and any question to ask first.
`--run` also does the first steps that need no judgement and no approval (show, compare).

| you say | what runs | what does not |
| --- | --- | --- |
| "Extract all features from these two repositories." | feature extraction, after reconnaissance only if it is missing or out of date | anything after extraction |
| "Compare their authentication systems." | the comparison (and the recorded conflicts for authentication, or a labelled preview) | no step at all; it writes only `mixer/analysis/` |
| "Show me the unresolved conflicts." | the recorded conflicts; a preview recomputed in memory only if the recorded analysis is stale | nothing is written |
| "Implement the selected dashboard." | only the units of the approved build plan that implement it, plus unbuilt units they need | other units; the build step completes only when every unit is built |
| "Build the complete application." | every step from the first one not done, stopping at each approval | nothing already done and current is redone |
| "Change the database from PostgreSQL to SQLite." | the impact; after your yes the change is recorded, its step and the finished steps after it are out of date until redone | nothing is edited before your yes; a change that is already the case is not recorded |

Questions ("show", "what", "which", "list") read results; they never recompute what is current. `fm.py resume`
gives everything needed to continue a project in a new conversation.

### One capability at a time (3.7)

```
fm.py capability status [NAME] [--json]      each capability's own state (completed, stale, running,
                                             needs-approval, needs-input, ready, waiting, failed, cancelled),
                                             its artifacts (made_by, used_by) and the shared context
fm.py capability history NAME [--json]       its recorded runs (from fm-log.jsonl)
fm.py capability cancel NAME [--reason ...]  stop an open run: back to what it was when nothing it made
                                             changed; else recorded as cancelled. Rejects its pending requests
```

`fm.py capability plan NAME` now has `execution` (independent, uses-existing, needs-prerequisites,
prerequisites-need-you, blocked, needs-input) and, on each prerequisite step, `as_prerequisite` and `may_start`.
`fm.py capability complete` refuses when the run changed another step's files. Refusals from the `capability`
and conversation commands now print `refused: ...` and exit 2 (they printed a traceback before 3.7).

### Several tasks in one message (3.6)

```
$ fm.py ask -- "Analyze this application, identify its weaknesses, and suggest improvements based on those weaknesses."
Understood: 3 task(s).
  T1. Study the source apps: already done (reused) (already done and current; reused, not redone)
  T2. Identify the weaknesses [answered in the reply]: ready (Claude answers it in the reply ...)
  T3. Suggest improvements [answered in the reply]: waits (after T2)
Order: T1 -> T2 -> T3.
None of these needs an approval.
Nothing has run yet: this is the plan.
```

With `--json` the reading has `intent` `compound`, `tasks` (id, objective, kind, capability, inputs, outputs,
depends_on, status, why, approvals) and `order`; `plan.steps` is one merged plan. Statuses and rules:
`feature-mixer/engines/capabilities.md` section 1a; design: [COMPOUND-REQUESTS-03.md](COMPOUND-REQUESTS-03.md).

### The 3.5 subcommands

```
fm.py ask [--json] [--run] [--previous TEXT]... [--presented STEP] -- <message>
                                             read a message, plan it, say it in plain words; --previous is an
                                             earlier user message (follow-ups, corrections; repeat it, oldest
                                             first, for a request with several tasks), --presented the
                                             approval request the last reply showed (R03; the only thing a "yes"
                                             can approve, and only while it is pending and unchanged)
fm.py show <capability | conflicts | features | selection | architecture | plan | units | tests | ...>
           [--all] [--topic T] [--json]      the recorded results and whether they are current
fm.py compare [TOPIC] [--features A-F001,B-F002] [--no-write] [--json]
                                             compare the sources; writes mixer/analysis/comparison-<topic>.*
                                             (--no-write: prints it and writes nothing)
fm.py change "<request>" [--record] [--step S] [--json]
fm.py change --list | --cancel CH01         change requests: impact, record (after the user's yes), cancel
fm.py resume [--json]                       the brief, sources, mode, every step, open changes, last events
fm.py capability list | show <id> | plan <id> [--mode run|show] [--units IU001,..] [--redo]
fm.py capability begin <id> [--units ..] [--redo] | complete <id> [--units ..]
fm.py capability doc [--write FILE] | graph  the contracts (markdown) and the dependency graph (mermaid)
fm.py init ... [--brief "<the job in the user's words>"] [--audience "..."]
```

`--mixer` is optional for every subcommand: `$FEATURE_MIXER_WORKSPACE`, `./mixer`, the current folder when it is
a workspace, a parent folder's `mixer/` (the way git finds `.git`), and, for commands that only read, the one
`*/mixer/` in a sub-folder. Without any of them it is `./mixer`, as before.

### Approval requests (3.5.2)

A yes is bound to a recorded request, never to free text:

```bash
python3 feature-mixer/scripts/approvals.py request-plan --mixer mixer/
recorded request R04 (answerable until ...): approve the implementation plan as it is now (fingerprint 1dcce8d6919a...).
python3 feature-mixer/scripts/fm.py ask --presented R04 -- "yes"
Understood: your approval.
Your yes to request R04 (...) is received. It is not recorded yet: it is recorded only when that command succeeds ...
python3 feature-mixer/scripts/approvals.py approve-plan --mixer mixer/ --request R04 --granted-by "you" --user-confirmed
implementation plan approved by you: A05 (fingerprint 1dcce8d6919a...; consent agent-recorded, signed; request R04)
```

`approvals.py request` (an action), `request-plan`, `request-phase --phase P` record requests; `grant`,
`approve-plan` and `approve-phase` take `--request R0n`; `reject --request R0n` records a no; `requests` lists
every request with its state (pending, recorded, rejected, superseded, expired, changed, invalid).

### Change requests

```bash
python3 feature-mixer/scripts/fm.py change "change the database from SQLite to PostgreSQL"
This changes "Design the combined app": it touches 1 decisions, 1 stack, 1 configuration, 2 entities, 2 units,
2 change plans, 2 tests. Once recorded, "Plan the build", "Build the app", "Check security", "Test and verify",
"Write the final report" go out of date until redone; needed again: your approval of "Design the combined app";
your approval of "Plan the build"; an apply approval for each changed change plan; a migration approval if
existing data must move; a test-run approval to verify again (sandboxed).
python3 feature-mixer/scripts/fm.py change --record "change the database from SQLite to PostgreSQL"
recorded CH01 against architecture-design (change). Next: fm.py begin architecture-design --redo
```

While CH01 is open, `status` shows the design and every finished step after it as out of date, and `begin` refuses
them. Completing the redone design closes the change; the fingerprints then show which later steps really
changed. `change --cancel CH01` withdraws it.

## The step commands (3.3)

```
/feature-mixer reconnaissance  ~/code/taskboard  https://github.com/acme/approvals
/feature-mixer feature-extraction
/feature-mixer feature-selection keep A-F001 A-F002, defer B-F003, B-F002 only if A-F002
/feature-mixer status
/feature-mixer mix these two apps into one team tool         (plain words: the whole task)
```

Installed as a Claude Code plugin the skill's name has the plugin in front:
`/feature-mixer-skill:feature-mixer feature-extraction`. Everything below works the same way.

## Ways to type a command

These are the same command: `/feature-mixer feature-extraction`, `/feature-mixer+feature-extraction`,
`/feature-mixer: feature-extraction`, and the short names in the table (`/feature-mixer extract`).
`/feature-mixer` on its own, and `/feature-mixer status`, show where the project stands. `/feature-mixer help`
shows the table.

A short name that is also an everyday word is read as a command only when nothing follows it, or what follows
looks like arguments (links, paths, feature ids, flags), or it is at most two words. So
`/feature-mixer build` is the implementation step, and `/feature-mixer build me one app from these two` is a
task in plain words. Check what Claude will do with:

```bash
python3 feature-mixer/scripts/fm.py route -- "/feature-mixer build me one app from these two"
{"command": "task", "args": "build me one app from these two"}
```

## The commands

| # | command | short names | does | stops for you | report (in `mixer/`) |
| --- | --- | --- | --- | --- | --- |
| | `status` | | every step's state, what is stale or waiting, the next command | | |
| 1 | `reconnaissance` | `recon`, `reverse-engineer` | adds the sources, scans, reads and audits their code, writes a report per source with evidence | high scan findings; any clone | `reconnaissance.md` |
| 2 | `feature-extraction` | `extract`, `features`, `inventory` | every feature of every source, with ids, evidence, dependencies and completeness | | `feature-inventory.md` |
| 3 | `feature-selection` | `select`, `pick`, `selection` | your include / exclude / defer / conditional choices, with dependency warnings | **yes** | `selected-features.md` |
| 4 | `compatibility-analysis` | `compat`, `compatibility`, `conflicts` | conflicts across twelve dimensions, confirmed or hypothetical, with strategies; your decisions | **yes** | `compatibility-report.md` |
| 5 | `architecture-design` | `architecture`, `arch`, `design` | style, modules, data model, API, migrations, decision records | **yes** | `architecture.md` |
| 6 | `implementation-plan` | `plan` | units of work: features, files, behaviour, tests, migrations, approvals. Runs nothing | **yes** | `implementation-plan.md` |
| 7 | `implementation` | `implement`, `build` | builds each approved unit through a change plan that may touch only that unit's files | each patch, install, migration, test run | `implementation-log.md` |
| 8 | `security-audit` | `security`, `audit` | audits the built app: confirmed vs potential findings, your decisions on high ones | confirmed critical or high findings | `security-report.md` |
| 9 | `verification` | `verify`, `test` | recorded and verified test runs, build verification, traceability | each test run | `verification-report.md` |
| 10 | `final-report` | `report` | what was built and verified, what was left out, what is still open | | `final-report.md` |

Each step needs the ones before it, with two exceptions: `verification` may run before `security-audit`, and
`final-report` runs without either and says what is missing.

## What a step does, every time

1. `fm.py begin <command>` checks the earlier steps. If one is missing, failed, stale or waiting for your
   approval, it refuses, says why, and names the command to run.
2. Claude reads the step's engine (`feature-mixer/engines/`) and does the work.
3. `fm.py complete <command>` runs the step's checks: `validate_project.py` for the seven original phases, and
   its own checks for the plan, the audit and the final report. On a problem the step is recorded as failed
   with the reason; Claude fixes it and runs `complete` again. On success it records the fingerprints of the
   steps it was built on, writes the report (the previous one goes to `mixer/history/`), and logs the event in
   `mixer/fm-log.jsonl`.

A step that is done is not redone unless you ask (`fm.py begin <command> --redo`).

## Stale steps

When an earlier step's results change after a later step finished (you change a pick, a conflict decision or
the design), `status` marks every later step **stale** and names what changed. Their results are kept, not
replaced, but they no longer count: the steps after them refuse to run until the stale step is done again.
Changing a decision you approved also puts that step back to **waiting for approval**.

Fields that later steps fill in to record progress (a slice marked done, a feature's tests listed, a menu note)
do not make anything stale.

## Rules the commands keep

- **Each source once.** Adding a folder or repository that is already there is refused. An https and an ssh
  link to the same GitHub repository are one source; a folder inside the project is matched by its path from
  the project folder, so this still works after the project moves.
- **No network without your yes.** Cloning a GitHub source (`fm.py source fetch`) needs an approval for the
  exact `git clone` command (no hooks, no submodules, depth 1).
- **A website gives behaviour, not code.** A public site is recorded as live behaviour only; a document gives
  documented claims, never observed ones.
- **Feature ids are never reused.** `A-F001`, `A-F002`... come from `mixer/feature-ids.json`. A feature that
  disappears is retired; its id is never given to another feature. Ids from older runs (`A-F01`) are kept.
- **Selection never adds a feature.** Only your rules decide. Keeping a feature whose dependency is excluded
  or undecided gives a warning, never a silent addition.
- **Conflicts say how they are known.** Confirmed: read from code (a file and line, the dependency graph).
  Hypothetical: from the source reports or from reasoning. The compatibility report labels each one.
- **Decisions cite conflicts.** Each architecture decision lists the conflicts it settles, or says why it is
  not from a conflict; two decisions may not settle one conflict differently.
- **Nothing is built without the approved plan.** In a 3.3 workspace (format 6) the validator refuses
  implementation unless `mixer/implementation-plan.json` is approved as it is now, and `patches.py` refuses a
  patch outside its unit's files. Any change to the plan, other than progress fields, needs your yes again.
- **No test is reported as passed unless it ran.** Only runs recorded by `run_tests.py` and confirmed by
  `verify_tests.py` count. The final report labels each feature verified, partially verified, tested but not
  verified, implemented but untested, or not implemented.

## Plain words: the whole task

A request for the whole job ("build the complete application", "mix these two apps into one", "continue") runs
the commands in order from the first step that is not done, and stops only at the approval points (3.4 read
anything that was not a command name this way; 3.5 first checks whether it asks for one capability):

1. high scan findings and any network use during reconnaissance;
2. the selection;
3. the compatibility decisions;
4. the architecture;
5. the implementation plan;
6. each risky action during implementation and verification (applying a patch, installing, migrating, running
   tests).

After your yes it records the approval and carries on. If you say no or change something, it updates that,
re-runs what is stale and continues. In `plan` mode it stops after the architecture.

## The implementation plan

`mixer/implementation-plan.json`, started from `feature-mixer/templates/implementation-plan.json` and checked
against `feature-mixer/schemas/implementation-plan.schema.json`:

```json
{"format": 1, "target": "app",
 "units": [{"id": "IU001", "title": "Storage and notes", "features": ["U01"], "depends_on": [],
            "files": {"create": ["tagnotes/notes.py", "tests/test_notes.py"], "modify": [], "remove": []},
            "behaviour": "Add a note (title required), list newest first, delete by id",
            "tests": ["tests.test_notes.NotesTest"], "approvals": ["apply-patch", "run-tests"]}]}
```

Checked before it can be approved: unit ids `IU001`..., known and acyclic dependencies, every unified feature of
`merge-plan.json` in some unit, files and tests listed for every unit, `destructive` approval for a unit that
removes files, a risk and a rollback (and the `migration` approval) for a unit that migrates data, and no
template placeholders left. Then:

```bash
python3 feature-mixer/scripts/approvals.py approve-plan --mixer mixer/ --granted-by "you" --user-confirmed
python3 feature-mixer/scripts/patches.py new --mixer mixer/ --target app --id P01 --title "..." --unit IU001
```

File paths are relative to the target folder; a path ending in `/` covers everything under it.

## Workspaces from 3.2 and earlier

```bash
python3 feature-mixer/scripts/fm.py --mixer mixer/ migrate
```

It moves the workspace to format 6 and keeps every id, approval and result. It starts the feature id registry
from the ids already there and records the fingerprints of every finished step, so later changes show as stale.
If the implementation had already started, the plan step is recorded as **not applicable (built before 3.3)**:
the existing change plans stay valid without a unit, and the validator does not ask for a plan. A workspace that
had not reached implementation goes through the plan step like a new one.

## All `fm.py` subcommands

```
fm.py route -- <text>                     what a /feature-mixer line means
fm.py status [--json]                     every step and the next command
fm.py init [--name] [--mode] [--selection] [--target]
fm.py begin <command> [--redo]
fm.py complete <command>
fm.py fail <command> --reason TEXT
fm.py report <command>|all                rewrite the step reports from the workspace files
fm.py source add <url | folder | document> [--name] [--access]
fm.py source set <APP> [--licence] [--code-reuse] [--slice] [--access]
fm.py source list
fm.py source fetch <APP> --approval <id>
fm.py ids new <APP> "<name>" | ids list | ids sync
fm.py select [--include] [--exclude] [--defer] [--clear] [--if X:Y]... [--note]
fm.py plan-fingerprint
fm.py migrate
fm.py ask | show | compare | change | resume | capability ...      (3.5, above)
```

All take `--mixer <folder>` before the subcommand (optional since 3.5; see above). Exit codes: 0 done, 1 not done (the
problems are listed), 2 refused.

## A full run

[`benchmarks/e2e-commands`](../benchmarks/e2e-commands) is a small project built from start to finish with only
these commands, with every command and its output in `commands.md`, including the refusals.

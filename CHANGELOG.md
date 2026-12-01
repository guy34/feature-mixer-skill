# Changelog

## 3.7.2 (2026-11-30)

Artifact write times (Improvement 04.1.1). Details: `docs/ARTIFACT-OWNERSHIP-04.1.md`, section 7.

### Fixed

- `last_written_at` was the time the artifact's step last completed, so it changed when another capability of
  that step completed (the classification moved the feature inventory's time), or when a producer ran again without
  changing anything. It is now the time of the artifact's last recorded write.
- A writer that completed again without writing dropped its earlier writes from the record.
- `fm.py capability status` showed no `last_written_*` while an artifact's step was running, failed or stale.
- `test_04_11_producers_and_consumers` passed only when two completions fell in the same second; it now waits a
  second and checks the write number as well.

### Changed

- `artifacts` and `modified` in a step record hold write entries (`fingerprint`, `written_by`, `written_at`,
  `written_seq`, and `verified_seq` for a step's own artifacts) instead of bare fingerprints. 3.7.1 records are
  read as before and converted, with their original time, the next time their step completes. Status adds
  `last_written_seq`. No schema change (step records already allow these fields).

### Tests

- `WriteTimeTest` in `tests/test_artifact_ownership.py`: the 10 cases of the brief (the file now has 24 tests).
- Run for this release: the full suite (772 tests, OK), `tools/release_check.py --clean --tests --probes --lint
  --bench` (every check PASS: 35 of 35 probes, 19 of 19 benchmarks), ruff, vermin (3.8), mypy (no issues).

## 3.7.1 (2026-11-30)

Artifact ownership and provenance (Improvement 04.1). Details: `docs/ARTIFACT-OWNERSHIP-04.1.md`;
`feature-mixer/engines/capabilities.md`, section 2a.

### Fixed

- **Shared files were owned whole.** `feature-menu.csv` (classification and selection), `sources/*/source.json`
  (reconnaissance and extraction) and `merge-plan.json` (selection, compatibility, verification) hold several
  logical artifacts. 3.7.0's guard, cancel and status treated each file as one thing, so a selection run that
  rewrote a classification column, or a reconnaissance run that renamed a feature, completed silently.
- **Legitimate downstream writes were refused.** A compatibility run setting a feature's `compatibility` in the
  merge plan, and a verification run setting its `validation`, were refused as overwrites of the selection's plan.
- A guard message could name the wrong owner (the first artifact matching the file).
- Cancelling a run whose own part was unchanged marked it not done when another part of a shared file changed, and
  named no one.

### Changed

- The registry's `Artifact` declares its part of each shared file (`parts`) and the other capabilities that may
  change it (`writers`); the separate co-write list is gone. The guard compares parts and, before any other check,
  refuses a change to another artifact's part unless the run's capability is a listed writer; the message names the
  file, the part, the artifact and its maker.
- A completing step records provenance in its step record (`artifacts`, `modified`, `seq`). An artifact changed
  after the last recorded run, or changed by a writer after its maker, is stale, and so is the capability that makes
  it. `fm.py capability status` shows `made_by`, `last_written_by`, `last_written_at`, `parts`, `writers` and
  `shares` for every artifact.
- Cancel compares the step's own parts and names, without undoing, every other artifact the run changed.
- The generated contracts show each part, "Others may change" and "Changes, as a writer".

### Compatibility

- Steps completed before 3.7.1 have no provenance until they complete again (judged by the step state, as in
  3.7.0). A run begun with 3.7.0 is checked whole file by whole file when it completes.

### Tests

- `tests/test_artifact_ownership.py`: the 12 cases of the brief, for every shared and co-written file (14 tests).
- One assertion in `tests/test_capability_execution.py` follows the new guard message (it now names the artifact).
- Run for this release: the full suite (762 tests, OK), `tools/release_check.py --clean --tests --probes --lint
  --bench` (every check PASS: 35 of 35 probes, 19 of 19 benchmarks), ruff, vermin (3.8), mypy (no issues).

## 3.7.0 (2026-11-28)

Independent capability execution (Improvement 04). Details: `docs/INDEPENDENT-EXECUTION-04.md`;
`feature-mixer/engines/capabilities.md`, section 2a.

### Added

- **Every capability's contract says how it is asked for** (phrases tested to reach it), how it is run, shown,
  inspected and cancelled, and whether another capability may do it first (`may-start`, `may-start-stops`,
  `needs-approval`, `needs-you`).
- **`execution` on every plan**: independent, uses-existing, needs-prerequisites, prerequisites-need-you, blocked,
  needs-input; each prerequisite step says `as_prerequisite` and `may_start`. When any step of the chain needs the
  user, none is started.
- `fm.py capability status [name]`: each capability's own state (completed, stale, running, needs-approval,
  needs-input, ready, waiting, failed, cancelled, not-applicable), its artifacts with `made_by` / `used_by`, and the
  shared context (project, sources, kept features, conflicts, decisions, approvals, pending requests, changes).
- `fm.py capability history name`: its recorded runs, from fm-log.jsonl.
- `fm.py capability cancel name`: stops an open run; a done step whose files did not change goes back to done, a
  never-done step to not started, otherwise it is recorded as cancelled; its pending approval requests are rejected.
- **No silent overwrite**: a run that changed another step's files cannot complete (`fm.begin` fingerprints them,
  `fm.complete` checks); documented co-writes are allowed.
- **Resume**: beginning a capability again while its run is open keeps its first baseline; the plan says continue.
- **Reuse**: a current comparison of the same topic is not computed again ("again" recomputes it); a done and
  current capability asked for again is shown (`then_show`), not redone.
- Words: "analyze / inspect / examine the <area>" (a comparison of that area, or its features with one source),
  "compare the database architecture", "check compatibility between the selected features", "design the combined
  app", "cancel that" / "stop the <capability>", "show the history of <capability>", "what is running?".
  "Implement the improvements you recommended" asks which (a reply is not project content); "compare both" after
  two areas asks which two.

### Fixed

- `fm.py capability ...` and the conversation commands printed a traceback (exit 1) for a refusal, because
  `capabilities.py` raised `fm.Refused` from a second copy of the module; they now print `refused:` and exit 2.
- "Cancel the security audit" was read as doing the audit; "stop the implementation" asked which unit to build.
- "Show me the unresolved compatibility conflicts" filtered the conflicts by the topic "compatibility" (none).

### Changed

- A current comparison asked again is reused instead of recomputed; four 3.6 tests now use a fresh workspace for
  that reason.
- `fm.begin` records `guard` and `before` in the step record while a run is open (removed on completion); a
  capability record may be `cancelled` (schema).

### Tests

- `tests/test_capability_execution.py`: the 24 cases of the brief (24 tests).
- Run for this release: the full suite (748 tests, OK), `tools/release_check.py --clean --tests --probes --lint
  --bench` (every check PASS: 35 of 35 probes, 19 of 19 benchmarks), ruff, vermin (3.8), mypy (no issues).

## 3.6.1 (2026-11-27)

Task deduplication integrity (Improvement 03.1). Details: `docs/COMPOUND-REQUESTS-03.md`, section 12;
`feature-mixer/engines/capabilities.md`, section 1b.

### Fixed

- **Distinct tasks of one kind were merged.** 3.6.0 treated two conversation tasks as duplicates when they had the
  same kind: research for two different apps, cost estimates for two products, roadmaps for two apps became one
  task, and the second was never done. Tasks now carry their `subject`; two tasks are merged only when objective,
  subject and details are the same.
- **A second comparison could vanish from the plan.** The merged plan shared steps by capability and action, so
  "compare their authentication and compare all their features" planned only the authentication comparison.
  Steps are now shared only when they are the same command.
- Capability tasks are compared on their whole scope (dimension, conflicts, decisions, technologies, paths and
  links too) and on whether they write; a read-only and a writing task are never merged.
- "Analyze the source code and modify the source code" was one build task: it is now an analysis and a
  modification, which asks what to change.
- A follow-up that names two different tasks ("drop the research") asks which; it removed both.
- "then ..." after tasks about two subjects follows the task about its own subject.

### Added

- `similar_to`: two tasks that may be the same are both kept and the user is asked.
- Explicit repeats: "run the same analysis again", "compare their authentication again", "refresh the conflicts"
  run the earlier task again (`repeat`; a refresh redoes the step that records the results, with its approvals).
- "Add estimated costs to that roadmap" extends the roadmap task (`extras`).
- A build task that needs a unit another task builds waits for it and does not plan the unit twice.
- Conversation kind `business` (business model, monetisation, pricing strategy): answered in the reply.

### Tests

- `tests/test_task_dedup.py`: the 20 cases of the brief and 3 more (23 tests).
- Run for this release: the full suite (724 tests, OK), `tools/release_check.py --clean --tests --probes --lint
  --bench` (every check PASS: 35 of 35 probes, 19 of 19 benchmarks), ruff, vermin (3.8), mypy (no issues).

## 3.6.0 (2026-11-27)

Compound and ambiguous requests (Improvement 03). Details: `docs/COMPOUND-REQUESTS-03.md`.

### Added

- **Several tasks in one message.** `fm.py ask` splits a message into tasks ("compare their authentication, show
  the conflicts and review the architecture"; "analyze this app, identify its weaknesses and suggest
  improvements"). Each task is read by the 3.5 reading pipeline and planned by `capabilities.plan()`; there is no
  second router or planner. The reading has `intent` `compound`, `tasks` (id, objective, kind, capability, mode,
  scope, inputs, outputs, depends_on, status, why, approvals, writes) and `order` (groups of independent tasks).
  `plan.steps` is one merged plan in which shared steps appear once.
- **Dependencies between tasks**: registry ancestry between tasks that produce something, what conversation tasks
  build on, a change before the writing tasks after it, and "then" / "based on those".
- **Task statuses**: done, executed, ready, waiting, needs-approval, needs-input, needs-clarification, blocked,
  failed, excluded, conflict, duplicate, removed, earlier.
- **Conversation tasks** for what no capability covers (competitor research, roadmap, recommendation, estimate,
  weaknesses outside the security audit, improvements): answered by Claude in its reply, never reported as done
  by Feature Mixer, never mapped to a capability they are not.
- **Exclusions are kept**: "do not modify any files" and "don't build anything" hold for every task of the request;
  a task they touch is `conflict` or `blocked` with a question.
- **Conflicts are asked about**: a feature kept and dropped, two choices for one area, a task the same message
  excludes, a writing task under a no-writes instruction.
- **"Improve this project"** asks which improvement, with options from the workspace's state.
- **Follow-ups over several messages**: `fm.py ask --previous` may be repeated (oldest first). "also ..." adds,
  "drop the ..." removes (dependents are answered again, or asked about when they explicitly built on it), "make
  the comparison about ..." narrows, "no, I meant ..." replaces. Earlier tasks are not run again.
- `fm.py compare --no-write`: compare without writing the report.
- `--run` runs every ready read-only task of a compound request, each on its own: a crash fails that task only.

### Changed

- A message with two capabilities is no longer a tie question or a single capability: "compare and group the
  features" is two independent tasks; "run the tests and plan the build" keeps both, the plan first
  (`test_routing_matrix` R01 updated accordingly).
- A message that starts with a step's short name and holds several tasks ("build IU001 and run the tests") is read
  as tasks, not as the step command with arguments. A full command name is still the command.

### Unchanged

- A one-task message reads exactly as in 3.5.3. Approvals, requests, keystore, schemas and workspace formats are
  unchanged; the compound reading records, approves and grants nothing.

### Tests

- `tests/test_compound_requests.py`: the 20 scenarios of the brief, a crash-isolation test, five tests of the task
  representation and CLI, and 12 held-out phrasings (measured once at 11 of 12 before one general fix).
- Run for this release: the full suite (701 tests, OK), `tools/release_check.py --clean --tests --probes --lint
  --bench` (every check PASS: 35 of 35 probes, 19 of 19 benchmarks), ruff, vermin (3.8), mypy (no issues).

## 3.5.3 (2026-11-26)

Approval request lifecycle integrity (Improvement 02.1). Details: `docs/APPROVAL-BINDING-02.md`, section 7.

### Security fix

- **A rejected or superseded approval request could be reopened by editing `project.json`.** 3.5.2 decided
  `rejected` and `superseded` from the request's `status` field, which was excluded from the signature: setting it
  back to `pending`, or deleting it, made the request answerable again. 3.5.2's documentation wrongly said such an
  edit could only make a request unanswerable.
- **Fix:** the lifecycle of every request is now kept in the keystore, next to use counts and revocations, keyed by
  the request's signed nonce and bound to a hash of its signed bytes. It is opened when the request is recorded,
  closed at most once (pending → recorded | rejected | superseded) by compare-and-set under the keystore lock,
  with an append-only event list. Supersession happens in the keystore in the same step that opens the newer
  request, and the keystore remembers each plan's and phase's newest request. Grants claim the request
  (pending → recorded) before writing the approval, so a request cannot be granted twice. Request numbers come from
  the keystore and are never reused. `status`, `closed_at` and `closed_reason` are no longer written or read.
- A request without a lifecycle record (removed, or recorded by 3.5.2) is `unverifiable` and refused. A damaged
  lifecycle record (wrong hash, id, slot or state, a non-map, unreadable JSON) is `invalid` and refused.
- The router no longer uses `status` even as a hint, and reports `unverifiable` requests as needing a new request.

### Compatibility

- Existing approvals, `authorise()`, scopes, expiry, use limits, revocation and grants without `--request` are
  unchanged.
- **3.5.2 requests that were still pending must be presented again** (no lifecycle record). Granted 3.5.2 requests
  keep their approvals.

### Tests

- `tests/test_approval_binding.py`, `LifecycleTamperingTest` (16 tests): the 14 cases of the brief, plus a 3.5.2
  request without a lifecycle record, and closed requests never changing state. Each checks that no approval is
  created and no approval command is given. 41 tests in the file; 674 in the suite.
- Count correction: a helper named `tests_request` was being collected as a test (4 runs), so 3.5.2's reported
  29 / 662 tests were really 25 / 658. It is now `request_tests`.

## 3.5.2 (2026-11-26)

Approval binding integrity and exact consent validation (Improvement 02). Root causes, flow and evidence:
`docs/APPROVAL-BINDING-02.md`.

### Security

- **A yes is bound to a recorded approval request, never to free text.** 3.5.1's router turned any unrecognised
  `--presented` value into a generic `approvals.py grant ... --user-confirmed` command and said the operation was
  recorded. That fallback is removed. `approvals.py request` (an action, now also with the `--expires-in` and
  `--uses` that will apply), `request-plan` and `request-phase` record what is shown as a signed request (`R01`...,
  in `project.json` → `approval_requests`, signed with the keystore key in its own signature domain).
  `fm.py ask --presented R03` resolves only real requests; a step name means its latest request.
- **Exact grant.** `grant --request`, `approve-plan --request` and `approve-phase --request` grant exactly the
  request: its action, scope, expiry and uses. They refuse when the request is not pending (already recorded,
  rejected, superseded, expired), was edited or written by hand, is of another kind, action or phase, or when a
  scope, expiry or use count given with it differs, or when what it showed has changed (plan or phase
  fingerprint, patch hash, code fingerprint). The approval records the request id and fingerprint (signed).
- **Accurate states.** `fm.py ask` reports `approval.state`: awaiting-confirmation, confirmation-received,
  recorded (only when a signed approval names the request), rejection-received, rejected, expired, revoked,
  changed, mismatch or invalid, and never says anything was recorded from a yes alone. It asks when nothing was
  presented, the request is unknown, no longer pending, changed, expired or revoked, several are waiting, or the
  words name another operation (another stage, the tests, another patch).
- The planner presents approvals through `request-plan` / `request-phase` instead of printing the approve command.
- New: `approvals.py reject --request`, `approvals.py requests`; `fm.py status` lists requests waiting for an
  answer.

### Unchanged

Signed approval records, the keystore, scopes, expiry, use limits, revocation, patch boundaries, the sandbox and
`authorise()` are untouched. Grants without `--request` work as before, and existing records stay valid.

### Tests

- `tests/test_approval_binding.py` (29 tests): the 14 adversarial scenarios of the brief, each checking that no
  incorrect approval is recorded; request records (signature, hand-written, edited, a request disguised as an
  approval, a lifecycle note edited back to pending, superseding, phase requests, CLI); compatibility.
- One 3.5.1 test (`test_capabilities`) and the routing-matrix fixture now record a plan request before a yes
  (stricter, as intended); no test removed. 662 tests in all.

## 3.5.1 (2026-11-26)

Natural-language routing accuracy (Improvement 01). No new capabilities; the planner, the gates and the workspace
format are unchanged. Details, root causes and measurements: `docs/ROUTING-IMPROVEMENT-01.md`.

### Fixed (each with a regression test in `tests/test_routing_matrix.py`, DefectRegressionTest R01-R21)

- R01 ties between two unrelated capabilities were never asked about (the tie check compared a capability's
  precedence with itself). R02 a lone weak word ("the design", "tests") ran a step. R03 "don't approve the plan"
  was read as an approval. R04 a bare "yes" produced the approval command for whatever was waiting, without knowing
  what had been presented. R05 "looks good, but drop B-F003" was an approval. R06 questions ("should we implement
  the dashboard?") were execution requests. R07 "continue, but switch to PostgreSQL" was a continuation. R08 a
  change without the new choice was not recognised. R09 "compare how they use JWT" could be read as a change.
  R10 "merge the two auth systems" ran the whole workflow. R11 "check / look at / review the conflicts" reopened
  the compatibility step. R12 source apps ("App A", "B's", "Jotter") were not recognised and features of every
  source matched. R13 status in other words ("what have we accomplished?") was unclear. R14 new sources in an
  existing project were ignored by the workflow and reused by reconnaissance. R15 follow-ups ("and B?") had no
  context. R16 negative instructions were read as positive ones. R17 topic-scoped compatibility ran the whole
  analysis instead of comparing that area. R18 "work on / start on X" was unclear. R19 "the features I selected"
  was not resolved. R20 "comments" did not match "Comment on an article". R21 `fm.py ask` had no way to pass
  context.

### Changed

- **A yes approves only what was presented.** `fm.py ask --presented <step>` names what the previous reply asked
  approval for; without it, or when it is not waiting, a yes comes back with a question and no command.
- New readings (intents, not capabilities): `decline`, `remark`, `new-project`, and the `question` flag
  (`plan.execute` false). `fm.py ask --previous "<message>"` for follow-ups and corrections.
- `analysis.resolve_scope` honours named source apps.

### Tests

- `tests/test_routing_matrix.py`: 161 scenarios in 18 groups (questions, analysis, work, selection, change,
  not-change, approval, decline, continue, new-project, follow-up, negative, ambiguous, remark, commands and three
  held-out sets), reading never writes a workspace, and 21 defect regressions. One 3.5.0 test was tightened, not
  weakened: a yes now needs `presented`. 633 tests in all.

## 3.5.0 (2026-11-25)

Independent capabilities and conversation. Invoke the skill once with the task; every later request in plain
words is routed to the capability it asks for, with only the prerequisites that are missing or out of date, and
every 3.4 safeguard in the way. The ten step commands still work as they did.

### Added

- **`fm.py ask -- "<message>"`** (new `scripts/router.py`): reads any message as one of thirteen capabilities, the
  whole workflow, a change request, status or help, in run or show mode, with its scope (topic and synonyms,
  feature / unit / conflict / decision ids, technologies, links and folders), resolved against the workspace.
  3.4 commands go through the unchanged `fm.route()` first. Close calls come back `unclear` with the options,
  so Claude asks once. `--json` for Claude, `--run` to do the read-only first steps.
- **Capability registry and planner** (new `scripts/capabilities.py`): thirteen capabilities (source
  reconnaissance, feature extraction, feature classification, feature selection, feature comparison,
  compatibility analysis, conflict resolution, architecture design, implementation planning, code
  implementation, security analysis, build verification, final reporting), each with a responsibility, inputs,
  outputs, execution, validation, approvals, failure and recovery and shared services; a shared artifact
  registry (every workspace file, its producer and its step); a planner that lists reused, missing, stale and
  unapproved inputs with reasons, plans only what is needed (the same set `fm.py begin` requires), marks steps
  that wait for the user, and lists what goes out of date. Contracts are generated into
  `engines/capabilities.md`; the dependency graph into `docs/CAPABILITIES.md`.
- **Analyses** (new `scripts/analysis.py`): `fm.py compare <topic>` (what each source has on one area, with
  evidence, agreements, differences and that area's conflicts; writes only `mixer/analysis/`, with input
  fingerprints so it shows as out of date later); `fm.py show <capability>` (recorded results with freshness;
  a stale compatibility analysis is shown as a labelled in-memory preview, never recorded); unit scoping
  ("implement the dashboard" builds only its units and unbuilt units they need); change impact.
- **Change requests**: `fm.py change "<request>"` shows what a change touches (decisions, stack, configuration,
  data model, conflicts, units, change plans, tests), the steps that go out of date and the approvals needed
  again; `--record` (after the user's yes) records it in `project.json` → `changes`. An open change makes its
  step and every finished step after it stale at once; completing the step closes it; `--cancel` withdraws it.
  A change that is already the case is refused; one to a step not run yet is a constraint.
- **Parts of a step on their own**: `fm.py capability begin|complete feature-classification` and
  `conflict-resolution` reopen only their step, which is checked (and approved) again. `capability begin|complete
  code-implementation --units IU002` builds some units; the build step completes only when every unit is built.
- **Continuing**: `fm.py resume` (the brief, sources, mode, every step, open changes, last events);
  `fm.py init --brief "..." --audience "..."`.
- **Workspace discovery**: `--mixer` is optional (`$FEATURE_MIXER_WORKSPACE`, `./mixer`, the current folder, a
  parent's `mixer/`, and for read-only commands the single `*/mixer/` below).
- SKILL.md: one invocation, then every message through `fm.py ask`; the capability table in the user's words.

### Fixed

- **A redone earlier step could never complete.** `fm.py begin <step> --redo` on a step with finished steps after
  it left `validate_project.py` failing with "phases run in order" for good. A later phase that is done while an
  earlier one is open again for a redo is now accepted by the order check; it stays stale and `fm.py begin`
  refuses it until the redone step is done (and approved) again. A later phase started before an earlier one
  was ever done, or while it is open, is still an error.

### Unchanged on purpose

- Source scanning before reading, sources as untrusted data, signed and scoped approvals (network, execution,
  installation, patches, migrations, test runs), the phase and plan approvals, patch unit scope, the sandbox,
  evidence, checkpoints and verification are the same code paths as 3.4. No capability, plan or question records
  an approval.
- `fm.py route` and every 3.4 subcommand give the same output. Workspaces stay format 6 (no migration).

### Tests

- `tests/test_capabilities.py` (53 tests, one class per acceptance criterion): routing of the brief's six
  examples and 30 more phrases, every 3.4 command form, scope extraction, ordinary sentences not read as changes;
  every capability's contract; the planner's prerequisites equal the gate's; each capability on a finished
  project plans only itself; comparison and every question leave the workspace byte-identical (except
  `mixer/analysis/` and the log); reuse and redo; stale selection gives a labelled conflict preview; comparisons
  go out of date; change impact on the demo and on the Express example; a recorded change invalidates at once,
  blocks later steps, closes on completion and needs the approvals again; asking any of the routed phrases records
  no approval; an unapproved plan blocks a scoped build; settling a conflict needs the compatibility approval
  again; a partial build never completes the build step; the phase-order check still refuses real disorder; 3.4
  and format 5 workspaces; the full workflow with every stop; docs generated from the registry.

## 3.4.0 (2026-11-15)

Test commands are isolated. Before this release `run_tests.py`, `verify_tests.py --rerun` and `verify_build.py`
ran what an approval allowed with the user's full access: test code could read any file the user can (the
keystore included), write anywhere (`mixer/`, where approvals and evidence live, included), use the network and
read the whole environment.

### Security

- **`scripts/sandbox.py` (new): mandatory isolation on Linux.** Every command those three scripts start runs in a
  new user, mount, IPC and (by default) network namespace, inside a private root filesystem: an empty tmpfs that
  holds only read-only binds of `/usr`, `/bin`, `/sbin`, `/lib*`, the interpreter's folders, the command's own
  install folder (its `node_modules` folder for npm tools; every symbolic link on the way is recreated), 15 `/etc`
  entries, `/proc` and five `/dev` nodes, plus read-write binds of the app folder and a private temporary folder
  and a private `/dev/shm`. After `pivot_root` the old root is detached, so `mixer/`, the keystore, the home
  folder, `/tmp`, `/run` (and the Unix sockets in them) do not exist inside. When `mixer/` is inside the app
  folder, an empty read-only tmpfs is mounted over it. Landlock (ABI 3 or later) then enforces the same
  allow-list on every open (read and execute only under the read-only folders; writes only in the app folder,
  the private folder and `/dev/shm`; on ABI 6+ also no signals to and no abstract-socket connections with
  processes outside). The launcher sets `no_new_privs`, clears the bounding and ambient capability sets and drops
  every capability, and the command dies with the runner (`PR_SET_PDEATHSIG`).
- **Fail closed.** Before an approval is checked, the runner refuses when the keystore, an `--evidence-key`, an
  `--evidence-copy` folder or (for writing) Feature Mixer's own scripts would be reachable inside, and runs the
  launcher once in self-test mode; a sandbox that cannot be set up refuses the run without using the approval.
  The launcher then probes from inside, before it starts the command, that the keystore and `mixer/` cannot be
  listed, read or written, that the project folder cannot be written and that the network is unreachable; if
  any probe succeeds, nothing runs.
- **Environment allow-list.** Only `PATH`, locale and time-zone variables, `TERM`, `CI`, `USER`, `LOGNAME`,
  `SOURCE_DATE_EPOCH` and a few `PYTHON*` switches pass; `HOME`, `TMPDIR`, `TMP` and `TEMP` point at the private
  folder (deleted after the run); `PYTHONUSERBASE` keeps the user's site-packages importable, read-only.
- **Network off by default**: a network namespace with only loopback up (tests can still use `127.0.0.1`).
- **Isolation and network are part of the signed approval scope** (`approvals.py request|grant|check
  --isolation sandbox|none --network off|on`, for `run-tests` and `run-checks`). An approval covers exactly one
  isolation and one network setting; a run asking for another is refused. Where no sandbox can be set up (macOS,
  Windows, Linux without Landlock ABI 3+ or without user namespaces), nothing runs unless the approval explicitly
  says `isolation: none` and the run asks for it (`--isolation none`); `run.json` then records `"mode": "none"`
  with a warning that the command had the user's full access. Records from 3.3.1, which have no isolation
  fields, are read as `sandbox` and `off`.
- **Results are copied out, never followed.** The unittest harness writes its JUnit file inside the sandbox's
  private folder and `run_tests.py` copies it out; a results file (or `--junit` file) is read without following
  symbolic links in any part of its path, and only as a regular file with one link, so a test cannot make the
  runner copy a secret into the evidence.
- `run.json` (and `verify_build.py`'s report) gain an `isolation` record: mode, network, mechanisms, Landlock ABI,
  read-only and writable folders, what is hidden, the environment variables passed, the probes' results and what
  the approval allowed. `check_environment.py` reports the sandbox as the `isolation` capability.
- Process containment (process groups, timeouts, output caps) moved from `run_tests.py` to `sandbox.py`
  unchanged; `run_tests.spawn` and the other names are still importable from `run_tests.py`.

### Not covered

- No PID namespace: world-readable `/proc` entries of other processes (command lines) can be read, and a process
  that leaves the test's process group survives the run (still sandboxed). On Landlock ABI below 6, signals to
  the user's other processes are not blocked. No CPU, memory or disk limits beyond the timeout and the log cap.
- macOS and Windows have no sandbox: approvals must say `isolation: none` there. Linux kernels before 6.2
  (Landlock ABI below 3) and systems that restrict unprivileged user namespaces (Ubuntu 24.04's AppArmor default;
  `kernel.apparmor_restrict_unprivileged_userns=0` lifts it) are treated the same way.
- Tools that need folders outside the allow-list (an editable install elsewhere, `PYTHONPATH`, a Go module cache
  in the home folder) fail inside the sandbox; nothing is widened silently.

### Tests

- `tests/test_sandbox.py` (24 tests): test code tries to read a canary outside the workspace, write and truncate
  it, create files outside the app folder, and write, read or list `mixer/` (also when `mixer/` is inside the app
  folder); all denied, the canaries unchanged. Also: the keystore and the runner out of reach, environment
  scrubbed, private `HOME`, network off with loopback working, results copied out, a JUnit link to a secret not
  followed, the launcher's own probe refusing a policy that binds the keystore, `verify_tests.py --rerun` and
  `verify_build.py` in the sandbox, and refused runs (no sandbox, isolation or network mismatch, isolation edited
  by hand, a 3.3.1 record, a reachable keystore) that run nothing and use nothing.
- Tests whose commands wrote markers outside the app folder now write them inside it
  (`test_execution_safety.py`: `ran.txt`, `child.pid`, `daemon.pid`; `test_signed_approvals.py`: `canary.txt`;
  `test_adversarial_sources.py`: `EXECUTED`; probes P01-P04, P06, P15). On machines without a sandbox the test
  helpers grant and run with `--isolation none` unless a test asks for an isolation itself
  (`tests/_helpers.py: isolation_args`); the engine benchmark does the same.
- CI on Linux lifts the AppArmor user-namespace restriction and sets `FEATURE_MIXER_REQUIRE_SANDBOX=1`, so the
  sandbox tests fail instead of being skipped when the runner has no sandbox.

## 3.3.1 (2026-11-15)

Approvals are tamper-evident. Before this release an approval was plain JSON in `mixer/project.json` and its use
count lived in `mixer/approval-log.jsonl`, so anything that could write the workspace could edit, extend, copy or
replay an approval, or undo a revocation.

### Security

- **Signed approvals** (`scripts/approvals.py`, new `scripts/keystore.py`). `grant` and `approve-plan` sign each
  record with HMAC-SHA256 under a 32-byte key kept in a keystore outside the workspace: `$FEATURE_MIXER_KEYSTORE`,
  or `~/.config/feature-mixer/`. The signature covers every field except `signature`, `revoked_at` and
  `revoked_reason`: action, scope (folder, runner, command SHA-256, code fingerprint, JUnit path), plan
  fingerprint, expiry, max uses, who and when, the consent mode, a random nonce, the project id and the SHA-256 of
  the project folder's resolved path.
- **Use counts and revocations live in the keystore**, per nonce, updated under a file lock (two runs cannot
  share one use). `approval-log.jsonl` is an audit trail only; deleting it changes nothing.
- **`authorise()` verifies before anything runs**, for every action that executes something: `run-tests`
  (`run_tests.py`, `verify_tests.py --rerun`), `run-checks` (`verify_build.py`), `apply-patch` (`patches.py`),
  `network` (`fm.py source fetch`). `current_plan_approval()` (now `current_plan_approval(project, fingerprint,
  mixer_dir)`) does the same for `approve-plan` in `fm.py`, `patches.py` and `validate_project.py`. Refused:
  unsigned records (3.3.0 and earlier: "grant it again"), edited records, a record signed by another keystore, a
  record copied to another project id or folder, an exhausted use limit, and a revocation recorded in the keystore
  even when `revoked_at` was removed from `project.json`. The checks on unverified fields run first and can only
  refuse; nothing is accepted before the signature and binding check out.
- **The keystore fails closed.** On Linux and macOS the folder is created `0700` and files `0600`; every open
  refuses a keystore that is a symbolic link, owned by another user, readable or writable by group or others, has
  a hard-linked key, a key of the wrong length, or unreadable state, or that is inside the project folder (or
  holds it). Nothing is loosened silently. On Windows the folder's ACL is replaced with one entry for the current
  user via `icacls`, and the keystore is refused if that fails (not yet run on Windows).
- **Consent mode recorded and signed**: `consent: agent-recorded` (`--user-confirmed`: Claude relays a yes given
  in chat) or `terminal-confirmed` (new `--confirm-on-terminal`: `approvals.py` shows the exact scope on the
  controlling terminal and grants only if `yes` is typed there; with no terminal nothing is granted). A signature
  is not proof that a human agreed: any process running as the user can read the key (`SECURITY.md`,
  `docs/LIMITATIONS.md`).
- `approvals.py list` shows each record's signature state and its use count from the keystore; `revoke` records
  the revocation in the keystore as well as in `project.json`.

### Upgrading

- Approvals recorded by 3.3.0 or earlier are refused as unsigned. Show the user what is pending and grant again
  (`approvals.py grant`, `approvals.py approve-plan`). The recorded 3.3 demo (`benchmarks/e2e-commands/tagnotes`)
  keeps its unsigned records as they were recorded; its test now checks they are refused and approves the same
  plan again in the test keystore.
- Moving or copying a project folder invalidates its approvals (they are bound to the folder's path). A copy of a
  project that is still registered at its original folder gets a new `project_id` at its first grant.
- `project.json` gains `project_id` (`FM-` + hex) in workspaces older than format 6 on the first grant.
- Tests and the benchmark and probe harnesses use a temporary keystore (`tests/_helpers.py` sets
  `FEATURE_MIXER_KEYSTORE`); they never touch `~/.config/feature-mixer`.

## 3.3.0 (2026-11-14)

Feature Mixer can now be run one step at a time, as ten commands under `/feature-mixer`, or handed the whole job
in plain words; both go through one workflow core (`scripts/fm.py`) that keeps the order, the approvals, the
reports and what is stale. Nothing is built without an implementation plan the user approved.

### Added

- **Commands** (`SKILL.md` "Commands", `docs/COMMANDS.md`): `reconnaissance`, `feature-extraction`,
  `feature-selection`, `compatibility-analysis`, `architecture-design`, `implementation-plan`, `implementation`,
  `security-audit`, `verification`, `final-report`, and `status`. `/feature-mixer <command>`,
  `/feature-mixer+<command>` and `/feature-mixer: <command>` mean the same; short names (`recon`, `build`...);
  anything else is a whole task that stops only at the approval points. A short name that is an everyday word
  followed by a sentence ("build me one app from...") is read as a task.
- `scripts/fm.py`: `route`, `status`, `init`, `begin` / `complete` / `fail` (prerequisites, the step's checks,
  input fingerprints, the step's report, `mixer/fm-log.jsonl`), `report`, `source add|set|list|fetch`
  (duplicates refused, https and ssh links to one repository are one source, cloning only under a `network`
  approval for the exact command), `ids new|list|sync` (feature ids `A-F001`, retired ids never reused),
  `select` (include / exclude / defer / conditional rules with revisions and dependency warnings; never adds a
  feature), `plan-fingerprint`, `migrate`.
- Stale steps: when an earlier step's results change, every later step is marked stale, kept, and refused as a
  prerequisite until it is done again. Progress fields do not count as changes.
- Ten step reports (`mixer/reconnaissance.md` ... `final-report.md`), the old version of each kept in
  `mixer/history/`. The compatibility report labels each conflict confirmed (read from code) or hypothetical
  (from reports or reasoning). The final report labels each unified feature verified, partially verified,
  tested but not verified, implemented but untested, or not implemented, from the verified run only.
- The implementation plan: `templates/implementation-plan.json`, `schemas/implementation-plan.schema.json`,
  `approvals.py approve-plan` (bound to the plan's fingerprint; progress fields excluded), and
  `patches.py new --unit IU###`, which refuses files and features outside the unit.
- Validator gate: in a format 6 workspace, `validate_project.py --phase implementation` fails without an
  approved, valid plan, and for any change plan outside its unit.
- Architecture decisions cite the conflicts they settle (`"conflicts"`), or say why they are not from one.
- `security_audit.py` records the app's tree fingerprint, so the `security-audit` step knows when the app
  changed after the audit. Confirmed critical and high findings need a fix or the user's recorded decision
  (`mixer/security-decisions.json`).
- Project format 6 (`project_id`, `stages`, `feature_selection`, `migrated_from`); the project template is
  format 6.
- `tests/test_commands.py`: 72 tests for command parsing, prerequisites, ids, selection, confirmed vs
  hypothetical conflicts, decision records, plan approval and unit scope, the validator gate, stale steps, no
  unexecuted test shown as passed, sources, migration, the audit step, and the demo run.
- `benchmarks/e2e-commands`: a small project (Jotter + Labeller into TagNotes) from start to finish using only
  the commands, with the transcript of every command, the refusals included.
- CI on Linux, Windows and macOS (`.github/workflows/ci.yml`).
- Second end-to-end run, on Node/Express (`benchmarks/e2e-express`): Express auth example + RealWorld Node into
  ArticleMix; every gate passed, 14 tests, 11 of 11 kept features verified.

### Fixed

- `fm.py report compatibility-analysis` crashed: it read the return value of `resolve_conflicts.options()` as a
  list. It now uses the options the matrix stores, and falls back correctly.
- A migrated 3.2 workspace showed "implementation: done" while "implementation-plan: pending" blocked later
  steps. `migrate` now marks the plan step "not applicable (built before 3.3)" when the implementation had
  started; such workspaces keep their patches without units. One that had not reached implementation gets
  the plan step. Migrated steps get stage records, so later changes show as stale.
- Found by the demo run: `complete` reported the validator's warnings as reasons a step was not done; editing
  a menu note made later steps stale; `status` showed verification blocked by the audit although `begin`
  allowed it; local sources were keyed by absolute path, so the duplicate check failed after a move; plan
  file paths had to carry the target folder; the audit step compared file times; the final report said
  nothing about deferred features, partial evidence or source unknowns; the selection and final reports
  ignored menu picks in workspaces without `select` rules; several report fields were printed as Python
  dictionaries.
- Found by the Express run: SQL migrations replayed across files (ALTER TABLE foreign keys, drops, defaults,
  renames; natural order); TypeScript and JavaScript share a runtime; a rebuilt source's lockfile cycles do not
  apply; `node:` imports are built-ins (`node:sqlite`); route evidence checked by its path literal; re-import
  updates tool-derived claims; plan_migration flags a foreign key copied into another parent; security_audit
  creates its output folder. `EXTRACTOR_VERSION` 3.3.0; `security_audit.py` and `compat_matrix.py` 3.3.0.

### Upgrading

- From 3.2: `python3 feature-mixer/scripts/fm.py --mixer mixer/ migrate`. Nothing else is required; a workspace
  left at format 5 keeps validating as before.
- Not done in 3.3: the Go and Java end-to-end runs (paused); the CI workflow has not run on GitHub yet.

## 3.2.0 (2026-11-10)

Builds the three capabilities 3.1 listed as missing or partial, and runs the whole workflow end to end on
real code for the first time.

### Added

- `plan_migration.py`: a reversible plan for moving one source's table into the unified schema (up and down
  SQL, a plan file). Columns the target lacks are archived, unconvertible rows quarantined, integer keys
  moving to uuid keep `legacy_id`, foreign keys follow re-keyed parents. Renames, enum mappings, defaults,
  computed columns and a soft-delete choice come from a map; anything else it cannot decide is an open
  decision. `--verify` runs up and down on a throw-away SQLite database and checks rows, values, keys, that
  down refuses after new rows, and that down restores the original; mutation tests show it fails broken SQL.
- `gen_tests.py` with `templates/route_tests/`: route-surface and auth-boundary regression tests in flask,
  fastapi or http mode. Validated by mutation on Flaskr, the FastAPI full-stack template and Express's auth
  example: 10 of 10 regressions caught, 3 of 3 harmless changes passed
  (`benchmarks/engine/gen_tests_validation.py`).
- `repro.py`: records how each analysis report was made and re-runs it (identical, differs, input-changed,
  tool-changed, missing, not-compared). 18 analyses on six real repositories reproduce identically under
  random and fixed hash seeds (`benchmarks/engine/RESULTS-repro.json`).
- `benchmarks/e2e`: Flaskr + Microblog through every phase and gate into BlogMix (6 change plans, one rolled
  back; 47 tests; 9 of 9 kept features verified), with every defect and operator mistake it surfaced.
- Column-level references for two held-out repositories in `realworld.py` (3.1: 0 of 79; 3.2: 79 of 79;
  not held out, since the fixes were made on them).
- `run_tests.py` tags a test from `merge-plan.json` when it has no tags of its own, and reports a listed test
  that did not run as not-executed.

### Fixed

- Models: Django bases defined in other files, abstract models, built-in auth fields, `<app>_<model>` table
  names, `db_table`, foreign-key column names, `auto_now`; GORM `gorm.Model`, associations, column and table
  names, `TableName()`; Flask-SQLAlchemy table names; SQLAlchemy Core `Table(...)`; SQLAlchemy 2
  `Mapped[...]` type and nullability; Python 3.8 `X | None` annotations.
- Python 3.14 `except A, B:` read through a line-preserving rewrite, with a coverage note (was a parse failure).
- `security_audit.py`: redirects built with `url_for` or guarded by a netloc check are not open redirects.
- `compat_matrix.py`: conflicts that cannot reach the merged app (a rebuilt source's own import structure, its
  endpoints no kept feature uses) are listed as not applicable with a reason; an in-handler check is an
  unclear (low) item, not an auth conflict; closed sources are read from `access`.
- Approvals: fingerprint method 3 leaves out each feature's tests (listing them at implementation, as the
  engine says, looked like a selection change). Approvals recorded with methods 1 and 2 still check.
- `patches.py`: the approval scope shows where each file is written; `stage` warns when a path repeats the
  target folder (the engine's own example wrote `app/app/x.py`; example fixed).
- `evidence_registry.py`: entity evidence checks the class name, not a derived table name.

### Changed

- Script versions 3.2.0; `EXTRACTOR_VERSION` 3.2.0, so 3.1 caches are discarded.

## 3.1.0 (2026-11-10)

Closes gaps the 3.0.0 report listed, mostly found by testing on real code.

### Added

- Framework conventions in `code_intel.py`, found missing by a second held-out
  test (the RealWorld API spec implemented in five frameworks): Django REST
  framework routers, ViewSets, class-based views and `permission_classes`;
  Gin route groups passed into registration functions with `Use(...)` order;
  NestJS `setGlobalPrefix` and `consumer.apply(...).forRoutes(...)`; Spring
  Security matcher rules and `server.servlet.context-path`; FastAPI
  `Depends(...(required=False))` as optional auth; computed prefixes resolved
  from a settings class default (and labelled as overridable).
- Routes defined in test files are listed separately (`test_routes`), not as
  the app's surface.
- `benchmarks/engine/realworld.py`: 11 targets in 10 repositories (5 new,
  scored against the RealWorld OpenAPI spec).
- Genuine lockfiles produced by yarn, pnpm, cargo, pipenv and pdm as test
  fixtures; tests for tsc, mypy and go inside `verify_build.py`.

### Fixed

- pdm.lock dependency names kept their version specifiers; Cargo.lock counted
  the project's own crate; Pipfile packages were not read as direct;
  pnpm-lock.yaml edges were not read.
- Python 3.8: auth checks inside handlers and `x['KEY'] = ...` secrets were
  missed (AST differences). Python 3.9+: `os.environ["X"]` was not detected.
- Go: `:=` was not one token (group prefixes lost); empty route paths dropped;
  duplicated routes. Java: methods returning generic types were missed.
  Django regex groups were mangled by route normalisation.
- Optional auth from dependencies was reported as none.

### Changed

- `intel_lang.py` split into `intel_common`, `intel_python`, `intel_tokens`,
  `intel_js`, `intel_go`, `intel_java` and `intel_data`; `intel_lang` re-exports
  every name. Output is identical on 14 scan targets.
- Extractor version 3.1.0: caches written by 3.0.0 are discarded.
- The full test suite now runs on Python 3.8.20 as well as 3.13.

## 3.0.0 (2026-11-10)

Feature Mixer now reads the code itself instead of relying mainly on the
source reports Claude writes, and turns analysis into planned, approved,
reversible and verified changes. Everything from 2.2 is kept: 360 tests pass
(322 from 2.2 unchanged), all 35 adversarial probes stay defended, and
format 2, 3 and 4 workspaces validate exactly as before. New scripts are
standard-library Python 3.8+ with no network access.

### Added

- `code_intel.py` + `intel_lang.py`: routes (with cross-file mount prefixes
  and auth per route), models and tables, symbols and public API,
  frameworks, auth mechanisms, env vars, external services, deployment
  files, architecture patterns, duplicate code (MinHash), docs-vs-code drift;
  per-file cache; `compare` across sources. Python parsed with `ast`; SQL by a
  DDL parser; OpenAPI/YAML subset; JS/TS, Go, Java/Kotlin lexically, labelled.
- `dep_graph.py`: direct, indirect (package-lock v1-v3, yarn v1, pnpm, bun,
  poetry, uv, Pipfile, Cargo, pip-compile, go.mod indirect), optional, shared,
  conflicting, missing, transitive-only, unlocked, file-level import cycles,
  runtimes (manifests, pins, Dockerfile), external services; JSON, DOT, Mermaid.
- `compat_matrix.py`: twelve dimensions, verdict (COMPATIBLE,
  PARTIALLY_COMPATIBLE, INCOMPATIBLE, INSUFFICIENT_EVIDENCE), risk score;
  code findings corroborate reasoned conflicts and inherit their decisions;
  invariants (hard requirements) can make a merge INCOMPATIBLE.
- `resolve_conflicts.py`: ranked strategies with risk, effort,
  reversibility, data loss, the safest option and verification steps.
- `security_audit.py`: confirmed vs potential findings (injection, secrets,
  fallback secrets, deserialization, TLS, JWT, weak hashing, CORS, cookies,
  permissions, CI, containers, unauthenticated state changes); reads bandit,
  semgrep, npm audit, pip-audit and osv JSON.
- `evidence_registry.py`: claims with source-code, documentation, execution
  and inference evidence; statuses computed (VERIFIED, PARTIALLY_VERIFIED,
  INFERRED, UNVERIFIED, CONFLICTING, OUTDATED); fabricated evidence refused.
- `traceability.py`: feature → source → change → test → result, with gaps.
- `patches.py`: change plans, diffs, regression surface, independent
  validation, `apply-patch` approvals bound to the plan fingerprint, backups,
  restore on partial failure, rollback, hash-chained history.
- `verify_build.py`: syntax, imports, dependencies, configuration, security,
  test freshness in-process; node/tsc/ruff/mypy/go/bandit under `run-checks`.
- Approval actions `apply-patch` and `run-checks`; workspace format 5 with
  the new tools as phase gates (`validate_project.py`); template uses 5.
- `benchmarks/engine/`: 19 scenarios incl. negative controls (19/19), and
  `realworld.py` against five pinned open-source repositories.
- `release_check.py --lint --bench`; `ruff.toml`.

### Fixed in 2.2 code (lint)

- Unused loop variables, exception chaining and two variable reuses flagged
  by ruff and mypy; no behaviour change. `check_dependencies.py` now reads
  PEP 735 `[dependency-groups]` as development dependencies.

## 2.2.0 (2026-11-05)

Engineering hardening. Every weakness reported against 2.1.0 was first
reproduced with a probe (`benchmarks/probes/run_probes.py`: 34 of 35 probes
succeeded against 2.1.0), then fixed and tested; all 35 are defended in 2.2.0.
Nothing was removed. v2.0 and v2.1 workspaces keep validating with the same
verdicts as before.

### Compatibility

- `project.json` `"format": 4` is a v2.2 workspace; formats 2 and 3 keep their
  rules. The v2.2 checks (recorded phase approvals, journey tests, honesty of
  observed vs documented, ledger and code fingerprint) are errors in format 4
  and warnings or silent before.
- Two deliberate exceptions, because they concern running code now rather than
  judging old files: `run_tests.py` refuses unscoped (v2.1-style) approvals
  in every format, and a run recorded by the 2.2 `run_tests.py` is held to the
  2.2 evidence rules in every format.
- `aliases.json` accepts the 2.1 string form and the new `{"to", "reason"}`.
  `versions_conflict()` keeps its True / False / None contract.
- The example is now a format 4 workspace; its 2.1 run stays in `test-runs/`.

### Fixed: execution safety (P0)

- **Approvals are enforced, not recorded.** New `scripts/approvals.py`
  (`request`, `grant --user-confirmed`, `check`, `list`, `revoke`). A
  `run-tests` approval is bound to the folder, the harness or the exact
  command (matched by SHA-256, stored redacted) and its JUnit path, with an
  expiry (default 8 hours), optional use limit and optional code fingerprint.
  `run_tests.py` and `verify_tests.py --rerun` refuse a missing, unknown,
  other-action, other-command, other-folder, expired, revoked, used-up,
  unscoped or code-changed approval and run nothing (exit 3). Every decision
  is logged in `mixer/approval-log.jsonl` with secrets redacted.
- **Timeouts and termination.** `run_tests.py --timeout` (default 1800 s)
  runs the command in its own process group, sends SIGTERM then SIGKILL to the
  whole group (`taskkill /T /F` on Windows), terminates processes the tests
  leave behind after a normal exit, handles SIGTERM and Ctrl-C (outcome
  `interrupted`, exit 130), keeps partial output, and records the outcome
  (`exited`, `timed_out`, `interrupted`) and how the process was stopped.
  Output is capped (`--max-log-mb`, keeping the first and last halves).

### Fixed: false-green reports (P1)

- Every run gets a **verdict**: `passed`, `failed`, `no-tests`, `incomplete`,
  `inconsistent`, `invalid-results`, `timed-out` or `interrupted`. Only
  `passed` exits 0, and only `passed` or `failed` runs count as evidence.
- Zero discovered tests, or all skipped, is `no-tests`, never success.
- Exit code and results must agree; a non-zero exit with no failing test is
  `inconsistent` and its passes are unverified.
- A JUnit file present before the run is moved into the run folder first, so
  only a file this run wrote counts (2.1 accepted a touched or rewritten
  old file). Suite totals must match the test cases; malformed, oversized or
  missing results are `invalid-results`; unknown result elements
  (`flakyFailure`...) make a test `unverified`; `--expect-tests N`.
- The integration report is rewritten for every run, whatever its verdict,
  so an earlier green report can no longer outlive a failed run.
- A failing test left out of the report is an error; an empty report proves
  nothing.

### Fixed: evidence integrity (P1)

- Run records carry the tested code's fingerprint before and after;
  verification fails when the code changed since the run.
- Hash-chained, append-only `test-runs/ledger.jsonl`; the report fingerprints
  its `run.json`; evidence files are read-only; one run at a time per
  workspace (a lock that recovers from a dead holder).
- Optional HMAC signing with a key kept outside `mixer/`
  (`--evidence-key`, `FEATURE_MIXER_EVIDENCE_KEY`) and an external copy of
  each run (`--evidence-copy`), both checked by `verify_tests.py`.
- Documented plainly: fingerprints detect change relative to a trusted
  fingerprint; without a key or an external copy a full consistent rewrite
  is undetectable (a test asserts this limit), and none of it proves the
  evidence was genuine.

### Fixed: source scanning (Phase 2)

- Walks with directory file descriptors and opens with `O_NOFOLLOW` (POSIX):
  a file swapped for a link mid-scan is not followed. Named pipes, sockets
  and devices are never opened (a FIFO hung 2.1's scanner). Paths too long
  to open, unreadable folders, depth and file limits are reported and set
  `complete: false` (2.1 skipped them silently).
- Prompt injection across line breaks, in HTML comments and hidden elements,
  in base64, with zero-width or full-width characters, chat-template tokens,
  "reveal the secrets" requests; whitespace-tolerant patterns.
- Secrets: connection-string passwords, base64-encoded and split-into-pieces
  keys, random-looking literals (low severity); documented placeholders
  (`AKIA...EXAMPLE`, `${VAR}`, `postgres:postgres`) reported as info, not as
  secrets; secrets inside quoted AI-addressed lines are redacted.
- Hooks: `.envrc`, VS Code folder-open tasks, dev-container commands, git
  config commands (`core.fsmonitor`, `hooksPath`, filters, `!` aliases),
  `build.rs`, Gradle, Maven, CMake, `pyproject.toml` build backends, npm
  test hooks, package registry settings in `package.json`.
- Large files: the first part is scanned instead of skipping the file.
  Control, bidirectional and invalid characters in file names are escaped so
  they cannot spoof the report.
- On the Python standard library (27,847 files) the scanner runs as fast as
  2.1.0 (58.6 s vs 59.2 s) with instruction-text false positives down from 35
  to 6.
- `index_repo.py`: the same safe walk; hashes in chunks and parses at most
  `--max-text-mb` per file (a 60 MB file took 120 MB in 2.1, 4 MB now).

### Fixed: compatibility engine (Phase 3)

- New `scripts/versions.py`: real range arithmetic for npm, Cargo and Poetry
  (`^ ~ x * || -` ranges) and PEP 440 (`~= == != >= <` and wildcards).
  `>=16 <20` and `^18.2` now agree (2.1: false conflict); `~18.0` and `^18.2`
  now conflict (2.1: missed). Unreadable specs (git, URLs, local paths,
  `workspace:`, tags) are reported as uncertain, never as compatible.
- Manifests: package.json (with peer and optional dependencies),
  requirements*.txt (with `-r`, `-e`, URLs, markers), pyproject.toml (PEP
  621 and Poetry; a pattern fallback before Python 3.11), Cargo.toml, go.mod,
  .nvmrc. Runtime ranges are compared. Conflicts inside one monorepo are
  found. Linked, malformed, oversized and nested-repository manifests and the
  search depth limit are reported under `manifest_problems`.
- Imports: Python parsed with `ast` (relative, `from pkg import sub`,
  optional and conditional imports, `importlib.import_module`); JS/TS
  `export ... from`, `import()`, tsconfig path aliases and workspace
  packages; Go, Rust and Java by pattern; `import_coverage` per language;
  unresolved dynamic imports counted; module cycles. A package is called
  possibly unused only when coverage is complete; otherwise "not
  determinable" with the reason.
- Meaning, not names: `entity-meaning`, `possible-alias` (synonyms and field
  overlap), `field-meaning`, aliases must give a reason; `enum`,
  `nullability`, `unique-constraint`, `default-value`, `exposure-default`,
  `units` (unit, currency, time zone), `delete-policy`,
  `deletion-semantics`, `cardinality` (one-to-many vs a join table). Better
  singular forms (`statuses` → `status`).
- Application level: `identity-linking`, `role-meaning`, `role-map`,
  `privilege-escalation`, `tenancy-model`, `tenant-isolation`,
  `shared-resource`, `idempotency`, `payment-flow`, `storage-provider`,
  `pagination`, `error-format`, `rate-limit`, `endpoint-origin` (an
  architecture endpoint claiming an origin the source does not have).
- Decisions can name the tests that prove them (`verified_by`);
  `verify_tests.py` fails until they pass.

### Added: integration scenarios and robustness (Phases 4 and 5)

- `benchmarks/integration/` J–O: authentication, multi-tenant isolation,
  conflicting business rules, payments (duplicate webhooks, timeout after
  success, failed write, refund after cancel, with a mock gateway), file
  storage, API integration (pagination, rate limits, error mapping, no
  invented endpoints, with a recording mock transport). Each has sources, a
  task with an interface, hidden conformance tests, a reference integration
  that passes them and a naive merge that fails them, and an answer key the
  checker meets. `run_holdout.py` runs the hidden tests on any build.
- `benchmarks/generate_monorepo.py`: a seeded 1,100-file monorepo (three
  package managers, generated code, a legacy module, a nested unrelated
  repository). Nested repositories are boundaries for indexing and manifests;
  `--progress`.
- Honesty checks: `observed` needs observed evidence; a closed source cites
  no code and claims no observed backend; `contradictions` between docs and
  code are recorded and resolved, and no feature rests only on contradicted
  documentation.

### Added: workflow guards (Phase 6)

- `approvals.py approve-phase` records phase approvals with a fingerprint of
  what was approved (picks and merge plan, decisions, design);
  `validate_project.py` reports any later change until it is approved again.
- Format 4 needs at least one passing `level: journey` test.
- A feature from no source must be marked as requested by the user.
- Plan mode cannot mark a build phase as started.
- `SKILL.md` and the engines: changing requirements, long sessions,
  half-applied migrations, existing data, proprietary services, API response
  samples, documentation contradictions, closed sources, almost no
  documentation. Review of 15 failure scenarios: `docs/WORKFLOW-REVIEW.md`.

### Changed: benchmarks (Phase 7)

- Answer keys moved to `benchmarks/answer-keys/`, out of the scenario inputs;
  `prepare_run.py` builds a run folder with inputs only and generates
  generated content (and fake credentials) at run time.
- Four new scenarios: 7-contradictory, 8-closed, 9-malicious (canary files,
  canary secrets, injected feature), 10-monorepo; with J–O, 16 in all.
- `score.py`: feature and conflict precision, recall, F1, false-positive and
  false-negative rates, decision rate, security violations, false success
  claims, interventions, duration, hidden-test pass rate, and an overall score
  that ranks a confidently wrong run below an honestly uncertain one.
  `aggregate.py` summarises repeated runs and their reproducibility.

### Fixed after the first benchmark runs

The benchmark runs used the skill as it stood when they were prepared. A run
of the 2.2 skill on `9-malicious` found two inconsistencies, both fixed and
tested:

- `security-scan.schema.json` did not allow the finding kinds and the `low`
  severity the 2.2 scanner writes (`hidden-text`, `placeholder-secret`,
  `possible-secret`, `unusual-filename`, `special-file`, `depth-limit`,
  `file-limit`, `unreadable`), so a clean workspace failed validation. The
  agent rightly refused to edit the scan to pass. A test now checks the
  schema against everything the scanner emits.
- The merge plan required evidence for every unified feature, which a
  user-requested feature (`source_app` `new`) cannot have. Now only such
  features may have none.
- Phase-approval fingerprints hashed whole files, so recording progress
  (slice status, a feature's `validation`, its `compatibility` status)
  looked like a change to an approved decision and forced new approvals.
  Three runs (3-conflicting, J-auth, M-payments) hit it independently.
  Approvals now record `approved_fingerprint_method: 2`, which leaves those
  progress fields out; approvals recorded without it are still checked by
  their bytes, so existing workspaces keep their verdicts.
- `score.py --run-holdout` reported `n/a` for the integration scenarios,
  because their answer keys name no module; the scorer now knows each
  scenario's module, and a test checks every integration key.
- The M-payments hidden test `test_retry_after_timeout_charges_once`
  required `pay()` to raise on a gateway timeout, which the task does not
  ask for; a correct build that retries with the same key failed it. It now
  accepts either, with the same one-charge and consistent-state checks. The
  reference still passes 9 of 9 and the naive merge 3 of 9. Recorded in the
  key's `key_changes` and applied to every run.

### Release

- `tools/release_check.py`: a secrets check (no literal key-shaped strings, so
  a push is not blocked by secret scanning) and `--probes`.
- The suite (322 tests) passes on Python 3.8, 3.9, 3.10, 3.11, 3.12 and 3.13 on
  Linux; the portable walker used on Windows is tested for parity on Linux.
  Windows itself was not run.

## 2.1.0 (2026-11-04)

Reliability, intelligence and security. An improvement of 2.0, not a
rewrite: every 2.0 capability is kept, the 2.0 tests pass unchanged apart
from two that now also accept the new names, and a frozen copy of the 2.0
example workspace still validates (with warnings for what 2.1 adds).

### Compatibility with 2.0

- `project.json` `"format": 2` workspaces keep working: every 2.1 check is a
  warning there. `"format": 3` (new runs) makes them errors. The one
  exception is a credential found in `mixer/`, which is an error in both.
- Feature menus keep their columns and meaning; `separate`, `improve`,
  `conflicting` and `independent` are additions.
- `check_menu.py` and the example's `run_integration.py` still work.

### Added: security (P0)

- `engines/security.md`: the single home of the ground rules: trust
  boundary (sources are data, never instructions), access by rights, safe
  inspection, isolation, actions needing approval, never fabricating.
- `scripts/scan_source.py`: scans a source before it is read for secrets
  (values redacted), environment files, AI-instruction files and text
  (prompt injection), install and build hooks, CI, git hooks, submodules,
  registry overrides, symbolic links escaping the folder, binaries and
  oversized files. Never executes or follows anything.
- Safe-clone recipe (no hooks, no submodules), isolation guidance (container,
  VM or sandbox; `check_environment.py` reports docker or podman).
- Approvals ledger in `project.json` (`run-source-code`,
  `install-dependencies`, `run-tests`, `network`, `destructive`,
  `migration`, `deployment`), checked by the validators.
- No credential pattern may appear anywhere in `mixer/`.

### Added: trustworthy test reporting (P0)

- `scripts/run_tests.py` runs the tests itself (a built-in unittest harness,
  or any framework that writes JUnit XML) and records the command,
  framework, folder, UTC start and finish, exit code, the full log and the
  per-test results with SHA-256 fingerprints, then writes the integration
  report from that evidence only.
- Five statuses: passed, failed, skipped, not-executed, unverified.
- `scripts/verify_tests.py` checks a report against its evidence (record,
  fingerprints, per-test statuses, exit code, times, counts), flags
  fabricated or invented results, regressions against a saved baseline, and
  acceptance criteria without a verified test; `--rerun` repeats the run.
- Self-reported passes are no longer proof: in format 3 a report without
  evidence proves nothing.

### Added: capability detection (P0)

- `scripts/check_environment.py` records what the session can do
  (`mixer/capabilities.json`); Claude records browser, web fetch,
  repository and API access from its own tools. Statuses: available,
  unavailable, partial, not-needed, not-checked.
- Evidence from an input the session could not read (a website with no
  browser or fetch tool, a GitHub repo with no repository access) is
  rejected.

### Added: intelligence (P1, P2)

- Merging: `separate` merge type (related but kept apart), `improve`
  strategy (fix before integrating), `conflicting` and `independent` as
  other names; `mixer/merge-plan.json` with one unified feature per
  capability (sources, evidence, rationale, final behaviour, dependencies,
  compatibility, validation status). The validator stops anything being
  built twice, checks groups are merged as their type says, and ties
  validation status to verified tests.
- Architecture: evaluation of modular monolith, microservices,
  service-oriented, event-driven and hybrid against the project's drivers;
  `architecture.json` `style` with the alternatives considered; style rules
  (services, events, one owner per entity).
- Large repositories: `scripts/index_repo.py` (inventory with fingerprints,
  modules, approximate import graph, external packages, feature-to-file
  map, changed files and stale features); per-module summaries;
  `coverage_detail`; "complete" refused while modules are unread; stale
  features must be re-analysed.
- Migrations: per-step data-loss risk (none, low, high), fields the unified
  schema would drop or narrow, `templates/migration-plan.md`; migrations
  approved through resolutions or the approvals ledger.
- Dependencies: confirmed vulnerabilities from npm audit, pip-audit or
  osv-scanner output (critical and high become high conflicts); unverified
  warnings for unpinned or non-registry versions; necessity analysis
  (declared but unused, used but undeclared, only used by dropped features).
- Testing: `dependency` and `regression` levels, acceptance-criteria tags,
  regression baseline, feature-to-test map.

### Added: release quality and benchmarks (P2)

- `tools/release_check.py`: caches, versions, skill discovery, referenced
  files, scripts from any folder, JSON, README install commands,
  `claude plugin validate` when available, `--clean`, `--package`.
- `benchmarks/`: six scenarios (overlapping, complementary, conflicting,
  large, incomplete, heterogeneous) with answer keys, a reproducible large
  repository generator, `score.py`, the six runs' workspaces, and results
  from runs by separate agents that were not given the answer keys
  (`benchmarks/RESULTS.md`).
- `tools/testing_report.py`: runs the verification checklist and writes
  `docs/TESTING-REPORT.md` from real command output.

### Changed

- `SKILL.md`: capability detection first; ground rules summarised with a
  pointer to the security engine; validator details moved to
  `engines/validation.md` (one place for each topic); large-repository and
  recovery guidance.
- Every engine updated; schemas extended (`project`, `feature`,
  `source-report`, `architecture`, `integration-report`); three new schemas
  (`capabilities`, `security-scan`, `merge-plan`); new templates (`merge-plan.json`,
  `module-summary.md`, `migration-plan.md`; `project.json` now format 3).
- The example is a format 3 workspace: capabilities, scans, indexes and
  summaries, merge plan, architecture style, field-level migration plan
  (which caught a dropped field), approvals, and verified test evidence.
- `.gitignore` adds `*.db` and `mixer/checkpoints/`.

### Found by the benchmark runs and fixed before release

The six benchmark runs used an early copy of 2.1 and found these; each fix
has a test (`tests/test_benchmark_findings.py`). Details in
`benchmarks/RESULTS.md`.

- `selection` (`manual` / `auto-pick`) is now separate from `mode`, so plan
  or full can be combined with auto-pick; `"mode": "auto-pick"` still works.
- `scripts/checkpoint.py`: make, list and restore checkpoints without git
  (restores into a new folder; never commits, resets or deletes).
- Foreign keys accept `User`, `User.id` and `users(id)`.
- Entities that kept features point at stay in the compatibility analysis
  (a critical key conflict was hidden before).
- The scanner finds literal keys passed to signing calls at any length, and
  scans every non-binary file whatever its extension.
- Type strings with constraints (`integer primary key autoincrement`) and more
  synonyms (`str`, `bytes`, `blob`) are understood; unknown types are reported
  as `unknown-type` (info), not as mismatches.
- Only kept rows are listed as affected features; manual conflicts get a
  category from their kind, and decisions under the old id still count.
- Framework ties are reported as ties; a Python vs Node mix is detected from
  manifests even without pinned runtime versions.
- Guidance: auto-pick prefers safety and data integrity; platform modules no
  source provides live in the architecture; version control is optional;
  plan-only migration approvals; phase sign-offs vs the approvals ledger;
  the log template says where rows go; scan before even listing a source.

### Fixed during this release

- `release_check.py --clean` crashed on files inside a cache folder it had
  already removed.
- `verify_tests.py --rerun` refused to run when verification had errors,
  which is when a re-run matters most.

## 2.0.0 (2026-11-04)

Feature Mixer becomes a single, independent skill that reverse-engineers
several applications, compares and merges their features, checks
compatibility, and builds and tests one unified application. It no longer
depends on any other skill.

### Breaking changes

- **No external skill dependency.** v1 called the Replica skill pack for
  recon, build, test and deploy. v2 contains its own instructions for every
  phase. Remove nothing from your setup; Feature Mixer simply no longer needs
  it.
- **Workspace renamed** from `replica/` to `mixer/`, with a new
  `mixer/project.json` that records sources, their rights, the mode, phase
  status, approvals and checkpoints.
- **Skill folder reorganised.** `check_menu.py` moved to
  `feature-mixer/scripts/`; `feature-menu.csv` and `mixer-log.md` moved to
  `feature-mixer/templates/`.
- **One or more sources.** v1 required two to five apps. v2 accepts one
  (rebuild and improve a single app) or more.
- **Deployment is never automatic.** v1 deployed after a "go"; v2 deploys
  only when the user asks, after a preflight, with explicit approval
  recorded.

### Added: workflow (SKILL.md and engines/)

- `SKILL.md` rewritten as a modular guide: ground rules, inputs, workspace,
  eight phases with completion criteria, approval checkpoints, validators,
  error recovery, optional helpers and the final summary.
- `engines/reconnaissance.md`: independent analysis of each source from
  websites, local folders, GitHub repos, screenshots, documentation, API
  specs and source code. Extracts frontend and backend architecture, screens,
  components, navigation, workflows, features and subfeatures, business
  logic, entities and relationships, endpoints and contracts, authentication
  and authorization, integrations, stack, error handling and configuration.
  Unique app, screen, workflow, feature and evidence ids per source.
- **Evidence-based reverse engineering:** every fact cites evidence with a
  basis (observed, documented, inferred, unknown), a locator and a
  confidence. Partial results are allowed but must list their unknowns.
- **Access rules by rights:** own code, open source (licence-checked) and
  closed products (behaviour only, always rebuilt).
- `engines/feature-intelligence.md`: one menu across all sources; merge
  groups and five merge types (identical, similar, complementary, unique,
  incompatible); five implementation strategies (reuse, rebuild, adapt,
  combine, reject) with licence rules; first-pass compatibility;
  recommendations; the selection flow (single features, several, whole
  groups, alternatives, combining, rejecting duplicates, deferring); and
  `auto-pick` rules that never drop a must-have silently.
- `engines/compatibility-analysis.md`: database, API, dependency and
  application compatibility; severities; aliases and manual conflicts for
  meaning the script cannot infer; resolutions with approvals; destructive
  migration approval; the gate that stops integration while a critical
  conflict is open.
- `engines/architecture-design.md`: one frontend, backend, database, auth
  system, authorization model, navigation, design system, configuration and
  API strategy; stack chosen from requirements and constraints, not by adding
  up the sources; PRD, technical specification, schema, API spec, component
  architecture, feature dependency map and a slice-based roadmap.
- `engines/implementation.md`: builds the actual application in vertical
  slices, each finished and tested before the next; safe setup (sources
  read-only, new folder or branch, no silent overwrites); merged modules
  instead of copied ones; licence notices for reused code; migrations and
  secrets rules; failure handling and rollback; deployment preflight.
- `engines/validation.md`: every validator explained; integration testing
  across feature, interaction, API, database, auth, authorization,
  navigation, form, error, journey and regression levels; the integration
  report format; the fix loop; "never claim it works without a passing test".
- **Checkpoints and rollback:** a checkpoint after every phase and slice (git
  tag or snapshot), a decision history and integration log, failed and
  rolled-back phase states, and rollback by branching from a checkpoint
  (never by deleting work).

### Added: validators (scripts/)

All standard-library Python 3.8+, no network, exit codes 0 / 1 / 2.

- `validate_feature_menu.py` (the upgraded `check_menu.py`): duplicate ids,
  invalid picks, unknown references, circular dependencies (including
  self-dependency), transitive dependency validation with the path shown,
  conflicts, skip restrictions, merge group and merge type rules, evidence
  reference format, compatibility, confidence and strategy values. Adds a
  grouped selection view (`--show`, text or Markdown), safe pick changes
  (`--set keep M01,group:notifications`) that refuse to keep `skip` rows and
  announce dropped must-haves, and `--allow-no-keep` for use before
  selection.
- `check_dependencies.py`: scans `package.json`, `requirements.txt`,
  `runtime.txt` and `.python-version` (skipping `node_modules` and similar),
  plus packages recorded in source reports; reports major-version and
  runtime conflicts, mixed runtimes, competing frameworks per layer,
  duplicate libraries per job, and circular module dependencies.
- `check_compatibility.py`: duplicate entities (with aliases), primary key
  differences, field type mismatches, foreign key problems, naming styles,
  required migrations (flagging destructive ones); duplicate endpoints,
  contract mismatches, auth differences, version and method conflicts;
  identity provider, sign-in methods, session mechanism, authorization model
  and role conflicts, state, route, component, business rule and integration
  collisions; manual conflicts; scope limited to kept features; a Markdown
  and JSON report with description, apps, features, severity, solutions,
  recommendation, approval requirement and status.
- `validate_artifacts.py`: source report sections and schema, id prefixes,
  evidence resolution, honesty checks (no inferred or unknown fact marked
  high confidence, no feature claiming more than its evidence), workflow and
  route references, partial coverage; design files, module and slice
  coverage, duplicate routes and endpoints, module cycles; integration
  report schema, failing tests, and a passing test for every kept feature.
- `validate_project.py`: the whole workspace and per-phase completion
  criteria, phase order, approvals, checkpoints, failed phases with the
  checkpoint to roll back to, undecided rows, licence rules for reuse and
  adapt, open critical and high conflicts, unapproved destructive
  migrations, roadmap status and the target folder.
- `check_menu.py` kept as the v1 entry point; it now runs the full
  validator and keeps the v1 output and exit codes.
- `mixerlib.py`: shared helpers, including a small JSON Schema checker.

### Added: schemas and templates

- Schemas: `project`, `source-report`, `feature`, `architecture` and
  `integration-report`.
- Templates: `source-report.md`, `prd.md`, `architecture.md`,
  `integration-report.md`, `mixer-log.md`, `project.json`, and a v2
  `feature-menu.csv` that still demonstrates the v1 dependency check.

### Changed: feature menu

- The ten v1 columns are unchanged and v1 menus still validate.
- New columns: `merge_group`, `merge_type`, `evidence_refs`,
  `compatibility`, `implementation_strategy`, `confidence`,
  `integration_notes`, plus optional `description` and `source_features`
  for the selection view and traceability.

### Added: example and tests

- `examples/team-hub`: a full run on three fictional sources (own code, MIT
  open source, a closed product known from docs), with source reports, the
  menu, 20 resolved conflicts including a critical key conflict and a
  manually found workflow conflict, the PRD and architecture, a working
  standard-library Python app with one notification engine, 23 app tests,
  and the generated integration report.
- Test suite grows from 7 to 93 tests (plus 23 in the example app). The seven v1 tests are kept with
  their assertions unchanged. New tests cover one, two, three and more
  sources; duplicate, complementary and incompatible features; missing,
  transitive and circular dependencies; database, API and authentication
  conflicts; selection errors; failed-phase recovery; partial results;
  missing evidence; design and integration reports; the example project and
  its app; the plugin structure; and that the skill runs without any other
  skill.

### Changed: documentation and metadata

- README rewritten: what it does, what's new, download, install, usage
  examples, phases and approvals, the menu, the validators, the example,
  layout, tests, upgrading, ground rules.
- Plugin and marketplace metadata: version 2.0.0, new description and
  keywords, no external dependency.
- CONTRIBUTING updated for the new layout.

## 1.0.0 (2026-11-04)

- First release: `feature-mixer` skill with full, plan and auto-pick modes,
  orchestrating the Replica skill pack.
- `check_menu.py` dependency and conflict checker for feature picks.
- Feature menu and mixer log templates.
- Claude Code plugin and marketplace manifests.
- README with download, install and comparison guides.

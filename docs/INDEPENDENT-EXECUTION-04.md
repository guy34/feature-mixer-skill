# Improvement 04: independent capability execution (3.7.0)

Every capability can be asked for in plain words, run on its own, inspected, resumed and cancelled, while sharing
one workspace with the others. This document says what was found, what changed and what is guaranteed. Everything
under "Measured" was run.

## 1. What was found (inspected and run on 3.6.1)

The 13 capabilities already had a registry (`capabilities.py`), a planner (`capabilities.plan`) and their own
begin/complete (`fm.py capability begin / complete`), sharing the step gates of `fm.py`. Before any change, every
capability was run through that path on a copy of the demo workspace (`capability begin <id> --redo`, begin again
as after an interruption, `capability complete <id>`; `fm.py compare` for the analysis): all 13 completed, and no
other step went stale. So the execution paths existed. The gaps were around them:

| area | what happened on 3.6.1 |
| --- | --- |
| words | "Analyze the authentication system", "Analyze the frontend", "Now inspect the backend": `unclear` (a tie) |
| words | "Now compare the database architecture", "Compare both architectures": a tie with designing the app |
| words | "Check compatibility between these selected features": showing the feature selection |
| words | "design the combined app" (alone): `unclear` |
| words | "Implement the improvements you recommended": a build plan, from nothing in the project |
| cancel | none. "Cancel the security audit" was read as doing the audit; "stop the implementation" asked which unit to build |
| history | none. A capability's record in project.json kept only its last run |
| status | per step only (`fm.py status`); no state per capability, no producers and consumers of artifacts |
| prerequisites | a plan listed them, but not whether each may be done without the user, nor which case the request is in |
| outputs | a run could rewrite another step's results: a design run that edited `implementation-plan.json` completed as done; only the plan's approval then failed, with nothing saying the design run did it. (A security run that rewrote the test results completed and verification still showed done; that write is one of the documented co-writes, still allowed, section 6) |
| reuse | the same comparison asked twice was computed twice |
| refusals | `fm.py capability begin` before its prerequisites printed a Python traceback (exit 1), not a refusal |

## 2. Root causes

1. Routing knew capability objects ("the conflicts", "the plan") but not a request about one area of the apps.
   "Compare" did not decide the capability when the sentence also said "architecture".
2. Cancellation, history and per-capability status had never been part of the capability contract.
3. The plan did not classify its prerequisites by authorization, so "may this be done first?" was left to the reader.
4. `fm.statuses` compares a step's inputs with what they were, not its own outputs, so a step whose files another
   run rewrote still looked done.
5. A comparison had no reuse check.
6. Run as a script, `fm.py` is the module `__main__`; `capabilities.py` imports `fm` again, so its `fm.Refused` was a
   different class from the one `fm.py`'s `main()` catches.

## 3. Files changed

| file | change |
| --- | --- |
| `feature-mixer/scripts/capabilities.py` | how each capability is asked for (`ASKS`) and whether it may be a prerequisite (`AS_PREREQUISITE`), in each contract; `execution` of every plan; comparison reuse; output guard; `cancel`, `history`, `status`, `context` |
| `feature-mixer/scripts/fm.py` | `begin` records the baseline (what the step was, its own files, every other step's files); `complete` refuses a run that changed another step's files; `capability status / history / cancel`; the module alias that makes refusals print as refusals |
| `feature-mixer/scripts/router.py` | areas, "compare ...", "check compatibility", "design the ...", replies are not project content, "both" after two areas, cancel, history, "what is running?"; `then_show` for done capabilities |
| `feature-mixer/schemas/project.schema.json` | a capability record may be `cancelled` |
| `feature-mixer/SKILL.md`, `engines/capabilities.md` (section 2a, intents, regenerated contracts), `docs/*` | as below |
| `tests/test_capability_execution.py` | new: 24 tests |
| `tests/test_compound_requests.py`, `tests/test_task_dedup.py` | four tests now use a fresh workspace, because a current comparison is reused (section 6) |

`approvals.py` and `keystore.py` are unchanged. There is no new router, planner, registry or approval path.

## 4. How a capability is invoked

`fm.py ask` reads the words with the same router; the plan comes from the same planner. Each contract in
`engines/capabilities.md` now lists phrases that reach it (a test routes each of them on three workspaces), its
entry points (begin/complete or compare, show, status, history, cancel) and its policy as a prerequisite.

```
USER: Analyze the authentication system.
Understood: compare the sources (about authentication).
Already done and reused: Study the source apps, List every feature.
2 of 2 source(s) have something on authentication: 2 matching feature(s), 3 difference(s), 0 point(s) in common,
2 conflict(s) (recorded).

USER: Now compare the database architecture.
Understood: compare the sources (about database).
2 of 2 source(s) have something on database: 0 matching feature(s), 1 difference(s), ...

USER: Show me the unresolved compatibility conflicts.
From the recorded compatibility analysis. 0 of 5 conflict(s) unresolved; verdict INSUFFICIENT_EVIDENCE.

USER: Analyze the frontend.          (then)   USER: Now inspect the backend.
USER: Compare both architectures.
Compare which two? (1) the two apps' ui and their backend (one comparison each); (2) the ui with the backend;
(3) the two apps as a whole. Nothing runs until you say.

USER: Implement the improvements you recommended.
What I recommended in a reply is not part of the project, so nothing can be built from it as it is. Which of
those recommendations should be done? Each one becomes either a change of a recorded decision ... or new features
in the selection; the build plan is then updated and approved before any code is written.
```

(Actual output on the Express example, with `--run` and the earlier messages passed as `--previous`.)

A done and current capability is not redone; its results are shown:

```
USER: plan the build
"Plan the build" is already done and current; nothing is redone. Say "redo" to do it again ...
It is not run again; with --run, what it found is shown.
Plan the build: up to date.  approved  IU001 Storage and notes: ...
```

## 5. Switching and returning

Switching needs nothing but the next message: each reading is planned against the workspace as it is now, so the
previous capability's results stay where they are and are reused when current ("now compare the database" keeps
the authentication comparison; both are in `fm.py capability history feature-comparison`). Returning ("return to
the compatibility analysis and show me the unresolved conflicts") reuses the recorded analysis: it is `done`, the
conflicts are shown, nothing is redone. "Show the history of X" lists X's recorded runs.

## 6. Shared context and artifacts

There is no new store. The shared context is what the workspace already holds, and `fm.py capability status`
reads it: project name, id and folder; sources; kept features; unresolved conflicts; design decisions; approvals;
pending approval requests; open changes; and for every artifact of the registry its state, its files, who made it
(`made_by`) and who uses it (`used_by`). Staleness is the existing fingerprints. Provenance: a comparison records
the fingerprints of the steps it read (`inputs`), and a step records its inputs and outputs when it completes.

New in 3.7:

- **No silent overwrite.** `fm.begin` fingerprints every file of every other step's artifacts; `fm.complete`
  refuses when one changed, appeared or went during the run, naming the file and the capability it belongs to.
  Two documented co-writes are allowed (`verify_tests.py` writes the test results during the build and the audit;
  `traceability.py` during the final report). 3.7.1 made this part by part and added provenance:
  [ARTIFACT-OWNERSHIP-04.1.md](ARTIFACT-OWNERSHIP-04.1.md).
- **No duplicate computation.** A comparison of the same topic or features whose inputs are unchanged is reused
  (shown from its file). "Again" computes it afresh.

## 7. Dependencies

The planner already lists exactly the missing, stale or failed prerequisites. 3.7 classifies them:

| `execution` | case |
| --- | --- |
| `independent` | needs nothing (studying the sources) |
| `uses-existing` | what it needs is done and current |
| `needs-prerequisites` | a missing step that may be done without asking (`may_start`), e.g. the feature list for a comparison |
| `prerequisites-need-you` | a missing step needs the user's approval or choices (selection, conflict decisions, a phase or plan approval); nothing in the chain is started |
| `blocked` | a step it needs failed, or there is nothing to show yet |
| `needs-input` | no project |

`ask` never runs a prerequisite that writes; Claude does a `may_start` step through its own begin/complete, saying
so. "Check compatibility between these selected features" on a workspace where only the sources were studied
names the feature list and the selection, starts neither, and makes up no compatibility result.

## 8. Execution states and recovery

`fm.py capability status` gives each capability its own state: `completed`, `stale`, `running`, `needs-approval`,
`needs-input`, `ready`, `waiting`, `failed`, `cancelled`, `not-applicable`. A step and its part share one step:
the capability that began it is `running`, the other `waiting` ("its step is open for ..."). A failed capability
stays `failed` while the others run and complete.

- **Resume.** Beginning a capability again while its run is open keeps the baseline of the first begin; the plan
  says `continue`. Completing it once completes the run (the log shows two begins and one completion).
- **Cancel.** `fm.py capability cancel <id>` (or "cancel that", "stop the compatibility analysis"): a step that was
  done goes back to exactly its earlier record when its own files did not change; one that was never done goes
  back to not started; otherwise it is recorded as cancelled. Its pending approval requests are rejected. Files of
  other steps it changed are named. "Cancel X" when X is not running cancels nothing and starts nothing; with two
  open runs it asks which.

## 9. Authorization

Nothing new decides approvals. A capability's begin is `fm.begin` of its step, so the same gates apply: the build
cannot begin while the plan is not approved; a changed plan invalidates its approval (fingerprint); a plan
approval does not authorise running the tests (`approvals.authorise` refuses it, test 15); applying a patch, an
install, a migration and a test run each need their own approval as before. Read-only capabilities (show,
compare) never begin a step. `ask` records, grants and starts nothing that writes; cancel only ever restores or
stops.

## 10. Measured

`tests/test_capability_execution.py`, 24 tests, all on real workspaces through the real commands (subprocesses
of `fm.py`, the router, the planner, the approvals module). Test 1 runs every one of the 13 capabilities through
its own entry point and checks that no other capability's state changed, that `show`, `status` and `history` work
for it, and that each of its documented phrases reaches it on three workspaces.

Eight hand-made mutations were each caught: turning the output guard off (test 13 fails); never restoring on cancel
(21); letting a prerequisite start when a later one needs the user (7); removing the module alias (7, 9, 16, 17);
never reusing a comparison (12); ignoring history words (4); removing the area rule (1, 3, 7, 18, 24); resetting the
baseline on a resumed begin (11).

Suite results are in the CHANGELOG entry for 3.7.0.

## 11. Limitations and compatibility

Limitations: `docs/LIMITATIONS.md`, "3.7 additions". Compatibility: every 3.6.1 command works as before. Visible
changes: the readings in section 1 (they were ties or wrong); a current comparison asked again is reused, not
recomputed (say "again"); `complete` refuses a run that changed another step's files; refusals of `capability`
commands print `refused:` and exit 2 instead of a traceback; `fm.begin` adds `guard` and `before` to the step
record while a run is open (removed when it completes).

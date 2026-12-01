# Improvement 03: compound and ambiguous requests (3.6.0; deduplication fixed in 3.6.1)

A message often holds several tasks: "Analyze this application, identify its weaknesses, and suggest improvements
based on those weaknesses." Up to 3.5.3 Feature Mixer read every message as exactly one capability. This document
says what was wrong, what changed, and what is guaranteed. Everything under "Measured" was run; nothing in it is
estimated.

## 1. What was wrong (inspected and run on 3.5.3)

The 3.5.3 router was run on ten compound messages against the demo workspace, the Express example and an empty
folder before any change was made:

| message | 3.5.3 reading | what was lost |
| --- | --- | --- |
| Analyze my startup idea, identify competitors, and create a feature comparison. | one comparison | the idea and the competitor research |
| Analyze this application, identify its weaknesses, and suggest improvements based on those weaknesses. | studying the sources (reused) | weaknesses and improvements |
| Analyze this application, research its competitors, identify missing features, and prepare a development roadmap. | listing the features (reused) | three of four tasks |
| Improve this project. | unclear, generic question | no options from the project |
| Compare these two applications and recommend the better one. (no workspace) | comparison, asks for apps | the recommendation |
| Analyze the application and identify its weaknesses, but do not modify any files. | studying the sources | the exclusion was dropped, not kept |
| Compare their authentication and show the conflicts and review the architecture | unclear (a tie) | three independent read-only tasks |
| plan the build and run the tests | test and verify | the plan |
| Compare the auth, then design the combined app, then build it | comparison | two dependent tasks |
| keep A-F001 and drop A-F001 | a plain selection | the contradiction |

## 2. Root causes

1. `router.understand()` returned exactly one capability: there was no notion of a part of a message.
2. When two capabilities scored the same, the router chose the later one (when one needs the other) or asked "which
   one?": both readings drop a task the user asked for.
3. `_split_negations()` removed negated clauses to read the rest. The exclusion was never kept, so nothing later
   could respect it.
4. Tasks no capability covers (competitor research, roadmap, recommendation, estimate, improvements) had no
   representation at all, so they vanished, or were scored against a capability they are not.
5. `--previous` was one string, so a follow-up could not add to, remove from or narrow a request of several tasks.
6. `run_auto()` ran only the first read-only step of a plan.
7. `fm.py compare` always wrote its report, so a comparison could not honour "do not modify any files".

## 3. Files changed

| file | change |
| --- | --- |
| `feature-mixer/scripts/router.py` | compound reading (section 4); `understand()` tries it first and falls back to the 3.5 reading (now `_understand_one`) for one task; `--previous` as a list; "improve ..." options; `respond()` reports compound readings; `run_compound()` |
| `feature-mixer/scripts/fm.py` | `ask --previous` repeatable; `compare --no-write`; version 3.6.0 |
| `feature-mixer/engines/capabilities.md` | section 1a (tasks, statuses, rules); exclusions; `--previous` |
| `feature-mixer/SKILL.md` | "Several tasks in one message (3.6)"; `--previous` |
| `docs/COMMANDS.md`, `docs/ARCHITECTURE.md`, `docs/LIMITATIONS.md`, `CHANGELOG.md` | as described |
| `tests/test_compound_requests.py` | new: the 20 scenarios and 7 more tests |
| `tests/test_routing_matrix.py` | R01 updated (section 9) |

`capabilities.py`, `analysis.py`, `approvals.py` and `keystore.py` are unchanged.

## 4. Decomposition

`split_tasks()` splits a message before an action verb ("..., compare X and show Y"), at "then", "after that",
"finally", ";", sentence breaks and "but". It never splits inside a list of objects: "compare the login and
sign-up of both apps" stays one part. Each part becomes one of:

- an **exclusion**, when it is negated ("do not modify any files" rules out every write; "don't build anything"
  rules out one capability);
- a **capability task**, read by the 3.5 reading pipeline (`_read`) exactly as a one-task message would be;
- a **change task** ("change the database to PostgreSQL");
- a **conversation task**, when no capability covers it (idea, competitor research, weaknesses, missing features
  when there is only one source, improvements, recommendation, roadmap, estimate). Security weaknesses stay the
  security capability; missing features with two or more sources are the comparison;
- an **aside** (thanks, status) or a **fragment** that belongs to the task before it.

A message containing a yes or a no is never decomposed: the approval reading decides it, as in 3.5.2/3.5.3.

Each task has `id`, `text`, `objective`, `kind`, `capability`, `mode`, `scope`, `inputs`, `outputs`,
`depends_on`, `status`, `why`, `approvals` and `writes`. Two tasks that ask for the same thing in other words are
one task: the second is `duplicate`. Several picks in one selection ("keep A-F001 and drop A-F002") are one
selection task. (3.6.0 treated two conversation tasks of one kind as the same whatever their subject; 3.6.1 fixes
that: section 12.)

**When the result is one task, the 3.5 reading is returned unchanged** (with `scope.excluded` if the message had
exclusions that do not touch the task). This keeps the 161 rows of the routing matrix and every other 3.5 test
as they were.

## 5. Dependency planning

There is no second planner. Each capability task is planned by `capabilities.plan()`, the planner every 3.5
capability uses; its prerequisites, reuse, staleness and approvals come from there. Between tasks:

- a capability task depends on another task of the request when that task's capability is a registry ancestor
  (`Capability.depends_on`, transitively) **and** it produces something (a read-only show or comparison is never
  a prerequisite);
- a writing task depends on a change task before it;
- a conversation task depends on the earlier tasks of the kinds it builds on (improvements on weaknesses, a
  roadmap on the analysis, research and comparison, an estimate on the roadmap);
- "then", "after that", "based on those", "using the results" make a task depend on the one before.

Levels of this graph give `order`: tasks in one group need nothing from each other and can go together. The
merged `plan.steps` contains each step once (keyed by capability, step, action and units, with `for_tasks`), so
shared research is not done twice. A task's own steps leave out the steps of the tasks it depends on, and its
`approvals` come only from its own steps, so an approval is listed under the one task that needs it.

Statuses come from the plan, then from dependencies: `done` (reused), `ready`, `waiting` (on a task in this
request), `needs-approval`, `needs-input`, `needs-clarification`, `blocked` (something it needs failed, was
excluded, removed or has nothing to show), `failed` (its own step failed), `excluded`, `conflict`, `duplicate`,
`removed`, `earlier`, and `executed` after `--run`. A task that is done but depends on a task that will rewrite
what it is built on is `waiting`, not `done`.

With `--run`, `run_compound()` runs the `ready` read-only tasks (show, compare) in dependency order, each in its own
try: a crash marks that task `failed`, the tasks that need it become `blocked`, and the others carry on. Nothing that
writes the project runs from `ask`.

## 6. Ambiguity and missing input

- "Improve this project" (and "improve it", "make the app better") is `unclear` with options built from the
  workspace: failed steps, stale steps, unresolved conflicts, unbuilt units, critical or high findings in the built
  app, then "add or change features" and "change a technology choice". Nothing starts until the user answers.
  Inside a compound request it is a `needs-clarification` task; the clear tasks still go on.
- A task that cannot start without information (no workspace, one source for a comparison, an idea with no
  description) is `needs-input` with one question; the tasks that need it are `blocked`, the others are not held.
- Contradictions are `conflict` with one question: a feature kept and dropped, two different choices for one area,
  a task the same message excludes, a writing task under "do not modify any files".
- A clear compound request asks nothing.

## 7. Follow-ups

Claude passes the earlier messages of a request with `--previous` (repeatable, oldest first; one string still
works). The last message is a follow-up when it adds ("also ...", "... too"), removes ("drop / skip / never mind
the ..."), narrows ("make the comparison about the databases") or corrects ("no, I meant ...", "not X, Y").
Otherwise it is a new request and the earlier tasks are not carried into it.

- Added tasks are planned; earlier tasks are `earlier` (not run again; `--run` does not repeat them). A repeated
  task is `duplicate`.
- A removed task is `removed`; a task that was inferred to need it is answered again without it; a task that
  explicitly built on it ("based on those weaknesses") is `blocked` and the user is asked whether to drop it too.
- A narrowed task keeps its id with the new scope and is planned again.
- A correction replaces the named (or last) task; the replacement keeps the mode of what it replaces ("not the
  conflicts, the architecture" is still something to show).
- A one-task follow-up ("and the databases?") is read the 3.5 way; after a compound request it applies to the
  last capability task that had a topic.

## 8. Approval and safety guarantees

- **No new approval mechanism.** The compound reading records nothing and grants nothing; its plan never contains
  `approve-plan`, `approve-phase` or `approvals.py grant` (checked by every compound test).
- **One approval, one task.** Approvals are listed per task, from each task's own steps. A yes after a compound
  reply goes through the 3.5.2 approval reading: without `--presented` it is `awaiting-confirmation`, and a
  presented request approves exactly that request. Test 16 approves the build plan through a recorded request and
  checks that no run-tests or apply-patch approval exists and that the test task still lists its own approvals.
- **Scope change needs a new approval.** This is the existing fingerprint binding; test 17 changes an approved plan
  and checks that the build task needs the plan approval again.
- **Analysis is not implementation; a plan is not execution.** `--run` runs only read-only tasks. A writing task
  stays `ready` or `needs-approval` and goes through `begin` / `complete`. `say` ends with "Nothing has run yet"
  unless something read-only ran.
- **Exclusions are respected** for every task of the request, including a comparison's report (`--no-write`).
- **Failed, rejected, expired, superseded or unverifiable approvals stay invalid**: the compound reading does not
  read or change approval records at all; each task's plan uses the same gates as before.
- **Ambiguous words never start anything consequential**: "improve this project" asks; a conflict asks; a task with
  missing input asks.

## 9. Tests and results (measured)

`tests/test_compound_requests.py` (27 tests), all integration tests on real workspaces (the 3.3 demo, the Express
example migrated from 3.0, a workspace through the build plan); one test (12b) injects an exception into one task.
Every scenario test also checks that reading the request changed no file outside `mixer/analysis/`, recorded no
approval or phase, and put no granting command in the plan.

| # | scenario | test |
| --- | --- | --- |
| 1 | three independent tasks | `test_01_three_independent_tasks` |
| 2 | three dependent tasks | `test_02_three_dependent_tasks` |
| 3 | mixed independent and dependent | `test_03_mixed_independent_and_dependent` |
| 4 | duplicates in different wording | `test_04_duplicate_tasks_in_different_wording` |
| 5 | "improve the project" | `test_05_ambiguous_improve_the_project` |
| 6 | missing required input | `test_06_missing_required_input` |
| 7 | follow-up adding a task | `test_07_follow_up_adding_a_task` |
| 8 | follow-up modifying a task | `test_08_follow_up_modifying_a_task` |
| 9 | follow-up removing a task | `test_09_follow_up_removing_a_task` |
| 10 | explicit negative instruction | `test_10_explicit_negative_instruction` |
| 11 | conflicting instructions | `test_11_conflicting_instructions` |
| 12 | one task failing, independent ones succeed | `test_12_...`, `test_12b_...` |
| 13 | a dependency failing blocks what follows | `test_13_a_dependency_failing_blocks_what_follows` |
| 14 | capabilities selected incorrectly | `test_14_multiple_capabilities_selected_incorrectly` |
| 15 | analysis and implementation together | `test_15_analysis_and_implementation_in_one_request` |
| 16 | approval for one task, not another | `test_16_approval_for_one_task_is_not_approval_for_another` |
| 17 | scope change after approval | `test_17_scope_change_after_approval` |
| 18 | duplicate execution from repeated follow-ups | `test_18_duplicate_execution_from_repeated_follow_ups` |
| 19 | the user correcting the interpretation | `test_19_a_user_correcting_the_interpretation` |
| 20 | a clear request does not ask | `test_20_a_clear_request_does_not_ask` |

Three mutations were made by hand to check that the tests can fail: running the comparison with writing on under
"do not modify any files" failed test 10; removing the `earlier` status failed tests 7 and 18; listing every
plan approval under every task failed test 16. Each mutation was reverted.

A held-out set of 12 phrasings was written after the 20 scenarios passed and measured once: 11 of 12 split as
expected. The miss ("identify what we are missing") had a general cause and was fixed; the set is now
`HeldOutTest`. It is a regression guard, not an accuracy figure.

`tests/test_routing_matrix.py` R01 changed on purpose: "compare and group the features" was `unclear` (a tie)
and is now two independent tasks; "run the tests and plan the build" kept only the tests and now keeps both, with
the plan first. Every other matrix row (161 in all) still passes its expectations.

The results of the full suite, the release check, lint and type checks are in the CHANGELOG entry for 3.6.0.

## 10. A conversation (actual output, Express example)

```
USER: Analyze this application, identify its weaknesses, and suggest improvements based on those weaknesses.
Understood: 3 task(s).
  T1. Study the source apps: already done (reused) (already done and current; reused, not redone)
  T2. Identify the weaknesses [answered in the reply]: ready (Claude answers it in the reply from what is known; nothing runs or is written)
  T3. Suggest improvements [answered in the reply]: waits (after T2)
Order: T1 -> T2 -> T3.
None of these needs an approval.
Nothing has run yet: this is the plan.

USER: also compare their authentication
  ... T2, T3: earlier request (asked in an earlier message; not repeated here)
  T4. Compare the sources (about authentication): ready (read-only: can run now)

USER: make the comparison about the databases
  T4. Compare the sources (about database): ready (read-only: can run now)

USER: drop the weaknesses
  T2. Identify the weaknesses [answered in the reply]: removed (removed by your later message "drop the weaknesses")
  T3. Suggest improvements [answered in the reply]: blocked (needs T2, which is removed)
T3 (Suggest improvements) was based on T2, which you removed: drop it too, or do it without that?
```

And on a workspace whose build plan is approved but not built:

```
USER: Show the build plan and build unit IU001, then run the tests
  T1. Show the results of "plan the build": ready (read-only: can run now)
  T2. Build the app (about IU001): ready (Claude can start it; it stops for the approvals listed)
  T3. Test and verify: waits (after T2)
Independent, so they can go together: T1, T2.
Order: T1/T2 -> T3.
Approvals, each for its own task only (a yes to one is not a yes to another): T2: each change plan before it is
applied, each install, each migration, each test run (sandboxed, network off); T3: each change plan before it is
applied, each install, each migration, each test run (sandboxed, network off), running without the sandbox needs
its own explicit yes.

USER: Improve this project.
"Improve" could mean several things here. Which one: (1) build the unit(s) not built yet (IU001, IU002); (2) add
or change features (a new selection); (3) change a technology choice (for example the database)? Nothing starts
until you say.

USER: Show the build plan and build unit IU001, but do not modify any files
  T1. Show the results of "plan the build": ready (read-only: can run now)
  T2. Build the app (about IU001): conflicts (needs "Build the app", which writes files, and you said "do not modify any files")
Before I go on, these contradict each other: T2 (Build the app (about IU001)): needs "Build the app", which writes
files, and you said "do not modify any files". Which do you want?
```

(T3 lists build approvals because testing needs the whole app built, and T2 builds only IU001.)

## 11. Remaining limitations and compatibility

Limitations: `docs/LIMITATIONS.md`, "3.6 additions". Compatibility: a one-task message reads exactly as in 3.5.3;
`--previous TEXT` once behaves as before; `fm.py compare` writes as before unless `--no-write` is given; no
workspace, schema, approval or keystore format changed. The one visible change for existing callers is that a
message with several tasks now comes back with `intent` `compound` instead of one capability or a tie question.

## 12. Improvement 03.1: deduplication (3.6.1)

**Root cause.** 3.6.0 had three places that decided that two tasks were the same, and two of them compared too
little:

1. `_same()` in the clause loop: conversation tasks were the same when their `topic_kind` matched. Nothing about
   their subject survived decomposition, so "research competitors for my fitness application" and "... for my
   financial management application" were one task; so were two cost estimates for Product A and Product B, and
   two roadmaps for two apps. Capability tasks compared capability, mode, topic, sources, units and features,
   but not dimension, conflicts, decisions, technologies, paths, links, the question flag or whether they write.
2. The merged plan keyed steps by (capability, step, action, units), not by command. "Compare their
   authentication and compare all their features" kept two tasks, but the second one's comparison was folded into
   the first's step (`compare "authentication"`): its work disappeared from the plan.
3. Follow-ups matched tasks by objective words: "drop the research" removed every research task, whatever it was
   about; "add estimated costs to that roadmap" became a duplicate of the roadmap; "run the same analysis again"
   was unclear.

The words "modify the source code" were not a split point either, so "analyze the source code and modify the
source code" was one build task.

**Fix** (all in `router.py`, in the existing functions; no new planner or subsystem):

- Conversation tasks carry a `subject` (the thing after "for / of / about ..." that is not the app itself or the
  kind's own word). `compare_tasks()` replaces the comparison inside `_same()` and returns same / similar /
  different with the reason. Capability tasks compare a signature of everything in the scope that decides what
  runs, plus mode, question and writes.
- Uncertain pairs are kept and asked about (`similar_to`); different kinds never merge.
- Merged-plan steps are keyed by their commands too.
- Dependencies of conversation tasks, and "then" links, follow the subject.
- Follow-ups: ambiguous removal or correction asks which (a `needs-clarification` task); "add X to that Y"
  extends Y; "again", "refresh", "latest data" repeat the named (or only, or explicitly "same") task under its own
  id; a refresh of shown results redoes the step that records them.
- "modify", "edit", "refactor", "rewrite", "update" split a message; a modification no capability reading covers
  is a `needs-clarification` task that writes, never a read-only answer.
- Two build tasks that need the same unit plan it once (`_share_units`).

**Tests** (`tests/test_task_dedup.py`, 23 tests, all integration on real workspaces): the 20 cases of the brief and
three on the other merging paths. Five hand-made mutations were checked: comparing conversation tasks by kind only
failed 9 tests; keying plan steps without commands failed tests 9 and 10; ignoring "again" failed test 15; merging
the uncertain pairs failed test 20; linking "then" to the task just before failed test 6. The same command-key
change in `covered()` (which steps of a dependency a task need not list) has no case in the current pipeline that
reaches it, so no test fails without it.

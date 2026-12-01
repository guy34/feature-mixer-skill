# Improvement 01: natural-language routing accuracy (3.5.1)

Scope: how `fm.py ask` reads a message (`scripts/router.py`), with the small supporting changes in `fm.py`
(context flags) and `analysis.py` (source-scoped matching). No capability was added; the planner
(`capabilities.py`), the gates (`fm.begin` / `fm.complete`), the approvals and the workspace format are unchanged.

How each statement here was established is marked: **[inspected]** from reading the code, **[executed]** from
running it.

## 1. How the weaknesses were found

1. **[inspected]** Read `router.understand()`, `respond()`, the pattern tables, `fm.route()`, the planner's use of
   the reading, `engines/capabilities.md`, `SKILL.md` and the 36 routing cases of `tests/test_capabilities.py`.
2. **[executed]** Wrote a scenario matrix of 100 messages in 15 groups with the reading each must (or must not)
   get, run against three real workspaces (the finished 3.3 demo, the Express example with two auth systems, a
   workspace with an approved build plan and a dashboard unit), and ran it against the unchanged 3.5.0 router:
   **34 of 100 passed**. Every failure was then traced to its cause in the code.
3. After the fixes, three further sets were written that the router had not been tuned on, each measured once
   before any fix (section 5).

## 2. Weaknesses found, and their root causes

| # | weakness (3.5.0, [executed] unless marked) | root cause |
| --- | --- | --- |
| R01 | Two unrelated capabilities asked for about equally ("compare and group the features") were never asked about | [inspected] the tie check compared `_precedence(top) == _precedence(second)`, which is only true for the same capability: dead code |
| R02 | A lone weak word ran a step ("I like the design" → architecture-design run; "I wrote some tests myself" → verification run) | no minimum score; bare `tests?` weighted 4, `design` 2, both enough to win |
| R03 | "Don't approve the plan yet" was an approval | `re.search(r"\bapprove\b")` with no negation check |
| R04 | A bare "yes" produced the approval command for whatever step was waiting | the router had no way to know what the previous reply presented; it picked the single waiting step |
| R05 | "Looks good, but drop B-F003" was an approval | the yes pattern matched the start; what followed was ignored |
| R06 | Questions executed ("should we implement the dashboard next?" → build run; "how would we build it?", "do we need to redo the design?") | no distinction between asking about an action and asking for it |
| R07 | "OK, continue, but switch to PostgreSQL" was a continuation | change patterns needed "from ... to", "instead of" or a named area; "switch to X" alone did not match, so the continue pattern won |
| R08 | A change without the new choice ("I don't like our current database choice", "something other than SQLite", "swap the database?", "I changed my mind about the labels") was unclear | no pattern for dissatisfaction or an open replacement; nothing looked up the current choice |
| R09 | A technology mentioned in a description could read as a change (risk once "use X" patterns were added: "compare how they use JWT") | change patterns were not anchored to the start of a clause |
| R10 | "merge the two auth systems" ran the whole workflow | the workflow's "merge/combine the ..." pattern did not look at what was being merged |
| R11 | "Check / look at / review the conflicts", "go over the build plan" reopened or ran the step | review verbs were not show verbs; bare "conflicts" scored for conflict-resolution run |
| R12 | Source apps were not recognised ("App A", "B's", "from B", "Jotter"); "the login from App A" matched features of every source | no source-reference extraction; `resolve_scope` had no source filter |
| R13 | Status in other words was unclear or wrong ("what have we accomplished so far?", "is anything waiting for me?", "a summary of where things stand" → final report) | narrow status vocabulary, checked after show objects |
| R14 | New sources in an existing project: the workflow ignored them; "add <link> as another source" reused the finished reconnaissance | neither path compared the named sources with the registered ones |
| R15 | Follow-ups ("and B?", "what about the database?", "all of them", "and the plan?") were unclear | no conversational context at all |
| R16 | Negative instructions were read as positive ("don't implement anything yet, just plan it" → build; "don't build the dashboard" → build; "without running tests, show me the security findings" → audit run) | every pattern matched the whole message, negated parts included |
| R17 | A compatibility question about one area ran the whole compatibility step ("is A's auth compatible with B's?") | compatibility words always meant the full step |
| R18 | "Let's work on the dashboard now", "start on X", "carry on with the build" were unclear or the whole workflow | no "work on X" reading; "carry on" was the continue pattern |
| R19 | "The features I selected" was not resolved | no lookup of the recorded selection |
| R20 | "comments" did not match "Comment on an article"; "deletion" did not match "Delete own comment" | whole-word matching of the exact topic word only |
| R21 | `fm.py ask` could not be given the previous message or what was presented | no context parameter |

Also found in held-out sets after the first fixes (section 5) and fixed the same way: decline synonyms ("hold off
on the build", "skip the security audit", "maybe later"), "combine the two notes features" (a menu grouping, not
the workflow), "redo the architecture with PostgreSQL" (a change), "I'd rather use MySQL", "how is the dashboard
coming along?", "why did you choose SQLite?", "start the design", "let's see the security report" (show, not run),
"compare A and B" (both sources), a follow-up noun phrase keeping the previous show mode ("and the security?").

## 3. What changed

### `scripts/router.py` (the only substantial change)

The reading is now an ordered pipeline of deterministic stages; the first stage that applies decides:

1. **3.4 commands** through the unchanged `fm.route()`.
2. **Corrections and follow-ups** ("no, I meant ...", "not X, Y", "and ...", "what about ...", or an elliptical
   message of a few words): the rest is read on its own; if it is not a full request, it is merged with the
   reading of `context["previous"]` (topic, sources, filter or object replaced, everything else kept). Without a
   previous message it asks.
3. **Remarks** (thanks, praise, "keep SQLite"): nothing to do.
4. **Decline** (no, not yet, hold on, stop, "don't approve / proceed", "skip / hold off on <step>").
5. **Approval**: a yes with nothing after it that changes anything; `context["presented"]` must name a waiting
   step (or an action) for an approval command to be produced; otherwise a question.
6. **Status** (wider vocabulary, before show objects).
7. **Change without the new choice**: dissatisfaction or an open replacement about a decision subject (a
   dimension, a technology, "design / approach / choice", or matched features). The current choice is read from
   `design/architecture.json` (stack, auth, decisions); the new one is never filled in.
8. **Negated clauses removed** (`don't`, `without`, `not yet`, `never`, `let's not`, `I don't want to`...); a
   message with every clause negated is a decline.
9. **Change** with the new choice; "use X" and "switch to X" now count only at the start of a clause and only for
   a known technology.
10. **Statements** ("I wrote some tests myself") ask what to do; **new project** requests are kept apart.
11. **Question flag** ("should we", "how would we", "do we need to", "what if", "can we"...): the plan comes back
    with `execute: false`.
12. **Show**: show verbs, review verbs on results ("check the conflicts"), yes/no questions about results ("did
    the tests pass?"), "why did you choose X" (the design); topic-scoped compatibility and two named sources with
    an area become a comparison.
13. **Scored capabilities**, as in 3.5.0, plus: "work on / start <X>" maps X to its capability or, for a feature,
    to a scoped build; a merge that names one area compares it; merging features groups them; source
    references with selection verbs are a selection; a minimum score (3) unless it is a question; ties between
    capabilities that do not depend on each other ask; when one depends on the other the dependent one is kept
    (its plan includes the other).

Supporting pieces: `source_refs()` (letters, possessives, names, words unique to one source's name, ordinals;
only registered ids), `current_choice()`, singular/plural and -ion/-ing/-ed topic variants, the selected-feature
lookup, `_new_sources()`, and new outcomes in `respond()` (decline, remark, new-project, the question line, a
change that asks, the add-or-new-project question, reconnaissance redo with `source add`).

### Other files

| file | change |
| --- | --- |
| `scripts/fm.py` | `ask --previous TEXT --presented STEP`; version 3.5.1 |
| `scripts/analysis.py` | `resolve_scope` keeps only the named sources' features (all of them when no topic is given) |
| `engines/capabilities.md`, `SKILL.md` | pass `--previous` / `--presented`; the new outcomes and what Claude does with each |
| `docs/COMMANDS.md`, `docs/LIMITATIONS.md`, `CHANGELOG.md`, `.claude-plugin/*.json` | documentation, 3.5.1 |
| `tests/test_routing_matrix.py` | new: the matrix and the defect regressions |
| `tests/test_capabilities.py` | one test tightened (a yes now needs `presented`); none removed or weakened |

### What cannot be bypassed [inspected and executed]

The router produces a reading; it never writes. The plan for a reading is still `capabilities.plan()`, whose
prerequisites are `fm.required_before()` (the gate), and every write still goes through `fm.begin` /
`fm.complete`, signed approvals, `patches.py` unit scope and the sandbox. `test_reading_never_writes_a_workspace`
runs all 161 scenarios and checks that every workspace is byte-identical afterwards, and
`ApprovalsStillEnforcedTest.test_asking_never_records_an_approval` runs every routed phrase and checks that no
approval or phase changed. Context only narrows: `presented` can make a yes valid only for a step that is
actually waiting, and `previous` only supplies scope.

## 4. Tests

| test | what it covers |
| --- | --- |
| `RoutingMatrixTest.test_matrix` | 161 scenarios in 18 groups: questions, analysis, work, selection, change, not-change, approval, decline, continue, new-project, follow-up, negative, ambiguous, remark, commands, held-out A, B, C |
| `RoutingMatrixTest.test_reading_never_writes_a_workspace` | all scenarios, all four workspaces unchanged |
| `RoutingMatrixTest.test_every_group_has_scenarios` | the matrix keeps every group |
| `DefectRegressionTest.test_R01` ... `test_R21` | one test per defect above |
| `tests/test_capabilities.py` (53, unchanged except R04's tightening) | the 36 routing cases of 3.5.0, every 3.4 command form, the planner and gates |
| `tests/test_commands.py` and the rest of the suite | 3.4 behaviour |

## 5. Results

**[executed]** on Linux, Python 3.13, sandbox available:

| measurement | result |
| --- | --- |
| scenario matrix, 3.5.0 router | 34 of 100 |
| scenario matrix, 3.5.1 router | 100 of 100 (161 of 161 with the held-out rows added) |
| held-out set A (30, written after the matrix passed), first run | 17 of 30; 2 misreadings would have planned the wrong work |
| held-out set B (30, written after A was fixed), first run | 20 of 30; 3 would have planned the wrong work |
| held-out set C (20, written after B was fixed), first run | 13 of 20; 1 would have planned the wrong work (fixed; the other 6 misses are left as measured, see `docs/LIMITATIONS.md`) |
| full test suite | 633 passed (556 of 3.4.0, 53 of 3.5.0, 24 new) |
| release checks (`--clean --tests --probes --lint --bench`) | all pass: probes 35 of 35, benchmark 19 of 19, ruff, vermin (3.8), `claude plugin validate` |
| mypy | no issues in 42 files |

The held-out numbers are the honest estimate of accuracy on new phrasings: roughly 60-67 % read exactly as
intended, with most of the rest coming back as a question rather than a wrong action. Sets A and B were fixed
afterwards and are now regression tests, so they no longer measure anything unseen.

## 6. Remaining limitations

- Pattern matching, not language understanding; unusual phrasing is asked about or misread (about one message in
  three on the held-out sets). A misreading cannot skip a gate or record an approval.
- Context is one previous message and one presented step, only when Claude passes them.
- Negation is per clause ("build everything except the comments" is not understood as an exclusion).
- Topics match words and a fixed synonym table; a feature named differently is not found.
- Six measured misreadings of set C are left unfixed and listed in `docs/LIMITATIONS.md`.

## Later additions

3.7 adds readings for one area analysed on its own, "compare the database architecture", "check compatibility
between the selected features", cancel, history and "what is running?": `engines/capabilities.md` section 1 and
[INDEPENDENT-EXECUTION-04.md](INDEPENDENT-EXECUTION-04.md).

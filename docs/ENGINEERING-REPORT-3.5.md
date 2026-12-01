# Feature Mixer 3.5.0: independent capabilities and conversational routing

Part 1 was written before any code changed (the assessment and the design). Part 2 records what was built and
the evidence for each acceptance criterion.

## Part 1. Assessment and design

### 1. The architecture as found (3.4.0)

Feature Mixer 3.4.0 is one skill folder (`feature-mixer/`) with four layers:

| layer | contents | role |
| --- | --- | --- |
| `SKILL.md` | ground rules, ten step commands, workspace, phases, approvals, recovery | entry point Claude reads when the skill is invoked |
| `engines/*.md` | seven engines (reconnaissance, feature-intelligence, compatibility-analysis, architecture-design, implementation, security, validation) | how each phase is done |
| `scripts/*.py` | 39 standard-library scripts | deterministic checks: ids, graphs, conflicts, evidence, signed approvals, sandboxed test runs, phase gates |
| `schemas/`, `templates/` | JSON schemas and starting files | shape of every workspace file |

The workflow core is `scripts/fm.py` (1,669 lines). It holds:

- `STAGES`: the ten step commands in a fixed order, each mapped to a `project.json` phase (or to
  `project["stages"]` for the three 3.3 steps), an approval kind, a report file and an engine.
- `statuses()`: per step `done / pending / in-progress / failed / blocked / stale / waiting-approval /
  not-applicable`. A done step is **stale** when the fingerprint (`outputs_fingerprint`) of an earlier step
  differs from the one recorded when it finished.
- `begin` / `complete` / `fail`: the gate. `begin` refuses unless every earlier required step is done, current
  and approved (`check_prereqs`); `complete` runs `validate_project.py --phase` plus step checks, records input
  fingerprints and writes the report.
- Sources, feature ids, selection rules, plan checks, the security-audit step checks, report rendering and
  `route()`.

Shared services already exist and are well separated: `approvals.py` + `keystore.py` (signed approvals,
phase and plan fingerprints), `evidence.py` / `evidence_registry.py`, `checkpoint.py`, `validate_artifacts.py`
/ `validate_project.py`, `scan_source.py` / `security_audit.py`, `compat_matrix.py` / `resolve_conflicts.py`,
`dep_graph.py`, `traceability.py`, `patches.py`, `sandbox.py` / `run_tests.py`.

Strengths to keep: one source of truth per fact, fingerprint-based staleness, refusals that name the next
command, signed approvals bound to exact scopes, sandboxed execution, 556 passing tests.

### 2. Command routing as found

`fm.py route -- "<text>"` strips `/feature-mixer`, `+` or `:` and looks the first word up in `ALIASES`. A full
command name, `recon` / `compat` / `arch`, or a short name followed by argument-like text is that command;
anything else is `{"command": "task"}`, which SKILL.md section 4 turns into "run every step in order from the
first one not done".

Consequences:

1. **The user has to know the step names.** "Compare their authentication systems" is not a command, so it
   becomes `task`, which means "run the whole workflow from the next step". There is no way to ask for one
   piece of analysis in plain words.
2. **Every follow-up needs the slash command.** SKILL.md only says what to do with the text after
   `/feature-mixer`; it says nothing about the next message in the conversation.
3. **Granularity is the step.** Classification lives inside `feature-extraction`, conflict decisions inside
   `compatibility-analysis`, and `implementation` is all units or nothing (`complete implementation` fails
   until every unit has an applied change plan). There is no comparison capability at all.
4. **Questions recompute nothing but also explain nothing.** "Show me the unresolved conflicts" has no route;
   the only read path is opening `compatibility-report.md`, which may be stale without saying so.
5. **Decision changes are only detected after the fact.** Staleness appears when an artifact's bytes change.
   "Change the database from PostgreSQL to SQLite" has no impact analysis, and until someone edits
   `architecture.json` nothing downstream is marked out of date.
6. **The prerequisite logic is all-or-nothing.** `check_prereqs` is correct as a gate, but nothing tells the
   user which prerequisites are already valid and will be reused, and which must run and why.

### 3. Capability dependency graph

Thirteen capabilities, derived from what the engines already do. Solid arrows are hard input dependencies
(the artifact must be current); the gate for the ten pipeline steps is unchanged.

```mermaid
graph LR
  REC[source-reconnaissance] --> EXT[feature-extraction]
  EXT --> CLS[feature-classification]
  CLS --> SEL[feature-selection]
  EXT --> CMP[feature-comparison]
  SEL --> CA[compatibility-analysis]
  CA --> CR[conflict-resolution]
  CR --> AD[architecture-design]
  AD --> IP[implementation-planning]
  IP --> CI[code-implementation]
  CI --> SA[security-analysis]
  CI --> BV[build-verification]
  SA -.optional.-> FR[final-reporting]
  BV -.optional.-> FR
  REC -. source audits .-> SA
```

`feature-comparison` depends only on the feature inventory, so it runs before any selection. Every other
capability inherits the pipeline order because its artifacts are produced inside a gated step.

### 4. Proposed architecture

```
user message ──► router.py (intent + scope) ──► capabilities.py (registry, artifact freshness, planner)
                                                     │
                     ┌───────────────────────────────┼──────────────────────────────┐
                     ▼                               ▼                              ▼
               show / analysis                 gated pipeline steps            change requests
             (analysis.py: comparison,       (fm.py begin/complete, the        (impact analysis,
              conflict view, compat           unchanged gate + validators)      invalidation records)
              preview, unit scoping)
                     └──────────── shared services: approvals, evidence, fingerprints, checkpoints ─┘
```

- **`capabilities.py`**: a registry of the 13 capabilities. Each has a responsibility, inputs (artifacts with
  their producers), outputs, execution instructions (engine sections), validation, dependencies, approvals,
  failure and recovery behaviour, and the shared services it uses. A shared **artifact registry** maps every
  workspace file to the capability that produces it and computes freshness from `fm.statuses()`; nothing
  re-implements staleness. `plan()` resolves a request into ordered steps (reuse, run, redo, approve,
  blocked), explains each, and lists the approvals ahead. Capability begin/complete delegate to `fm.begin` /
  `fm.complete` for the step that owns the work, so phase validation and approval gates cannot be skipped.
- **`router.py`**: deterministic intent detection (patterns with weights, show vs run mode, workflow,
  status, change), entity extraction (URLs, paths, feature / unit / conflict ids, technologies) and topic
  scope with synonyms (authentication, database, dashboard...). Legacy slash commands go through the
  unchanged `fm.route()` first, so every 3.4 command means what it meant.
- **`analysis.py`**: the capability work that needs no judgement: feature comparison by topic, the conflict
  view (recomputes an in-memory preview only when the recorded analysis is stale, and says so), compatibility
  preview limited to one dimension, unit scoping for "implement the dashboard", and change-impact analysis.
- **`fm.py`**: new subcommands `ask`, `show`, `compare`, `change`, `resume`, `capability list|show|plan|begin|
  complete|doc|graph`; workspace discovery; `statuses()` also honours open change records.

### 5. Files to modify

| file | change |
| --- | --- |
| `scripts/capabilities.py` | new: registry, artifacts, planner, capability begin/complete, change records |
| `scripts/router.py` | new: intents, entities, scope |
| `scripts/analysis.py` | new: comparison, conflict view, compatibility preview, unit scope, change impact |
| `scripts/fm.py` | new subcommands; workspace discovery; open changes make steps stale; close them on completion; `brief` and `constraints` in `init` |
| `schemas/project.schema.json` | optional `capabilities`, `changes`, `brief`, `constraints` |
| `SKILL.md` | one invocation, then every message routed; capability table; commands kept |
| `engines/capabilities.md` | new: routing engine and the generated capability contracts |
| `docs/COMMANDS.md`, `docs/ARCHITECTURE.md`, `docs/CAPABILITIES.md`, `docs/MIGRATION-3.5.md`, `docs/LIMITATIONS.md`, `README.md`, `CHANGELOG.md` | documentation |
| `.claude-plugin/*.json` | version 3.5.0 |
| `tests/test_capabilities.py` | new: one class per acceptance criterion |

### 6. Backward-compatibility risks

| risk | mitigation |
| --- | --- |
| `fm.py route` output used by Claude and tests | unchanged; `ask` is a new subcommand |
| `--mixer` default changes behaviour | discovery only when `--mixer` is not given and `./mixer` does not exist; parents first (like git); a single child `*/mixer` only for read-only commands |
| open change records alter `statuses()` | only when a change is recorded; absent key means 3.4 behaviour exactly |
| new `project.json` keys rejected by older readers | all optional; schema has no `additionalProperties: false`; format stays 6 |
| scoped implementation marks the step done early | never: it records unit progress; `fm.complete("implementation")` still needs every unit and the validator |
| show mode writes into the workspace | the conflict and compatibility previews are computed in memory or written only under `mixer/analysis/`, which no stage fingerprint reads |

### 7. Migration strategy

No workspace migration is needed: 3.5 reads format 6 workspaces as they are and only adds optional keys when
a new feature is used. Format 5 workspaces keep `fm.py migrate`. Rolling back to 3.4.0 works on a 3.5
workspace too (3.4 ignores `capabilities`, `changes`, `brief`, `constraints` and `mixer/analysis/`); an open
change record is then simply not honoured, so close or cancel changes before downgrading.

Implementation order: registry and planner (read-only), then router and analysis (read-only), then the
write paths (capability begin/complete, change records), each with tests before the next.

## Part 2. What was built

### Changed files

| file | status | what changed |
| --- | --- | --- |
| `feature-mixer/scripts/capabilities.py` | new | 13 capability contracts, the artifact registry, freshness, the planner, capability begin / complete over `fm.begin` / `fm.complete`, generated docs and graph |
| `feature-mixer/scripts/router.py` | new | intents, show vs run, entities, topics and technologies, change parsing, the approve intent, `respond()` (the words for the user), status and resume summaries |
| `feature-mixer/scripts/analysis.py` | new | comparison, conflict view with in-memory preview, scope resolution, unit selection, change impact, show |
| `feature-mixer/scripts/fm.py` | modified | `ask`, `show`, `compare`, `change`, `resume`, `capability`; `find_mixer()`; change records (`record_change`, `close_changes`, `cancel_change`, `open_changes`) honoured by `statuses()` and closed by `complete()`; `init --brief --audience`; version 3.5.0 |
| `feature-mixer/scripts/validate_project.py` | modified | the phase-order check accepts a later phase that is done while an earlier one is reopened for a redo (fix) |
| `feature-mixer/schemas/project.schema.json` | modified | optional `brief`, `capabilities`, `changes` |
| `feature-mixer/SKILL.md` | modified | description; "Talking to Feature Mixer (3.5)" with the capability table and change requests; step commands kept |
| `feature-mixer/engines/capabilities.md` | new | the routing engine and the generated contracts |
| `feature-mixer/engines/validation.md` | modified | the 3.5 scripts and the order-check change |
| `docs/CAPABILITIES.md` | new | architecture and dependency diagrams, capability and artifact tables |
| `docs/COMMANDS.md`, `docs/ARCHITECTURE.md`, `docs/LIMITATIONS.md`, `README.md`, `CHANGELOG.md` | modified | documentation |
| `docs/MIGRATION-3.5.md`, `docs/ENGINEERING-REPORT-3.5.md` | new | migration notes; this report |
| `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json` | modified | 3.5.0 |
| `tests/test_capabilities.py` | new | 53 tests, one class per acceptance criterion |
| `dist/feature-mixer-claude-ai.zip` | rebuilt | the claude.ai upload, from `feature-mixer/` |

### Design points worth knowing

- **One gate.** `capabilities.plan()` computes prerequisites with `fm.required_before()`, the function
  `fm.check_prereqs()` uses, and a test asserts the sets are equal for every capability. `capabilities.begin()`
  calls `fm.begin()` (or `fm.check_prereqs()` when the step is already open), and `complete()` calls
  `fm.complete()`; `capability begin` for every step refuses with the same message `fm.begin` gives (tested).
- **One staleness.** Artifact freshness is the status of the step that makes it, from `fm.statuses()`. The only
  new staleness source is an open change record, implemented inside `fm.statuses()` so `status`, `begin` and the
  planner all see it.
- **Read paths cannot write.** `show`, `ask` and change impact are tested to leave the workspace byte-identical;
  `compare` writes only `mixer/analysis/`, which no fingerprint reads. The conflict preview is
  `compat_matrix.from_mixer()` in memory.
- **Parts reopen their step.** Classification and conflict resolution have no gate of their own; they reopen the
  extraction or compatibility step (`begin --redo`), so its validator and approval run again. This exposed the
  3.4 defect fixed in `validate_project.py` (a redone middle step could never complete).
- **Scoped builds are progress, not completion.** `capability complete code-implementation --units` returns
  `partial` while any unit is unbuilt; only `fm.complete("implementation")` marks the step done.
- **The router is replaceable.** It is deterministic patterns plus a workspace lookup; the plan and every gate
  sit behind it, so a misreading can at worst plan different gated work, which Claude shows before doing it.

### Acceptance criteria and evidence

All tests are in `tests/test_capabilities.py` unless named otherwise; the full suite and release checks are
under "Results" below.

| criterion | evidence |
| --- | --- |
| One slash-command invocation starts the complete workflow | `OneInvocationTest.test_a_new_task_in_one_line_becomes_the_whole_workflow_starting_with_its_sources` (sources added first, then all ten steps); `test_without_sources_it_asks_once_for_them`; `test_the_brief_is_kept_for_later_conversations` |
| Later natural-language requests route correctly without the slash command | `RoutingTest.test_plain_language` (36 phrasings, including the brief's six examples), `test_scope_is_read_from_the_words`, `test_ordinary_sentences_are_not_change_requests`, `test_a_close_call_asks_instead_of_guessing`, `test_ask_cli_without_the_slash_command`, `test_the_workspace_is_found_without_mixer` |
| Every capability operates independently when its prerequisites are available | `IndependentCapabilityTest.test_every_capability_has_a_full_contract`, `test_on_a_finished_project_each_capability_plans_only_itself` (all 13), `test_comparison_needs_only_the_feature_inventory`, `test_scoped_implementation_builds_only_the_asked_feature_and_its_unbuilt_dependencies` |
| Individual capabilities do not trigger unrelated phases | `NoUnrelatedPhasesTest.test_comparing_changes_nothing_but_its_own_files` (statuses and every file unchanged; auth mechanisms session cookie vs JWT found; the recorded auth conflict reused), `test_showing_conflicts_never_writes_the_workspace`, `test_compatibility_on_request_does_not_start_reconnaissance_or_building`; `IndependentCapabilityTest.test_the_planner_requires_exactly_what_the_gate_requires` |
| Existing artifacts are reused when valid | `ReuseTest` (done step reused with no command; redo only when asked; done prerequisites listed as reused; settled conflicts not reopened) |
| Stale artifacts are detected correctly | `StaleDetectionTest` (changed selection gives a labelled conflict preview and a refresh plan; comparisons go out of date; stale prerequisites planned with the reason in plain words; a done step with a missing output is not current) |
| Upstream changes invalidate dependent outputs | `InvalidationTest` (database change impact on the demo: decision, stack, units IU001/IU002, change plans P01/P02, tests, the five later steps, the approvals needed again, workspace unchanged; already-the-case change refused on the Express example; a recorded change makes its step and all later steps stale at once and blocks `begin`; the redone step needs re-approval, closes the change, and the plan step is stale by fingerprint; cancel restores; a change to a step not run yet is a constraint) |
| Existing approval mechanisms remain enforced | `ApprovalsStillEnforcedTest` (asking all 36 phrasings records no approval and changes no phase; a "yes" is mapped to what waits and never recorded by the router; an unsigned plan approval blocks a scoped build; settling a conflict needs the compatibility approval again before it completes, and later steps stay refused; a partial build never completes the build step; a part of a step that never ran is refused; `capability begin` refuses exactly as `fm.begin`; the phase-order check still refuses real disorder); the whole 3.4 suite (approvals, sandbox, patches, probes) passes unchanged |
| Existing workspace formats remain supported or migrate safely | `WorkspaceCompatibilityTest` (the 3.4 demo reads as before and validates against the schema; the new keys validate; a format 5 workspace after `migrate`; every old subcommand); `tests/test_commands.py` unchanged and passing |
| The full workflow remains available | `FullWorkflowTest` (all ten steps in order with the four approval stops and `blocked_by`; plan mode stops after the design; "continue" resumes; the finished demo needs nothing) |
| Documentation accurately describes the implemented behaviour | `DocumentationTest` (engine contracts generated from the registry and compared byte for byte; the dependency diagram is the registry's; SKILL.md uses `fm.py ask` and lists every capability and every 3.4 command; COMMANDS.md lists every new subcommand; versions agree); `tools/release_check.py` references and scripts checks |

### Known limitations

See `docs/LIMITATIONS.md`, "3.5 additions": the router is pattern-based; topics resolve by words; change impact is
a search (recording a change still invalidates everything downstream regardless); parts reopen their whole
step's validation; a scoped build keeps the build step open; comparisons use the recorded reports; 3.4 does not
see change records.

### Results

Run on Linux (Python 3.13, sandbox available: Landlock ABI 7, user, mount, IPC and network namespaces) with
`python3 tools/release_check.py --clean --tests --probes --lint --bench`:

| check | result |
| --- | --- |
| tests | 609 passed (556 from 3.4.0, unchanged, plus 53 new) |
| weakness probes | 35 of 35 defended |
| engine benchmark | 19 of 19 scenarios; precision 1.0, recall 1.0 |
| ruff, vermin (Python 3.8), mypy | clean |
| versions, discovery, references, scripts (41 answer `--help`), JSON, install docs, secrets | pass |
| `claude plugin validate` | pass |

Not run here: Windows and macOS (CI matrix), Python 3.8 itself (vermin checks the syntax and library use).

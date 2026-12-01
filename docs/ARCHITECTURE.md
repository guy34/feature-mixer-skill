# How Feature Mixer is built

This describes the skill itself: its parts, how a run flows through them,
and the decisions behind them. For the architecture of the apps Feature Mixer
builds, see `feature-mixer/engines/architecture-design.md`.

## Principle

**Claude reasons; scripts check.** Understanding a codebase, judging which
features belong together, designing an architecture and writing code need
judgement, so Claude does them, guided by instruction files. Whether ids
resolve, dependencies are complete, conflicts are decided, evidence exists,
tests really ran and phases happened in order needs no judgement, so
deterministic scripts check it. A phase is done when its script says so.

## Layers

```
SKILL.md                     entry point: rules, inputs, workspace, phases, approvals, recovery
  engines/*.md               how each phase is done (read at the start of that phase)
    security.md              rules for every phase (the one home of the ground rules)
    reconnaissance.md        phase 1
    feature-intelligence.md  phases 2 and 3
    compatibility-analysis.md phase 4
    architecture-design.md   phase 5
    implementation.md        phases 6 and 8
    validation.md            phase 7, and the reference for every script
    capabilities.md          3.5: how every message is routed; the thirteen capability contracts (generated)
  scripts/*.py               deterministic tools (Python 3.8+, standard library, offline)
  schemas/*.json             the shape of every machine-readable file
  templates/*                starting points for every file a run writes
```

Only `SKILL.md`'s frontmatter is in Claude's context until the skill is
used. The engines load one at a time, so a run never carries every
instruction at once.

## Scripts

| script | reads | writes | role |
| --- | --- | --- | --- |
| `fm.py` (3.3) | `project.json`, every workspace file a step produces | `project.json` stages, `fm-log.jsonl`, `feature-ids.json`, the ten step reports, `history/` | the `/feature-mixer` commands: routing, prerequisites, stale steps, sources, feature ids, selection rules, plan checks, migration to format 6; 3.5: change records, workspace discovery, the `ask` / `show` / `compare` / `change` / `resume` / `capability` subcommands |
| `router.py` (3.5) | the message; the workspace (to resolve a topic) | nothing | intent, mode and scope of a plain-language request; 3.4 commands through `fm.route()` |
| `capabilities.py` (3.5) | `project.json`, `fm.statuses()` | `project.json` `capabilities` (through `fm.begin` / `fm.complete`) | the capability registry and contracts, the artifact registry, the dependency planner |
| `analysis.py` (3.5) | source reports, intel, the matrix, design, plan, patches | `analysis/comparison-*` only | comparison, conflict view and preview, unit scope, change impact |
| `check_environment.py` | the system | `capabilities.json` | what the session can do |
| `scan_source.py` | a source folder | `security-scan.json` | risks before reading |
| `index_repo.py` | a source folder, `source.json` | `index.json` | inventory, modules, imports, feature-to-file map, changes |
| `checkpoint.py` | `mixer/`, the app folder | `checkpoints/CPn/`, `project.json` | snapshots and restore |
| `validate_feature_menu.py` (`check_menu.py`) | `feature-menu.csv` | the menu (with `--set`) | menu rules, selection view |
| `check_dependencies.py` | manifests, `source.json`, audits, indexes | stdout | stack conflicts, vulnerabilities, necessity |
| `check_compatibility.py` | every `source.json`, menu, aliases, manual conflicts, resolutions, architecture | `compat/compatibility-report.*` | conflicts and migrations |
| `approvals.py` | `project.json`, the folder to run in, the keystore | `project.json` approvals (signed) and phase approvals, `approval-log.jsonl` (audit only) | scoped, signed approvals and the check that enforces them; phase fingerprints |
| `keystore.py` | `$FEATURE_MIXER_KEYSTORE` or `~/.config/feature-mixer/` | the signing key, project registry, use counts and revocations (outside the workspace) | the private, fail-closed store `approvals.py` signs with (3.3.1) |
| `run_tests.py` | the app's tests | `test-runs/<id>/`, `test-runs/ledger.jsonl`, integration report | authorised, time-limited execution; evidence and a verdict |
| `sandbox.py` | the command, the app folder, the allow-lists | a private temporary folder (deleted after the run) | process containment (process group, timeout, output cap) and, on Linux, mandatory isolation: namespaces, a private root, Landlock, no capabilities, allow-listed environment, network off; fails closed (3.4.0) |
| `verify_tests.py` | integration report, test runs, ledger, the tested code, PRD, baseline, resolutions | `test-verification.json`, baseline | is the report true, and does it still describe the code |
| `evidence.py` | | | fingerprints, the hash-chained ledger, HMAC signing, the run lock, atomic writes |
| `versions.py` | | | version-range arithmetic for npm, Cargo, Poetry and PEP 440 |
| `validate_artifacts.py` | everything in `mixer/` | stdout | file-level checks |
| `validate_project.py` | everything in `mixer/` | stdout | phase gates |
| `mixerlib.py` | | | shared constants, schema checker, graph cycles, reports |
| `intel_lang.py` | | | 3.0: facade re-exporting the extractors below (3.1 split) |
| `intel_common.py`, `intel_tokens.py` | | | 3.1: shared constants, clone fingerprints; C-family tokenizer |
| `intel_python.py` | | | 3.1: Python (ast): Flask, FastAPI, Django / DRF, SQLAlchemy, SQLModel, Pydantic |
| `intel_js.py`, `intel_go.py`, `intel_java.py` | | | 3.1: lexical JS/TS (Express, Koa, NestJS, Next), Go (net/http, gin, echo, chi, gorilla), Java/Kotlin (Spring, JPA, Spring Security) |
| `intel_data.py` | | | 3.1: SQL DDL, Prisma, YAML subset, OpenAPI, README endpoints |
| `code_intel.py` | a source folder; intel files | `intel.json`, `cross-intel.json` | 3.0: what the code contains, with file:line; cross-source comparison |
| `dep_graph.py` | manifests, lockfiles, imports | `dep-graph.json/.dot/.mmd/.md` | 3.0: classified dependency graph |
| `security_audit.py` | code, config, tool JSON | `security-audit.json` | 3.0: confirmed vs potential weaknesses |
| `compat_matrix.py` | reports, intel, dep graph, audits, invariants | `compat/compatibility-matrix.*` | 3.0: twelve dimensions, verdict, risk |
| `resolve_conflicts.py` | the matrix | `compat/resolution-options.*` | 3.0: ranked strategies and verification |
| `evidence_registry.py` | claims, cited files, verified runs | `evidence/claims*.json` | 3.0: claim statuses computed from evidence |
| `traceability.py` | merge plan, reports, change plans, test reports | `traceability.*` | 3.0: feature → source → change → test → result |
| `patches.py` | change plans, approvals | `patches/<id>/`, `history.jsonl` | 3.0: planned, approved, reversible changes |
| `verify_build.py` | the app, approvals, verified run | `verification/<id>/` | 3.0: build verification |
| `plan_migration.py` | two models from intel.json, a map | `design/migrations/<n>.up.sql/.down.sql/.json` | 3.2: reversible data-move plan, verified on throw-away SQLite |
| `gen_tests.py` | the app's intel.json, `templates/route_tests/` | a unittest file, `fm_setup.py` | 3.2: route-surface and auth-boundary regression tests |
| `repro.py` | an analysis command and its inputs | `repro.json` | 3.2: record how each report was made; re-run and compare |

```mermaid
graph TD
  validate_project --> validate_artifacts
  validate_project --> check_compatibility
  validate_project --> validate_feature_menu
  validate_artifacts --> verify_tests
  validate_artifacts --> validate_feature_menu
  verify_tests --> run_tests
  verify_tests --> evidence
  run_tests --> approvals
  run_tests --> evidence
  validate_project --> approvals
  check_dependencies --> versions
  check_compatibility --> check_dependencies
  check_compatibility --> validate_feature_menu
  check_menu --> validate_feature_menu
  code_intel --> intel_lang
  code_intel --> index_repo
  dep_graph --> check_dependencies
  dep_graph --> index_repo
  compat_matrix --> code_intel
  compat_matrix --> resolve_conflicts
  compat_matrix --> check_compatibility
  security_audit --> intel_lang
  verify_build --> code_intel
  verify_build --> dep_graph
  verify_build --> security_audit
  verify_build --> approvals
  verify_build --> run_tests
  patches --> approvals
  patches --> index_repo
  evidence_registry --> code_intel
  validate_project --> traceability
```

Every script imports its siblings from its own folder, so it runs the same
from any working directory, inside the repository or copied to
`~/.claude/skills/`.

## Capabilities and conversation (3.5)

The step pipeline is unchanged; 3.5 puts a capability layer on top of it
([CAPABILITIES.md](CAPABILITIES.md) has both diagrams). A message goes
`fm.py ask` → `router.py` (what is asked, and about what) →
`capabilities.py` (what that needs, what is current, what must run first
and why) → either a read-only analysis (`analysis.py`) or the step's own
`fm.begin` / `fm.complete`. Freshness has one implementation
(`fm.statuses()`); approvals have one (`approvals.py`); the capability
layer adds none of its own. Open change records (`project.json` →
`changes`) make a step and every finished step after it stale before any
file is edited.

Since 3.6 a message may hold several tasks. `router.py` splits it into parts,
reads each with the same reading pipeline, and plans each capability task with
the same `capabilities.plan()`; dependencies between tasks come from the
registry's `depends_on`, from what a conversation task builds on and from the
user's words ("then", "based on those"). The result is a task list with a
status per task and one merged plan in which shared prerequisites appear once.
There is no second planner and no new approval path: per-task approvals are
the approvals each task's own steps already have
([COMPOUND-REQUESTS-03.md](COMPOUND-REQUESTS-03.md)).

Since 3.7 each capability is also run, shown, inspected and cancelled on its
own (`fm.py capability begin / complete / status / history / cancel`) through
the same records: the artifact registry, the step records and approvals in
project.json, and fm-log.jsonl. `fm.begin` fingerprints every other step's files
and what the step was before; `fm.complete` refuses a run that changed another
step's files; `capability cancel` puts a step back from that baseline
([INDEPENDENT-EXECUTION-04.md](INDEPENDENT-EXECUTION-04.md)).

## A run

```
capabilities ─ scan ─ index ─ report      (per source)
     └────────────────────────────┬────── feature menu ─ selection ─ merge plan
                                  │                                     │
                     compatibility analysis ─ resolutions ─ architecture (style, schema, API, slices)
                                                                        │
                         approvals.py grant ─ build slice ─ run_tests ─ verify_tests ─ next slice
                                                                        │
                                                integration report ─ verified features ─ (deployment if asked)
```

State lives in files, not in the conversation: `project.json` (phases,
approvals, checkpoints) and `mixer-log.md` (decisions). A run that stops can
resume from them.

## Trust model

| claim | accepted when |
| --- | --- |
| "the source does X" | evidence with a locator and a basis; confidence no higher than the basis allows; the session had the capability the input needed |
| "coverage is complete" | every indexed module analysed or skipped with a reason; no stale features |
| "these features merge" | the menu's merge type allows it; the merge plan puts them in one unified feature |
| "no blocking conflicts" | every critical conflict resolved and every high one decided with recorded approval |
| "the feature works" | a test tagged with it passed in a run recorded by `run_tests.py` whose verdict is `passed` or `failed` (not `no-tests`, `timed-out`, `inconsistent`...), the run is in an intact ledger, the code has not changed since, and `verify_tests.py` matched the report to that run |
| "this may run" | an approval in `project.json` scoped to this action, folder and exact command, unexpired, unrevoked, not used up (`approvals.py`); `run_tests.py` checks it before executing anything |
| "the user approved" | an entry in `project.json` (`phases.*.approved` with `approved_fingerprint`, or `approvals`); it is a record the workspace holds, not proof a human agreed (see SECURITY.md) |
| "the decision still stands" | the fingerprint of the approved files still matches; otherwise the phase changed after approval |
| "the code has X at file:line" (3.0) | an evidence item whose file is inside the source, whose lines exist, whose symbol is in range and whose file fingerprint is unchanged (`evidence_registry.py`); a changed file makes the claim OUTDATED |
| "these features are compatible" (3.0) | `compat_matrix.py` assessed every core dimension with evidence for every source and found nothing open above low; "not assessed" is never "compatible" |
| "this change is safe to apply" (3.0) | a validated change plan, an `apply-patch` approval bound to its fingerprint, base fingerprints unchanged, originals backed up |
| "the build is verified" (3.0) | `verify_build.py` overall passed: every applicable check executed and passed for the current code fingerprint |
| "this input is current" (3.5) | the step that made it is done, approved and not stale in `fm.statuses()` (no open change request on it or before it); a step in progress or waiting for approval is never an input |
| "this capability may run now" (3.5) | `capabilities.plan()` lists no missing, stale, failed or unapproved prerequisite; its prerequisite set is `fm.required_before()`, the one `fm.begin` enforces |

## Workspace formats

`project.json` `"format"` selects strictness:

- `2`: a 2.0 workspace. 2.1 checks are warnings, legacy test reports still
  count (marked unverified).
- `3`: a 2.1 workspace. 2.1 checks are errors; only verified test results
  prove anything.
- `4`: a 2.2 workspace. 2.2 checks are errors too: recorded phase approvals
  and no change since, a passing journey test, observed vs documented
  honesty, a ledger and a code fingerprint for every run.
- `5`: a 3.0 workspace. The 3.0 tools are phase gates: code intelligence and
  a security audit per source with code, the compatibility matrix, change
  plans and a passing build verification, and traceability at integration.
- `6`: a 3.3 workspace. The commands' stage records and feature id registry,
  and an approved implementation plan before any change plan (every patch
  inside one unit). A workspace migrated from 5 after its implementation had
  started keeps its patches without units (plan step "not applicable").
  3.5 keeps format 6: it only adds optional keys (`capabilities`, `changes`,
  `brief`) and the `analysis/` folder, which 3.4 ignores.

Two things apply in every format because they are about running code now:
`run_tests.py` needs a scoped approval, and a run recorded by the 2.2 runner
is held to the 2.2 evidence rules. Credentials in `mixer/` are an error in all
formats.

## Defences in depth (2.2)

| layer | what it stops | what it does not stop |
| --- | --- | --- |
| scoped approvals | running anything other than the approved command in the approved folder; reuse after expiry or code change | an agent that writes its own approval record (a rule, not a lock) |
| process group, timeout | hung suites, forked daemons, output floods | processes that leave the group (`setsid`) |
| verdicts | zero tests, all skipped, exit code vs results, stale, malformed or self-contradicting results | tests that pass trivially |
| ledger, read-only files, report and code fingerprints | editing evidence, reusing another run's or another workspace's evidence, evidence for code that has since changed | a consistent rewrite of everything, without a key or an external copy |
| HMAC key outside `mixer/`, external copy | that consistent rewrite | a writer who can read the key or reach the copy |
| `--rerun` under approval | evidence that does not describe the code's real behaviour | nothing that a fresh run in isolation would not show |

## Design decisions

- **One skill, many instruction files.** Phases need different guidance;
  loading it per phase keeps context small. Engines are not separate
  skills, so nothing else must be installed.
- **Standard library only.** The validators run anywhere Python 3.8 runs,
  with nothing to install and nothing to audit.
- **Offline scripts.** No script touches the network. Anything that needs it
  (audits, cloning) is a separate, approved step whose output the scripts
  then read.
- **Additive schema changes.** 2.1 and 2.2 add fields and values; they
  remove nothing, so 2.0 and 2.1 workspaces keep validating.
- **Probe first, then fix.** Every 2.2 fix began as a probe that succeeded
  against 2.1.0 (`benchmarks/probes/run_probes.py`); the same probes now
  gate releases (`release_check.py --probes`).
- **Evidence over trust.** The validators cannot read code, but they can make
  every claim traceable and refuse claims without a trace.

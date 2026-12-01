# Audit of Feature Mixer 2.2.0 (start of the 3.0 upgrade)

Done on 2026-11-10 against the uploaded `feature-mixer-skill-main` (2.2.0),
before any change. A copy was committed as the baseline (`git` commit
"Baseline: Feature Mixer v2.2.0 as uploaded") and all work happened on the
branch `upgrade/v3.0`.

## Baseline measurements (before any change)

| check | result |
| --- | --- |
| test suite (`pytest tests`) | 322 passed, 35 s |
| release check | all checks pass except caches (the test run's own `.pytest_cache`) |
| adversarial probes (`release_check.py --probes`) | 35 of 35 defended |
| ruff, bug-finding rules (F, E9, B) on the scripts | 16 findings: unused loop variables, missing exception chaining, two closures in a loop; none changed behaviour |
| mypy on the scripts | 2 errors (a variable named like an exception variable); no behaviour impact |
| size | 15 scripts, about 7,900 lines of Python in `feature-mixer/scripts`; 8 schemas; 7 engine files |

## Implementation inventory

Statuses: IMPLEMENTED AND VERIFIED (code exists and tests or probes exercise
it), IMPLEMENTED BUT NOT VERIFIED, PARTIALLY IMPLEMENTED, DOCUMENTATION ONLY
(the engine files instruct Claude; no script does or checks it), NOT
IMPLEMENTED, NOT APPLICABLE.

| capability | 2.2 implementation | status |
| --- | --- | --- |
| Session capabilities record | `check_environment.py` | IMPLEMENTED AND VERIFIED |
| Pre-read source scan (secrets, AI-directed text, hooks, links, supply chain) | `scan_source.py` | IMPLEMENTED AND VERIFIED |
| Repository index (files, languages, modules, imports, cycles, changes) | `index_repo.py` | IMPLEMENTED AND VERIFIED |
| Classes, functions, public API, routes, models extracted from code | none | NOT IMPLEMENTED |
| Framework and architecture-pattern detection from code | frameworks only from manifests in `check_dependencies.py` | PARTIALLY IMPLEMENTED |
| Duplicated-functionality detection in code | menu-level only (`merge_type`), by Claude | DOCUMENTATION ONLY |
| Feature menu rules and selection | `validate_feature_menu.py` | IMPLEMENTED AND VERIFIED |
| Compatibility (database, API, application, dependency; meaning, tenancy, payments) | `check_compatibility.py` over Claude-written `source.json` | IMPLEMENTED AND VERIFIED (on the reports' facts) |
| Compatibility from code facts | none | NOT IMPLEMENTED |
| Dependency version ranges, runtimes, competing frameworks, audits, unused / undeclared | `check_dependencies.py`, `versions.py` | IMPLEMENTED AND VERIFIED |
| Lockfiles, indirect dependencies, shared dependencies, external services, graph output | none | NOT IMPLEMENTED |
| Evidence with basis (observed / documented / inferred / unknown) and honesty rules | `validate_artifacts.py` | IMPLEMENTED AND VERIFIED |
| Evidence locators checked against the code | file must be in the index; line ranges and content not checked | PARTIALLY IMPLEMENTED |
| Claim registry with computed statuses | none | NOT IMPLEMENTED |
| Feature → test → result | merge plan test lists, `verify_tests.py` | IMPLEMENTED AND VERIFIED |
| Feature → source → change → test → result in one record | none | NOT IMPLEMENTED |
| Change plans, patches, approval before applying, rollback | `checkpoint.py` snapshots and restore into a new folder | PARTIALLY IMPLEMENTED |
| Scoped approvals for running code | `approvals.py` | IMPLEMENTED AND VERIFIED |
| Test execution with evidence, verdicts, ledger, fingerprints | `run_tests.py`, `verify_tests.py`, `evidence.py` | IMPLEMENTED AND VERIFIED |
| Syntax, static analysis, build, configuration checks of the built app | none | NOT IMPLEMENTED |
| Code-level security analysis (injection, auth weaknesses) of sources or app | none | NOT IMPLEMENTED |
| Conflict solutions and a recommended resolution per kind | `GUIDE` tables, `resolutions.json` | IMPLEMENTED AND VERIFIED |
| Comparing alternative strategies, trade-offs, "cannot integrate" verdict | none | NOT IMPLEMENTED |
| Incremental re-analysis | `index_repo.py --previous` and stale features | IMPLEMENTED AND VERIFIED |
| Parse cache | none | NOT IMPLEMENTED |
| Phase gates | `validate_project.py` | IMPLEMENTED AND VERIFIED |
| Reverse engineering of websites, screenshots, closed products | engine instructions, Claude's work | DOCUMENTATION ONLY |
| Architecture design, building the app | engine instructions; structure checked by `validate_artifacts.py` | DOCUMENTATION ONLY (structure verified) |
| Model-run benchmarks | scenarios, answer keys, scoring, recorded runs | IMPLEMENTED BUT NOT VERIFIED here (needs model runs) |
| Windows process handling | code paths exist | IMPLEMENTED BUT NOT VERIFIED |
| Automatic deployment | deliberately absent | NOT APPLICABLE |

## The weakness hypotheses, checked

Each hypothesis from the 2.2 review was checked against the code. Probes were
run on a throw-away copy of the bundled example.

| | hypothesis | finding | evidence |
| --- | --- | --- | --- |
| A | weak repository intelligence | confirmed: `index_repo.py` stops at imports; nothing reads routes, models, symbols or patterns | `index_repo.build()` output keys |
| B | weak dependency analysis | partly: range arithmetic and audits are strong; lockfiles, transitive and missing dependencies, services and a graph are absent | `check_dependencies.py` |
| C | compatibility not systematic | partly: about 50 conflict kinds, but all read from Claude-written `source.json`; no dimensions, verdict, "why", "where" or verification | probe: the example's `comments` tables use `uuid` in A and `serial` in B (`sources/*/db/schema.sql`); no 2.2 conflict mentions it |
| D | no evidence registry | confirmed: evidence exists per source report, but a locator at line 9999 of a 45-line file passes, and summaries are never checked | probe: `validate_artifacts.py` accepted `routes.js:9999` |
| E | no traceability | partly: features link to tests and verified results; nothing links to source code locations or to changes | `merge-plan.json`, `verify_tests.py` |
| F | no patch management | confirmed: checkpoints only; no plan, diff, approval to apply or rollback in place | `checkpoint.py` |
| G | no automated verification beyond tests | confirmed | no syntax / lint / build step anywhere |
| H | limited security analysis | confirmed: `scan_source.py` is pre-read hygiene; no code weakness analysis | rule list in `scan_source.py` |
| I | no conflict-resolution process | partly: solutions and a recommendation per kind; no comparison, no safest option, no "not integrable" | `check_compatibility.GUIDE` |
| J | research efficiency | partly: incremental index; no parse cache, no structured code facts to reuse | `index_repo.py` |

What 2.2 does very well, and 3.0 keeps unchanged: untrusted-source handling,
scoped approvals, tamper-evident test evidence, honest verdicts for test runs,
and 35 adversarial probes.

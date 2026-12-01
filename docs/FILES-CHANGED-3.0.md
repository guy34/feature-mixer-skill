# Files changed in 3.0.0

Compared with the 2.2.0 baseline commit: 46 files changed, 10,831 lines added,
32 removed. No file was deleted. `git diff main..upgrade/v3.0` shows every line.

## Added (20)

| file | lines | why |
| --- | ---: | --- |
| `feature-mixer/scripts/intel_lang.py` | 2,074 | per-language extractors: Python (ast), SQL DDL, Prisma, OpenAPI / YAML subset, JS/TS, Go, Java/Kotlin (lexical), clone fingerprints |
| `feature-mixer/scripts/code_intel.py` | 1,357 | repository intelligence, cross-file mount graph, cache, cross-source comparison |
| `feature-mixer/scripts/dep_graph.py` | 828 | dependency graph with lockfiles, missing / transitive-only, cycles, runtimes, services |
| `feature-mixer/scripts/security_audit.py` | 673 | code weaknesses, confirmed vs potential |
| `feature-mixer/scripts/patches.py` | 662 | change plans, approval-gated apply, rollback, history |
| `feature-mixer/scripts/compat_matrix.py` | 578 | twelve dimensions, verdict, risk score |
| `feature-mixer/scripts/evidence_registry.py` | 568 | claims with computed statuses |
| `feature-mixer/scripts/verify_build.py` | 449 | build verification |
| `feature-mixer/scripts/resolve_conflicts.py` | 367 | strategy library, safest option, verification |
| `feature-mixer/scripts/traceability.py` | 221 | feature → source → change → test → result |
| `tests/test_v3_intelligence.py` | 273 | 20 tests: extractors, code_intel, dep_graph, matrix, resolution |
| `tests/test_v3_execution.py` | 420 | 21 tests: registry, traceability, patches (incl. injected write failure), security audit, verify_build, format-5 gates, benchmark |
| `benchmarks/engine/run_engine_bench.py` | 518 | 19-scenario engine benchmark with negative controls |
| `benchmarks/engine/realworld.py` | 201 | real-repository check at pinned commits |
| `benchmarks/engine/RESULTS.json`, `RESULTS.md`, `RESULTS-realworld.json` | | recorded results |
| `benchmarks/engine/README.md` | 26 | how to run, and the limits |
| `docs/AUDIT-3.0.md` | | audit of 2.2 (phase 1-2) |
| `docs/ENGINEERING-REPORT-3.0.md` | | final report and rating |
| `docs/FILES-CHANGED-3.0.md` | | this file |
| `ruff.toml` | 17 | lint configuration (bug-finding rules) |

## Modified (26)

| file | change |
| --- | --- |
| `feature-mixer/SKILL.md` | approvals for apply-patch / run-checks; phase "done when" includes the 3.0 tools; a 3.0 tools table |
| `feature-mixer/engines/reconnaissance.md` | section 2b: code_intel, security_audit, compare, dep_graph |
| `feature-mixer/engines/compatibility-analysis.md` | the matrix, invariants, how to read each verdict |
| `feature-mixer/engines/implementation.md` | section 3b: change plans, rollback, build verification |
| `feature-mixer/engines/validation.md` | reference table for the 3.0 scripts; format-5 gates |
| `feature-mixer/engines/security.md` | the two new approval actions; confirmed vs potential |
| `feature-mixer/scripts/validate_project.py` | `check_v3()`: format-5 phase gates (93 lines added) |
| `feature-mixer/scripts/mixerlib.py` | approval actions `apply-patch`, `run-checks`; format docstring |
| `feature-mixer/scripts/check_dependencies.py` | reads PEP 735 `[dependency-groups]` as dev; one lint rename |
| `feature-mixer/scripts/approvals.py`, `validate_artifacts.py` | variable renames (mypy); no behaviour change |
| `feature-mixer/scripts/check_compatibility.py`, `index_repo.py`, `scan_source.py` | unused loop variables renamed (ruff B007) |
| `feature-mixer/scripts/evidence.py`, `run_tests.py` | `raise ... from None` (ruff B904); messages unchanged |
| `feature-mixer/schemas/project.schema.json` | format 5; actions apply-patch, run-checks |
| `feature-mixer/templates/project.json` | `"format": 5` for new runs |
| `.claude-plugin/plugin.json`, `marketplace.json` | version 3.0.0; description and keywords |
| `CHANGELOG.md` | 3.0.0 entry |
| `README.md` | what's new in 3.0, scripts table, benchmarks, release commands |
| `docs/ARCHITECTURE.md` | scripts table, dependency graph of scripts, trust model rows, format 5 |
| `docs/LIMITATIONS.md` | 3.0 limitations |
| `tools/release_check.py` | `--lint` (ruff, vermin) and `--bench` |
| `benchmarks/score.py` | unused loop variable renamed |

## Unchanged

Everything else, including all 2.2 tests (322), the probes, the example
workspace and app (its recorded test runs stay valid), the benchmark
scenarios, answer keys and recorded runs, and every other schema and
template.

## 3.1.0 (on top of 3.0.0)

| file | change |
| --- | --- |
| `feature-mixer/scripts/intel_common.py`, `intel_python.py`, `intel_tokens.py`, `intel_js.py`, `intel_go.py`, `intel_java.py`, `intel_data.py` | added: `intel_lang.py` split by language (output identical on 14 targets) |
| `feature-mixer/scripts/intel_lang.py` | now a facade re-exporting every name |
| `feature-mixer/scripts/code_intel.py` | DRF routes, Gin cross-function groups, NestJS prefix / middleware, Spring Security and context path, settings-default prefixes, test-file routes, optional auth from dependencies, route normalisation fix |
| `feature-mixer/scripts/dep_graph.py` | pdm / Cargo / Pipfile / pnpm fixes |
| `feature-mixer/scripts/security_audit.py` | version-independent subscript handling |
| version constants in six scripts, `plugin.json`, `marketplace.json` | 3.1.0 |
| `tests/test_v3_intelligence.py`, `tests/test_v3_execution.py` | 11 more tests (framework conventions, genuine lockfiles, go.mod, env vars, tsc / mypy / go) |
| `tests/fixtures/lockfiles/` | added: genuine yarn, pnpm, Cargo, Pipfile and pdm lockfiles |
| `benchmarks/engine/realworld.py`, `RESULTS-realworld.json` | round 2 (RealWorld spec, five frameworks); 11 targets |
| `CHANGELOG.md`, `README.md`, `docs/ARCHITECTURE.md`, `docs/LIMITATIONS.md`, `docs/ENGINEERING-REPORT-3.0.md` | 3.1 entries and figures |

## 3.2.0 (on top of 3.1.0)

37 files changed, about 3,800 lines added and 70 removed, plus `benchmarks/e2e` (212 files of recorded
evidence). `git diff 65a0acc..` shows every line.

| file | change |
| --- | --- |
| `feature-mixer/scripts/plan_migration.py`, `gen_tests.py`, `repro.py` | added |
| `feature-mixer/templates/route_tests/*.py.tmpl` | added: the generated test file's parts (kept out of gen_tests.py so it stays stdlib-only) |
| `feature-mixer/scripts/intel_python.py`, `intel_go.py`, `intel_common.py`, `code_intel.py` | model extraction (Django, GORM, Flask-SQLAlchemy, SQLAlchemy Core and 2.0), PEP 758 fallback, 3.8 annotations, cross-file model resolution |
| `feature-mixer/scripts/compat_matrix.py`, `resolve_conflicts.py` | not-applicable scoping, unclear auth kind, `access` |
| `feature-mixer/scripts/security_audit.py` | internal and guarded redirects |
| `feature-mixer/scripts/approvals.py`, `schemas/project.schema.json` | fingerprint method 3 |
| `feature-mixer/scripts/patches.py`, `engines/implementation.md` | real paths in scope and apply; repeated-target warning; doc example |
| `feature-mixer/scripts/run_tests.py` | tags from merge-plan.json |
| `feature-mixer/scripts/evidence_registry.py`, `verify_build.py` | entity symbol; parse fallback |
| `feature-mixer/SKILL.md`, `engines/validation.md`, `compatibility-analysis.md`, `reconnaissance.md` | the 3.2 tools |
| `tests/test_v32_*.py`, `tests/test_workflow_guards.py` | 52 new tests (the suite runs 373 at 3.1.0, 425 now) |
| `benchmarks/engine/realworld.py`, `gen_tests_validation.py`, `RESULTS*.json` | column references; mutation check; reproducibility |
| `benchmarks/e2e/` | added: the end-to-end run |
| version constants, `plugin.json`, `marketplace.json`, `CHANGELOG.md`, `README.md`, `docs/*` | 3.2.0 |

# Feature Mixer 3.0 / 3.1 / 3.2: engineering report

Upgrade of 2.2.0, done on 2026-11-10. Baseline audit: [AUDIT-3.0.md](AUDIT-3.0.md).
Every file: [FILES-CHANGED-3.0.md](FILES-CHANGED-3.0.md). Every number below
was produced by a command in this repository, on Linux, Python 3.13.18; the
commands are listed with each result.

## 3.2 update

3.2 builds the capabilities 3.1 still marked NOT IMPLEMENTED or PARTIALLY IMPLEMENTED and, for the first
time, runs the whole workflow end to end on real code. Each new tool was checked against something it did not
write: real databases' worth of generated rows with deliberately broken SQL, real apps with deliberate
regressions, real repositories under different hash seeds, and a full run that had to pass every gate.

| 3.1 gap | 3.2 | evidence (command) | result |
| --- | --- | --- | --- |
| migration planning: partial, nothing verified | `plan_migration.py` | `tests/test_v32_migration.py` (mutation tests); held-out pair Django <-> Gin, 4 tables both ways; e2e Microblog -> Flaskr users and posts | the verifier fails all five broken-SQL mutations (rows dropped, a copied value changed, down without its guard, down that does not restore, a dangling foreign key); on the Django/Gin pair it raised the real decisions (Tag.slug, Gin soft-deletes) instead of guessing; the e2e imports verified, 1 Microblog user without a password hash quarantined |
| regression-test generation: not implemented | `gen_tests.py` | `benchmarks/engine/gen_tests_validation.py --repos ... --fastapi-python ...` | Flaskr 4/4, FastAPI template 4/4, Express auth example 2/2 regressions caught; 3/3 harmless controls pass; one of my own mutations was malformed (an unimported name read as a query parameter) and is recorded as a limit: a 422 is not an auth change |
| reproducible reports: partial | `repro.py` | `RESULTS-repro.json`: 18 analyses on six repositories, `check` with PYTHONHASHSEED random, 1, 987654 | 18/18 identical each time; negative controls: edited input -> input-changed, edited report -> differs with the JSON paths |
| no end-to-end run | `benchmarks/e2e` | the workspace and app are in the repository | all seven phase gates passed; 6 change plans (P01 rolled back); 47 tests, 9/9 kept features verified, traceability 5/5; `validate_project.py` valid |

**What the end-to-end run found.** 13 defects that every per-tool test had missed, all fixed with tests
(full list in `benchmarks/e2e/README.md`): three Python model-extraction gaps (Flask-SQLAlchemy table names,
SQLAlchemy Core tables, SQLAlchemy 2 `Mapped[...]`), a Python 3.8 annotation gap, five false open redirects,
a matrix that reported 42 conflicts of which 30 could not reach the merged app, four repro.py defects, an
approval fingerprint that made the documented order of work look like a changed selection, a patch scope that
did not show where files land (the engine's own example wrote `app/app/x.py`), a feature-test mapping that had
to be written twice, and an evidence check on the wrong name. It also found operator mistakes, recorded with
their corrections: the merge plan written one phase late, and a `cp -r` of a symlinked benchmark clone that led
me to delete that clone's `.git` folder and, earlier, to write into the pinned Express clone. Both clones were
restored and checked clean; neither is user data.

**Found by the package smoke test.** Recording an analysis whose input lies outside the working folder and
checking it straight away reported "differs": the input's placeholder contained its own path and was rewritten
a second time. Placeholders no longer contain paths, entries record the normalisation method, and older
entries are reported as tool-changed instead of being compared (test added).

**Held-out checks this round.** Held out at first contact: the Django and Gin RealWorld models (3.1 extractor:
0 of 79 columns at the exact table and column name), and the Flaskr + Microblog pair (13 defects). After the
fixes the column references score 79 of 79, which is not a held-out figure.

**Performance**, same 32,002-file corpus as 3.1 (`/usr/local/lib/python3.13`): cold scan 121 s / 588 MB
(3.1 on the same machine today: 125 s / 583 MB); warm 12.4 s; intel.json 135.7 MB in both. On Django
(7,028 files, `9425a85`) 3.2 finds 2,803 persistent models against 3.1's 2,295 at the same time and memory.

**Test counts.** 425 tests (373 in 3.1) pass on Python 3.13.18 and 3.8.20 (3.8: two skipped, one because
Flask is not installed for it); ruff, mypy and vermin clean; engine benchmark 19/19; real-world 11/11 targets.

## Update: 3.1.0 (same day)

3.1.0 works through the weaknesses this report listed for 3.0.0. Each was
tested against real tools or real code, which surfaced 24 problems, all
fixed: 13 defects in existing logic (lockfile readers 2, Python-version AST
differences 3, Go tokenizer and route handling 3, Java generic return types,
Django route normalisation, two false-positive classes, optional auth from
dependencies) and 11 framework conventions that were not modelled (Pipfile and
pnpm edges, DRF class views / routers / permissions, Gin groups through
functions, NestJS prefix and middleware, Spring Security rules, FastAPI
optional dependencies, settings-default prefixes).

| 3.0.0 weakness | what was done | result |
| --- | --- | --- |
| six lockfile readers never exercised | lockfiles generated by yarn 1.22.22, pnpm 9.12.0, cargo 1.97, pipenv and pdm kept as fixtures | 4 defects fixed (pdm names, Cargo root crate, Pipfile direct deps, pnpm edges); go.mod `// indirect` tested only with a hand-written file (the Go module proxy is blocked here) |
| tsc, mypy, go in `verify_build.py` never run | one clean and one broken project per tool | all three pass clean code and fail broken code |
| no real Python 3.8 run | CPython 3.8.20 via uv | 3 defects fixed (two AST differences on 3.8; `os.environ["X"]` missed on 3.9+); 373 tests and 19/19 scenarios pass on 3.8 and 3.13 |
| only two held-out repositories | round 2: five RealWorld implementations (Django REST framework, Gin, Spring Boot, NestJS, FastAPI) scored against the RealWorld OpenAPI spec, read with PyYAML, not the tool | first run **0 of 95** exact paths (54 of 95 ignoring the `/api` prefix); after the fixes 94/94 plus 6 real extra routes, 0 false positives, auth correct on all |
| a 2,074-line extractor module | split into seven modules; `intel_lang.py` re-exports every name | scan and audit output identical on 14 targets before and after |

Held-out first runs, both rounds: **34 of 148 exact route paths**. That is the
honest measure on unseen code. Route *discovery* was much better than path
accuracy: the misses were mostly framework conventions for prefixes,
middleware and generated routes.

Checked in round 2, and recorded in `realworld.py`: the Spring
implementation serves the API without `/api` (no context path is set), so it
is scored against the spec paths without that prefix. The Django
implementation has no `DELETE /api/articles/{slug}` (its `ArticleViewSet` has
no destroy action). Six routes beyond the spec exist in the code, each checked
(Django admin, `PATCH /api/user`, two NestJS routes, Gin `GET /api/ping`).
Ten reported extras were real false positives (PATCH assumed for ViewSets;
routes registered in test files) and were fixed.

## 1. Upgrade summary

2.2 checked Claude's *descriptions* of source apps very rigorously, but no
script read the code itself, nothing turned analysis into controlled changes,
and only tests (not builds) were verified. 3.0 adds ten scripts that close
those gaps, wires them into the phase gates for new workspaces (format 5),
and keeps every 2.2 behaviour.

| need | what 3.0 does | script |
| --- | --- | --- |
| read the source, not just its description | routes with real prefixes and auth, tables and models, symbols and public API, frameworks, auth, env vars, services, deployment, architecture patterns, duplicate code, docs-vs-code drift, all with file:line; a parse cache | `code_intel.py`, `intel_lang.py` |
| dependencies as a graph | direct, indirect (eleven lockfile readers), optional, shared, conflicting, missing, transitive-only, unlocked, import cycles, runtimes, services; JSON, DOT, Mermaid | `dep_graph.py` |
| systematic compatibility | twelve dimensions; per conflict what / where / why / severity / solutions / modifications / verification; verdict incl. INCOMPATIBLE and INSUFFICIENT_EVIDENCE; risk score | `compat_matrix.py` |
| conflict resolution | ranked strategies (risk, effort, reversibility, data loss), safest option, "not integrable" | `resolve_conflicts.py` |
| evidence registry | claims whose status is computed from source-code, documentation, execution and inference evidence; fabricated evidence refused | `evidence_registry.py` |
| traceability | feature → source → change → test → result, with gaps | `traceability.py` |
| patch management | change plans, diffs, regression surface, validation, approval bound to the plan fingerprint, backups, restore on failure, rollback, hash-chained history | `patches.py` |
| automated verification | syntax, imports, dependencies, configuration, security, test freshness; external linters / compilers under approval | `verify_build.py` |
| security analysis | code weaknesses, confirmed vs potential | `security_audit.py` |

## 2. Before and after

| | 2.2.0 | 3.0.0 |
| --- | --- | --- |
| scripts | 15 | 25 |
| facts about a source | written by Claude in source.json | also read from code with file:line (Python parsed; SQL DDL parsed; JS/TS/Go/Java lexical) |
| compatibility input | source reports | source reports + code facts + dependency graph + security audit + invariants |
| compatibility output | conflicts with solutions | + 12-dimension matrix, verdict, risk score, where/why/verification, ranked strategies |
| evidence locator at line 9999 of a 45-line file | accepted | refused; an edited cited file makes the claim OUTDATED |
| changing the built app | Claude edits files; checkpoints copy the workspace | planned, validated, approved against its fingerprint, backed up, reversible, logged |
| verification after a change | tests (when approved) | + syntax, imports, dependencies, config, security, lint / type check / build under approval; stale test runs demoted |
| security | pre-read scan of sources | + code audit of sources and the built app |
| incremental work | index diff | + per-file parse cache (10.8x faster re-scan, identical output) |
| tests | 322 | 362 (322 unchanged + 40) |
| benchmarks | 16 model-run scenarios, 35 probes | + 19 deterministic engine scenarios, real-repository check |
| workspace formats | 2, 3, 4 | 2, 3, 4 unchanged; 5 with 3.0 gates |

A concrete difference, on the bundled example: the example's two sources both
have a `comments` table, keyed `uuid` in A and `serial` in B
(`sources/taskboard/db/schema.sql:20`, `sources/approvals/db/schema.sql:17`).
2.2's report-based analysis never recorded it; 3.0 raises it as an open
critical conflict (plus the dependent `comments.author_id` type difference),
and in a format-5 workspace the compatibility gate blocks until the user
decides it. Two other code findings (the auth mechanisms and the `users.role`
values) were matched to 2.2's resolved conflicts and inherited those
decisions, with file:line attached.

## 3. File-by-file

See [FILES-CHANGED-3.0.md](FILES-CHANGED-3.0.md): 20 files added, 26 modified,
0 deleted; changes to 2.2 scripts are limited to the format-5 gate, two
approval actions, PEP 735 dependency groups, and lint-only renames.

## 4. Implementation status

### Core weaknesses (A-J)

| | improvement | status | verified by |
| --- | --- | --- | --- |
| A | repository intelligence | IMPLEMENTED AND VERIFIED (Python, SQL, Prisma, OpenAPI parsed; JS/TS, Go, Java/Kotlin lexical; Ruby, PHP, C#, Rust, Swift and others not analysed) | unit tests; 5 real repositories |
| B | dependency analysis and graph | IMPLEMENTED AND VERIFIED (3.1: package-lock, yarn, pnpm, bun, Pipfile, poetry, uv, pdm, Cargo and pip-compile against genuine lockfiles; go.mod `// indirect` against a hand-written file); Java/Rust imports not mapped to artifacts | unit tests; S04-S06; real repositories |
| C | compatibility engine, 12 dimensions | IMPLEMENTED AND VERIFIED (performance dimension is heuristic) | unit tests; S01-S03, S07-S12 |
| D | evidence registry | IMPLEMENTED AND VERIFIED | unit tests (every status, every refusal); S13, S14 |
| E | traceability | IMPLEMENTED AND VERIFIED | unit tests; S15; example workspace (8/8 verified) |
| F | patch management | IMPLEMENTED AND VERIFIED | unit tests incl. injected write failure and history tampering; S19 |
| G | automated verification | IMPLEMENTED AND VERIFIED (3.1: tsc, mypy and go build each tested on a clean and a broken project) | unit tests; S17, S18 |
| H | security analysis | IMPLEMENTED AND VERIFIED (pattern/ast based) | unit tests incl. real-world false-positive regressions; bandit cross-check |
| I | conflict resolution | IMPLEMENTED AND VERIFIED | unit tests; S03 (not integrable) |
| J | research efficiency | IMPLEMENTED AND VERIFIED (cache, structured intermediate reports, reuse via intel.json) | cold/warm comparison below |

### Advanced capabilities (phase 3)

| capability | status | note |
| --- | --- | --- |
| multi-repository analysis | IMPLEMENTED AND VERIFIED | `code_intel.py compare`, matrix for N sources (S11: three) |
| cross-language compatibility | IMPLEMENTED AND VERIFIED | shared endpoints across Python and Node (S09, S12) |
| architecture comparison | IMPLEMENTED AND VERIFIED | fingerprints and differences (S09) |
| database migration planning | IMPLEMENTED AND VERIFIED (3.2) | `plan_migration.py`: reversible plans verified on throw-away SQLite with mutation tests; SQLite dialect; generated rows, not the user's data; running against real data stays an approved, manual step |
| API contract comparison | IMPLEMENTED AND VERIFIED | methods, paths, auth, required request fields from OpenAPI (S07) |
| feature duplication detection | IMPLEMENTED AND VERIFIED | exact and near clones across sources, duplicate routes and tables |
| dependency graph visualisation | IMPLEMENTED AND VERIFIED | Mermaid (rendered with mmdc during development) and DOT |
| automated regression-test generation | IMPLEMENTED AND VERIFIED for route surface and auth boundary (3.2) | `gen_tests.py`, validated by mutation on three real apps (10/10 caught, 3/3 controls pass); labelled as characterization tests; behaviour tests are still written per feature |
| integration risk scoring | IMPLEMENTED AND VERIFIED | documented heuristic, bounded 0-100 |
| rollback and change history | IMPLEMENTED AND VERIFIED | byte-identical restore, refusal over later edits, tamper detection |
| reproducible analysis reports | IMPLEMENTED AND VERIFIED (3.2) | `repro.py run` / `check`: 18 analyses on six repositories identical under three hash seeds; negative controls detected |
| independent validation of plans | PARTIALLY IMPLEMENTED | `patches.py validate` and `plan_migration.py --verify` check plans mechanically; no independent reviewer agent |

## 5. Testing report

| command | result |
| --- | --- |
| `python3 -m unittest discover -s tests` | Ran 362 tests, OK (40 s) |
| `python3 tools/release_check.py --clean --probes --lint --bench` | every check PASS: versions 3.0.0, 25 scripts run from an unrelated folder, 35 of 35 probes defended, ruff clean, vermin: scripts need Python 3.7+ (3.8 target met), bench 19/19 |
| `mypy --ignore-missing-imports feature-mixer/scripts` | no issues in 26 files |
| `python3 benchmarks/engine/run_engine_bench.py` | 19/19 scenarios; 44 true positives, 0 false positives, 0 false negatives, 13 true negatives; two runs identical |
| `python3 benchmarks/engine/realworld.py --repos ...` | 6 targets in 5 repositories: routes 103/103, 0 extra; auth status 103/103; table keys as expected; non-literal prefix flagged on 23/23 FastAPI routes |

**Engine benchmark first run**: 16 of 19. All three failures were mistakes in
the benchmark, not the tools (S10: expected line numbers I had counted by
hand were off by one or two; S18/S19: the harness passed a relative folder to
approvals). After fixing those, S19 failed once more because the "wrong"
implementation used in the fixture (`a * b`) gives the right answer for
2 + 2. These were fixed in the benchmark; no tool changed.

**Real repositories.** Ground truth was written by reading the code at pinned
commits (listed in `realworld.py`). Three repositories (Flask tutorial, two
Express examples, FastAPI full-stack template) were used *during*
development and exposed 12 defects that were fixed: middleware named
`requireSession` and `restrict` not recognised as auth; a hook that only loads
the user taken as enforcing auth (false "required" on public routes); SQLModel
`table=True` models missed; FastAPI `current_user` dependencies missed; CSS
class strings such as `"select-none"` read as SQL; a non-literal prefix
silently dropped; a router resolved to the wrong `utils.py`; packages that
arrive through Flask / FastAPI reported as missing; folder-level loops called
import cycles; `bun.lock` not read; asset imports taken for packages. Their
scores are therefore not a held-out measure.

Two repositories (microblog, node-express-realworld-example-app) were held
out until the extractor was finished. Their reference was computed by a
different method (a text scan written for them). **First run, before any fix:
all 54 routes found, but only 18 of 54 with the exact path** (blueprints
imported under aliases and defined in another file; routers mounted through
chained `Router().use(...)`), auth correct on the 18 comparable routes. After
adding a cross-file mount graph: 35/35 and 20/20 (the reference had missed a
real `GET /` in `src/main.ts`), auth 55/55 including `auth.optional` read as
not required. The first-run figure is the honest held-out number.

**Security audit, checked against real code.** On the five repositories the
audit reports 11 confirmed findings, each checked by reading the code and each
genuine: the Flask tutorial's `SECRET_KEY="dev"`, five literal session
secrets and one literal password in the Express examples, and fallback secrets in microblog
(`os.environ.get('SECRET_KEY') or '...'`) and the Node app (`process.env.JWT_SECRET
|| 'superSecret'`, three places). On a 32,002-file corpus that is not a web app
(the installed Python 3.13 and its packages) the first version reported 50
confirmed findings; reading them showed false positives (positional
`SafeLoader`, `verify=False` on non-HTTP functions, `pad_token = "[PAD]"`,
minified bundles, an internal `DEBUG = True`, local `argv` / environment input
treated as remote). After fixing them it reports 0 confirmed and 264
potential. One fix over-corrected (phrase secrets such as `'keyboard cat'`
were lost) and was caught by re-running on the Express examples. Every one of
these cases now has a regression test. Cross-check with bandit 1.9.4: on the
Flask tutorial both tools report the same single finding at the same line; on
the FastAPI backend bandit reports only `assert` usage (B101), which the audit
deliberately does not flag.

**Not run**: Windows and macOS; an actual Python 3.8 interpreter (compatibility
was checked statically with vermin); `tsc`, `mypy` and `go` inside
`verify_build.py`; model-driven runs of the full 3.0 workflow (the 2.2
model-run benchmarks were not re-run).

## 6. Security report

**Confirmed issues in Feature Mixer**: none found. Checked: paths in change
plans and evidence (absolute, `..`, `.git`, symbolic links, mixer/, source
folders) are refused (tests); a hostile repository (scenario S16) with
symbolic links out of the tree, AI-directed text and planted `json.py` /
`ast.py` modules is scanned without following links, without importing the
planted modules (a canary file is never created) and with the command
injection and instruction text reported. The new scripts never execute or
import anything from a source.

**Potential risks and mitigations**

| risk | mitigation |
| --- | --- |
| external tools run by `verify_build.py` can execute project-configured plugins (for example mypy plugins) or compiler directives (cgo) | they run only under a `run-checks` approval for the exact command list, only on the built app, ruff runs `--isolated`, Go with `GOPROXY=off` |
| approval and evidence records are files the agent could write | unchanged from 2.2 (see SECURITY.md): the scripts enforce scope, fingerprints, expiry, use limits and logging; consent itself remains a rule |
| claim fingerprints are not signed | an edit makes claims OUTDATED; a consistent rewrite of files and registry is not detectable (same limit as 2.2's ledger without a key) |
| security audit false negatives (taint across functions, dynamic code, JS beyond lines and tokens) | "confirmed" and "potential" are labelled; known dependency vulnerabilities need an audit tool's JSON; a clean audit is reported as "nothing found", never "safe" |
| a merge importing weak code | confirmed high or critical findings in sources become `security` conflicts in the matrix and block `verify_build.py` for the app |

## 7. Performance report

| workload | 2.2 | 3.0 |
| --- | --- | --- |
| 32,002 files, 10,955 code files, 236,097 symbols (Python 3.13 installation) | `index_repo.py` 76.5 s, 393 MB peak | `code_intel.py` cold 126.1 s, 570 MB; warm (cache) 11.6 s, 581 MB; same output |
| same corpus, 3.1 | | `code_intel.py` cold 130.5 s, 583 MB; warm 12.7 s, 604 MB; intel.json 136 MB (about 3% slower than 3.0 for the added conventions) |
| same corpus, security audit | n/a | 64.3 s, 133 MB |
| FastAPI template (246 files) | | `code_intel.py` 0.26 s cold, 0.10 s warm; `dep_graph.py` with three repositories 0.11 s |
| 19-scenario engine benchmark | | 2.1 s |
| full test suite | 35 s (322 tests) | 40 s (362 tests) |

Output size is the main cost: the large scan wrote a 132 MB intel.json (an
84 MB cache). For monorepos, scan per package. Research cost in model tool
calls was not measured: the tools replace file-by-file reading for routes,
models, dependencies and auth, but no model-run comparison was made.

### 3.1 test figures

| command | result |
| --- | --- |
| `python3 -m unittest discover -s tests` (3.13.18 and 3.8.20) | Ran 373 tests, OK on both (one 2.2 test skips on 3.8: it needs 3.10 to list standard modules) |
| `python3 benchmarks/engine/run_engine_bench.py` (3.13 and 3.8) | 19/19 on both |
| `python3 benchmarks/engine/realworld.py --repos ...` | 11 targets in 10 repositories: routes 202/202, 0 false positives, auth 202/202 (required vs not); held-out first runs 34/148 |
| `ruff check .`, `mypy`, `vermin -t=3.8-` | clean; 33 files type-checked |
| `release_check.py --clean --probes --lint --bench` | all PASS, 35/35 probes |

## 8. Remaining limitations

- JS/TS, Go and Java/Kotlin are read lexically; a TypeScript-compiler or
  tree-sitter backend would make them semantic. Several languages are not
  analysed at all.
- Real-repository validation: 10 repositories, all now used for fixes. The
  held-out first runs (34 of 148 exact paths) show that unseen framework
  conventions are still the main failure; every new framework needs its
  conventions added and a fresh held-out check.
- Auth is graded as required vs not; "optional" is reported but not graded.
- The engine benchmark and its expectations were written by the same author
  as the tools.
- Authenticity of approvals and claims still rests on the agent following the
  rules (no signatures).
- Generated tests cover route surface and auth boundary only; migrations are
  verified on generated rows and run on real data only by the user; no visual
  comparison, no independent reviewer agent.
- One end-to-end run (two Flask apps), done by the author with approvals given
  by the operator; other stacks have per-tool benchmarks only.
- Windows and macOS are untested. go.mod indirect markers were not produced by
  real tooling here.

## 9. Release readiness

- **Analysis (code intelligence, dependency graph, matrix, security audit,
  evidence, traceability)**: suitable for **practical use** on real projects,
  as decision support reviewed by a person. Lexical languages and unseen
  frameworks call for spot checks.
- **Change control and verification (patches, verify_build)**: suitable for
  **practical use**; failure handling is tested, including injected write
  failures.
- **End-to-end building of merged apps**: **experimental, with one complete
  run**. 3.2 took two real Flask apps through every gate into a working, tested
  app; the build is still the agent's work, and the run was not independently
  graded.
- **Production use as a security gate or at large-monorepo scale**: **not
  ready**. Passing unit tests and these benchmarks do not establish real-world
  integration reliability.

## 10. Rating

Strict 10-point scale. Documented-only features get no credit; verified
behaviour on self-authored fixtures counts for less than real-repository
evidence; held-out first runs count for more than post-fix scores.

| category | weight | 2.2.0 | 3.0.0 | 3.1.0 | 3.2.0 | why 3.2 is not higher |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Architecture and design | 10% | 7.5 | 8.0 | 8.5 | 8.5 | unchanged; conventions are still hand-maintained tables |
| Repository intelligence | 10% | 4.0 | 7.5 | 8.0 | 8.0 | model extraction much wider, but the e2e run still found three Python model gaps on first contact; JS/TS, Go and Java are lexical |
| Compatibility analysis | 12% | 5.5 | 7.5 | 7.5 | 8.0 | verified migration plans; 30 irrelevant conflicts now set aside with reasons; measured on one real pair |
| Dependency analysis | 8% | 6.0 | 8.0 | 8.5 | 8.5 | unchanged in 3.2 |
| Evidence and traceability | 12% | 5.0 | 8.0 | 8.0 | 8.5 | reproducible reports and a complete traceability chain on a real run; approvals are still unsigned |
| Implementation capability | 12% | 3.5 | 7.0 | 7.0 | 7.5 | a real app built through change plans with a real rollback, generated regression tests, migrations planned; one run, built by the agent |
| Testing and validation | 12% | 7.0 | 8.0 | 8.5 | 8.5 | mutation-validated test generation and an e2e run, but both by the author; no independent grader; Windows and macOS untested |
| Security and reliability | 10% | 7.0 | 7.5 | 7.5 | 7.5 | fewer false positives, safer patch scopes; still pattern-based; the harness mistakes show how easily a symlink misleads |
| Performance and efficiency | 6% | 5.0 | 7.0 | 7.0 | 7.0 | re-measured: unchanged on the same corpus |
| Documentation and maintainability | 8% | 7.5 | 8.0 | 8.0 | 8.0 | docs follow the code, including the fixed engine example; many documents |

**Weighted calculation**

- 2.2.0: 0.75 + 0.40 + 0.66 + 0.48 + 0.60 + 0.42 + 0.84 + 0.70 + 0.30 + 0.60 = **6.15 / 10**
- 3.0.0: 0.80 + 0.75 + 0.90 + 0.64 + 0.96 + 0.84 + 0.96 + 0.75 + 0.42 + 0.64 = **7.66 / 10**
- 3.1.0: 0.10×8.5 + 0.10×8.0 + 0.12×7.5 + 0.08×8.5 + 0.12×8.0 + 0.12×7.0 + 0.12×8.5 +
  0.10×7.5 + 0.06×7.0 + 0.08×8.0 = 0.85 + 0.80 + 0.90 + 0.68 + 0.96 + 0.84 + 1.02 +
  0.75 + 0.42 + 0.64 = **7.86 / 10**
- 3.2.0: 0.10×8.5 + 0.10×8.0 + 0.12×8.0 + 0.08×8.5 + 0.12×8.5 + 0.12×7.5 + 0.12×8.5 +
  0.10×7.5 + 0.06×7.0 + 0.08×8.0 = 0.85 + 0.80 + 0.96 + 0.68 + 1.02 + 0.90 + 1.02 +
  0.75 + 0.42 + 0.64 = **8.04 / 10**

**Strongest capabilities**

1. Evidence integrity end to end: statuses are computed, fabricated evidence
   is refused, stale evidence is demoted, and every change is bound to an
   approval of its exact fingerprint and is reversible byte for byte.
2. Code-grounded compatibility: conflicts come from the code with file:line,
   corroborate reasoned ones, and the verdict refuses to call unexamined
   dimensions compatible (it found a key-type conflict 2.2 missed).
3. Verification honesty: nothing is reported as passed unless it executed and
   passed for the current code; missing tools, refused approvals and stale
   test runs are named as such. Each claim in this report was checked the
   same way, including the unflattering held-out numbers.

**Remaining weaknesses**

1. Coverage of unseen frameworks: held-out first runs found the correct path
   for 34 of 148 routes. Discovery is good; prefixes, middleware and generated
   routes depend on conventions that must be added per framework.
2. Independent validation: fixtures are self-authored; the real corpus is 10
   repositories, all now used for fixes; the workflow has not been run end to
   end by a model under an independent grader; Windows and macOS untested.
3. Scale: about 580 MB and a 136 MB report for 32,000 files.

**Verdict.** 3.1 is a code-grounded analysis and change-control tool (7.9)
whose claims trace to files, lines, approvals and test runs, and which now
runs on the oldest supported Python. It does not reach 9.5. That would need
semantic parsers for JS/TS, Go and Java, convention coverage measured on a
much larger held-out corpus, independent end-to-end evaluation, and other
platforms.

**Verdict for 3.2.** 8.0. The three capabilities that were missing or partial now exist and each was
checked against evidence it did not produce, and the workflow has run end to end on real code, which found
13 defects the unit tests could not. It is still not 9.5: one end-to-end run on one stack, done and graded by
the author; lexical parsing for three language families; conventions that each unseen framework must add; no
Windows or macOS run; approvals that rest on the agent following the rules.

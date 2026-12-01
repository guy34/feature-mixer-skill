# End-to-end run: Flaskr + Microblog -> BlogMix (3.2)

One full format-5 run of Feature Mixer on two real open-source apps, through every phase and every gate,
done to find what breaks when the tools are used together rather than one at a time.

| | |
| --- | --- |
| Source A | Flaskr, `pallets/flask` `examples/tutorial` at `49943b5a94413a530761350f04e896f76e8d620e` (BSD-3-Clause) |
| Source B | Microblog, `miguelgrinberg/microblog` at `a975ef64864354867c88e0ed3a17ba7d17dca752` (MIT), slice: following and the feed |
| Result | `blogmix/app`: accounts and posts adapted from A, follows and a feed rebuilt from B |
| Workspace | `blogmix/mixer` (checkpoints and caches left out; the sources are not included: fetch them at the commits above into `sources/flaskr` and `sources/microblog` next to `mixer/`) |
| How the reports were written | `operator/`: the scripts the operator used to write source reports, design documents and log rows |

**Approvals in this run were given by the test operator, standing in for a user.** They test the mechanism
(every action was requested, granted for its exact scope and recorded), not a real user's choices.

## What ran

| phase | tools | outcome |
| --- | --- | --- |
| recon | check_environment, scan_source, index_repo, code_intel, security_audit, code_intel compare, dep_graph | A complete, B partial (slice); no high findings; confirmed medium: literal SECRET_KEY (A), literal SECRET_KEY fallback (B) |
| extraction | feature-menu.csv, validate_feature_menu | 11 features with evidence |
| selection | approve-phase | 9 kept, 1 deferred, 1 dropped |
| compatibility | check_compatibility, compat_matrix, resolve_conflicts | 42 conflicts at first, 12 after three tool fixes (30 listed as not applicable, each with a reason); 12 decided; COMPATIBLE, risk 1.5 |
| architecture | merge plan, PRD, architecture, migration plan, plan_migration (2 imports, both verified on throw-away SQLite) | approved |
| implementation | patches.py (P01-P06; P01 rolled back), run_tests, verify_tests, verify_build (ruff, bandit under approval), gen_tests | 47 tests pass (20 behaviour, 26 generated route tests, 1 journey); build verification passed |
| integration | evidence_registry, traceability, validate_project | 9 of 9 kept features verified; traceability 5 of 5 verified, no gaps; whole project valid |

`repro.py check --manifest blogmix/mixer/repro.json`: 18 of 18 recorded analyses reproduced identically with
the scripts as they were at the end of the run. Scripts changed afterwards (the 3.8 annotation fix, the 3.2.0
version bump), so with the released scripts `check` reports these entries as tool-changed, which is what it
should say; `repro.py run` records them again (with the sources at the commits above).

## Defects the run found, all fixed in 3.2 with tests

| where | defect | effect before the fix |
| --- | --- | --- |
| code_intel (Python) | Flask-SQLAlchemy default table names not derived | Microblog's models had no table |
| code_intel (Python) | SQLAlchemy Core `sa.Table(...)` not read | the `followers` table, the heart of the merged feature, was invisible |
| code_intel (Python) | SQLAlchemy 2 `Mapped[...]` annotations ignored for type and nullability | `username` read as optional, `id` type unknown: two false conflicts |
| code_intel (Python 3.8) | `X \| None` annotations lost by the 3.8 fallback | nullable columns read as NOT NULL on 3.8 |
| security_audit | `redirect(url_for(...))` and netloc-checked redirects flagged as open redirects | 5 of 6 Microblog findings were false positives |
| compat_matrix | a rebuilt source's own import cycles counted as merge conflicts; endpoints no kept feature uses counted; an in-handler check read as an auth conflict; closed sources read from `rights` instead of `access` | 42 open conflicts, 30 of them irrelevant |
| repro.py | ids reused after re-recording; workspace inputs too broad then too narrow; `--write` tools not recordable; output-relative paths and index timestamps not normalised | duplicate ids, false input-changed / differs |
| approvals | listing a feature's tests (as the implementation engine says to) changed the selection fingerprint | every run following the documented order needed a re-approval; fingerprint method 3 |
| patches.py + engine doc | the doc's `--path app/x.py` with `--target app` wrote `app/app/x.py`, and the approval scope did not show where files land | the approved scope did not match the files written; scope now shows real paths, stage warns |
| run_tests.py | tests listed per feature in merge-plan.json were not used to tag tests | the feature-to-test mapping had to be written twice |
| evidence_registry | entity evidence checked the derived table name instead of the class name | 4 claims refused |
| plan_migration | no way to fill a required column from an expression | Microblog posts (no title) could not be imported into Flaskr's post table |
| project schema | fingerprint method 3 not allowed | validator error |

## Operator mistakes during the run, and how they were corrected

- The merge plan was written in the architecture phase; the engine places it at the end of selection. The
  validator refused the old approval; selection was approved again and the change logged.
- The first change plan (P01) used `--path app/...`; its files landed in `app/app/`. It was rolled back under its
  own approval (all 18 files restored and checked) and redone as P02. This led to the patches.py fix above.
- While setting up, `cp -r` of a symlinked checkout made `sources/microblog` a link to the pinned benchmark clone,
  and removing `sources/microblog/.git` deleted that clone's `.git` folder. The clone was restored from GitHub at the
  pinned commit and its working tree compared identical. An earlier test harness had written three folders and
  `node_modules` into the pinned Express clone the same way; they were removed (`git clean`, after listing them).
  Neither clone is user data; every pinned clone was checked clean afterwards.
- Draft code was run locally during development before each change plan; those runs are not evidence. Only the
  runs recorded by `run_tests.py` under an approval count, and only after `verify_tests.py` confirmed them.

## Limits

- One run, by the tool's author, on two Python/Flask apps; other stacks were covered by the benchmarks, not by an
  end-to-end run.
- `verify_build` warns that `BLOGMIX_SECRET_KEY` is undocumented: it reads only `.env.example`, not the README.
- 12 evidence claims are PARTIALLY_VERIFIED by design: their evidence is a file and line without a symbol to check.

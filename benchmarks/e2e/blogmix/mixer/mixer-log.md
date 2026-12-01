# Mixer log

Project: BlogMix · Mode: full · Selection: manual · Sources: A Flaskr, B Microblog

The decision history and integration log for this run (an end-to-end test of Feature Mixer 3.2: every
approval below is given by the test operator standing in for a user). Rows are added at the end of each
table and never rewritten.

## Decisions and approvals

| Date | Phase | Decision | Why | Approved by |
| --- | --- | --- | --- | --- |
| 2026-11-10 | recon | Fixed tool defects before writing the reports: Flask-SQLAlchemy table names, SQLAlchemy Core followers table, 5 false open-redirect findings | found by reading the code the tools summarised | e2e operator |
| 2026-11-10 | selection | keep M01-M09, defer M10, drop M11 | M11 duplicates M03; profiles are not part of this build | e2e operator (stands in for the user) |
| 2026-11-10 | compatibility | D01 one auth mechanism (A's session cookie); D02 / public, feed at /feed; D03 one user table (A's); D04 one post table (A's), B timestamp->created, user_id->author_id; D05 raw sqlite3 kept; D06 declare click and werkzeug directly | 12 open conflicts from compat_matrix, each decided in compat/resolutions.json | e2e operator (stands in for the user) |
| 2026-11-10 | selection | Merge plan (U01-U05) written after the selection approval; the engine puts it at the end of selection. Menu unchanged; selection approved again with the merge plan | the validator refused the old approval because it did not cover merge-plan.json (operator's order was wrong) | e2e operator (stands in for the user) |
| 2026-11-10 | compatibility | migration:user approved (B's email, about_me, last_seen archived, not deleted; import optional and not run); compatibility approved again | the architecture drops B's profile fields, which made migration:user destructive | e2e operator (stands in for the user) |
| 2026-11-10 | selection | Selection approval recorded again with fingerprint method 3; no pick or merge-plan decision changed | 3.2 fix: listing each feature's tests (implementation) no longer counts as a selection change; the old method-2 approval read it as one | e2e operator (stands in for the user) |
| 2026-11-10 | implementation | run_tests.py reads the tests listed per unified feature in merge-plan.json when a test has no tags; fingerprint method 3 | found by this run: the documented order (tests listed at implementation) broke the selection approval, and the feature-test mapping had to be written twice | e2e operator |

## Integration log

| Date | Phase / slice | What ran | Result | Checkpoint |
| --- | --- | --- | --- | --- |
| 2026-11-10 | recon | capabilities; scan_source, index_repo, code_intel, security_audit on A and B; code_intel compare; dep_graph (10 runs in mixer/repro.json) | A complete, B partial (slice: following); no high findings; confirmed medium: literal SECRET_KEY (A flaskr/__init__.py:11), SECRET_KEY literal fallback (B config.py:9); repro check 10 identical | CP1 |
| 2026-11-10 | extraction | feature-menu.csv: 11 rows from A-F01..F06 and B-F01..F05 | validate_feature_menu: 11 features; extraction valid | CP2 |
| 2026-11-10 | selection | validate_feature_menu --show; approvals.py approve-phase selection | 9 keep, 1 later, 1 drop; approved with fingerprint | CP3 |
| 2026-11-10 | compatibility | check_compatibility, compat_matrix, resolve_conflicts (repro R011-R013) | 42 conflicts first; 3 tool defects fixed (30 not applicable, with reasons); 12 decided; verdict COMPATIBLE, risk 1.5 | CP4 |
| 2026-11-10 | architecture | merge-plan U01-U05, prd.md, architecture.md/.json, migration-plan.md; plan_migration 0001_user and 0002_post (repro R014, R015) | both imports verified on throw-away SQLite (1 user without a password hash quarantined; post titles computed from the body); architecture valid and approved | CP5 |
| 2026-11-10 | implementation V1 | P01 applied, then rolled back (A03): its files landed in app/app/ because --path repeated the target folder; patches.py now shows real locations and warns. P02 applied (A04); run_tests.py (A02) | P01 rollback: 18 files restored and checked; P02 18 files; tests 10 passed, verdict passed |  |
| 2026-11-10 | implementation V2 | P03 (A05): social.py, follows table, 0001_follows up/down, feed and follow buttons; P04 (A06): gen_tests.py route tests; P05 (A08): README; run_tests.py (A02, A09); verify_tests; verify_build (A07: ruff, bandit) | tests 46 passed (20 behaviour, 26 generated), 9 of 9 kept features verified; verify_build overall passed (configuration warning: BLOGMIX_SECRET_KEY documented in README, the check reads only .env.example) | CP6 |
| 2026-11-10 | integration | P06 journey test (A10); run_tests (A09) 47 passed; verify_tests; verify_build passed; evidence_registry import + verify; traceability; security_audit of app; repro.py check | 9/9 kept features verified, traceability 5/5 verified, 0 gaps; claims VERIFIED 59, PARTIALLY_VERIFIED 12 (location-only evidence); app audit: 0 confirmed findings | CP7 |

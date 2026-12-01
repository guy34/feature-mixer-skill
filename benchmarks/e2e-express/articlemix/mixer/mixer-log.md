# Mixer log

Project: <name> · Mode: full | plan | auto-pick · Sources: A <name>, B <name>

The decision history and integration log for this run. Add a row for every
decision and approval to the first table, and a row for every phase, slice
and run to the second (insert rows at the end of the right table, not at the
end of the file). Never rewrite past rows; add a new one that corrects them.

## Decisions and approvals

| Date | Phase | Decision | Why | Approved by |
| --- | --- | --- | --- | --- |
| 2026-01-01 | selection | Keep M01-M05, drop M06, defer M08 | <reason> | user |
| 2026-11-12 | selection | keep M01-M11; merge plan U01-U04 written with the selection | all of both slices | e2e operator (stands in for the user) |
| 2026-11-12 | compatibility | D01 session cookie; D02 declare express, express-session, node:crypto pbkdf2; D03 secret from the environment; D04 members added by command | 5 conflicts after 2 matrix fixes (TypeScript and JavaScript share a runtime; a rebuilt source's lockfile cycles do not apply) | e2e operator (stands in for the user) |
| 2026-11-12 | compatibility | INSUFFICIENT_EVIDENCE (dependency, A) accepted; compatibility approved again. Recon checkpoint taken late (the operator missed it; the validator warned) | A's manifest is the Express repository's root package.json, outside the copied folder | e2e operator (stands in for the user) |
| 2026-11-12 | architecture | modular monolith, Express + node:sqlite, D01-D06; migration:comment approved (B's Comment.updatedAt not kept); 0001_article import planned and verified, not run | plan_migration flagged that B's authorId points at User, not member | e2e operator (stands in for the user) |

## Integration log

| Date | Phase / slice | What ran | Result | Checkpoint |
| --- | --- | --- | --- | --- |
| 2026-01-01 | recon | Read A (repo @ 3f2a1c9) and B (docs + API spec) | A complete, B partial (2 unknowns) | CP1 |
| 2026-11-12 | recon | scan_source, index_repo, code_intel, security_audit, compare, dep_graph (repro R001-R010) | A complete, B partial (slice: articles, comments); A: 2 confirmed high hardcoded secrets; B: JWT secret fallback (confirmed medium); 2 extractor defects fixed first (SQL ALTER TABLE foreign keys, DROP TABLE across migrations) | CP1 |
| 2026-11-12 | implementation | npm ci in app (A02, install-dependencies) | 75 packages from package-lock.json |  |
| 2026-11-12 | implementation and integration | P01 V1 (A03), P02 V2 (A04), P03 config + README; npm ci (A02); run_tests.py with node --test JUnit (A05); verify_tests; verify_build with node --check (A06); evidence_registry; traceability; security_audit of app | 14 tests pass (incl. a journey test), 11 of 11 kept features verified, traceability 4 of 4; build verification passed; claims VERIFIED 36, PARTIALLY_VERIFIED 11 (report features: location only); 4 more tool defects fixed (node: built-ins, route evidence, re-import, copied foreign keys into another parent) | CP7 |

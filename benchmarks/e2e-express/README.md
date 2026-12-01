# End-to-end run: Express auth example + RealWorld Node -> ArticleMix (3.3, in progress)

The second full format-5 run, on Node/Express: every phase and gate, the merged app built only through change
plans, its tests run under approval and recorded.

| | |
| --- | --- |
| Source A | `expressjs/express` `examples/auth` at `43fca52d28a422c8be48fd489cbd4f2d6152bab6` (MIT): session sign-in, members-only page |
| Source B | `gothinkster/node-express-realworld-example-app` at `30b68e1e881462b2f4164ea09ab4c4f5699c7b0b` (MIT declared in package.json, no licence file), slice: articles and comments |
| Result | `articlemix/app`: an Express JSON API on `node:sqlite` (Prisma's engines cannot be downloaded in this environment) |
| Sources | not included: copy `examples/auth` (plus the repository's LICENSE) to `sources/expressauth` and the RealWorld app to `sources/realworld` next to `mixer/` |

**Approvals were given by the test operator, standing in for a user.**

## Outcome

| phase | outcome |
| --- | --- |
| recon | A complete, B partial (slice); A: two confirmed high hardcoded secrets; B: JWT secret falls back to a literal |
| extraction, selection | 11 features kept; merge plan U01-U04 written with the selection |
| compatibility | 5 real conflicts after two matrix fixes, all decided (D01-D04); INSUFFICIENT_EVIDENCE for A's dependencies accepted with the reason (they are declared in the Express repository's root package.json) |
| architecture | the target schema written as SQL first and scanned, so `plan_migration.py` planned and verified an import of B's articles against it |
| implementation | P01 sessions, P02 articles and comments, P03 configuration; `npm ci` under an install approval; `node --test` JUnit recorded by `run_tests.py`; `verify_build.py` passed (`node --check` under approval) |
| integration | 14 tests pass including a journey test; 11 of 11 kept features verified; traceability 4 of 4; whole project valid |

`repro.py check`: 10 identical, 4 input-changed (workspace files written after those entries ran), 2 tool-changed
(the audit script was fixed during the run); none differs.

## Defects found and fixed (with tests in `tests/test_v33.py`)

| where | defect |
| --- | --- |
| SQL extraction | `ALTER TABLE ... ADD FOREIGN KEY` ignored; tables dropped by a later migration still reported; defaults, renames and NOT NULL changes ignored. DDL is now replayed across migration files in natural order (`V10` after `V2`) with a history per table |
| compat_matrix | JavaScript and TypeScript reported as languages that cannot share a process; a rebuilt source's lockfile cycles counted |
| index_repo / check_dependencies | `require('node:sqlite')` reported as an undeclared package; Node built-in list incomplete |
| evidence_registry | routes with inline handlers could only be location-checked (36 claims); re-import never updated claims the tools now derive differently |
| plan_migration | a foreign key copied into a table with another parent (RealWorld `User` vs `member`) passed silently; now a check |
| security_audit | failed when its output folder did not exist |

## Limits

- Node's JUnit reporter names tests `test.<title>` without their file; two files with the same title would collide.
- `gen_tests.py` has no in-process Express mode; its http mode needs a running server, so it was not used here.
- The Go and Java runs planned with this one were not done (stopped at the user's request).

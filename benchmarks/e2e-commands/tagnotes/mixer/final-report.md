# TagNotes: final report

Project FM-b6cfaf5c73 · generated 2026-11-13T19:28:35+00:00 by `fm.py report final-report` from the workspace files named below. Edit those files, not this one.

## Workflow

| Step | Status | Detail |
| --- | --- | --- |
| reconnaissance | done |  |
| feature-extraction | done |  |
| feature-selection | done |  |
| compatibility-analysis | done |  |
| architecture-design | done |  |
| implementation-plan | done |  |
| implementation | done |  |
| security-audit | done |  |
| verification | done |  |
| final-report | done |  |

## Sources

- A Jotter: sources/jotter
- B Labeller: sources/labeller

## Features

- Selected: A-F001 Add a note, A-F002 List notes, A-F003 Delete a note, B-F001 Label an item, B-F002 Remove a label, B-F003 Find items by label
- Not selected: B-F004 (deferred)

## Implemented functionality

| Unified | Feature | Menu rows | Status |
| --- | --- | --- | --- |
| U01 | Notes | M01, M02, M03 | verified |
| U02 | Labels on notes | M04, M05, M06 | verified |

## Compatibility conflicts

- 2 conflict(s), verdict COMPATIBLE; 0 not applicable; details in `compatibility-report.md`

## Architectural decisions

- D01: Labels reference note ids with a foreign key, ON DELETE CASCADE
- D02: One database file: TAGNOTES_DB, else XDG_DATA_HOME/tagnotes.db
- D03: argparse instead of click; no third-party dependency

## Security

- audit of the built app: 0 confirmed; 0 potential

## Tests

- 11 total, 11 passed, 0 failed, 0 skipped, 0 not executed, 0 unverified, verdict passed (run 20261113T192833394486Z-091e7e, verified by verify_tests.py)

## Evidence

- Claims: 7 PARTIALLY_VERIFIED, 4 VERIFIED (`evidence/claims-status.md`)

## Remaining limitations

- every workflow step is done
- B-F004 Label counts: deferred, not built
- Evidence claims not fully verified: 7 PARTIALLY_VERIFIED (see `evidence/claims-status.md` for why)
- Unknown in B Labeller: Items are free text: nothing checks that an item exists anywhere
- Capability vulnerability audit: partial (audit tools present: npm (they need network; run only with approval))

Labels: verified = a recorded, confirmed test run proves it; partially verified = some of its rows; tested, not verified = tests exist but the run is not confirmed; implemented, untested = code without a test.

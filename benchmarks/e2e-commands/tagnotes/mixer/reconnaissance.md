# TagNotes: reconnaissance

Project FM-b6cfaf5c73 · generated 2026-11-13T19:28:29+00:00 by `fm.py report reconnaissance` from the workspace files named below. Edit those files, not this one.

## A Jotter

- Input: sources/jotter
- Access: own-code · licence: MIT · code reuse: allowed
- What could be inspected: the code in sources/jotter
- Code read by code_intel.py: 8 files, 0 routes, 1 data models; coverage complete
- Languages: markdown (1 files), python (4 files), sql (1 files), toml (1 files)
- Stack (report): Python 3, click 8, sqlite3, SQLite
- Architecture: a click command group over three functions in notes.py and a SQLite file
- Auth: none: a local, single-user tool
- Report coverage: complete; unknowns: none
- Evidence: 6 items (6 observed); full list in `sources/A-jotter/report.md`
- Security (security_audit.py): confirmed 0, potential 0; `sources/A-jotter/security-audit.md`

## B Labeller

- Input: sources/labeller
- Access: own-code · licence: MIT · code reuse: allowed
- What could be inspected: the code in sources/labeller
- Code read by code_intel.py: 8 files, 0 routes, 1 data models; coverage complete
- Languages: markdown (1 files), python (4 files), sql (1 files), toml (1 files)
- Stack (report): Python 3, click 8, sqlite3, SQLite
- Architecture: a click command group over labels.py and a SQLite file
- Auth: none: a local, single-user tool
- Report coverage: complete; unknowns: Items are free text: nothing checks that an item exists anywhere
- Evidence: 8 items (8 observed); full list in `sources/B-labeller/report.md`
- Security (security_audit.py): confirmed 0, potential 0; `sources/B-labeller/security-audit.md`

Confirmed findings are those read from code (basis observed); documented and inferred items are labelled so in each source report. A website gives live behaviour only, never its backend code.

# Demo run: Jotter + Labeller -> TagNotes, using only the commands (3.3)

One small project from start to finish through the ten `/feature-mixer` commands, kept as a benchmark: every
step went through `fm.py begin` and `fm.py complete`, and every gate on the way was met by doing what the
step's engine asks, never by editing a status.

| | |
| --- | --- |
| Source A | Jotter (`tagnotes/sources/jotter`): short notes in SQLite, a click CLI. Written for this demo, MIT |
| Source B | Labeller (`tagnotes/sources/labeller`): labels on free-text items in SQLite, a click CLI. Written for this demo, MIT |
| Result | `tagnotes/app`: TagNotes, notes with labels in one SQLite file, standard library only |
| Workspace | `tagnotes/mixer` (checkpoints and caches left out) |
| Transcript | `commands.md`: every command of the run and the first lines it printed |
| How to run it again | `python3 operator/run.py <copy of tagnotes/> all` (needs `ruff` and `bandit` installed for the build verification) |

**Approvals were given by the demo operator, standing in for a user.** They test the mechanism (each action
requested, granted for its exact scope and recorded), not a real user's choices. The operator also did Claude's
part: the source reports, the menu, the design, the plan and the code (`operator/run.py`, `operator/draft/`).

## What ran

| command | what happened |
| --- | --- |
| (setup) | `fm.py route` read the user's plain words as a whole task; `init`; `source add` twice; adding `./sources/jotter/` again was refused |
| reconnaissance | capabilities; scan, index, `code_intel`, `security_audit` per source; compare; `dep_graph`; rights recorded with `source set`; feature ids from `ids new` (A-F001 ... B-F004); source reports and module summaries |
| feature-extraction | the menu (M01-M07), `ids sync` |
| feature-selection | rules: include five, B-F002 only if B-F001, defer B-F004. A what-if exclusion of B-F001 produced the dependency warning for B-F003 and was undone. Merge plan U01-U02; approved |
| compatibility-analysis | two conflicts: `deployment:env-collision:XDG_DATA_HOME` **confirmed** from code (both sources read it, `db.py:8` / `store.py:8`), `database:workflow:label-item` **hypothetical** (from reasoning: free-text items vs note ids). Both decided; COMPATIBLE |
| architecture-design | modular monolith, standard library only. D01 and D02 cite the conflicts they settle; D03 (argparse, no click) says why it is not from a conflict. Writing the design made the compatibility check find `migration:label` (text item to integer note id): its plan was approved (nothing is imported), and the changed decision file put compatibility back to "waiting for approval" until the user approved it again |
| implementation-plan | the template was refused (placeholders); the filled-in plan (IU001-IU003) waited for approval; `approve-plan` |
| implementation | a patch with no unit and one with an unknown unit were refused; a file outside IU002 (`tagnotes/counts.py`) failed validation and was discarded; P01-P03, one per unit, each applied under its own approval; tests run under approval and verified; `verify_build` passed (ruff and bandit under a `run-checks` approval) |
| security-audit | `code_intel` and `security_audit` on the built app: no findings; the audit carries the app's tree fingerprint |
| verification | evidence registry import and verify; traceability: U01 and U02 verified |
| final-report | every step done; `validate_project.py`: complete and valid |

Result: 11 tests passed in the one recorded run (`verify_tests.py` confirms it), 6 of 6 kept menu rows verified,
both unified features verified, no security findings. Left out: B-F004 label counts (deferred). 7 evidence
claims are PARTIALLY_VERIFIED: their evidence is a file and line without a symbol to check.

## What the run changed in Feature Mixer (all in 3.3.0, with tests in `tests/test_commands.py`)

| where | change |
| --- | --- |
| `fm.py` | `init` and `source set` added, so a run needs no hand edits of `project.json` |
| `fm.py source add` | folders inside the project are keyed by their path from the project folder, so the duplicate check still works after the project is moved |
| `fm.py complete` | only the validator's problems count; its warnings were being reported as reasons the step was not done |
| `fm.py` stale check | the selection's fingerprint is each row's pick, as the approval counts it; editing a row's notes made later steps stale |
| `fm.py status` | `verification` showed as blocked by `security-audit` although `begin verification` allowed it |
| `fm.py` final report | lists deferred features, evidence that is not fully verified, source unknowns and capability limits under "Remaining limitations" |
| `patches.py` | plan files may be written relative to the target (`tagnotes/db.py`) as the template says, or with the target in front |
| `security_audit.py` / `fm.py` | the audit records the app's tree fingerprint, and the security-audit step compares it with the app (it used file times) |

## Limits

- Both sources are small and were written for the demo; the earlier end-to-end runs (`../e2e`, `../e2e-express`)
  are the ones on real open-source code.
- No network was used, so `source fetch` (clone under a `network` approval) is covered by tests only.
- Draft code was run locally during development before each change plan; those runs are not evidence. Only the
  run recorded by `run_tests.py` under approval A05 counts, after `verify_tests.py` confirmed it.

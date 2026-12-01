# Migrating to 3.5

## In short

Nothing to migrate. A 3.4 (format 6) workspace works with 3.5 as it is; format 5 and older workspaces keep
`fm.py migrate` as before. The skill folder is replaced as a whole (plugin update, or copy `feature-mixer/` over
the old one).

## What 3.5 reads and writes in a workspace

| item | when it appears | 3.4 reading it |
| --- | --- | --- |
| `project.json` → `brief`, `audience` | `fm.py init --brief ... --audience ...` | ignored (`audience` already existed) |
| `project.json` → `capabilities` | `fm.py capability begin / complete` | ignored |
| `project.json` → `changes` | `fm.py change --record` | ignored: **an open change is not honoured by 3.4** |
| `project.json` → `stages.<step>.redo` | `fm.py begin <step> --redo` (already in 3.3) | the same |
| `mixer/analysis/comparison-*.json/.md` | `fm.py compare` | ignored; no step fingerprint reads `analysis/` |
| `mixer/fm-log.jsonl` events `comparison`, `change-*`, `capability-*` | the new subcommands | ignored |

`"format"` stays 6. `schemas/project.schema.json` describes the new optional keys; all of them are optional.

## Behaviour that changed

1. **Messages after the first are routed.** In 3.4 anything that was not a step name was "the whole task". In
   3.5 `fm.py ask` first checks whether a message asks for one capability ("compare their auth"), a question
   about results ("show the conflicts"), a change ("switch to SQLite"), status or help. Every 3.4 step command and
   every short name means what it meant (`fm.py route` is unchanged and a test checks every form).
2. **`--mixer` is optional.** Without it, the workspace is `$FEATURE_MIXER_WORKSPACE`, `./mixer`, the current
   folder when it is a workspace, or the nearest parent's `mixer/`; read-only commands also accept a single
   `*/mixer/` one level down. When none exists it is `./mixer`, as in 3.4. Pass `--mixer` in scripts that must
   not depend on the current folder.
3. **A redone earlier step can now complete.** 3.4's phase-order check refused to complete a step reopened with
   `--redo` while later steps were done, so a redo in the middle of the workflow could not finish. 3.5 accepts
   that case only (the earlier phase in progress with its step record marked `redo`); the later steps are stale
   and refused by `fm.py begin` until the redone step is done and approved again.
4. **Open change requests make steps stale.** Only when you record one. Close it by completing its step again, or
   withdraw it with `fm.py change --cancel CH01`.

## Rolling back to 3.4

Copy the 3.4 skill folder back. The workspace keeps working; first complete or cancel any open change request
(`fm.py change --list`), because 3.4 does not see them and would let later steps run on the decision you meant to
change. Comparisons in `mixer/analysis/` can be deleted or left.

## Check after upgrading

```bash
python3 feature-mixer/scripts/fm.py --mixer mixer/ status       # the same as before the upgrade
python3 feature-mixer/scripts/fm.py --mixer mixer/ resume       # the brief (if recorded), sources, steps
python3 feature-mixer/scripts/fm.py --mixer mixer/ ask -- "what's next?"
python3 feature-mixer/scripts/validate_project.py mixer/
```

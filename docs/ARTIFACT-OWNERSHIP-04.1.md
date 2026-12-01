# Improvement 04.1: artifact ownership and provenance (3.7.1)

Several logical artifacts share physical files. 3.7.0 handled ownership one whole file at a time, so it could not
tell whose part of a shared file a run changed. This document says what was wrong, what changed and what is
guaranteed. Everything under "Measured" was run.

## 1. What was found (run on 3.7.0, copies of the demo workspace)

The registry has three files that more than one logical artifact claims, and three that other steps' tools
rewrite:

| file | claimed by | rewritten by (documented) |
| --- | --- | --- |
| `feature-menu.csv` | feature-menu (feature-classification), selection (feature-selection) | |
| `sources/*/source.json` | source-reports (source-reconnaissance), feature-inventory (feature-extraction) | reconnaissance writes the feature list first (engines/reconnaissance.md, 4) |
| `merge-plan.json` | merge-plan (feature-selection) | the compatibility analysis writes each unified feature's `compatibility`, the verification its `validation` and `tests` (template, engines/feature-intelligence.md) |
| `test-verification.json` | verified-tests | `verify_tests.py` during the build and the audit |
| `traceability.json` | verified-tests | `traceability.py` in the final report |
| `feature-ids.json` | feature-inventory | `fm.py ids new` during reconnaissance |

Executed before any change:

| case | 3.7.0 |
| --- | --- |
| a selection run rewrites a classification column (`area`) | completed as done: silent |
| a reconnaissance run renames a feature in `source.json` | completed as done; extraction still completed |
| a classification run changes a pick | refused, but only by the selection's approval check; the guard did not see it (the whole menu counted as the extraction step's own) |
| a design run changes a pick | refused by the prerequisite check; the guard named feature-menu (the wrong owner) |
| a compatibility run sets a feature's `compatibility` in the merge plan (its documented job) | **refused** as an overwrite of feature-selection's merge plan |
| a verification run sets a feature's `validation` | **refused** the same way |
| a classification column edited by hand after classification | the menu reported current, classification completed |
| cancel of a selection run whose picks did not change, while a classification column changed | the selection marked not done; the change named no one |

## 2. Root causes

1. The registry described an artifact by file patterns only. Two artifacts on one file were the same thing to the
   guard, cancel and status; `_producer_of()` returned whichever came first.
2. `_own()` treated every file matching an own-stage pattern as entirely the step's, so the selection owned the
   whole menu and the reconnaissance the whole `source.json`.
3. The co-writes were a separate list (`CO_WRITES`) outside the registry, allowed silently.
4. Nothing recorded which run last wrote an artifact, so a change after completion was invisible at the artifact
   level.

`fm.py` itself already fingerprinted the shared files by part (the menu without `pick` and `notes` for the
extraction step, only the picks for the selection, the merge plan without its progress fields), which is why the
step states were right and the guard, status and cancel were not.

## 3. What changed

All in the existing registry and the existing begin/complete (no new registry, no new engine, no change to
approvals):

- `Artifact` has `parts` (which part of a shared file it is) and `writers` (the other capabilities that may change
  that part). The registry declares them for every shared and co-written file (table in
  `engines/capabilities.md`, section 2a). `CO_WRITES`, `_own()` and `_producer_of()` are gone.
- `part_value()` fingerprints one part: the menu without `pick` and `notes`; the picks per row; `source.json`
  without its feature list, or the feature list alone; the merge plan without its progress fields, or the
  `compatibility` of each feature, or its `validation` and `tests`. Other JSON files are compared without their
  timestamps.
- The guard (`fm.begin` / `fm.complete`) compares parts. A change to another artifact's part is refused, before any
  other check, with the file, the part, the artifact and the capability that makes it, unless the run's capability
  is a listed writer of that part. A writer's change is allowed and recorded.
- Provenance: a completing step records `artifacts` (each artifact it made), `modified` (each artifact it changed
  as a writer) and `seq` (the order of completions). `provenance()` finds the last recorded writer of each
  artifact: `verified` (its maker, unchanged since), `modified` (a writer changed it after its maker: out of date)
  or `changed` (it differs from every recorded run: out of date). A step's own report that is also its artifact
  (`final-report.md`) is recorded after it is written.
- `fm.py capability status` gives each artifact `made_by`, `last_written_by`, `last_written_at`, `parts`, `writers`,
  `shares` (the other artifacts in its files) and a state that uses that provenance. The capability that makes an
  out-of-date artifact is `stale`, and its plan redoes it.
- Cancel compares the step's own parts. It names every other artifact the run changed (refused or allowed) and
  leaves those changes as they are: it never restores or deletes another capability's work.
- The generated contracts list, for each capability, its part of each shared file, who else may change what it
  makes ("Others may change"), and what it changes as a writer.

## 4. Examples (from the tests)

```
selection run, M07 pick later -> drop, selection approved again       done
  feature-classification: completed; the classified menu: current, last written by feature-classification

selection run, M02 area changed                                       not done
  feature-menu.csv (every column but pick and notes) was changed during this run; it is "the classified feature
  menu" (feature-menu), made by "Group and classify the features" (feature-classification), not by
  feature-selection: put it back as it was (mixer/history/ or git), or redo feature-classification itself

compatibility run, U02 compatibility adaptable -> compatible          done (3.7.0: refused)

reconnaissance run, a feature renamed in source.json                  done
  the feature inventory: stale, made by feature-extraction, last written by source-reconnaissance:
  "was changed by source-reconnaissance (which may change it) after feature-extraction made it"

design run, U01 validation set                                        not done: names "the verified test results"
                                                                      (verified-tests), made by build-verification
```

## 5. Measured

`tests/test_artifact_ownership.py`, 14 tests, on copies of the demo workspace through real runs
(`capabilities.begin` / `complete` / `cancel`, i.e. `fm.begin` / `fm.complete`), covering the brief's 12 cases and
every shared and co-written file: each unauthorized change to each part (five cases, each with the exact owner in
the message), the permitted writes (the merge plan's compatibility; the reconnaissance's feature list), the
co-write by the build (`test-verification.json`), cancel with an allowed and a refused change, a failed run, hand
edits, several consumers of one artifact, and compatibility with runs begun by 3.7.0 and with workspaces that have
no provenance yet. Test 12 runs the approval-binding, signed-approval, capability-execution and compound-request
suites again.

Eight hand-made mutations were each caught: comparing whole files instead of parts (tests 1, 2, 3, 8 and the part
test); refusing every writer's change (6, 8, 10); trusting writers for everything (6, 8, 9, compatibility);
dropping the provenance check (6, 9, 10); not recording writers' changes (6, 10); cancel comparing whole files (8);
checking the guard after the prerequisites (6, 9, compatibility); counting new menu rows as pick changes (1).

Suite results are in the CHANGELOG entry for 3.7.1.

## 6. Limitations and compatibility

`docs/LIMITATIONS.md`, "3.7.1 additions". Existing workspaces work as before: their steps have no provenance record
until they complete again, and are judged by the step state as in 3.7.0. A run begun with 3.7.0 is checked whole
file by whole file when it completes. The guard message now names the artifact as well as its maker; refusals of
another step's part are reported before the prerequisite and validation checks.

## 7. Improvement 04.1.1: write times (3.7.2)

**What was wrong.** 3.7.1 recorded an artifact's fingerprint at each completion of its step and reported the step's
`completed_at` as the artifact's `last_written_at`. So the time moved when the step completed for another reason:
the feature inventory got a new write time when the classification (the same step) completed, and a producer that
ran again without changing anything looked as if it had written. `test_04_11_producers_and_consumers` checked the
time and passed only when the two completions fell in the same second. A second fault, found by the new tests: a
writer that completed again without changing anything dropped its earlier `modified` entries, so its recorded write
was lost.

**What changed** (same records, same registry):

- Each entry in `artifacts` and `modified` is a write entry (`fingerprint`, `written_by`, `written_at`,
  `written_seq`; `verified_seq` for a step's own artifacts). At a completion, an artifact whose fingerprint equals
  its last recorded write (the producer's or a writer's) keeps that write; only a changed artifact gets a new
  entry with this completion's time and number. Recording happens after the step's report is written.
- A writer's earlier writes stay on record when it completes again without writing.
- `provenance()` takes the last write for `last_written_by`, `last_written_at` and `last_written_seq`, and the last
  event (a write, or the producer's completion on that content) for the state: `verified`, `modified` (a writer
  changed it after its producer last completed) or `changed`. A producer that completes on a writer's change makes
  the artifact current again while the write stays the writer's.
- `fm.py capability status` reports `last_written_at` and `last_written_seq` from the last recorded write, whatever
  the artifact's state now (3.7.1 left them empty while its step was running, failed or stale).
- Records from 3.7.1 (a bare fingerprint per artifact) are read as a write at that step's completion, and turned
  into write entries before the step's record is updated, so they keep their original time.

**Tests.** `WriteTimeTest` (10 tests) in `tests/test_artifact_ownership.py`, one per case of the 04.1.1 brief,
waiting a second wherever two times must differ (`fm.now()` has one-second resolution); and
`test_04_11_producers_and_consumers` now waits a second before the later completions and also checks
`last_written_seq`, so it fails on a stage time instead of passing by timing. Four hand-made mutations were each
caught: every completion counted as a write (3.7.1's behaviour: 9 tests fail), a writer's earlier writes dropped,
3.7.1 records not normalised before the update, status taking provenance only when the artifact is current.


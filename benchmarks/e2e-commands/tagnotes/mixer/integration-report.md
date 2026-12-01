# TagNotes: integration report

Run `20261113T192833394486Z-091e7e` by run_tests.py · Command: `python -m unittest discover -s tests -t . (Feature Mixer harness)` · Framework: unittest
Started 2026-11-13T19:28:33+00:00 · Finished 2026-11-13T19:28:33+00:00 · Exit code 0 · Outcome exited · **Verdict: passed**
Evidence: `test-runs/20261113T192833394486Z-091e7e/output.log` (sha256 c3135cd6b66e...), `test-runs/20261113T192833394486Z-091e7e/results.xml` (sha256 ac8651d7230d...)

Statuses come from the results file of this run. Run `verify_tests.py` to check this report against the evidence; only verified passes prove a feature.

## Summary

| Total | Passed | Failed | Skipped | Not executed | Unverified |
| --- | --- | --- | --- | --- | --- |
| 11 | 11 | 0 | 0 | 0 | 0 |

| Feature | Tests passed | Status |
| --- | --- | --- |
| M01 | 4 of 4 | passing |
| M02 | 2 of 2 | passing |
| M03 | 3 of 3 | passing |
| M04 | 5 of 5 | passing |
| M05 | 2 of 2 | passing |
| M06 | 2 of 2 | passing |

## Results

| Test | Level | Features | Acceptance | Expected | Actual | Status |
| --- | --- | --- | --- | --- | --- | --- |
| tests.test_journey.JourneyTest.test_add_label_find_unlabel_delete | journey | M01, M02, M03, M04, M05, M06 |  | the core loop through the command line, on a real database file | as expected | passed |
| tests.test_journey.JourneyTest.test_errors_are_reported_not_raised | feature | M01, M04 |  | an empty title or a missing note gives exit code 1 and a message | as expected | passed |
| tests.test_labels.LabelsTest.test_deleting_a_note_removes_its_labels | feature | M03, M04 |  | no label is left pointing at a deleted note (D01) | as expected | passed |
| tests.test_labels.LabelsTest.test_find_notes_by_label_newest_first | feature | M06 |  | only the notes with the label, newest first | as expected | passed |
| tests.test_labels.LabelsTest.test_labelling_a_missing_note_is_an_error | feature | M04 |  | a label must point at a note that exists (D01) | as expected | passed |
| tests.test_labels.LabelsTest.test_labels_are_normalised_and_added_once | feature | M04 |  | 'Work Stuff' becomes work-stuff; adding twice keeps one label; bad names are refused | as expected | passed |
| tests.test_labels.LabelsTest.test_remove_is_harmless_when_missing | feature | M05 |  | removing a label takes it off; removing a missing one does nothing | as expected | passed |
| tests.test_notes.NotesTest.test_add_needs_a_title | feature | M01 |  | a note is saved with its title and body; an empty title is refused | as expected | passed |
| tests.test_notes.NotesTest.test_default_path_follows_the_environment | feature | M01 |  | TAGNOTES_DB wins, else XDG_DATA_HOME/tagnotes.db | as expected | passed |
| tests.test_notes.NotesTest.test_delete | feature | M03 |  | a deleted note is gone; deleting an unknown id is an error | as expected | passed |
| tests.test_notes.NotesTest.test_list_is_newest_first | feature | M02 |  | notes come back newest first | as expected | passed |

## Failures and fixes

None in this run.

## Not testable here

Nothing recorded.

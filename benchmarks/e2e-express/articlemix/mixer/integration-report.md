# ArticleMix: integration report

Run `20261111T191616396376Z-57d915` by run_tests.py · Command: `node --test --test-reporter=junit --test-reporter-destination=test-results.xml test/*.test.js` · Framework: other
Started 2026-11-11T19:16:16+00:00 · Finished 2026-11-11T19:16:20+00:00 · Exit code 0 · Outcome exited · **Verdict: passed**
Evidence: `test-runs/20261111T191616396376Z-57d915/output.log` (sha256 e3b0c44298fc...), `test-runs/20261111T191616396376Z-57d915/results.xml` (sha256 93049643c0a2...)

Statuses come from the results file of this run. Run `verify_tests.py` to check this report against the evidence; only verified passes prove a feature.

## Summary

| Total | Passed | Failed | Skipped | Not executed | Unverified |
| --- | --- | --- | --- | --- | --- |
| 14 | 14 | 0 | 0 | 0 | 0 |

| Feature | Tests passed | Status |
| --- | --- | --- |
| M01 | 6 of 6 | passing |
| M02 | 6 of 6 | passing |
| M03 | 6 of 6 | passing |
| M04 | 4 of 4 | passing |
| M05 | 4 of 4 | passing |
| M06 | 5 of 5 | passing |
| M07 | 5 of 5 | passing |
| M08 | 5 of 5 | passing |
| M09 | 4 of 4 | passing |
| M10 | 4 of 4 | passing |
| M11 | 4 of 4 | passing |

## Results

| Test | Level | Features | Acceptance | Expected | Actual | Status |
| --- | --- | --- | --- | --- | --- | --- |
| test.deleting an article deletes its comments | feature | M09, M10, M11 |  | the test passes | as expected | passed |
| test.everyone reads comments; members comment; body required | feature | M09, M10, M11 |  | the test passes | as expected | passed |
| test.journey: sign in, publish, read and comment, edit, tidy up, strangers read only | journey | M01, M02, M03, M04, M05, M06, M07, M08, M09, M10, M11 |  | the core loop end to end | as expected | passed |
| test.list newest first, filter by author, page | feature | M04, M05 |  | the test passes | as expected | passed |
| test.missing article is 404 | feature | M04, M05, M06, M07, M08 |  | the test passes | as expected | passed |
| test.no session secret: the app refuses to start | feature | M01, M02, M03 |  | the test passes | as expected | passed |
| test.only the author edits or deletes; a new title gives a new slug | feature | M06, M07, M08 |  | the test passes | as expected | passed |
| test.passwords are stored salted and hashed | feature | M01, M02, M03 |  | the test passes | as expected | passed |
| test.sign in, see who I am, sign out | feature | M01, M02, M03 |  | the test passes | as expected | passed |
| test.sign-in regenerates the session id | feature | M01, M02, M03 |  | the test passes | as expected | passed |
| test.someone else's comment is 403; a comment of another article is 404 (D05) | feature | M09, M10, M11 |  | the test passes | as expected | passed |
| test.strangers read but cannot write | feature | M04, M05, M06, M07, M08 |  | the test passes | as expected | passed |
| test.write: required fields, slug from title and author, unique | feature | M06, M07, M08 |  | the test passes | as expected | passed |
| test.wrong username or password: 401 and no session | feature | M01, M02, M03 |  | the test passes | as expected | passed |

## Failures and fixes

None in this run.

## Not testable here

Nothing recorded.

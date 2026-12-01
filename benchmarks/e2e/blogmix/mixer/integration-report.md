# BlogMix: integration report

Run `20261110T192613586298Z-ad0b85` by run_tests.py · Command: `python -m unittest discover -s tests -t . (Feature Mixer harness)` · Framework: unittest
Started 2026-11-10T19:26:13+00:00 · Finished 2026-11-10T19:26:19+00:00 · Exit code 0 · Outcome exited · **Verdict: passed**
Evidence: `test-runs/20261110T192613586298Z-ad0b85/output.log` (sha256 bc121eda57e6...), `test-runs/20261110T192613586298Z-ad0b85/results.xml` (sha256 71b44715d572...)

Statuses come from the results file of this run. Run `verify_tests.py` to check this report against the evidence; only verified passes prove a feature.

## Summary

| Total | Passed | Failed | Skipped | Not executed | Unverified |
| --- | --- | --- | --- | --- | --- |
| 47 | 47 | 0 | 0 | 0 | 0 |

| Feature | Tests passed | Status |
| --- | --- | --- |
| M01 | 6 of 6 | passing |
| M02 | 6 of 6 | passing |
| M03 | 2 of 2 | passing |
| M04 | 5 of 5 | passing |
| M05 | 5 of 5 | passing |
| M06 | 5 of 5 | passing |
| M07 | 8 of 8 | passing |
| M08 | 8 of 8 | passing |
| M09 | 4 of 4 | passing |

## Results

| Test | Level | Features | Acceptance | Expected | Actual | Status |
| --- | --- | --- | --- | --- | --- | --- |
| tests.test_accounts_posts.AccountsTest.test_no_secret_key_refuses_to_start | feature | M01, M02 |  | the test passes | as expected | passed |
| tests.test_accounts_posts.AccountsTest.test_protected_pages_redirect_to_login | feature | M01, M02 |  | the test passes | as expected | passed |
| tests.test_accounts_posts.AccountsTest.test_register_rules | feature | M01, M02 |  | the test passes | as expected | passed |
| tests.test_accounts_posts.AccountsTest.test_register_then_login_and_logout | feature | M01, M02 |  | the test passes | as expected | passed |
| tests.test_accounts_posts.AccountsTest.test_wrong_credentials | feature | M01, M02 |  | the test passes | as expected | passed |
| tests.test_accounts_posts.PostsTest.test_author_edits_and_deletes | feature | M04, M05, M06 |  | the test passes | as expected | passed |
| tests.test_accounts_posts.PostsTest.test_everyone_reads_all_posts_newest_first | feature | M03 |  | the test passes | as expected | passed |
| tests.test_accounts_posts.PostsTest.test_missing_post_is_404 | feature | M04, M05, M06 |  | the test passes | as expected | passed |
| tests.test_accounts_posts.PostsTest.test_only_the_author_may_change_a_post | feature | M04, M05, M06 |  | the test passes | as expected | passed |
| tests.test_accounts_posts.PostsTest.test_write_requires_a_title | feature | M04, M05, M06 |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_auth_GET_auth_login | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_auth_GET_auth_logout | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_auth_GET_auth_register | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_auth_GET_create | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_auth_GET_feed | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_auth_GET_root | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_auth_GET_update | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_auth_POST_create | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_auth_POST_delete | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_auth_POST_follow | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_auth_POST_unfollow | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_auth_POST_update | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_surface_GET_auth_login | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_surface_GET_auth_logout | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_surface_GET_auth_register | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_surface_GET_create | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_surface_GET_feed | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_surface_GET_root | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_surface_GET_update | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_surface_POST_auth_login | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_surface_POST_auth_register | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_surface_POST_create | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_surface_POST_delete | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_surface_POST_follow | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_surface_POST_unfollow | feature |  |  | the test passes | as expected | passed |
| tests.test_fm_routes.RouteSurface.test_surface_POST_update | feature |  |  | the test passes | as expected | passed |
| tests.test_journey.JourneyTest.test_read_register_post_follow_feed_unfollow | journey | M01, M02, M03, M04, M05, M06, M07, M08, M09 |  | a visitor reads, registers and posts; following brings another member's posts into the feed and | as expected | passed |
| tests.test_social.FeedTest.test_feed_shows_followed_and_own_posts_newest_first | feature | M09 |  | the test passes | as expected | passed |
| tests.test_social.FeedTest.test_public_list_still_shows_everything | feature | M09 |  | the test passes | as expected | passed |
| tests.test_social.FeedTest.test_unfollowed_posts_leave_the_feed | feature | M09 |  | the test passes | as expected | passed |
| tests.test_social.FollowTest.test_cannot_follow_yourself_or_nobody | feature | M07, M08 |  | the test passes | as expected | passed |
| tests.test_social.FollowTest.test_database_refuses_self_follow_and_cascades_deletes | feature | M07, M08 |  | the test passes | as expected | passed |
| tests.test_social.FollowTest.test_follow_and_unfollow_need_a_login | feature | M07, M08 |  | the test passes | as expected | passed |
| tests.test_social.FollowTest.test_follow_is_recorded_once | feature | M07, M08 |  | the test passes | as expected | passed |
| tests.test_social.FollowTest.test_index_offers_follow_and_unfollow | feature | M07, M08 |  | the test passes | as expected | passed |
| tests.test_social.FollowTest.test_unfollow | feature | M07, M08 |  | the test passes | as expected | passed |
| tests.test_social.MigrationTest.test_v1_database_gains_follows_and_loses_nothing | feature | M07, M08 |  | the test passes | as expected | passed |

## Failures and fixes

None in this run.

## Not testable here

Nothing recorded.

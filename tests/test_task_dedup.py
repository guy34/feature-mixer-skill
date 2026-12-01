"""Improvement 03.1: two tasks are merged only when they are the same requested work.

3.6.0 merged conversation tasks that shared a category ("research", "estimate", "roadmap") whatever they were about,
and its merged plan folded steps of the same capability into one even when their commands differed ("compare the
authentication" and "compare all their features" became one comparison). These tests pin down the 20 cases of the
Improvement 03.1 brief. All of them run the real router and planner on real workspaces; each checks the number of
tasks, their identities, subjects or scopes, dependencies, what runs, and the approvals of each task.
assertSafe (from test_compound_requests) also checks that reading never records an approval or changes a file.
"""

import os
import shutil
import time
import unittest

import _helpers  # noqa: F401
import router  # noqa: E402
from test_capabilities import articlemix, dashboard_ws  # noqa: E402
from test_compound_requests import Base, by_cap  # noqa: E402

NOWHERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "no-such-workspace", "mixer")


def live(u):
    return [t for t in u["tasks"] if t["status"] not in ("removed", "duplicate")]


class DedupTest(Base):
    def tasks(self, text, mixer=NOWHERE, previous=None, run=False):
        r = self.ask(mixer, text, previous=previous, run=run)
        self.assertEqual(r["understood"]["intent"], "compound", r["say"])
        return r, r["understood"]["tasks"]

    def assertApart(self, a, b):
        """Two separate tasks: neither is a duplicate of the other, and each has its own answer step."""
        self.assertNotEqual(a["id"], b["id"])
        for t in (a, b):
            self.assertNotIn(t["status"], ("duplicate", "removed"))
            self.assertIsNone(t.get("duplicate_of"))
        self.assertNotEqual(a["objective"], b["objective"])

    # 1 ---------------------------------------------------------------------------------------------------------
    def test_01_research_with_different_subjects(self):
        r, t = self.tasks("Research competitors for my fitness application and research competitors for my "
                          "financial management application.")
        self.assertEqual(len(t), 2)
        self.assertApart(*t)
        self.assertEqual([x["topic_kind"] for x in t], ["research", "research"])
        self.assertEqual([x["subject"] for x in t], ["my fitness application",
                                                     "my financial management application"])
        self.assertEqual(t[0]["outputs"], ["the answer about my fitness application, in the reply"])
        self.assertEqual(t[1]["outputs"], ["the answer about my financial management application, in the reply"])
        self.assertEqual([x["depends_on"] for x in t], [[], []])
        self.assertEqual(r["understood"]["order"], [["T1", "T2"]])
        answers = [s["for_tasks"] for s in r["plan"]["steps"] if s["action"] == "answer"]
        self.assertEqual(answers, [["T1"], ["T2"]], "two answers, one per subject")
        self.assertEqual(router.compare_tasks(*t)[0], "different")

    # 2 ---------------------------------------------------------------------------------------------------------
    def test_02_research_with_the_same_subject_and_objective(self):
        r, t = self.tasks("Research the competitors of my application and identify its main competitors.")
        self.assertEqual(len(t), 2)
        self.assertEqual((t[1]["status"], t[1]["duplicate_of"]), ("duplicate", "T1"))
        self.assertIn("the same objective on the same subject", t[1]["why"])
        self.assertEqual(len(live(r["understood"])), 1)
        self.assertEqual([s["for_tasks"] for s in r["plan"]["steps"]], [["T1"]], "researched once")

    # 3 ---------------------------------------------------------------------------------------------------------
    def test_03_same_category_different_objectives(self):
        r, t = self.tasks("Research the pricing of my competitors and research the marketing of my competitors")
        self.assertEqual(len(t), 2)
        self.assertApart(*t)
        verdict, why = router.compare_tasks(*t)
        self.assertEqual(verdict, "different")
        self.assertIn("pricing", why)
        self.assertIn("marketing", why)
        self.assertIsNone(r["ask_user"], "nothing uncertain: no question")

    # 4 ---------------------------------------------------------------------------------------------------------
    def test_04_same_objective_different_target_products(self):
        r, t = self.tasks("Research the competitors of Product A and research the competitors of Product B")
        self.assertEqual([x["subject"] for x in t], ["Product A", "Product B"])
        self.assertApart(*t)
        self.assertIn("different subjects", router.compare_tasks(*t)[1])

    # 5 ---------------------------------------------------------------------------------------------------------
    def test_05_separate_cost_estimates_for_different_products(self):
        r, t = self.tasks("Estimate the development cost of Product A and estimate the development cost of "
                          "Product B.")
        self.assertEqual(len(t), 2)
        self.assertApart(*t)
        self.assertEqual([x["objective"] for x in t], ["Estimate cost and effort for Product A",
                                                       "Estimate cost and effort for Product B"])
        # each estimate uses the roadmap of its own product only
        r, t = self.tasks("Prepare a roadmap for Product A, prepare a roadmap for Product B, then estimate the cost "
                          "of Product B")
        self.assertEqual(len(live(r["understood"])), 3)
        self.assertEqual(t[2]["depends_on"], ["T2"])
        self.assertIn("the result of T2", t[2]["inputs"])
        self.assertNotIn("the result of T1", t[2]["inputs"])

    # 6 ---------------------------------------------------------------------------------------------------------
    def test_06_separate_roadmaps_for_different_applications(self):
        r, t = self.tasks("Create a roadmap for the mobile app and create a roadmap for the web app")
        self.assertEqual([x["subject"] for x in t], ["the mobile app", "the web app"])
        self.assertApart(*t)
        # a roadmap after research about two apps builds on the research about its own app
        r, t = self.tasks("Research competitors for my fitness app, research competitors for my finance app, then "
                          "prepare a roadmap for my fitness app")
        self.assertEqual(t[2]["depends_on"], ["T1"], "not the finance app research, though it came just before")
        self.assertEqual(r["understood"]["order"], [["T1", "T2"], ["T3"]])

    # 7 ---------------------------------------------------------------------------------------------------------
    def test_07_security_analysis_versus_business_analysis(self):
        r, t = self.tasks("Analyze the security of my application and analyze its business model.", self.express)
        self.assertEqual(len(t), 2)
        self.assertEqual((t[0]["kind"], t[0]["capability"]), ("capability", "security-analysis"))
        self.assertEqual((t[1]["kind"], t[1]["topic_kind"]), ("conversation", "business"))
        self.assertApart(*t)
        self.assertFalse(t[1]["writes"])
        self.assertEqual(t[1]["approvals"], [], "the business analysis needs no approval")
        self.assertEqual(router.compare_tasks(*t)[0], "different")

    # 8 ---------------------------------------------------------------------------------------------------------
    def test_08_analysis_versus_implementation(self):
        # 3.6.0 read this as one build task: the analysis was lost and its words became part of a build
        r, t = self.tasks("Analyze the source code and modify the source code.", self.express, run=True)
        self.assertEqual(len(t), 2)
        self.assertEqual((t[0]["capability"], t[0]["writes"]), ("source-reconnaissance", True))
        self.assertEqual(t[0]["status"], "done", "the analysis is already done: reused")
        self.assertEqual((t[1]["topic_kind"], t[1]["writes"], t[1]["status"]), ("modify", True,
                                                                                 "needs-clarification"))
        self.assertIn("each needs its own approval", r["ask_user"])
        self.assertEqual(r["result"]["executed"], [], "neither runs from ask")
        # with a build plan: the analysis needs no approval, the build needs its own
        ws = dashboard_ws()
        self.addCleanup(ws.close)
        r, t = self.tasks("Show the build plan and build unit IU001", ws.mixer, run=True)
        a, b = by_cap(r["understood"])["implementation-planning"], by_cap(r["understood"])["code-implementation"]
        self.assertEqual((a["status"], a["approvals"]), ("executed", []))
        self.assertEqual(b["status"], "ready")
        self.assertIn("each change plan before it is applied", b["approvals"])
        self.assertEqual(router.compare_tasks(a, b)[0], "different")

    # 9 ---------------------------------------------------------------------------------------------------------
    def test_09_different_input_references(self):
        r, t = self.tasks("compare A-F001 with B-F001 and compare A-F002 with B-F002", self.express, run=True)
        self.assertEqual([x["scope"]["features"] for x in t], [["A-F001", "B-F001"], ["A-F002", "B-F002"]])
        self.assertApart(*t)
        steps = [s for s in r["plan"]["steps"] if s["action"] == "analyse"]
        self.assertEqual([s["for_tasks"] for s in steps], [["T1"], ["T2"]])
        self.assertIn("A-F001,B-F001", steps[0]["commands"][0])
        self.assertIn("A-F002,B-F002", steps[1]["commands"][0])
        self.assertEqual(r["result"]["executed"], ["T1", "T2"], "both comparisons run")

    # 10 --------------------------------------------------------------------------------------------------------
    def test_10_different_execution_scopes(self):
        ws = dashboard_ws()
        self.addCleanup(ws.close)
        r, t = self.tasks("build unit IU001 and build unit IU002", ws.mixer)
        self.assertEqual([x["scope"]["units"] for x in t], [["IU001"], ["IU002"]])
        self.assertApart(*t)
        units = [s["units"] for s in r["plan"]["steps"] if s["action"] == "build-units"]
        self.assertEqual(units, [["IU001"], ["IU002"]], "IU001, which IU002 needs, is planned once (by T1)")
        self.assertEqual(t[1]["depends_on"], ["T1"])
        self.assertEqual(t[1]["status"], "waiting")
        # 3.6.0 folded the second comparison into the first's step: its work was dropped from the plan
        r, t = self.tasks("compare their authentication and compare all their features", self.express)
        steps = [s for s in r["plan"]["steps"] if s["action"] == "analyse"]
        self.assertEqual([s["for_tasks"] for s in steps], [["T1"], ["T2"]])
        self.assertIn('compare "authentication"', steps[0]["commands"][0])
        self.assertNotIn("authentication", steps[1]["commands"][0])

    # 11 --------------------------------------------------------------------------------------------------------
    def test_11_different_permission_requirements(self):
        ws = dashboard_ws()
        self.addCleanup(ws.close)
        r, t = self.tasks("show the build plan and plan the build again", ws.mixer, run=True)
        self.assertEqual([x["capability"] for x in t], ["implementation-planning"] * 2)
        self.assertEqual([x["mode"] for x in t], ["show", "run"])
        self.assertApart(*t)
        verdict, why = router.compare_tasks(*t)
        self.assertEqual(verdict, "different")
        self.assertIn("separate approvals", why)
        self.assertEqual(t[0]["approvals"], [])
        self.assertIn("your approval of the build plan (bound to its fingerprint)", t[1]["approvals"])
        self.assertEqual((t[0]["status"], t[1]["status"]), ("executed", "ready"), "only the read-only one ran")

    # 12 --------------------------------------------------------------------------------------------------------
    def test_12_the_same_task_in_different_wording(self):
        for text, mixer in (("estimate the cost of development and estimate the development cost", NOWHERE),
                            ("Compare the auth and compare the authentication of both apps", self.express),
                            ("Research the competitors of my app and identify its main competitors", NOWHERE)):
            with self.subTest(text=text):
                r, t = self.tasks(text, mixer)
                self.assertEqual((len(t), t[1]["status"], t[1]["duplicate_of"]), (2, "duplicate", "T1"))
                self.assertEqual(len(live(r["understood"])), 1)

    # 13 --------------------------------------------------------------------------------------------------------
    def test_13_a_follow_up_modifying_an_existing_task(self):
        first = "Create a development roadmap for my application."
        r, t = self.tasks("Add estimated costs to that roadmap.", previous=[first])
        self.assertEqual(len(t), 1, "the roadmap grows; no second task")
        self.assertEqual((t[0]["id"], t[0]["topic_kind"], t[0]["status"]), ("T1", "roadmap", "ready"))
        self.assertEqual(t[0]["extras"], ["estimated costs"])
        self.assertIn("with estimated costs", t[0]["objective"])
        self.assertNotIn("estimate", [x["topic_kind"] for x in t])

    # 14 --------------------------------------------------------------------------------------------------------
    def test_14_a_follow_up_adding_a_genuinely_new_task(self):
        r, t = self.tasks("also research competitors for my finance app",
                          previous=["Research competitors for my fitness app"])
        self.assertEqual(len(t), 2)
        self.assertEqual([(x["subject"], x["status"]) for x in t], [("my fitness app", "earlier"),
                                                                    ("my finance app", "ready")])

    # 15 --------------------------------------------------------------------------------------------------------
    def test_15_an_explicit_request_to_repeat_an_earlier_task(self):
        dx, ex = articlemix()
        self.addCleanup(shutil.rmtree, dx, True)
        first = "Compare their authentication"
        self.ask(ex, first, run=True)
        reports = os.path.join(ex, "analysis")
        before = {f: os.path.getmtime(os.path.join(reports, f)) for f in os.listdir(reports)}
        time.sleep(0.05)
        r, t = self.tasks("Run the same analysis again using the latest data.", ex, previous=[first], run=True)
        self.assertEqual(len(t), 1)
        self.assertEqual((t[0]["id"], t[0]["capability"], t[0]["status"]), ("T1", "feature-comparison", "executed"))
        self.assertTrue(t[0]["repeat"])
        after = {f: os.path.getmtime(os.path.join(reports, f)) for f in os.listdir(reports)}
        self.assertTrue(any(after[f] > before[f] for f in before), "a fresh comparison was written")
        # without "again" the same request is a duplicate, and nothing runs twice
        r, t = self.tasks("also compare their authentication", ex, previous=[first + " and show the conflicts"],
                          run=True)
        self.assertEqual(r["result"]["executed"], [])
        # the same task asked again, with "again", inside a new message: run again, not a duplicate
        r, t = self.tasks("also compare their authentication again", ex,
                          previous=[first + " and show the conflicts"], run=True)
        self.assertEqual([x["status"] for x in t], ["executed", "earlier"])
        self.assertTrue(t[0]["repeat"])
        # "again" on one of two earlier tasks repeats only that one
        r, t = self.tasks("run the comparison again", ex, previous=[first + " and show the conflicts"], run=True)
        self.assertEqual(r["result"]["executed"], ["T1"])
        self.assertEqual(t[1]["status"], "earlier")

    # 16 --------------------------------------------------------------------------------------------------------
    def test_16_an_explicit_request_to_refresh_outdated_results(self):
        first = "Compare their authentication and show the conflicts"
        r, t = self.tasks("refresh the conflicts", self.express, previous=[first], run=True)
        c = t[1]
        self.assertEqual((c["id"], c["refresh_via"], c["mode"], c["writes"]),
                         ("T2", "compatibility-analysis", "run", True))
        self.assertIn("redone with the latest inputs", c["objective"])
        self.assertEqual([(s["capability"], s["action"]) for s in r["plan"]["steps"]],
                         [("compatibility-analysis", "redo")])
        self.assertIn("your approval of the compatibility analysis", c["approvals"])
        self.assertEqual(r["result"]["executed"], [], "a refresh writes: it is planned, never run from ask")
        self.assertEqual(t[0]["status"], "earlier")
        # showing them again is read-only and runs
        r, t = self.tasks("show the conflicts again", self.express, previous=[first], run=True)
        self.assertEqual((t[1]["mode"], t[1]["status"]), ("show", "executed"))

    # 17 --------------------------------------------------------------------------------------------------------
    def test_17_two_overlapping_but_not_identical_tasks(self):
        r, t = self.tasks("compare their authentication and compare all their features", self.express, run=True)
        self.assertEqual(len(t), 2)
        self.assertApart(*t)
        self.assertEqual(router.compare_tasks(*t)[0], "different")
        self.assertEqual(r["result"]["executed"], ["T1", "T2"])

    # 18 --------------------------------------------------------------------------------------------------------
    def test_18_duplicates_in_different_positions(self):
        dx, ex = articlemix()  # fresh: no comparison recorded yet
        self.addCleanup(shutil.rmtree, dx, True)
        r, t = self.tasks("show the conflicts, compare the auth and show the conflicts", ex, run=True)
        self.assertEqual([x["status"] for x in t], ["executed", "executed", "duplicate"])
        self.assertEqual(t[2]["duplicate_of"], "T1")
        self.assertEqual(r["result"]["executed"], ["T1", "T2"])
        r, t = self.tasks("research competitors for my fitness app, estimate the cost and research the competitors "
                          "of my fitness app")
        self.assertEqual([x["status"] for x in t], ["ready", "ready", "duplicate"])

    # 19 --------------------------------------------------------------------------------------------------------
    def test_19_duplicates_across_several_follow_ups(self):
        history = ["Research competitors for my fitness app", "also estimate the cost"]
        r, t = self.tasks("and research the competitors of my fitness app too", previous=history)
        self.assertEqual([x["status"] for x in t], ["earlier", "earlier", "duplicate"])
        self.assertEqual(t[2]["duplicate_of"], "T1")
        r, t = self.tasks("also research competitors for my finance app", previous=history)
        self.assertEqual(t[2]["status"], "ready")
        # a follow-up that could mean either of two distinct tasks removes neither; it asks
        history = ["Research competitors for my fitness app and research competitors for my finance app"]
        r, t = self.tasks("drop the competitor research", previous=history)
        self.assertEqual([x["status"] for x in t[:2]], ["earlier", "earlier"])
        self.assertEqual(t[2]["status"], "needs-clarification")
        self.assertIn("which one to remove", r["ask_user"])
        r, t = self.tasks("drop the research for the finance app", previous=history)
        self.assertEqual([x["status"] for x in t], ["earlier", "removed"])

    # 20 --------------------------------------------------------------------------------------------------------
    def test_20_an_uncertain_duplicate_is_not_silently_merged(self):
        for text, extra in (("estimate the cost and estimate the development cost", "development"),
                            ("Identify the weaknesses of the login flow and identify the weaknesses", "login")):
            with self.subTest(text=text):
                r, t = self.tasks(text)
                self.assertEqual(len(live(r["understood"])), 2)
                self.assertEqual([x["status"] for x in t], ["ready", "ready"])
                self.assertEqual(t[1]["similar_to"], "T1")
                self.assertIn(extra, r["ask_user"])
                self.assertIn("I kept them as separate tasks", r["ask_user"])
                self.assertNotEqual(t[0]["objective"], t[1]["objective"])


class PathTest(Base):
    """Every place that merges or matches tasks, beyond the clause loop."""

    def test_a_selection_with_several_picks_is_one_task(self):
        u = self.ask(self.demo.mixer, "keep A-F001 and drop A-F002")["understood"]
        self.assertEqual((u["intent"], u["capability"]), ("capability", "feature-selection"))

    def test_shared_prerequisites_still_appear_once(self):
        r = self.ask(self.express, "Analyze this application, research its competitors, identify missing features, "
                                   "and prepare a development roadmap.")
        steps = [(s["capability"], s["action"]) for s in r["plan"]["steps"]]
        self.assertEqual(steps.count(("source-reconnaissance", "reuse")), 1)

    def test_compare_tasks_is_symmetric(self):
        r = self.ask(NOWHERE, "estimate the cost and estimate the development cost")
        a, b = r["understood"]["tasks"]
        self.assertEqual(router.compare_tasks(a, b)[0], router.compare_tasks(b, a)[0])


if __name__ == "__main__":
    unittest.main()

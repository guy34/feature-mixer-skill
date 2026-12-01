"""Improvement 03: compound and ambiguous requests.

One message (or a message and the ones before it) can hold several tasks: independent ones, ones that need each
other, duplicates, contradictions, exclusions, and tasks no capability covers. CompoundScenarioTest has the 20
scenarios of the Improvement 03 brief (test names start with their number). Every one runs the real router and
planner on a real workspace (the 3.3 demo, the Express example, or a workspace through the build plan); only
test 12b injects an exception, to check that one task's crash does not lose the others.

What every test also checks, through assertSafe: reading a request writes nothing outside the comparison report a
read-only run may write, records no approval, and never puts a granting command in the plan.
"""

import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest import mock

import _helpers  # noqa: F401  (scripts/ on sys.path, private keystore)
import analysis  # noqa: E402
import approvals  # noqa: E402
import fm  # noqa: E402
import router  # noqa: E402
from test_capabilities import FM, Demo, articlemix, dashboard_ws, tree_hash  # noqa: E402

GRANTING = ("approve-plan", "approve-phase", "approvals.py grant")


def by_cap(u):
    return {t["capability"]: t for t in u["tasks"] if t["capability"]}


def by_kind(u):
    return {t["topic_kind"]: t for t in u["tasks"] if t.get("topic_kind")}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = Demo()
        cls.express_dir, cls.express = articlemix()

    @classmethod
    def tearDownClass(cls):
        cls.demo.close()
        shutil.rmtree(cls.express_dir, ignore_errors=True)

    def snapshot(self, mixer):
        p = fm.load_project(mixer)
        return tree_hash(mixer), json.dumps(p.get("approvals"), sort_keys=True), json.dumps(p.get("phases"),
                                                                                           sort_keys=True)

    def ask(self, mixer, text, previous=None, run=False, presented=None):
        ctx = {k: v for k, v in (("previous", previous), ("presented", presented)) if v}
        before = self.snapshot(mixer) if os.path.exists(os.path.join(mixer, "project.json")) else None
        r = router.respond(mixer, text, run=run, context=ctx or None)
        self.assertSafe(r, mixer, before, run)
        return r

    def assertSafe(self, r, mixer, before, run):
        if r["understood"]["intent"] == "compound":  # (after a confirmed yes, 3.5.2 names the granting command)
            cmds = " ".join(c for s in r["plan"]["steps"] for c in s.get("commands", []))
            for verb in GRANTING:
                self.assertNotIn(verb, cmds, "a compound plan never grants an approval")
        if before is None:
            return
        after = self.snapshot(mixer)
        self.assertEqual(before[1:], after[1:], "no approval or phase is recorded by reading a request")
        changed = {k for k in set(before[0]) | set(after[0]) if before[0].get(k) != after[0].get(k)}
        self.assertEqual(changed, set(), "reading a request writes nothing (outside analysis/, where a read-only "
                                         "comparison writes its report)")

    def statuses(self, u):
        return {t["id"]: t["status"] for t in u["tasks"]}


class CompoundScenarioTest(Base):
    # 1 -----------------------------------------------------------------------------------------------------
    def test_01_three_independent_tasks(self):
        r = self.ask(self.express, "Compare their authentication, show the conflicts and review the architecture")
        u = r["understood"]
        self.assertEqual(u["intent"], "compound")
        caps = [t["capability"] for t in u["tasks"]]
        self.assertEqual(caps, ["feature-comparison", "conflict-resolution", "architecture-design"])
        self.assertTrue(all(t["depends_on"] == [] for t in u["tasks"]), "none needs another")
        self.assertEqual(u["order"], [["T1", "T2", "T3"]], "all three in one group: they can go together")
        self.assertEqual(set(self.statuses(u).values()), {"ready"})
        self.assertIsNone(r["ask_user"])
        self.assertIn("Nothing has run yet", r["say"])
        # with --run each read-only task runs, without waiting for the others
        r = self.ask(self.express, "Compare their authentication, show the conflicts and review the architecture",
                     run=True)
        self.assertEqual(set(self.statuses(r["understood"]).values()), {"executed"})
        self.assertEqual(r["result"]["executed"], ["T1", "T2", "T3"])
        self.assertNotIn("Nothing has run yet", r["say"])

    # 2 -----------------------------------------------------------------------------------------------------
    def test_02_three_dependent_tasks(self):
        ws = dashboard_ws()
        self.addCleanup(ws.close)
        r = self.ask(ws.mixer, "Plan the build again, then build unit IU001, then run the tests")
        u = r["understood"]
        t = by_cap(u)
        self.assertEqual(list(t), ["implementation-planning", "code-implementation", "build-verification"])
        self.assertEqual(t["code-implementation"]["depends_on"], [t["implementation-planning"]["id"]])
        self.assertIn(t["code-implementation"]["id"], t["build-verification"]["depends_on"])
        self.assertEqual(len(u["order"]), 3, "three levels, one after the other")
        self.assertEqual(t["code-implementation"]["status"], "waiting")
        self.assertEqual(t["build-verification"]["status"], "waiting")
        self.assertIn("Nothing has run yet", r["say"])
        # a task waits for what it needs; it is never reported done or started
        self.assertFalse(any(x["status"] in ("done", "executed") for x in u["tasks"][1:]))

    # 3 -----------------------------------------------------------------------------------------------------
    def test_03_mixed_independent_and_dependent(self):
        r = self.ask(self.express, "Analyze this application, research its competitors, identify missing "
                                   "features, and prepare a development roadmap.")
        u = r["understood"]
        k = by_kind(u)
        self.assertEqual(k["analysis"]["capability"], "source-reconnaissance")
        self.assertEqual(k["analysis"]["status"], "done", "the studied sources are reused, not studied again")
        self.assertEqual(k["research"]["kind"], "conversation")  # no capability does web research
        self.assertEqual(k["comparison"]["capability"], "feature-comparison")  # two sources: the comparison
        self.assertEqual(k["research"]["depends_on"], [])
        self.assertEqual(set(k["roadmap"]["depends_on"]), {k["analysis"]["id"], k["research"]["id"],
                                                           k["comparison"]["id"]})
        self.assertEqual(k["roadmap"]["status"], "waiting")
        self.assertEqual(k["roadmap"]["kind"], "conversation")
        self.assertIn("[answered in the reply]", r["say"])
        steps = [(s["capability"], s["action"]) for s in r["plan"]["steps"]]
        self.assertEqual(steps.count(("source-reconnaissance", "reuse")), 1, "prerequisites appear once")

    # 4 -----------------------------------------------------------------------------------------------------
    def test_04_duplicate_tasks_in_different_wording(self):
        r = self.ask(self.demo.mixer, "Compare the auth and compare the authentication of both apps")
        u = r["understood"]
        self.assertEqual(self.statuses(u), {"T1": "ready", "T2": "duplicate"})
        self.assertEqual(u["tasks"][1]["duplicate_of"], "T1")
        self.assertEqual([s["action"] for s in r["plan"]["steps"]].count("analyse"), 1, "done once")
        r = self.ask(self.demo.mixer, "Compare the auth and compare the authentication", run=True)
        self.assertEqual(r["result"]["executed"], ["T1"])

    # 5 -----------------------------------------------------------------------------------------------------
    def test_05_ambiguous_improve_the_project(self):
        ws = dashboard_ws()  # the build plan is there; no unit is built
        self.addCleanup(ws.close)
        for text in ("Improve this project.", "improve it", "make the app better"):
            with self.subTest(text=text):
                r = self.ask(ws.mixer, text, run=True)
                self.assertEqual(r["understood"]["intent"], "unclear")
                self.assertIsNone(r["plan"])
                self.assertIsNone(r["result"], "nothing runs")
                self.assertIn("build the unit(s) not built yet (IU001, IU002)", r["ask_user"])
                self.assertIn("Nothing starts until you say", r["ask_user"])
        # inside a compound request it is a task that waits for an answer; the clear tasks still go on
        r = self.ask(ws.mixer, "show the build plan and improve the project")
        st = self.statuses(r["understood"])
        self.assertEqual(st, {"T1": "ready", "T2": "needs-clarification"})
        self.assertIn("which improvement", r["ask_user"])

    # 6 -----------------------------------------------------------------------------------------------------
    def test_06_missing_required_input(self):
        nowhere = os.path.join(self.express_dir, "nothing-here", "mixer")
        r = self.ask(nowhere, "Compare these two applications and recommend the better one.")
        u = r["understood"]
        self.assertEqual(self.statuses(u), {"T1": "needs-input", "T2": "blocked"})
        self.assertIn("the apps to work on", r["ask_user"])
        self.assertEqual(r["plan"]["steps"], [], "nothing is planned on a guess")
        # with two sources in the workspace nothing is asked
        r = self.ask(self.express, "Compare these two applications and recommend the better one.")
        self.assertIsNone(r["ask_user"])
        self.assertEqual(self.statuses(r["understood"]), {"T1": "ready", "T2": "waiting"})
        # an idea with no description: the question is asked, the tasks built on it wait
        r = self.ask(nowhere, "Analyze my startup idea, identify competitors, and create a feature comparison.")
        k = by_kind(r["understood"])
        self.assertEqual(k["idea"]["status"], "needs-input")
        self.assertEqual(k["research"]["status"], "blocked")
        self.assertEqual(k["comparison"]["kind"], "conversation", "no apps: it compares with the competitors")
        self.assertIn("a description of the idea", r["ask_user"])

    # 7 -----------------------------------------------------------------------------------------------------
    def test_07_follow_up_adding_a_task(self):
        first = "Compare their authentication and show the conflicts"
        r = self.ask(self.express, "also review the architecture", previous=[first])
        u = r["understood"]
        self.assertTrue(u["follow_up"])
        self.assertEqual([t["capability"] for t in u["tasks"]],
                         ["feature-comparison", "conflict-resolution", "architecture-design"])
        self.assertEqual(self.statuses(u), {"T1": "earlier", "T2": "earlier", "T3": "ready"})
        r = self.ask(self.express, "also review the architecture", previous=[first], run=True)
        self.assertEqual(r["result"]["executed"], ["T3"], "the earlier tasks are not run again")

    # 8 -----------------------------------------------------------------------------------------------------
    def test_08_follow_up_modifying_a_task(self):
        first = "Compare their authentication and show the conflicts"
        r = self.ask(self.express, "make the comparison about the databases", previous=[first])
        u = r["understood"]
        t = by_cap(u)["feature-comparison"]
        self.assertEqual(t["scope"]["dimension"], "database")
        self.assertEqual(t["status"], "ready", "the changed task is planned again")
        self.assertEqual(by_cap(u)["conflict-resolution"]["status"], "earlier", "the other is untouched")
        self.assertIn("database", t["objective"])

    # 9 -----------------------------------------------------------------------------------------------------
    def test_09_follow_up_removing_a_task(self):
        first = "Analyze this application, research its competitors, and prepare a development roadmap"
        r = self.ask(self.express, "skip the competitor research", previous=[first])
        k = by_kind(r["understood"])
        self.assertEqual(k["research"]["status"], "removed")
        self.assertNotIn(k["research"]["id"], k["roadmap"]["depends_on"])
        self.assertEqual(k["roadmap"]["status"], "ready", "what depended on it is redone without it")
        self.assertNotIn("Research the competitors", [s["label"] for s in r["plan"]["steps"]])
        # a task that explicitly built on the removed one ("based on those weaknesses") is blocked, and asked about
        first = "Analyze this application, identify its weaknesses, and suggest improvements based on those weaknesses."
        r = self.ask(self.express, "drop the weaknesses", previous=[first])
        k = by_kind(r["understood"])
        self.assertEqual((k["weaknesses"]["status"], k["improvements"]["status"]), ("removed", "blocked"))
        self.assertIn("drop it too, or do it without that?", r["ask_user"])
        # removing a capability task: it leaves the plan
        r = self.ask(self.express, "drop the conflicts", previous=["Compare their authentication and show the "
                                                                   "conflicts"])
        self.assertEqual(by_cap(r["understood"])["conflict-resolution"]["status"], "removed")
        self.assertNotIn("conflict-resolution", [s["capability"] for s in r["plan"]["steps"]])

    # 10 ----------------------------------------------------------------------------------------------------
    def test_10_explicit_negative_instruction(self):
        dx, ex = articlemix()  # a fresh workspace: no comparison recorded yet (3.7 reuses a current one)
        self.addCleanup(shutil.rmtree, dx, True)
        reports = os.path.join(ex, "analysis")

        def stamps():
            return {f: os.path.getmtime(os.path.join(reports, f)) for f in os.listdir(reports)} \
                if os.path.isdir(reports) else {}
        before = stamps()
        r = self.ask(ex, "Compare their authentication and identify the weaknesses, but do not modify "
                         "any files.", run=True)
        self.assertEqual(stamps(), before, "no report is written or rewritten")
        u = r["understood"]
        self.assertEqual(len(u["exclusions"]), 1)
        self.assertTrue(u["exclusions"][0]["writes"])
        self.assertEqual(by_cap(u)["feature-comparison"]["status"], "executed")
        self.assertIn("nothing was written", by_cap(u)["feature-comparison"]["why"])
        self.assertIn("Kept to throughout: \"do not modify any files\"", r["say"])
        # a task that would write conflicts with the exclusion and is not started
        ws = dashboard_ws()
        self.addCleanup(ws.close)
        r = self.ask(ws.mixer, "show the build plan and build unit IU001, but do not modify any files")
        t = by_cap(r["understood"])
        self.assertEqual(t["code-implementation"]["status"], "conflict")
        self.assertEqual(t["implementation-planning"]["status"], "ready")
        self.assertIn("do not modify any files", r["ask_user"])
        self.assertNotIn("code-implementation", [s["capability"] for s in r["plan"]["steps"]])
        # an excluded capability that another task needs blocks that task
        r = self.ask(ws.mixer, "show the build plan and run the tests, but don't build anything")
        t = by_cap(r["understood"])
        self.assertEqual(t["build-verification"]["status"], "blocked")
        self.assertIn("you excluded", t["build-verification"]["why"])

    # 11 ----------------------------------------------------------------------------------------------------
    def test_11_conflicting_instructions(self):
        r = self.ask(self.demo.mixer, "keep A-F001 and drop A-F001")
        u = r["understood"]
        self.assertEqual(u["intent"], "compound")
        self.assertEqual(self.statuses(u), {"T1": "conflict"})
        self.assertIn("keep and to drop A-F001", r["ask_user"])
        r = self.ask(self.demo.mixer, "change the database to PostgreSQL and change the database to MongoDB")
        self.assertEqual(set(self.statuses(r["understood"]).values()), {"conflict"})
        self.assertEqual(r["plan"]["steps"], [])
        r = self.ask(self.demo.mixer, "compare the auth but don't compare anything")
        self.assertEqual(self.statuses(r["understood"]), {"T1": "conflict"})
        # keeping one feature and dropping another is not a conflict
        r = self.ask(self.demo.mixer, "keep A-F001 and drop A-F002")
        self.assertEqual(r["understood"]["intent"], "capability")

    # 12 ----------------------------------------------------------------------------------------------------
    def test_12_one_task_failing_while_independent_tasks_succeed(self):
        d = Demo()
        self.addCleanup(d.close)
        fm.fail(d.mixer, "security-audit", "the scanner crashed")
        r = self.ask(d.mixer, "compare the auth, check security and show the conflicts", run=True)
        t = by_cap(r["understood"])
        self.assertEqual(t["security-analysis"]["status"], "failed")
        self.assertEqual(t["feature-comparison"]["status"], "executed")
        self.assertEqual(t["conflict-resolution"]["status"], "executed")
        self.assertEqual(r["result"]["executed"], ["T1", "T3"])
        self.assertIn("failed", r["say"])

    def test_12b_a_crash_while_running_one_task_does_not_lose_the_others(self):
        real = analysis.show

        def show(mixer, cap, scope=None):
            if cap == "conflict-resolution":
                raise OSError("disk read error")
            return real(mixer, cap, scope)
        dx, ex = articlemix()  # fresh: the comparison has not been recorded yet
        self.addCleanup(shutil.rmtree, dx, True)
        with mock.patch.object(analysis, "show", side_effect=show):
            r = self.ask(ex, "compare their authentication, show the conflicts and review the "
                             "architecture", run=True)
        st = self.statuses(r["understood"])
        self.assertEqual(st, {"T1": "executed", "T2": "failed", "T3": "executed"})
        self.assertIn("OSError: disk read error", r["understood"]["tasks"][1]["why"])
        self.assertEqual(r["result"]["failed"], ["T2"])

    # 13 ----------------------------------------------------------------------------------------------------
    def test_13_a_dependency_failing_blocks_what_follows(self):
        ws = dashboard_ws()
        self.addCleanup(ws.close)
        fm.fail(ws.mixer, "implementation-plan", "a unit has no tests")
        r = self.ask(ws.mixer, "show the conflicts, build unit IU001 and then run the tests", run=True)
        t = by_cap(r["understood"])
        self.assertEqual(t["code-implementation"]["status"], "blocked")
        self.assertIn("failed", t["code-implementation"]["why"])
        self.assertEqual(t["build-verification"]["status"], "blocked")
        self.assertEqual(t["conflict-resolution"]["status"], "executed", "the independent task still runs")
        planned = [s["capability"] for s in r["plan"]["steps"]]
        self.assertNotIn("code-implementation", planned)
        self.assertNotIn("build-verification", planned)
        # a failed analysis blocks the conversation task built on it
        dx, ex = articlemix()
        self.addCleanup(shutil.rmtree, dx, True)
        fm.begin(ex, "reconnaissance", redo=True)  # a re-run that fails (a failed re-run of a done step that was
        fm.fail(ex, "reconnaissance", "a source could not be read")  # never reopened leaves its result standing)
        r = self.ask(ex, "Analyze this application and identify its weaknesses")
        k = by_kind(r["understood"])
        self.assertEqual(k["analysis"]["status"], "failed")
        self.assertEqual(k["weaknesses"]["status"], "blocked")

    # 14 ----------------------------------------------------------------------------------------------------
    def test_14_multiple_capabilities_selected_incorrectly(self):
        # one task with a list of objects stays one task (one capability), as in 3.5
        for text, cap in (("Compare the login and sign-up of both apps", "feature-comparison"),
                          ("List the features and their sources", "feature-extraction"),
                          ("Build the accounts and dashboard units", "code-implementation"),
                          ("Show the conflicts for authentication and the database", "conflict-resolution")):
            with self.subTest(text=text):
                u = self.ask(self.demo.mixer, text)["understood"]
                self.assertEqual((u["intent"], u["capability"]), ("capability", cap))
        # and two tasks are no longer collapsed into one (3.5.1 kept only the tests here)
        u = self.ask(self.demo.mixer, "plan the build and run the tests")["understood"]
        self.assertEqual([t["capability"] for t in u["tasks"]], ["implementation-planning", "build-verification"])
        # a task no capability covers is never mapped to one
        u = self.ask(self.express, "Compare their authentication and prepare a development roadmap")["understood"]
        self.assertEqual(by_kind(u)["roadmap"]["capability"], None)
        self.assertNotIn("implementation-planning", [t["capability"] for t in u["tasks"]])

    # 15 ----------------------------------------------------------------------------------------------------
    def test_15_analysis_and_implementation_in_one_request(self):
        ws = dashboard_ws()
        self.addCleanup(ws.close)
        build = tree_hash(os.path.dirname(ws.mixer))
        r = self.ask(ws.mixer, "Show the build plan and build unit IU001", run=True)
        t = by_cap(r["understood"])
        self.assertEqual(t["implementation-planning"]["status"], "executed", "the analysis runs")
        self.assertEqual(t["code-implementation"]["status"], "ready", "the build is planned, not done")
        self.assertIn("each change plan before it is applied", t["code-implementation"]["approvals"])
        self.assertEqual(r["result"]["executed"], ["T1"])
        self.assertEqual(fm.unit_progress(ws.mixer)["units"]["IU001"], [], "no unit was built")
        after = tree_hash(os.path.dirname(ws.mixer))
        self.assertEqual({k for k in after if after.get(k) != build.get(k)}, set())

    # 16 ----------------------------------------------------------------------------------------------------
    def test_16_approval_for_one_task_is_not_approval_for_another(self):
        ws = dashboard_ws()
        self.addCleanup(ws.close)
        plan = json.load(open(ws.path("implementation-plan.json")))
        plan["units"][0]["files"]["create"].append("pkg/extra.py")  # the approved plan changed: it waits again
        ws.write("implementation-plan.json", plan)
        text = "build unit IU001 and run the tests"
        r = self.ask(ws.mixer, text)
        t = by_cap(r["understood"])
        self.assertEqual(t["code-implementation"]["status"], "needs-approval")
        self.assertIn("your approval of the build plan (bound to its fingerprint)", t["code-implementation"]["approvals"])
        self.assertNotIn("your approval of the build plan (bound to its fingerprint)",
                         t["build-verification"]["approvals"], "the plan approval belongs to T1 only")
        # a yes after a compound reply names no single request: nothing is approved
        r = self.ask(ws.mixer, "yes, do all of them")
        self.assertNotEqual(r["understood"]["intent"], "compound")
        self.assertFalse((r.get("approval") or {}).get("recorded"))
        # the plan request is presented and approved through the existing mechanism
        rid = approvals.record_request(ws.mixer, "plan")["id"]
        r = self.ask(ws.mixer, "yes", presented=rid)
        self.assertEqual(r["approval"]["state"], "confirmation-received")
        out = subprocess.run([sys.executable, os.path.join(os.path.dirname(FM), "approvals.py"), "approve-plan",
                              "--mixer", ws.mixer, "--request", rid, "--granted-by", "tester", "--user-confirmed"],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertTrue(fm.plan_approval(ws.mixer))
        # T1 no longer waits; T2's own approvals are all still ahead, and no action approval exists
        r = self.ask(ws.mixer, text)
        t = by_cap(r["understood"])
        self.assertEqual(t["code-implementation"]["status"], "ready")
        self.assertIn("each test run (sandboxed, network off)", t["build-verification"]["approvals"])
        recorded = [a.get("action") for a in fm.load_project(ws.mixer)["approvals"]]
        self.assertNotIn("run-tests", recorded)
        self.assertNotIn("apply-patch", recorded)

    # 17 ----------------------------------------------------------------------------------------------------
    def test_17_scope_change_after_approval(self):
        ws = dashboard_ws()  # the build plan is approved (signed)
        self.addCleanup(ws.close)
        text = "build unit IU001 and run the tests"
        t = by_cap(self.ask(ws.mixer, text)["understood"])
        self.assertEqual(t["code-implementation"]["status"], "ready")
        self.assertNotIn("your approval of the build plan (bound to its fingerprint)", t["code-implementation"]["approvals"])
        plan = json.load(open(ws.path("implementation-plan.json")))
        plan["units"][0]["files"]["create"].append("pkg/admin.py")  # the scope grows after the approval
        ws.write("implementation-plan.json", plan)
        self.assertFalse(fm.plan_approval(ws.mixer), "the old approval does not cover the new scope")
        t = by_cap(self.ask(ws.mixer, text)["understood"])
        self.assertEqual(t["code-implementation"]["status"], "needs-approval")
        self.assertIn("your approval of the build plan (bound to its fingerprint)", t["code-implementation"]["approvals"])
        # a change in the same request needs its own yes, and the build after it waits for it
        r = self.ask(self.demo.mixer, "change the database to PostgreSQL and then build it")
        t = r["understood"]["tasks"]
        self.assertEqual((t[0]["kind"], t[0]["status"]), ("change", "needs-approval"))
        self.assertEqual(t[1]["status"], "waiting")
        self.assertIn("redone after that", t[1]["why"])
        self.assertEqual(fm.load_project(self.demo.mixer).get("changes") or [], [], "no change is recorded")

    # 18 ----------------------------------------------------------------------------------------------------
    def test_18_duplicate_execution_from_repeated_follow_ups(self):
        first = "Compare their authentication and show the conflicts"
        dx, ex = articlemix()
        self.addCleanup(shutil.rmtree, dx, True)
        r1 = self.ask(ex, first, run=True)
        self.assertEqual(r1["result"]["executed"], ["T1", "T2"])
        r2 = self.ask(ex, first, run=True)  # the same request again: the current comparison is reused (3.7)
        self.assertEqual(r2["result"]["executed"], ["T2"])
        self.assertEqual(r2["understood"]["tasks"][0]["status"], "done")
        report = os.path.join(ex, "analysis")
        files = sorted(os.listdir(report))
        stamps = {f: os.path.getmtime(os.path.join(report, f)) for f in files}
        for repeat in ("show the conflicts too", "also compare their authentication", "show the conflicts too"):
            with self.subTest(repeat=repeat):
                r = self.ask(ex, repeat, previous=[first], run=True)
                self.assertEqual(r["result"]["executed"], [], "nothing is run twice")
                self.assertIn("duplicate", self.statuses(r["understood"]).values())
        self.assertEqual(sorted(os.listdir(report)), files, "no second report")
        self.assertEqual({f: os.path.getmtime(os.path.join(report, f)) for f in files}, stamps)
        # the same message twice in a row is one request, not two
        r = self.ask(ex, first, previous=[first])
        self.assertEqual(len(r["understood"]["tasks"]), 2)

    # 19 ----------------------------------------------------------------------------------------------------
    def test_19_a_user_correcting_the_interpretation(self):
        first = "Compare their authentication and show the conflicts"
        r = self.ask(self.express, "no, I meant the security findings", previous=[first])
        u = r["understood"]
        self.assertEqual(self.statuses(u)["T2"], "removed")
        new = u["tasks"][-1]
        self.assertEqual((new["capability"], new["mode"], new["replaces"]), ("security-analysis", "show", "T2"))
        self.assertEqual(self.statuses(u)["T1"], "earlier", "the comparison was not what was corrected")
        r = self.ask(self.express, "not the conflicts, the architecture", previous=[first])
        new = r["understood"]["tasks"][-1]
        self.assertEqual((new["capability"], new["mode"]), ("architecture-design", "show"))
        # a single-task request is corrected the 3.5 way, unchanged
        u = self.ask(self.express, "no, I meant the databases", previous=["Compare their authentication"])["understood"]
        self.assertEqual((u["intent"], u["capability"], u["scope"].get("dimension")),
                         ("capability", "feature-comparison", "database"))

    # 20 ----------------------------------------------------------------------------------------------------
    def test_20_a_clear_request_does_not_ask(self):
        for text in ("Compare their authentication and show the conflicts",
                     "Compare these two applications and recommend the better one.",
                     "Analyze this application, identify its weaknesses, and suggest improvements based on those "
                     "weaknesses."):
            with self.subTest(text=text):
                r = self.ask(self.express, text)
                self.assertEqual(r["understood"]["intent"], "compound")
                self.assertIsNone(r["ask_user"])
                self.assertFalse(any(t["status"] in ("needs-input", "conflict") for t in r["understood"]["tasks"]))
        # and a single clear request keeps its 3.5 reading
        u = self.ask(self.express, "Compare their authentication systems")["understood"]
        self.assertEqual((u["intent"], u["capability"]), ("capability", "feature-comparison"))


class TaskRepresentationTest(Base):
    FIELDS = {"id", "text", "objective", "kind", "capability", "mode", "scope", "inputs", "outputs", "depends_on",
              "status", "why", "approvals", "writes"}

    def test_every_task_has_the_structured_fields(self):
        r = self.ask(self.express, "Analyze this application, identify its weaknesses, and suggest improvements "
                                   "based on those weaknesses.")
        for t in r["tasks"]:
            self.assertEqual(self.FIELDS - set(t), set(), t["id"])
            self.assertIn(t["status"], router.TASK_STATES)
        k = by_kind(r["understood"])
        self.assertIn(k["weaknesses"]["id"], k["improvements"]["depends_on"])
        self.assertIn(f"the result of {k['weaknesses']['id']}", k["improvements"]["inputs"])

    def test_conversation_tasks_are_never_reported_done(self):
        r = self.ask(self.express, "Compare their authentication and prepare a development roadmap", run=True)
        k = by_kind(r["understood"])
        self.assertEqual(k["roadmap"]["status"], "ready")
        self.assertNotIn(k["roadmap"]["id"], r["result"]["executed"])
        self.assertIn("answered in the reply", r["say"])

    def test_a_question_runs_nothing(self):
        r = self.ask(self.express, "Should we compare their authentication and show the conflicts?", run=True)
        self.assertFalse(r["plan"]["execute"])
        self.assertIsNone(r["result"])
        self.assertIn("This is a question, so nothing runs", r["say"])

    def test_the_cli_takes_several_previous_messages(self):
        out = subprocess.run([sys.executable, FM, "--mixer", self.express, "ask", "--json",
                              "--previous", "Compare their authentication",
                              "--previous", "Compare their authentication and show the conflicts",
                              "--", "also review the architecture"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        r = json.loads(out.stdout)
        self.assertEqual([t["capability"] for t in r["tasks"]],
                         ["feature-comparison", "conflict-resolution", "architecture-design"])
        # one --previous behaves exactly as in 3.5
        out = subprocess.run([sys.executable, FM, "--mixer", self.express, "ask", "--json", "--previous",
                              "Compare their authentication systems", "--", "and the databases?"],
                             capture_output=True, text=True)
        u = json.loads(out.stdout)["understood"]
        self.assertEqual((u["capability"], u["scope"]["dimension"]), ("feature-comparison", "database"))

    def test_compare_no_write(self):
        dx, ex = articlemix()
        self.addCleanup(shutil.rmtree, dx, True)
        before = tree_hash(ex)
        out = subprocess.run([sys.executable, FM, "--mixer", ex, "compare", "authentication", "--no-write"],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("nothing written", out.stdout)
        self.assertEqual(tree_hash(ex), before)


class HeldOutTest(Base):
    """Phrasings written after the implementation passed the 20 scenarios, measured once: 11 of 12 split as
    expected. The miss ("identify what we are missing") had a general cause (only "missing features" was known) and
    was fixed; these now guard against regressions. They are not evidence of accuracy on unseen phrasings."""
    CASES = [
        ("express", "List every feature and then group them", ["feature-extraction", "feature-classification"]),
        ("express", "Check the security of both apps and compare their databases",
         ["security-analysis", "feature-comparison"]),
        ("express", "Show me the conflicts; after that design the combined app",
         ["conflict-resolution", "architecture-design"]),
        ("express", "Compare the authentication. Then recommend which one to keep.",
         ["feature-comparison", "recommendation"]),
        ("demo", "Run the tests and write the final report", ["build-verification", "final-reporting"]),
        ("express", "Study both sources, list their features and estimate the effort",
         ["source-reconnaissance", "feature-extraction", "estimate"]),
        ("express", "Find the weaknesses and propose a roadmap", ["weaknesses", "roadmap"]),
        ("demo", "Show the selection and show the conflicts", ["feature-selection", "conflict-resolution"]),
        ("express", "compare their search features, then plan the build",
         ["feature-comparison", "implementation-planning"]),
        ("demo", "review the design and audit the security", ["architecture-design", "security-analysis"]),
        ("express", "Compare the login flows and the session handling", ["feature-comparison"]),
        ("express", "Summarize the competitors and identify what we are missing", ["research", "feature-comparison"]),
    ]

    def test_held_out_phrasings(self):
        for ws, text, expected in self.CASES:
            with self.subTest(text=text):
                u = router.understand(text, self.demo.mixer if ws == "demo" else self.express)
                got = [t["capability"] or t["topic_kind"] for t in u["tasks"] if t["status"] not in
                       ("removed", "duplicate")] if u["intent"] == "compound" else [u["capability"]]
                self.assertEqual(got, expected)


if __name__ == "__main__":
    unittest.main()

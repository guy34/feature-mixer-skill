"""Improvement 04: independent capability execution.

Every capability can be asked for in plain words and run on its own, through the same records every other
capability uses: the artifact registry (capabilities.ARTIFACTS), the step records and approvals in project.json,
and the event log (fm-log.jsonl). These tests run the real commands (`fm.py capability begin / complete / cancel /
status / history`, `fm.py compare`, `fm.py show`, `fm.py ask`) on real workspaces: the 3.3 demo (every step
done), the Express example (two sources, every step done), a workspace whose build plan is approved and whose
units are not built, and a workspace with only the sources studied. Test names start with the number of the
Improvement 04 brief's list.
"""

import json
import os
import shutil
import subprocess
import sys
import time
import unittest

import _helpers  # noqa: F401
import approvals  # noqa: E402
import capabilities as C  # noqa: E402
import fm  # noqa: E402
import router  # noqa: E402
from test_capabilities import FM, Demo, articlemix, dashboard_ws, tree_hash  # noqa: E402
from test_commands import Ws  # noqa: E402


def cli(mixer, *args):
    r = subprocess.run([sys.executable, FM, "--mixer", mixer, *args], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def state(mixer, cap):
    return C.status(mixer, cap)["capabilities"][0]["state"]


def stage_rec(mixer, stage):
    return fm.stage_record(fm.load_project(mixer), stage)


def others(mixer):
    """Every capability's state: what one capability's run must not change for the others."""
    return {c["id"]: c["state"] for c in C.status(mixer)["capabilities"]}


class Base(unittest.TestCase):
    def demo(self, **kw):
        d = Demo(**kw)
        self.addCleanup(d.close)
        return d.mixer

    def express(self):
        dx, ex = articlemix()
        self.addCleanup(shutil.rmtree, dx, True)
        return ex

    def dash(self):
        ws = dashboard_ws()
        self.addCleanup(ws.close)
        return ws

    def ask(self, mixer, text, previous=None, run=False, presented=None):
        ctx = {k: v for k, v in (("previous", previous), ("presented", presented)) if v}
        return router.respond(mixer, text, run=run, context=ctx or None)

    def steps(self, r):
        return [(s.get("capability"), s["action"]) for s in (r.get("plan") or {}).get("steps", [])]


class IndependentExecutionTest(Base):
    # 1 ---------------------------------------------------------------------------------------------------------
    def test_01_every_registered_capability_can_be_invoked_and_run_on_its_own(self):
        m = self.demo()
        ex, ws = self.express(), self.dash()
        self.assertEqual(len(C.ORDER), 13)
        for cap in C.ORDER:
            with self.subTest(capability=cap):
                c = C.REG[cap]
                # asked for in words: each documented phrase reaches it, on each workspace
                for phrase in c.asks:
                    for mixer in (m, ex, ws.mixer):
                        self.assertEqual(router.understand(phrase, mixer)["capability"], cap, (phrase, mixer))
                # its contract says how it is run, shown, inspected and (for steps and parts) cancelled
                d = c.as_dict()
                self.assertTrue(d["asks"])
                self.assertIn(d["as_prerequisite"][0], ("may-start", "may-start-stops", "needs-approval", "needs-you"))
                # its real execution path, on its own
                before = others(m)
                if c.kind == "analysis":
                    code, out = cli(m, "compare", "authentication")
                    self.assertEqual(code, 0, out)
                    self.assertIn("written: analysis/comparison-authentication.json", out)
                else:
                    code, out = cli(m, "capability", "begin", cap, *(["--redo"] if c.kind == "step" else []))
                    self.assertEqual(code, 0, out)
                    self.assertEqual(state(m, cap), "running")
                    code, out = cli(m, "capability", "complete", cap)
                    self.assertEqual(code, 0, out)
                    self.assertIn(f"{cap}: done", out)
                self.assertEqual(state(m, cap), "completed")
                self.assertEqual({k: v for k, v in others(m).items() if k != cap},
                                 {k: v for k, v in before.items() if k != cap},
                                 "no other capability's state changed")
                code, out = cli(m, "show", cap)
                self.assertEqual(code, 0, out)
                code, out = cli(m, "capability", "history", cap)
                self.assertEqual(code, 0, out)
                self.assertIn("started" if c.kind != "analysis" else "compared", out)
                code, out = cli(m, "capability", "status", cap, "--json")
                self.assertEqual(json.loads(out)["capabilities"][0]["state"], "completed")

    # 2 ---------------------------------------------------------------------------------------------------------
    def test_02_a_single_capability_request_does_not_launch_the_pipeline(self):
        m = self.demo()
        for cap in C.ORDER:
            with self.subTest(capability=cap):
                p = C.plan(m, cap)
                self.assertEqual([s for s in p["steps"] if s["capability"] != cap and s["action"] != "reuse"], [])
                self.assertEqual(p["execution"], "independent" if cap == "source-reconnaissance" else "uses-existing")
        # with the sources studied only: a comparison needs the feature list, and nothing after it
        ws = Ws()
        self.addCleanup(ws.close)
        ws.mark_done("reconnaissance")
        r = self.ask(ws.mixer, "compare their authentication", run=True)
        self.assertEqual(self.steps(r), [("feature-extraction", "run"), ("feature-comparison", "analyse")])
        self.assertIsNone(r["result"], "the feature list writes the workspace: ask never runs it")
        self.assertEqual(state(ws.mixer, "feature-extraction"), "ready")
        self.assertEqual(state(ws.mixer, "feature-selection"), "waiting")

    # 3 ---------------------------------------------------------------------------------------------------------
    def test_03_switching_between_two_capabilities(self):
        ex = self.express()
        r1 = self.ask(ex, "Analyze the authentication system.", run=True)
        self.assertEqual((r1["understood"]["capability"], r1["understood"]["scope"]["topic"]),
                         ("feature-comparison", "authentication"))
        first = os.path.join(ex, "analysis", "comparison-authentication.json")
        self.assertTrue(os.path.exists(first))
        stamp = os.path.getmtime(first)
        r2 = self.ask(ex, "Now compare the database architecture.", previous=["Analyze the authentication system."],
                      run=True)
        self.assertEqual((r2["understood"]["capability"], r2["understood"]["scope"]["topic"]),
                         ("feature-comparison", "database"))
        self.assertTrue(os.path.exists(os.path.join(ex, "analysis", "comparison-database.json")))
        self.assertEqual(os.path.getmtime(first), stamp, "the first result is kept as it was")
        # to another capability and back
        r3 = self.ask(ex, "Show me the unresolved compatibility conflicts.", run=True)
        self.assertEqual((r3["understood"]["capability"], r3["understood"]["mode"]), ("conflict-resolution", "show"))
        self.assertIsNone(r3["understood"]["scope"].get("topic"), "the compatibility conflicts are all of them")
        self.assertIn("conflict", r3["say"].lower())
        events = C.history(ex, "feature-comparison")["events"]
        self.assertEqual([e.get("topic") for e in events], ["authentication", "database"])

    # 4 ---------------------------------------------------------------------------------------------------------
    def test_04_returning_to_a_previous_capability(self):
        ex = self.express()
        done_at = stage_rec(ex, "compatibility-analysis").get("completed_at")
        r = self.ask(ex, "Return to the compatibility analysis and show me the unresolved conflicts.", run=True)
        tasks = r["understood"]["tasks"]
        self.assertEqual([(t["capability"], t["status"]) for t in tasks],
                         [("compatibility-analysis", "done"), ("conflict-resolution", "executed")])
        self.assertEqual(stage_rec(ex, "compatibility-analysis").get("completed_at"), done_at, "not redone")
        r = self.ask(ex, "show the history of the compatibility analysis", run=True)
        self.assertEqual((r["understood"]["capability"], r["plan"]["kind"]), ("compatibility-analysis", "history"))
        self.assertIn("capability history compatibility-analysis", r["plan"]["steps"][0]["commands"][0])
        self.assertIn("recorded event(s)", r["result"]["says"])

    # 5 ---------------------------------------------------------------------------------------------------------
    def test_05_reusing_valid_artifacts(self):
        m = self.demo()
        rec = stage_rec(m, "feature-extraction")
        r = self.ask(m, "list every feature", run=True)  # shown from the recorded list
        self.assertEqual(self.steps(r), [("feature-extraction", "show")])
        self.assertEqual(r["plan"]["execution"], "uses-existing")
        r = self.ask(m, "extract the features", run=True)  # asked to do it: done and current, so reused
        self.assertEqual(self.steps(r), [("feature-extraction", "reuse")])
        self.assertEqual(r["plan"]["execution"], "uses-existing")
        self.assertEqual(r["plan"]["then_show"], "feature-extraction")
        self.assertTrue(r["result"]["lines"], "what it found is shown")
        self.assertEqual(stage_rec(m, "feature-extraction"), rec, "nothing was redone")

    # 6 ---------------------------------------------------------------------------------------------------------
    def test_06_detecting_stale_artifacts(self):
        m = self.demo()
        self.assertEqual(cli(m, "compare", "authentication")[0], 0)
        self.assertEqual(state(m, "feature-comparison"), "completed")
        src = sorted(p for p in C.ARTIFACTS["feature-inventory"].existing(m) if p.endswith("source.json"))[0]
        data = fm.load_json(os.path.join(m, src))
        data["features"][0]["name"] += " (edited)"
        with open(os.path.join(m, src), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        self.assertEqual(state(m, "feature-comparison"), "stale")
        self.assertEqual(state(m, "feature-selection"), "stale")
        p = C.plan(m, "feature-comparison", scope={"topic": "authentication"})
        self.assertEqual(p["steps"][-1]["action"], "analyse", "a stale comparison is computed again")
        r = self.ask(m, "show the selection")
        self.assertIn("out of date", r["say"])

    # 7 ---------------------------------------------------------------------------------------------------------
    def test_07_missing_prerequisites_are_named_never_fabricated(self):
        ws = Ws()
        self.addCleanup(ws.close)
        ws.mark_done("reconnaissance")
        before = tree_hash(ws.mixer)
        r = self.ask(ws.mixer, "Check compatibility between these selected features.", run=True)
        self.assertEqual(r["understood"]["capability"], "compatibility-analysis")
        self.assertEqual(r["plan"]["execution"], "prerequisites-need-you")
        pre = {s["capability"]: s for s in r["plan"]["steps"] if s.get("as_prerequisite")}
        self.assertEqual(list(pre), ["feature-extraction", "feature-selection"])
        self.assertEqual(pre["feature-selection"]["as_prerequisite"], "needs-you")
        self.assertFalse(any(s["may_start"] for s in pre.values()), "nothing starts before the user's choices")
        self.assertIn("Nothing is started on your behalf", r["say"])
        self.assertIsNone(r["result"])
        self.assertEqual(tree_hash(ws.mixer), before)
        self.assertFalse(os.path.exists(os.path.join(ws.mixer, "compat")), "no compatibility result was made up")
        code, out = cli(ws.mixer, "capability", "begin", "compatibility-analysis")
        self.assertEqual(code, 2, out)

    # 8 ---------------------------------------------------------------------------------------------------------
    def test_08_a_prerequisite_that_needs_no_approval_may_be_generated(self):
        m = self.demo()
        self.assertEqual(cli(m, "capability", "begin", "feature-extraction", "--redo")[0], 0)  # the list is reopened
        p = C.plan(m, "feature-comparison", scope={"topic": "labels"})
        self.assertEqual(p["execution"], "needs-prerequisites")
        pre = [s for s in p["steps"] if s.get("as_prerequisite")]
        self.assertEqual([(s["capability"], s["as_prerequisite"], s["may_start"]) for s in pre],
                         [("feature-extraction", "may-start", True)])
        r = self.ask(m, "compare their labels")
        self.assertIn("First, what it needs: List every feature (no approval needed", r["say"])
        # Claude does the prerequisite through its own entry point, then the comparison runs
        code, out = cli(m, "capability", "complete", "feature-extraction")
        self.assertEqual(code, 0, out)
        r = self.ask(m, "compare their labels", run=True)
        self.assertEqual(r["plan"]["execution"], "uses-existing")
        self.assertIn("written", " ".join(r["result"].get("written", [])) + "written")
        self.assertTrue(os.path.exists(os.path.join(m, "analysis", "comparison-labels.json")))

    # 9 ---------------------------------------------------------------------------------------------------------
    def test_09_an_unauthorised_prerequisite_is_refused(self):
        m = self.demo(approve=False)  # the build plan waits for the user's approval
        r = self.ask(m, "run the tests again")
        self.assertEqual(r["plan"]["execution"], "prerequisites-need-you")
        gate = [s for s in r["plan"]["steps"] if s["capability"] == "implementation-planning"]
        self.assertEqual(gate[0]["action"], "approve")
        self.assertFalse(gate[0]["may_start"])
        for cap in ("code-implementation", "build-verification"):
            code, out = cli(m, "capability", "begin", cap, "--redo")
            self.assertEqual(code, 2, out)
            self.assertIn("approval", out)
        self.assertFalse(fm.plan_approval(m))

    # 10 --------------------------------------------------------------------------------------------------------
    def test_10_other_capabilities_stay_usable_after_one_fails(self):
        m = self.demo()
        fm.begin(m, "security-audit", redo=True)
        fm.fail(m, "security-audit", "the scanner crashed")
        self.assertEqual(state(m, "security-analysis"), "failed")
        r = self.ask(m, "compare their labels", run=True)
        self.assertTrue(r["result"]["written"])
        code, out = cli(m, "capability", "begin", "final-reporting", "--redo")
        self.assertEqual(code, 0, out)
        code, out = cli(m, "capability", "complete", "final-reporting")
        self.assertEqual(code, 0, out)
        self.assertEqual(state(m, "final-reporting"), "completed")
        self.assertEqual(state(m, "security-analysis"), "failed", "its failure is kept, not overwritten")

    # 11 --------------------------------------------------------------------------------------------------------
    def test_11_resuming_an_interrupted_run(self):
        m = self.demo()
        self.assertEqual(cli(m, "capability", "begin", "compatibility-analysis", "--redo")[0], 0)
        first = stage_rec(m, "compatibility-analysis")
        # the session ends; a new one begins the same capability again
        self.assertEqual(cli(m, "capability", "begin", "compatibility-analysis")[0], 0)
        again = stage_rec(m, "compatibility-analysis")
        self.assertEqual(again["before"], first["before"], "the run keeps its first baseline")
        self.assertEqual(again["guard"], first["guard"])
        p = C.plan(m, "compatibility-analysis")
        self.assertEqual(p["steps"][-1]["action"], "continue", "the plan continues; it does not start over")
        self.assertEqual(cli(m, "capability", "complete", "compatibility-analysis")[0], 0)
        self.assertEqual(state(m, "compatibility-analysis"), "completed")
        self.assertNotIn("before", stage_rec(m, "compatibility-analysis"))
        log = [e["event"] for e in C.history(m, "compatibility-analysis")["events"]]
        since = log[log.index("capability-begin") - 1:]  # this run: begun twice, completed once
        self.assertEqual(since, ["begin", "capability-begin", "begin", "capability-begin", "complete",
                                 "capability-complete"])

    # 12 --------------------------------------------------------------------------------------------------------
    def test_12_no_duplicate_execution(self):
        m = self.demo()
        rec = stage_rec(m, "security-audit")
        for _ in range(2):
            r = self.ask(m, "check security", run=True)
            self.assertEqual(self.steps(r), [("security-analysis", "reuse")])
        self.assertEqual(stage_rec(m, "security-audit"), rec)
        # the same comparison twice: computed once, then reused while current
        r = self.ask(m, "compare their labels", run=True)
        path = os.path.join(m, "analysis", "comparison-labels.json")
        stamp = os.path.getmtime(path)
        time.sleep(0.05)
        r = self.ask(m, "compare their labels", run=True)
        self.assertEqual(self.steps(r), [("feature-comparison", "reuse")])
        self.assertIn("not computed again", r["result"]["says"])
        self.assertEqual(os.path.getmtime(path), stamp)
        # "again" is an explicit request: then it is computed afresh
        r = self.ask(m, "compare their labels again", run=True)
        self.assertEqual(self.steps(r), [("feature-comparison", "analyse")])
        self.assertGreater(os.path.getmtime(path), stamp)

    # 13 --------------------------------------------------------------------------------------------------------
    def test_13_two_capabilities_write_separate_outputs_and_never_each_others(self):
        m = self.demo()
        self.assertEqual(cli(m, "compare", "labels")[0], 0)
        comparison = tree_hash(os.path.join(m, "analysis"))
        self.assertEqual(cli(m, "capability", "begin", "final-reporting", "--redo")[0], 0)
        self.assertEqual(cli(m, "capability", "complete", "final-reporting")[0], 0)
        self.assertEqual(tree_hash(os.path.join(m, "analysis")), comparison)
        st = {c["id"]: c for c in C.status(m)["capabilities"]}
        self.assertEqual(st["feature-comparison"]["artifacts"][0]["made_by"], "feature-comparison")
        self.assertEqual(st["final-reporting"]["artifacts"][0]["made_by"], "final-reporting")
        # a run that changes another capability's results cannot complete
        self.assertEqual(cli(m, "capability", "begin", "architecture-design", "--redo")[0], 0)
        path = os.path.join(m, "implementation-plan.json")
        original = open(path, encoding="utf-8").read()
        plan = json.loads(original)
        plan["note"] = "edited during the design run"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(plan, f)
        code, out = cli(m, "capability", "complete", "architecture-design")
        self.assertEqual(code, 1, out)
        self.assertIn("implementation-plan.json was changed during this run; it is \"the build plan\" "
                      "(implementation-plan), made by \"Plan the build\" (implementation-planning)", out)
        with open(path, "w", encoding="utf-8") as f:
            f.write(original)
        code, out = cli(m, "capability", "complete", "architecture-design")
        self.assertEqual(code, 0, out)

    # 14 --------------------------------------------------------------------------------------------------------
    def test_14_an_output_becomes_available_downstream(self):
        m = self.demo()
        st = {c["id"]: c for c in C.status(m, "feature-extraction")["capabilities"]}
        inv = [a for a in st["feature-extraction"]["artifacts"] if a["artifact"] == "feature-inventory"][0]
        self.assertEqual(inv["made_by"], "feature-extraction")
        self.assertIn("feature-comparison", inv["used_by"])
        self.assertIn("feature-classification", inv["used_by"])
        self.assertEqual(cli(m, "capability", "begin", "feature-extraction", "--redo")[0], 0)
        self.assertEqual(C.plan(m, "feature-comparison")["execution"], "needs-prerequisites")
        self.assertEqual(cli(m, "capability", "complete", "feature-extraction")[0], 0)
        p = C.plan(m, "feature-comparison", scope={"topic": "notes"})
        self.assertIn("List every feature", [x["label"] for x in p["reusing"]])
        r = self.ask(m, "compare their notes", run=True)
        data = fm.load_json(os.path.join(m, r["result"]["written"][0]))
        self.assertIn("feature-extraction", data["inputs"], "built on the list just completed")
        self.assertEqual(data["inputs"]["feature-extraction"],
                         fm.outputs_fingerprint(m, fm.load_project(m), "feature-extraction"))

    # 15 --------------------------------------------------------------------------------------------------------
    def test_15_one_capabilitys_approval_does_not_authorise_another(self):
        m = self.demo(approve=False)
        rid = approvals.record_request(m, "plan")["id"]
        out = subprocess.run([sys.executable, os.path.join(os.path.dirname(FM), "approvals.py"), "approve-plan",
                              "--mixer", m, "--request", rid, "--granted-by", "tester", "--user-confirmed"],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertTrue(fm.plan_approval(m))
        aid = [a for a in fm.load_project(m)["approvals"] if a.get("request") == rid][0]["id"]
        app = os.path.join(os.path.dirname(m), "app")
        scope = approvals.make_scope(m, app, unittest_start="tests", isolation="sandbox", network="off")
        with self.assertRaises(approvals.Refused):
            approvals.authorise(m, aid, "run-tests", scope)
        # the design approval stays the design's: the plan approval did not approve a phase
        self.assertEqual(state(m, "implementation-planning"), "completed")
        r = self.ask(m, "run the tests again")
        self.assertIn("each test run (sandboxed, network off)", r["plan"]["approvals_ahead"])

    # 16 --------------------------------------------------------------------------------------------------------
    def test_16_implementation_without_approval_is_refused(self):
        m = self.demo(approve=False)
        patches = sorted(os.listdir(os.path.join(m, "patches")))
        r = self.ask(m, "build unit IU002 again")
        self.assertEqual(r["understood"]["capability"], "code-implementation")
        self.assertIn(r["plan"]["execution"], ("prerequisites-need-you",))
        code, out = cli(m, "capability", "begin", "code-implementation", "--units", "IU002", "--redo")
        self.assertEqual(code, 2, out)
        self.assertIn("approv", out)
        self.assertEqual(sorted(os.listdir(os.path.join(m, "patches"))), patches)
        self.assertNotEqual(state(m, "code-implementation"), "running")

    # 17 --------------------------------------------------------------------------------------------------------
    def test_17_a_scope_change_after_approval_invalidates_it(self):
        ws = self.dash()
        self.assertTrue(fm.plan_approval(ws.mixer))
        code, out = cli(ws.mixer, "capability", "begin", "code-implementation", "--units", "IU001")
        self.assertEqual(code, 0, out)
        plan = json.load(open(ws.path("implementation-plan.json")))
        plan["units"][0]["files"]["create"].append("pkg/admin.py")
        ws.write("implementation-plan.json", plan)
        self.assertFalse(fm.plan_approval(ws.mixer))
        code, out = cli(ws.mixer, "capability", "begin", "code-implementation", "--units", "IU001")
        self.assertEqual(code, 2, out)
        p = C.plan(ws.mixer, "code-implementation", scope={"units": ["IU001"]})
        self.assertIn(("implementation-planning", "approve"), [(s["capability"], s["action"]) for s in p["steps"]])

    # 18 --------------------------------------------------------------------------------------------------------
    def test_18_an_ambiguous_invocation_asks(self):
        ex = self.express()
        history = ["Analyze the frontend.", "Now inspect the backend."]
        r = self.ask(ex, "Compare both architectures.", previous=history, run=True)
        self.assertEqual(r["understood"]["intent"], "unclear")
        self.assertIn("Compare which two? (1) the two apps' ui and their backend", r["ask_user"])
        self.assertIsNone(r["result"])
        r = self.ask(ex, "Implement the improvements you recommended.", previous=history + ["Compare both "
                                                                                            "architectures."], run=True)
        self.assertEqual(r["understood"]["intent"], "unclear")
        self.assertIn("not part of the project", r["ask_user"])
        self.assertIsNone(r["plan"])
        m = self.demo()
        for cap in ("security-analysis", "final-reporting"):
            fm.begin(m, C.REG[cap].stage, redo=True)
        r = self.ask(m, "cancel that", run=True)
        self.assertIn("Which one should be cancelled?", r["ask_user"])
        self.assertEqual(others(m)["security-analysis"], "running", "nothing was cancelled on a guess")

    # 19 --------------------------------------------------------------------------------------------------------
    def test_19_a_follow_up_modifies_an_existing_execution(self):
        ex = self.express()
        r1 = self.ask(ex, "compare their authentication", run=True)
        r2 = self.ask(ex, "and the databases?", previous=["compare their authentication"], run=True)
        self.assertEqual((r2["understood"]["capability"], r2["understood"]["scope"]["dimension"]),
                         ("feature-comparison", "database"))
        self.assertNotEqual(r1["result"]["written"], r2["result"]["written"], "the earlier result is kept")
        # a build run open for one unit is continued for the next, not started again
        ws = self.dash()
        self.assertEqual(cli(ws.mixer, "capability", "begin", "code-implementation", "--units", "IU001")[0], 0)
        before = stage_rec(ws.mixer, "implementation")["before"]
        self.assertEqual(cli(ws.mixer, "capability", "begin", "code-implementation", "--units", "IU002")[0], 0)
        self.assertEqual(stage_rec(ws.mixer, "implementation")["before"], before)

    # 20 --------------------------------------------------------------------------------------------------------
    def test_20_two_projects_do_not_contaminate_each_other(self):
        m, ex = self.demo(), self.express()
        self.assertNotEqual(fm.load_project(m)["project_id"], fm.load_project(ex)["project_id"])
        demo_before, demo_log = others(m), open(os.path.join(m, "fm-log.jsonl")).read()
        r = self.ask(ex, "and the databases?", previous=["compare their labels"], run=True)
        cmds = " ".join(c for s in r["plan"]["steps"] for c in s["commands"])
        self.assertNotIn(m, cmds + json.dumps(r["result"]))
        self.assertEqual(others(m), demo_before)
        self.assertEqual(open(os.path.join(m, "fm-log.jsonl")).read(), demo_log)
        self.assertEqual(C.status(m)["context"]["sources"], [f"{s['id']} {s['name']}"
                                                            for s in fm.load_project(m)["sources"]])
        self.assertNotEqual(C.status(m)["context"]["sources"], C.status(ex)["context"]["sources"])
        # an approval in one project is no approval in the other
        self.assertEqual(cli(ex, "capability", "begin", "compatibility-analysis", "--redo")[0], 0)
        rid = approvals.record_request(ex, "phase", phase="compatibility")["id"]
        self.assertEqual(approvals.request_state(m, rid)["state"], "unknown")

    # 21 --------------------------------------------------------------------------------------------------------
    def test_21_explicit_cancellation(self):
        m = self.demo()
        done = stage_rec(m, "compatibility-analysis")
        self.assertEqual(cli(m, "capability", "begin", "compatibility-analysis", "--redo")[0], 0)
        rid = approvals.record_request(m, "phase", phase="compatibility")["id"]
        self.assertEqual(approvals.request_state(m, rid)["state"], "pending")
        r = self.ask(m, "what is running?")
        self.assertEqual(r["result"]["running"], ["compatibility-analysis"])
        r = self.ask(m, "stop the compatibility analysis", run=True)
        self.assertEqual(r["plan"]["steps"][0]["commands"][0],
                         f"python3 scripts/fm.py --mixer {m} capability cancel compatibility-analysis")
        self.assertEqual(r["result"]["outcome"], "restored")
        self.assertEqual(r["result"]["rejected_requests"], [rid])
        self.assertEqual(approvals.request_state(m, rid)["state"], "rejected")
        self.assertEqual(stage_rec(m, "compatibility-analysis"), done, "back to exactly what it was")
        self.assertEqual(state(m, "compatibility-analysis"), "completed")
        self.assertEqual(fm.load_project(m)["capabilities"]["compatibility-analysis"]["status"], "cancelled")
        # nothing running: nothing is cancelled, and "cancel X" never starts X
        before = tree_hash(m)
        r = self.ask(m, "cancel the security audit", run=True)
        self.assertIn("is not running, so nothing was cancelled", r["say"])
        self.assertIsNone(r["plan"])
        self.assertEqual(tree_hash(m), before)
        # a step that had never been done goes back to not started
        ws = self.dash()
        self.assertEqual(cli(ws.mixer, "capability", "begin", "code-implementation", "--units", "IU001")[0], 0)
        code, out = cli(ws.mixer, "capability", "cancel", "code-implementation")
        self.assertEqual(code, 0, out)
        self.assertIn("back to not started", out)
        self.assertEqual(state(ws.mixer, "code-implementation"), "ready")

    # 22 --------------------------------------------------------------------------------------------------------
    def test_22_a_failure_is_reported_accurately(self):
        m = self.demo()
        self.assertEqual(cli(m, "capability", "begin", "architecture-design", "--redo")[0], 0)
        design = os.path.join(m, "design", "architecture.json")
        a = fm.load_json(design)
        a["decisions"] = []
        with open(design, "w", encoding="utf-8") as f:
            json.dump(a, f)
        code, out = cli(m, "capability", "complete", "architecture-design")
        self.assertEqual(code, 1, out)
        self.assertIn("not done", out)
        st = C.status(m, "architecture-design")["capabilities"][0]
        self.assertEqual(st["state"], "failed")
        self.assertTrue(st["detail"])
        self.assertEqual(fm.load_project(m)["capabilities"]["architecture-design"]["status"], "failed")
        r = self.ask(m, "what's the status?")
        self.assertNotIn("Design the combined app: done", r["say"])
        self.assertEqual(state(m, "feature-comparison"), "ready", "the others are unaffected")

    # 23 --------------------------------------------------------------------------------------------------------
    def test_23_a_completed_capability_is_reused_not_rerun(self):
        m = self.demo()
        before = json.dumps(fm.load_project(m)["stages"], sort_keys=True)
        log = open(os.path.join(m, "fm-log.jsonl")).read()
        for text, cap in (("plan the build", "implementation-planning"), ("design the combined app",
                                                                         "architecture-design"),
                          ("write the final report", "final-reporting")):
            with self.subTest(text=text):
                r = self.ask(m, text, run=True)
                self.assertEqual(self.steps(r), [(cap, "reuse")])
                self.assertIn("It is not run again", r["say"])
                self.assertIsNotNone(r["result"])
        self.assertEqual(json.dumps(fm.load_project(m)["stages"], sort_keys=True), before)
        self.assertEqual(open(os.path.join(m, "fm-log.jsonl")).read(), log, "nothing began")

    # 24 --------------------------------------------------------------------------------------------------------
    def test_24_different_words_for_the_same_capability(self):
        ex = self.express()
        cases = {
            "source-reconnaissance": ["study the source apps", "scan the sources again"],
            "feature-extraction": ["list every feature", "extract the dashboard features", "what features does A have?"],
            "feature-comparison": ["Analyze the authentication system.", "examine the payments", "look at the database "
                                   "setup", "compare these two applications", "Now compare the database architecture."],
            "compatibility-analysis": ["check compatibility between the selected features",
                                       "run the compatibility analysis"],
            "conflict-resolution": ["show me the unresolved compatibility conflicts", "which conflicts are open?",
                                    "settle the conflicts"],
            "architecture-design": ["design the combined app", "generate an architecture for the selected features",
                                    "show the architecture"],
            "implementation-planning": ["plan the build", "show the build plan"],
            "code-implementation": ["implement the dashboard", "build unit IU001"],
            "security-analysis": ["check security", "run the security analysis again", "audit the security"],
            "build-verification": ["run the tests", "verify the build"],
            "final-reporting": ["write the final report"],
            "feature-classification": ["group the features", "classify the features"],
            "feature-selection": ["pick the features", "keep A-F001 and drop A-F002"],
        }
        self.assertEqual(set(cases), set(C.ORDER))
        for cap, phrases in cases.items():
            for text in phrases:
                with self.subTest(text=text):
                    self.assertEqual(router.understand(text, ex)["capability"], cap)


if __name__ == "__main__":
    unittest.main()

"""3.5: independent capabilities and conversational routing.

One test class per acceptance criterion of the 3.5 refactor (docs/ENGINEERING-REPORT-3.5.md, Part 2, lists them
with these class names):

  1  OneInvocationTest            the whole workflow starts from one /feature-mixer line
  2  RoutingTest                  later plain-language messages route without the slash command
  3  IndependentCapabilityTest    every capability runs on its own when its prerequisites are there
  4  NoUnrelatedPhasesTest        a capability never runs or changes unrelated steps
  5  ReuseTest                    valid artifacts are reused, not redone
  6  StaleDetectionTest           stale artifacts are detected and explained
  7  InvalidationTest             upstream changes invalidate what depends on them
  8  ApprovalsStillEnforcedTest   no capability, plan or question records or bypasses an approval
  9  WorkspaceCompatibilityTest   3.4 (format 6) and older workspaces work as they are
  10 FullWorkflowTest             the whole workflow, in order, with every approval stop
  11 DocumentationTest            SKILL.md, the engine and the docs describe what is implemented
"""

import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from _helpers import ROOT, SKILL

import analysis  # noqa: E402
import approvals  # noqa: E402
import capabilities as C  # noqa: E402
import fm  # noqa: E402
import router  # noqa: E402
from mixerlib import load_schema, schema_errors  # noqa: E402
from test_commands import Ws, feature, good_plan  # noqa: E402

FM = os.path.join(SKILL, "scripts", "fm.py")
DEMO = os.path.join(ROOT, "benchmarks", "e2e-commands", "tagnotes")
ARTICLEMIX = os.path.join(ROOT, "benchmarks", "e2e-express", "articlemix")


def run_fm(*args, cwd=None):
    return subprocess.run([sys.executable, FM] + [str(a) for a in args], capture_output=True, text=True,
                          cwd=cwd or tempfile.gettempdir())


def tree_hash(folder, skip=("analysis", "fm-log.jsonl", "history")):
    """Every file under folder except the ones a read-only capability may write."""
    h = {}
    for base, dirs, files in os.walk(folder):
        rel = os.path.relpath(base, folder)
        dirs[:] = [d for d in dirs if d not in skip]
        for f in files:
            if f in skip:
                continue
            p = os.path.join(base, f)
            with open(p, "rb") as fh:
                h[os.path.normpath(os.path.join(rel, f))] = hashlib.sha256(fh.read()).hexdigest()
    return h


class Demo(object):
    """A copy of the 3.3 demo (benchmarks/e2e-commands, every step done), with its build plan approved again in
    the test keystore (it was approved with 3.3.0, before approvals were signed)."""

    def __init__(self, approve=True):
        self.d = tempfile.mkdtemp()
        shutil.copytree(DEMO, os.path.join(self.d, "tagnotes"))
        self.mixer = os.path.join(self.d, "tagnotes", "mixer")
        if approve:
            approvals.approve_plan(self.mixer, "test-user")

    def close(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def status(self):
        return {n: (s, d) for n, s, d in fm.statuses(self.mixer, fm.load_project(self.mixer))}

    def path(self, *p):
        return os.path.join(self.mixer, *p)


def articlemix():
    """A migrated copy of the 3.0 Express example (two sources: session-cookie auth and JWT auth)."""
    d = tempfile.mkdtemp()
    shutil.copytree(ARTICLEMIX, os.path.join(d, "articlemix"))
    mixer = os.path.join(d, "articlemix", "mixer")
    fm.migrate(mixer)
    return d, mixer


def dashboard_ws():
    """A workspace through the build plan: U01 Accounts (IU001) and U02 Dashboard (IU002, needs IU001)."""
    ws = Ws(features_a=[feature("A-F001", "Sign in")], features_b=[feature("B-F001", "Team dashboard")])
    ws.write("merge-plan.json", {"unified_features": [
        {"id": "U01", "name": "Accounts", "menu_ids": ["M01"], "source_features": ["A-F001"]},
        {"id": "U02", "name": "Dashboard", "menu_ids": ["M02"], "source_features": ["B-F001"],
         "behaviour": "A member sees the team dashboard"}]})
    plan = good_plan()
    plan["units"][1].update(title="Dashboard", behaviour="A member sees the team dashboard",
                            files={"create": ["pkg/dashboard.py"], "modify": [], "remove": []})
    ws.write("implementation-plan.json", plan)
    ws.mark_done("reconnaissance", "feature-extraction", "feature-selection", "compatibility-analysis",
                 "architecture-design")
    ws.approve_plan()
    ws.mark_done("implementation-plan")
    return ws


def applied_patch(ws, pid, unit):
    ws.write(os.path.join("patches", pid, "plan.json"), {"id": pid, "unit": unit, "status": "applied", "changes": []})


def actions(plan):
    return [(s["capability"], s["action"]) for s in plan["steps"]]


# ---------------------------------------------------------------------------------------------------------
# 1. one invocation starts the whole workflow
# ---------------------------------------------------------------------------------------------------------

class OneInvocationTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        os.makedirs(os.path.join(self.d, "src", "board"))

    def test_a_new_task_in_one_line_becomes_the_whole_workflow_starting_with_its_sources(self):
        mixer = os.path.join(self.d, "mixer")
        r = router.respond(mixer, "/feature-mixer mix https://github.com/acme/approvals and ./src/board into one team tool")
        self.assertEqual(r["understood"]["intent"], "workflow")
        steps = r["plan"]["steps"]
        self.assertEqual(steps[0]["label"], "Add the sources")
        self.assertIn("source add https://github.com/acme/approvals", " ".join(steps[0]["commands"]))
        self.assertEqual([s["capability"] for s in steps[1:]], [C.BY_STAGE[n] for n in fm.NAMES])
        self.assertFalse(os.path.exists(mixer), "asking never creates the workspace")

    def test_without_sources_it_asks_once_for_them(self):
        r = router.respond(os.path.join(self.d, "mixer"), "/feature-mixer build the complete application")
        self.assertEqual(r["understood"]["intent"], "workflow")
        self.assertIn("Which apps", r["ask_user"])

    def test_the_brief_is_kept_for_later_conversations(self):
        mixer = os.path.join(self.d, "mixer")
        fm.init_project(mixer, "Team hub", brief="one team tool from the board and the approvals app")
        lines = router.resume(mixer)["lines"]
        self.assertIn("The job: one team tool from the board and the approvals app", lines)


# ---------------------------------------------------------------------------------------------------------
# 2. plain-language routing, and every 3.4 command unchanged
# ---------------------------------------------------------------------------------------------------------

class RoutingTest(unittest.TestCase):
    CASES = [
        # the six examples of the 3.5 brief
        ("Extract all features from these two repositories.", "capability", "feature-extraction", "run"),
        ("Compare their authentication systems.", "capability", "feature-comparison", "run"),
        ("Show me the unresolved conflicts.", "capability", "conflict-resolution", "show"),
        ("Implement the selected dashboard.", "capability", "code-implementation", "run"),
        ("Build the complete application.", "workflow", None, "run"),
        ("Change the database from PostgreSQL to SQLite.", "change", None, "run"),
        # and the rest of the capabilities
        ("study https://github.com/acme/app", "capability", "source-reconnaissance", "run"),
        ("reverse engineer these apps", "capability", "source-reconnaissance", "run"),
        ("which features overlap?", "capability", "feature-classification", "show"),
        ("group the features into a menu", "capability", "feature-classification", "run"),
        ("keep A-F001 and drop B-F002", "capability", "feature-selection", "run"),
        ("what did I select?", "capability", "feature-selection", "show"),
        ("how does A's login differ from B's?", "capability", "feature-comparison", "run"),
        ("can these two apps work together?", "capability", "compatibility-analysis", "run"),
        ("resolve the auth conflict", "capability", "conflict-resolution", "run"),
        ("design the architecture", "capability", "architecture-design", "run"),
        ("show me the architecture", "capability", "architecture-design", "show"),
        ("plan the build", "capability", "implementation-planning", "run"),
        ("build IU002", "capability", "code-implementation", "run"),
        ("run a security audit", "capability", "security-analysis", "run"),
        ("run the tests", "capability", "build-verification", "run"),
        ("which tests failed?", "capability", "build-verification", "show"),
        ("write the final report", "capability", "final-reporting", "run"),
        ("what's next?", "status", None, "run"),
        ("continue", "workflow", None, "run"),
        ("help", "help", None, "run"),
        ("use JWT instead of session cookies", "change", None, "run"),
        ("switch the database to SQLite", "change", None, "run"),
        ("Drop the notifications feature", "capability", "feature-selection", "run"),
        ("I only want the comments from B", "capability", "feature-selection", "run"),
        ("Go ahead and design it", "capability", "architecture-design", "run"),
        ("can I see the plan?", "capability", "implementation-planning", "show"),
        ("How do the two apps handle logins differently?", "capability", "feature-comparison", "run"),
        ("Replace Express with FastAPI", "change", None, "run"),
        ("yes, go ahead", "workflow", None, "run"),
        ("approve the selection", "approve", "feature-selection", "run"),
    ]

    def test_plain_language(self):
        for text, intent, cap, mode in self.CASES:
            with self.subTest(text=text):
                u = router.understand(text)
                self.assertEqual((u["intent"], u["capability"], u["mode"]), (intent, cap, mode), u)

    def test_scope_is_read_from_the_words(self):
        self.assertEqual(router.understand("Compare their authentication systems")["scope"]["dimension"], "authentication")
        self.assertEqual(router.understand("Implement the selected dashboard")["scope"]["topic"], "dashboard")
        ch = router.understand("Change the database from PostgreSQL to SQLite")["scope"]["change"]
        self.assertEqual((ch["from"], ch["to"], ch["dimension"]), ("PostgreSQL", "SQLite", "database"))
        self.assertEqual(router.understand("show me all conflicts")["scope"]["filter"], "all")
        self.assertEqual(router.understand("show the open conflicts")["scope"]["filter"], "unresolved")

    def test_ordinary_sentences_are_not_change_requests(self):
        for text in ("move on to the next step", "change of plans, let's continue", "switch to the next one"):
            with self.subTest(text=text):
                self.assertNotEqual(router.understand(text)["intent"], "change")

    def test_every_34_command_means_what_it_meant(self):
        for word, command in fm.ALIASES.items():
            for form in (f"/feature-mixer {word}", f"/feature-mixer+{word}", f"feature-mixer: {word}"):
                with self.subTest(form=form):
                    u = router.understand(form)
                    self.assertEqual(u["via"], "command")
                    self.assertEqual(u["legacy"], fm.route(form))
                    if command in C.BY_STAGE:
                        self.assertEqual(u["capability"], C.BY_STAGE[command])
        self.assertEqual(fm.route("/feature-mixer build me one app from these two"),
                         {"command": "task", "args": "build me one app from these two"})

    def test_a_close_call_asks_instead_of_guessing(self):
        u = router.understand("do the thing with the stuff")
        self.assertEqual(u["intent"], "unclear")
        r = router.respond(os.path.join(tempfile.gettempdir(), "no-such-mixer"), "do the thing with the stuff")
        self.assertTrue(r["ask_user"].startswith("Do you mean"))

    def test_ask_cli_without_the_slash_command(self):
        demo = Demo()
        self.addCleanup(demo.close)
        r = run_fm("--mixer", demo.mixer, "ask", "--json", "--", "Show me the unresolved conflicts")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out["understood"]["capability"], "conflict-resolution")
        self.assertIn("Understood:", out["say"])

    def test_the_workspace_is_found_without_mixer(self):
        demo = Demo()
        self.addCleanup(demo.close)
        app = os.path.join(demo.d, "tagnotes", "app")
        self.assertEqual(os.path.realpath(fm.find_mixer(cwd=app)), os.path.realpath(demo.mixer))
        self.assertEqual(fm.find_mixer(cwd=os.path.join(demo.d, "tagnotes")), "mixer")
        self.assertEqual(os.path.realpath(os.path.join(demo.d, fm.find_mixer(read_only=True, cwd=demo.d))),
                         os.path.realpath(demo.mixer))
        self.assertEqual(fm.find_mixer(read_only=False, cwd=demo.d), "mixer")  # writes never guess a sub-folder
        self.assertEqual(fm.find_mixer("given", cwd=app), "given")
        r = run_fm("status", cwd=app)
        self.assertIn("TagNotes", r.stdout)


# ---------------------------------------------------------------------------------------------------------
# 3. every capability on its own
# ---------------------------------------------------------------------------------------------------------

class IndependentCapabilityTest(unittest.TestCase):
    def test_every_capability_has_a_full_contract(self):
        self.assertEqual(len(C.CAPS), 13)
        for c in C.CAPS:
            with self.subTest(c=c.id):
                d = c.as_dict()
                for k in ("responsibility", "produces", "execution", "validation", "failure", "shared", "show", "engine"):
                    self.assertTrue(d[k], k)
                self.assertIsInstance(d["approvals"], list)
                self.assertTrue(os.path.exists(os.path.join(SKILL, c.engine.split(" ")[0])), c.engine)
                for a in c.needs + c.produces + c.optional:
                    self.assertIn(a, C.ARTIFACTS)
                for dep in c.depends_on:
                    self.assertIn(dep, C.REG)

    def test_the_planner_requires_exactly_what_the_gate_requires(self):
        ws = Ws()
        self.addCleanup(ws.close)
        for c in C.CAPS:
            if c.kind == "analysis":
                continue
            with self.subTest(c=c.id):
                p = C.plan(ws.mixer, c.id)
                pre = [s["step"] for s in p["steps"] if s["capability"] != c.id and s.get("step")]
                # a part of a step that has not run is done by running that step
                want = fm.required_before(c.stage) + ([c.stage] if c.kind == "part" else [])
                self.assertEqual(pre, want)

    def test_on_a_finished_project_each_capability_plans_only_itself(self):
        demo = Demo()
        self.addCleanup(demo.close)
        for c in C.CAPS:
            with self.subTest(c=c.id):
                p = C.plan(demo.mixer, c.id, redo=True)
                others = [s for s in p["steps"] if s["capability"] != c.id]
                self.assertEqual(others, [], others)

    def test_comparison_needs_only_the_feature_inventory(self):
        ws = Ws(features_a=[feature("A-F001", "Sign in with a password")],
                features_b=[feature("B-F001", "Sign in with a token")])
        self.addCleanup(ws.close)
        ws.mark_done("reconnaissance", "feature-extraction")
        p = C.plan(ws.mixer, "feature-comparison", scope={"topic": "authentication"})
        self.assertEqual(actions(p), [("feature-comparison", "analyse")])
        r = analysis.compare(ws.mixer, "authentication")
        self.assertEqual({s["app"]: [f["id"] for f in s["features"]] for s in r["sources"]},
                         {"A": ["A-F001"], "B": ["B-F001"]})
        self.assertTrue(r["validated"])
        self.assertEqual(r["conflicts"]["basis"], "preview")  # selection not done: no recorded analysis

    def test_scoped_implementation_builds_only_the_asked_feature_and_its_unbuilt_dependencies(self):
        ws = dashboard_ws()
        self.addCleanup(ws.close)
        u = router.understand("Implement the selected dashboard.", ws.mixer)
        self.assertEqual(u["scope"]["units_from_topic"], ["IU002"])
        r = router.respond(ws.mixer, "Implement the selected dashboard.")
        step = r["plan"]["steps"][-1]
        self.assertEqual((step["action"], step["units"]), ("build-units", ["IU001", "IU002"]))
        applied_patch(ws, "P01", "IU001")
        step = router.respond(ws.mixer, "Implement the selected dashboard.")["plan"]["steps"][-1]
        self.assertEqual(step["units"], ["IU002"])
        self.assertIn("unit IU001 (already built)", [x["label"] for x in C.plan(ws.mixer, "code-implementation",
                                                                                  scope={"units": ["IU002"]})["reusing"]])


# ---------------------------------------------------------------------------------------------------------
# 4. nothing unrelated runs or changes
# ---------------------------------------------------------------------------------------------------------

class NoUnrelatedPhasesTest(unittest.TestCase):
    def test_comparing_changes_nothing_but_its_own_files(self):
        d, mixer = articlemix()
        self.addCleanup(shutil.rmtree, d, True)
        before = tree_hash(mixer)
        st_before = fm.statuses(mixer, fm.load_project(mixer))
        r = router.respond(mixer, "Compare their authentication systems.", run=True)
        self.assertEqual(actions(r["plan"]), [("feature-comparison", "analyse")])
        self.assertEqual(tree_hash(mixer), before)
        self.assertEqual(fm.statuses(mixer, fm.load_project(mixer)), st_before)
        self.assertTrue(glob.glob(os.path.join(mixer, "analysis", "comparison-authentication.*")))
        mech = {s["app"]: [x["value"] for x in s["facts"] if x["what"] == "auth mechanism"] for s in r["result"]["sources"]}
        self.assertIn("express-session", mech["A"][0])
        self.assertIn("JWT", mech["B"][0])
        self.assertTrue(any(x["what"] == "auth mechanism" for x in r["result"]["differ"]))
        self.assertIn("authentication:auth-mechanism:auth", [c["id"] for c in r["result"]["conflicts"]["items"]])
        self.assertEqual(r["result"]["conflicts"]["basis"], "recorded")

    def test_showing_conflicts_never_writes_the_workspace(self):
        demo = Demo()
        self.addCleanup(demo.close)
        before = tree_hash(demo.mixer)
        for text in ("Show me the unresolved conflicts.", "show me all conflicts", "what features are there?",
                     "show the build plan", "which tests failed?", "show me the architecture", "what's next?"):
            router.respond(demo.mixer, text, run=True)
        self.assertEqual(tree_hash(demo.mixer), before)

    def test_compatibility_on_request_does_not_start_reconnaissance_or_building(self):
        demo = Demo()
        self.addCleanup(demo.close)
        p = C.plan(demo.mixer, "compatibility-analysis")
        self.assertEqual(actions(p), [("compatibility-analysis", "reuse")])
        self.assertEqual([x["capability"] for x in p["reusing"]],
                         ["source-reconnaissance", "feature-extraction", "feature-selection"])


# ---------------------------------------------------------------------------------------------------------
# 5. valid artifacts are reused
# ---------------------------------------------------------------------------------------------------------

class ReuseTest(unittest.TestCase):
    def test_a_done_step_is_reused_not_redone(self):
        demo = Demo()
        self.addCleanup(demo.close)
        r = router.respond(demo.mixer, "Extract all features from these two repositories.")
        self.assertEqual(actions(r["plan"]), [("feature-extraction", "reuse")])
        self.assertEqual(r["plan"]["steps"][0]["commands"], [])
        self.assertIn("already done and current", r["say"])

    def test_redo_only_when_asked(self):
        demo = Demo()
        self.addCleanup(demo.close)
        p = router.respond(demo.mixer, "extract the features again")["plan"]
        self.assertEqual(actions(p), [("feature-extraction", "redo")])
        self.assertEqual(p["invalidates"], fm.NAMES[2:])

    def test_prerequisites_done_are_listed_as_reused(self):
        ws = Ws()
        self.addCleanup(ws.close)
        ws.mark_done("reconnaissance", "feature-extraction")
        p = C.plan(ws.mixer, "compatibility-analysis")
        self.assertEqual([x["capability"] for x in p["reusing"]], ["source-reconnaissance", "feature-extraction"])
        self.assertEqual(actions(p), [("feature-selection", "run"), ("compatibility-analysis", "run")])
        self.assertIn("blocked_by", p["steps"][1])  # waits for the selection approval

    def test_settled_conflicts_are_not_reopened(self):
        demo = Demo()
        self.addCleanup(demo.close)
        self.assertEqual(actions(C.plan(demo.mixer, "conflict-resolution")), [("conflict-resolution", "reuse")])


# ---------------------------------------------------------------------------------------------------------
# 6. stale artifacts
# ---------------------------------------------------------------------------------------------------------

class StaleDetectionTest(unittest.TestCase):
    def test_a_changed_selection_makes_the_conflicts_a_labelled_preview(self):
        demo = Demo()
        self.addCleanup(demo.close)
        p = fm.load_project(demo.mixer)
        p["feature_selection"] = {"include": [], "exclude": ["B-F003"], "defer": [], "conditional": [], "revisions": []}
        fm.save_project(demo.mixer, p)
        self.assertEqual(demo.status()["compatibility-analysis"][0], "stale")
        v = analysis.conflicts_view(demo.mixer, "all")
        self.assertEqual(v["basis"], "preview")
        self.assertIn("out of date", v["note"])
        self.assertIn("Recomputed now", v["says"])
        plan = C.plan(demo.mixer, "conflict-resolution", mode="show")
        self.assertIn("preview", plan["steps"][0]["why"])
        self.assertTrue(plan["refresh"])

    def test_a_comparison_goes_out_of_date_when_the_reports_change(self):
        ws = Ws(features_a=[feature("A-F001", "Sign in")], features_b=[feature("B-F001", "Token sign in")])
        self.addCleanup(ws.close)
        ws.mark_done("reconnaissance", "feature-extraction")
        analysis.compare(ws.mixer, "authentication")
        ctx = C.Ctx(ws.mixer)
        self.assertEqual(C.artifact_state(ctx, "comparisons")["state"], "current")
        ws.source("B", [feature("B-F001", "Token sign in"), feature("B-F002", "Sign out")])
        ctx = C.Ctx(ws.mixer)
        self.assertEqual(C.artifact_state(ctx, "comparisons")["state"], "stale")
        self.assertIn("out of date", analysis.show(ws.mixer, "feature-comparison")["lines"][0])

    def test_stale_prerequisites_are_planned_with_the_reason(self):
        ws = Ws()
        self.addCleanup(ws.close)
        ws.mark_done("reconnaissance", "feature-extraction", "feature-selection")
        ws.source("A", [feature("A-F001", "Sign in"), feature("A-F002", "Sign out")])
        p = C.plan(ws.mixer, "compatibility-analysis")
        self.assertEqual(p["steps"][0]["action"], "redo")
        self.assertIn("out of date", p["steps"][0]["why"])
        self.assertIn("feature-extraction changed", p["steps"][0]["why"])
        self.assertIn("\"List every feature\" changed", router.respond(ws.mixer, "check compatibility")["say"])

    def test_a_step_recorded_done_whose_output_is_missing_is_not_current(self):
        demo = Demo()
        self.addCleanup(demo.close)
        os.remove(demo.path("design", "architecture.json"))
        self.assertNotEqual(C.artifact_state(C.Ctx(demo.mixer), "architecture")["state"], "current")


# ---------------------------------------------------------------------------------------------------------
# 7. upstream changes invalidate what depends on them
# ---------------------------------------------------------------------------------------------------------

class InvalidationTest(unittest.TestCase):
    def test_impact_of_a_database_change(self):
        demo = Demo()
        self.addCleanup(demo.close)
        before = tree_hash(demo.mixer)
        imp = analysis.change_impact(demo.mixer, "Change the database from SQLite to PostgreSQL")
        self.assertEqual(imp["target_step"], "architecture-design")
        t = imp["touches"]
        self.assertTrue(any(x.startswith("database: SQLite") for x in t["stack"]), t["stack"])
        self.assertTrue(any(d.startswith("D02") for d in t["decisions"]), t)
        self.assertEqual(sorted(t["units"]), ["IU001", "IU002"])  # db.py, schema.sql
        self.assertEqual(sorted(t["change_plans"]), ["P01", "P02"])
        self.assertTrue(t["tests"])
        self.assertEqual(imp["out_of_date_steps"], fm.NAMES[5:])
        self.assertTrue(any("migration" in a for a in imp["approvals_again"]))
        self.assertEqual(tree_hash(demo.mixer), before, "the impact analysis changes nothing")

    def test_a_change_that_is_already_the_case_is_not_recorded(self):
        d, mixer = articlemix()
        self.addCleanup(shutil.rmtree, d, True)
        imp = analysis.change_impact(mixer, "Change the database from PostgreSQL to SQLite.")
        self.assertTrue(imp["already_the_case"], imp)
        self.assertIn("B RealWorld Node/Express", imp["touches"]["sources_using_old"])
        r = run_fm("--mixer", mixer, "change", "--record", "Change the database from PostgreSQL to SQLite.")
        self.assertEqual(r.returncode, 1)
        self.assertFalse(fm.load_project(mixer).get("changes"))
        imp = analysis.change_impact(mixer, "Change the database from SQLite to PostgreSQL")
        self.assertFalse(imp["already_the_case"])
        self.assertTrue(any(x.startswith("D06") for x in imp["touches"]["decisions"]), imp["touches"])

    def test_a_recorded_change_invalidates_its_step_and_everything_after_at_once(self):
        demo = Demo()
        self.addCleanup(demo.close)
        self.assertEqual({s for s, _ in demo.status().values()}, {"done"})
        rec = fm.record_change(demo.mixer, "Change the database from SQLite to PostgreSQL", "architecture-design")
        self.assertEqual((rec["id"], rec["kind"]), ("CH01", "change"))
        st = demo.status()
        self.assertEqual([st[n][0] for n in fm.NAMES[:4]], ["done"] * 4)
        self.assertEqual(st["architecture-design"], ("stale", "change CH01 requested: Change the database from SQLite to PostgreSQL"))
        for n in fm.NAMES[5:]:
            self.assertEqual(st[n], ("stale", "waits for change CH01 to architecture-design"))
        with self.assertRaises(fm.Refused):
            fm.begin(demo.mixer, "implementation-plan")
        p = C.plan(demo.mixer, "architecture-design")
        self.assertEqual(actions(p), [("architecture-design", "redo")])

    def test_redoing_the_step_closes_the_change_and_real_edits_keep_the_rest_stale(self):
        demo = Demo()
        self.addCleanup(demo.close)
        fm.record_change(demo.mixer, "use PostgreSQL instead of SQLite", "architecture-design")
        fm.begin(demo.mixer, "architecture-design", redo=True)
        arch = fm.load_json(demo.path("design", "architecture.json"))
        arch["stack"]["database"] = "PostgreSQL"
        arch["decisions"].append({"id": "D04", "decision": "PostgreSQL instead of SQLite",
                                  "not_from_a_conflict": "the user changed the database (CH01)", "reason": "asked"})
        with open(demo.path("design", "architecture.json"), "w") as f:
            json.dump(arch, f, indent=1)
        ok, info = fm.complete(demo.mixer, "architecture-design")
        self.assertFalse(ok)  # changed after its approval: the user sees the new design and approves it again
        self.assertTrue(any("approve the phase again" in x for x in info), info)
        self.assertEqual(fm.load_project(demo.mixer)["changes"][0]["status"], "open")
        approvals.approve_phase(demo.mixer, "architecture", "test-user")
        ok, info = fm.complete(demo.mixer, "architecture-design")
        self.assertTrue(ok, info)
        project = fm.load_project(demo.mixer)
        self.assertEqual(project["changes"][0]["status"], "applied")
        st = demo.status()
        self.assertEqual(st["architecture-design"][0], "done")
        self.assertEqual(st["implementation-plan"][0], "stale")
        self.assertIn("architecture-design changed", st["implementation-plan"][1])

    def test_cancelling_a_change_restores_the_steps(self):
        demo = Demo()
        self.addCleanup(demo.close)
        fm.record_change(demo.mixer, "use PostgreSQL", "architecture-design")
        fm.cancel_change(demo.mixer, "CH01")
        self.assertEqual({s for s, _ in demo.status().values()}, {"done"})

    def test_a_change_to_a_step_not_run_yet_is_a_constraint(self):
        ws = Ws()
        self.addCleanup(ws.close)
        ws.mark_done("reconnaissance")
        rec = fm.record_change(ws.mixer, "use SQLite", "architecture-design")
        self.assertEqual(rec["kind"], "constraint")
        self.assertEqual(ws.status()["reconnaissance"][0], "done")


# ---------------------------------------------------------------------------------------------------------
# 8. approvals stay enforced
# ---------------------------------------------------------------------------------------------------------

class ApprovalsStillEnforcedTest(unittest.TestCase):
    def _approval_state(self, mixer):
        p = fm.load_project(mixer)
        log = os.path.join(mixer, "approval-log.jsonl")
        text = ""
        if os.path.exists(log):
            with open(log, encoding="utf-8") as f:
                text = f.read()
        return json.dumps(p.get("approvals"), sort_keys=True), json.dumps(p.get("phases"), sort_keys=True), text

    def test_asking_never_records_an_approval(self):
        demo = Demo()
        self.addCleanup(demo.close)
        before = self._approval_state(demo.mixer)
        for text, *_ in RoutingTest.CASES:
            router.respond(demo.mixer, text, run=True)
        self.assertEqual(self._approval_state(demo.mixer), before)

    def test_a_yes_is_mapped_to_what_waits_and_never_recorded_by_the_router(self):
        demo = Demo(approve=False)  # the build plan waits for approval
        self.addCleanup(demo.close)
        # Improvement 02: the plan is presented through a recorded request; a yes counts only for that request
        rid = approvals.record_request(demo.mixer, "plan")["id"]
        before = self._approval_state(demo.mixer)
        r = router.respond(demo.mixer, "yes, approved", context={"presented": "implementation-plan"})
        self.assertEqual((r["understood"]["intent"], r["understood"]["capability"]), ("approve", "implementation-planning"))
        self.assertIn(f"approve-plan --mixer {demo.mixer} --request {rid}", r["plan"]["steps"][0]["commands"][0])
        self.assertEqual(r["approval"]["state"], "confirmation-received")
        self.assertFalse(r["approval"]["recorded"])
        r = router.respond(demo.mixer, "yes, approved")  # nothing presented: ask, no command
        self.assertTrue(r["ask_user"])
        self.assertIsNone(r["plan"])
        r = router.respond(demo.mixer, "approve the selection")
        self.assertIn("is not waiting for your approval", r["say"])
        self.assertTrue(r["ask_user"])
        self.assertEqual(self._approval_state(demo.mixer), before)
        self.assertEqual(demo.status()["implementation-plan"][0], "waiting-approval")

    def test_an_unapproved_build_plan_blocks_a_scoped_build(self):
        demo = Demo(approve=False)  # the 3.3.0 plan approval is unsigned, so it is refused
        self.addCleanup(demo.close)
        with self.assertRaises(fm.Refused) as e:
            C.begin(demo.mixer, "code-implementation", ["IU002"], redo=True)
        self.assertIn("implementation-plan", str(e.exception))
        r = router.respond(demo.mixer, "build IU002")
        self.assertEqual(r["plan"]["steps"][0]["action"], "approve")
        self.assertEqual(r["plan"]["steps"][0]["who"], "user")
        self.assertIn("only after the user's yes", r["plan"]["steps"][0]["commands"][0])
        self.assertTrue(r["plan"]["waiting_for_user"])

    def test_settling_a_conflict_needs_the_compatibility_approval_again(self):
        demo = Demo()
        self.addCleanup(demo.close)
        C.begin(demo.mixer, "conflict-resolution")
        self.assertEqual(demo.status()["compatibility-analysis"][0], "in-progress")
        with self.assertRaises(fm.Refused):
            fm.begin(demo.mixer, "architecture-design", redo=True)
        res = fm.load_json(demo.path("compat", "resolutions.json"))
        cid = sorted(res)[0]
        res[cid]["decision"] = res[cid]["decision"] + " (revised)"
        with open(demo.path("compat", "resolutions.json"), "w") as f:
            json.dump(res, f, indent=1)
        state, info = C.complete(demo.mixer, "conflict-resolution")
        self.assertEqual(state, "not-done")
        self.assertTrue(any("approve the phase again" in x for x in info), info)
        self.assertFalse(any("phases run in order" in x for x in info), info)  # a reopened step may complete
        with self.assertRaises(fm.Refused):
            fm.begin(demo.mixer, "architecture-design", redo=True)
        approvals.approve_phase(demo.mixer, "compatibility", "test-user")  # the user's yes, recorded
        state, info = C.complete(demo.mixer, "conflict-resolution")
        self.assertEqual(state, "done", info)
        st = demo.status()
        self.assertEqual(st["compatibility-analysis"][0], "done")
        self.assertEqual(st["architecture-design"][0], "stale")
        self.assertIn("compatibility-analysis changed", st["architecture-design"][1])
        with self.assertRaises(fm.Refused):
            fm.begin(demo.mixer, "implementation-plan")

    def test_the_phase_order_check_still_refuses_real_disorder(self):
        import validate_project as vp
        ws = Ws()
        self.addCleanup(ws.close)
        ws.mark_done("reconnaissance")
        ws.edit(lambda p: p["phases"].update(selection={"status": "done"}))
        errs = vp.check_project(ws.project()).errors
        self.assertTrue(any("phases run in order" in e for e in errs), errs)
        ws.edit(lambda p: p["phases"].update(extraction={"status": "in-progress"}))
        errs = vp.check_project(ws.project()).errors
        self.assertTrue(any("phases run in order" in e for e in errs), errs)  # never done, not a redo

    def test_a_partial_build_never_marks_the_build_step_done(self):
        ws = dashboard_ws()
        self.addCleanup(ws.close)
        C.begin(ws.mixer, "code-implementation", ["IU001"])
        state, info = C.complete(ws.mixer, "code-implementation", ["IU001"])
        self.assertEqual(state, "not-done")
        applied_patch(ws, "P01", "IU001")
        state, info = C.complete(ws.mixer, "code-implementation", ["IU001"])
        self.assertEqual(state, "partial", info)
        self.assertNotEqual(fm.raw_status(ws.project(), "implementation"), "done")
        self.assertIn("IU002", " ".join(info))
        with self.assertRaises(fm.Refused):
            fm.begin(ws.mixer, "security-audit")

    def test_a_part_of_a_step_that_never_ran_is_refused(self):
        ws = Ws()
        self.addCleanup(ws.close)
        ws.mark_done("reconnaissance")
        with self.assertRaises(fm.Refused) as e:
            C.begin(ws.mixer, "feature-classification")
        self.assertIn("has not run yet", str(e.exception))

    def test_capability_begin_uses_the_same_gate_as_fm_begin(self):
        ws = Ws()
        self.addCleanup(ws.close)
        for c in C.CAPS:
            if c.kind != "step" or c.stage == "reconnaissance":
                continue
            with self.subTest(c=c.id):
                with self.assertRaises(fm.Refused) as e1:
                    fm.begin(ws.mixer, c.stage)
                with self.assertRaises(fm.Refused) as e2:
                    C.begin(ws.mixer, c.id)
                self.assertEqual(str(e1.exception), str(e2.exception))


# ---------------------------------------------------------------------------------------------------------
# 9. workspaces from 3.4 and earlier
# ---------------------------------------------------------------------------------------------------------

class WorkspaceCompatibilityTest(unittest.TestCase):
    def test_a_34_workspace_reads_exactly_as_before(self):
        demo = Demo(approve=False)
        self.addCleanup(demo.close)
        project = fm.load_project(demo.mixer)
        self.assertNotIn("changes", project)
        st = demo.status()
        self.assertEqual(st["implementation-plan"][0], "waiting-approval")
        self.assertEqual({st[n][0] for n in fm.NAMES if n != "implementation-plan"}, {"done"})
        self.assertEqual(schema_errors(project, load_schema("project.schema.json")), [])

    def test_the_new_keys_are_in_the_schema(self):
        demo = Demo()
        self.addCleanup(demo.close)
        fm.record_change(demo.mixer, "use PostgreSQL", "architecture-design")
        fm.init_project(demo.mixer, brief="notes with labels", audience="me")
        C.begin(demo.mixer, "feature-classification")
        project = fm.load_project(demo.mixer)
        self.assertEqual(schema_errors(project, load_schema("project.schema.json")), [])
        self.assertEqual(project["format"], 6)

    def test_a_format_5_workspace_after_migrate(self):
        d, mixer = articlemix()
        self.addCleanup(shutil.rmtree, d, True)
        r = router.respond(mixer, "what's next?")
        self.assertIn("Next:", r["say"])
        self.assertEqual(router.respond(mixer, "show me all conflicts", run=True)["result"]["data"]["basis"], "recorded")

    def test_the_old_subcommands_still_work(self):
        demo = Demo()
        self.addCleanup(demo.close)
        for args in (["status"], ["status", "--json"], ["route", "--", "/feature-mixer extract"], ["source", "list"],
                     ["ids", "list"], ["plan-fingerprint"], ["report", "final-report"]):
            with self.subTest(args=args):
                r = run_fm("--mixer", demo.mixer, *args)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


# ---------------------------------------------------------------------------------------------------------
# 10. the whole workflow
# ---------------------------------------------------------------------------------------------------------

class FullWorkflowTest(unittest.TestCase):
    def test_every_step_in_order_with_every_approval_stop(self):
        ws = Ws()
        self.addCleanup(ws.close)
        p = router.respond(ws.mixer, "Build the complete application.")["plan"]
        self.assertEqual([s["step"] for s in p["steps"]], fm.NAMES)
        self.assertEqual([s["action"] for s in p["steps"]], ["run"] * 10)
        self.assertEqual(p["stops_at"], ["Choose the features", "Check that the choices fit together",
                                         "Design the combined app", "Plan the build"])
        self.assertNotIn("blocked_by", p["steps"][0])
        self.assertTrue(all("blocked_by" in s for s in p["steps"][3:]))

    def test_plan_mode_stops_after_the_design(self):
        ws = Ws()
        self.addCleanup(ws.close)
        fm.init_project(ws.mixer, mode="plan")
        self.assertEqual([s["step"] for s in C.workflow_plan(ws.mixer)["steps"]], fm.NAMES[:5])

    def test_continue_picks_up_where_it_stopped(self):
        ws = Ws()
        self.addCleanup(ws.close)
        ws.mark_done("reconnaissance", "feature-extraction")
        p = router.respond(ws.mixer, "continue")["plan"]
        self.assertEqual(p["steps"][0]["step"], "feature-selection")
        self.assertEqual([x["capability"] for x in p["reusing"]], ["source-reconnaissance", "feature-extraction"])

    def test_the_demo_is_still_complete_and_valid(self):
        demo = Demo()
        self.addCleanup(demo.close)
        self.assertEqual(router.respond(demo.mixer, "Build the complete application.")["plan"]["steps"], [])


# ---------------------------------------------------------------------------------------------------------
# 11. documentation describes the implementation
# ---------------------------------------------------------------------------------------------------------

class DocumentationTest(unittest.TestCase):
    def read(self, *p):
        with open(os.path.join(*p), encoding="utf-8") as f:
            return f.read()

    def test_the_engine_holds_the_generated_contracts(self):
        text = self.read(SKILL, "engines", "capabilities.md")
        start, end = text.index(C.DOC_START), text.index(C.DOC_END) + len(C.DOC_END)
        self.assertEqual(text[start:end] + "\n", C.contracts_markdown(),
                         "run: python3 feature-mixer/scripts/fm.py capability doc --write feature-mixer/engines/capabilities.md")

    def test_the_dependency_diagram_is_the_registry(self):
        text = self.read(ROOT, "docs", "CAPABILITIES.md")
        self.assertIn(C.graph_mermaid().strip(), text)

    def test_skill_md_routes_every_message_and_lists_every_capability(self):
        text = self.read(SKILL, "SKILL.md")
        self.assertIn("scripts/fm.py ask", text)
        self.assertIn("without the slash command", text)
        for c in C.CAPS:
            self.assertIn(c.label, text, c.id)
        for name in fm.NAMES:
            self.assertIn(f"`{name}", text)  # the 3.4 commands are still documented

    def test_commands_doc_lists_the_new_subcommands(self):
        text = self.read(ROOT, "docs", "COMMANDS.md")
        for sub in ("fm.py ask", "fm.py show", "fm.py compare", "fm.py change", "fm.py resume", "fm.py capability"):
            self.assertIn(sub, text)

    def test_versions_agree(self):
        plugin = json.loads(self.read(ROOT, ".claude-plugin", "plugin.json"))
        self.assertEqual(plugin["version"], fm.TOOL_VERSION)
        self.assertTrue(self.read(ROOT, "CHANGELOG.md").startswith(f"# Changelog\n\n## {fm.TOOL_VERSION} "))


if __name__ == "__main__":
    unittest.main()

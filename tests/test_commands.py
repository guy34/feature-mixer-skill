"""3.3: the /feature-mixer commands (fm.py), the implementation plan, and the gates around them.

One test class per item of the 3.3 testing list: command parsing, prerequisites, feature ids, selection,
confirmed vs hypothetical conflicts, decision records, plan approval and unit scope, stale steps, no
unexecuted test shown as passed; plus the two defects the 3.3.0-wip trial run found, sources, and migration.
"""

import copy
import json
import os
import shutil
import tempfile
import unittest

from _helpers import MENU_HEADER, ROOT, SKILL, row, run_script, write_csv

import approvals  # noqa: E402  (scripts/ is on sys.path through _helpers)
import fm  # noqa: E402
import patches  # noqa: E402
import validate_project as vp  # noqa: E402

BLOGMIX = os.path.join(ROOT, "benchmarks", "e2e", "blogmix")


def feature(fid, name, depends_on=(), evidence=None):
    app = fid.split("-")[0]
    return {"id": fid, "name": name, "description": name, "evidence": evidence or [f"{app}-E01"],
            "basis": "observed", "confidence": "high", "depends_on": list(depends_on)}


def good_plan(units=None, target="app"):
    return {"format": 1, "target": target, "units": units or [
        {"id": "IU001", "title": "Accounts", "features": ["U01"], "depends_on": [],
         "files": {"create": ["pkg/auth.py", "tests/"], "modify": ["pkg/__init__.py"], "remove": []},
         "behaviour": "A visitor can register and sign in", "tests": ["tests/test_auth.py::test_sign_in"],
         "approvals": ["apply-patch", "run-tests"]},
        {"id": "IU002", "title": "Posts", "features": ["U02"], "depends_on": ["IU001"],
         "files": {"create": ["pkg/posts.py"], "modify": [], "remove": []},
         "behaviour": "A member can write a post", "tests": ["tests/test_posts.py::test_write"],
         "approvals": ["apply-patch", "run-tests"]}]}


class Ws:
    """A format 6 workspace made through fm.py itself: two local sources, A and B."""

    def __init__(self, features_a=None, features_b=None):
        self.root = tempfile.mkdtemp()
        self.mixer = os.path.join(self.root, "mixer")
        for name in ("taskboard", "approvals"):
            os.makedirs(os.path.join(self.root, "src", name))
        fm.new_project(self.mixer, "Demo")
        self.a = fm.source_add(self.mixer, os.path.join(self.root, "src", "taskboard"))
        self.b = fm.source_add(self.mixer, os.path.join(self.root, "src", "approvals"))
        self.source("A", features_a if features_a is not None else [feature("A-F001", "Sign in")])
        self.source("B", features_b if features_b is not None else [feature("B-F001", "Approve a request")])
        os.makedirs(os.path.join(self.root, "app"))

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def path(self, *p):
        return os.path.join(self.mixer, *p)

    def source(self, app, feats):
        s = self.a if app == "A" else self.b
        with open(self.path("sources", f"{app}-{s['slug']}", "source.json"), "w") as f:
            json.dump({"app": {"id": app, "name": s["name"]}, "coverage": "complete", "features": feats,
                       "evidence": [{"id": f"{app}-E01", "basis": "observed", "locator": "x:1"}]}, f)

    def write(self, rel, data):
        p = self.path(rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            if isinstance(data, str):
                f.write(data)
            else:
                json.dump(data, f, indent=1)

    def project(self):
        return fm.load_project(self.mixer)

    def edit(self, fn):
        p = self.project()
        fn(p)
        fm.save_project(self.mixer, p)

    def mark_done(self, *names):
        """Record steps as done the way `fm.py complete` does (status, approval, input fingerprints), without
        running each phase's full validator."""
        for name in names:
            p = self.project()
            phase = fm.BY_NAME[name][1]
            if phase:
                entry = p.setdefault("phases", {}).setdefault(phase, {})
                entry.update(status="done", date="2026-11-14")
                if fm.BY_NAME[name][2] == "phase":
                    entry["approved"] = True
            i = fm.NAMES.index(name)
            p.setdefault("stages", {})[name] = {
                "status": "done", "inputs": {q: fm.outputs_fingerprint(self.mixer, p, q) for q in fm.NAMES[:i]},
                "outputs": fm.outputs_fingerprint(self.mixer, p, name)}
            fm.save_project(self.mixer, p)

    def status(self):
        return {n: (s, d) for n, s, d in fm.statuses(self.mixer, self.project())}

    def merge_plan(self, ids=("U01", "U02")):
        self.write("merge-plan.json", {"unified_features": [
            {"id": u, "name": f"Feature {u}", "menu_ids": [f"M0{k + 1}"]} for k, u in enumerate(ids)]})

    def approve_plan(self):
        return approvals.approve_plan(self.mixer, "test-user")


# ---------------------------------------------------------------------------------------------------------
# 1. command parsing
# ---------------------------------------------------------------------------------------------------------

class CommandParsingTest(unittest.TestCase):
    def test_space_plus_and_colon_forms_are_the_same_command(self):
        for text in ("/feature-mixer feature-extraction", "/feature-mixer+feature-extraction",
                     "/feature-mixer: feature-extraction", "feature-mixer feature-extraction",
                     "/Feature-Mixer +Feature-Extraction", "feature-extraction"):
            self.assertEqual(fm.route(text), {"command": "feature-extraction", "args": ""}, text)

    def test_every_command_name_routes_to_itself(self):
        for name in fm.NAMES + ["status", "help"]:
            self.assertEqual(fm.route(f"/feature-mixer {name}")["command"], name)
            self.assertEqual(fm.route(f"/feature-mixer+{name}")["command"], name)

    def test_nothing_after_the_name_means_status(self):
        self.assertEqual(fm.route("/feature-mixer")["command"], "status")
        self.assertEqual(fm.route("  ")["command"], "status")

    def test_short_names_and_arguments(self):
        r = fm.route("/feature-mixer recon https://github.com/a/b ./local-app")
        self.assertEqual(r, {"command": "reconnaissance", "args": "https://github.com/a/b ./local-app"})
        self.assertEqual(fm.route("/feature-mixer select keep A-F001, drop B-F002")["command"], "feature-selection")
        self.assertEqual(fm.route("/feature-mixer plan")["command"], "implementation-plan")
        self.assertEqual(fm.route("/feature-mixer build")["command"], "implementation")

    def test_plain_words_are_a_whole_task(self):
        for text in ("/feature-mixer mix these three apps into one", "take the board from X and the approvals from Y",
                     "/feature-mixer build me one app from these two repositories",
                     "/feature-mixer test the merged app end to end please"):
            self.assertEqual(fm.route(text)["command"], "task", text)
        self.assertEqual(fm.route("/feature-mixer mix these")["args"], "mix these")

    def test_route_cli_prints_json(self):
        r = run_script("fm.py", "route", "--", "/feature-mixer+compatibility-analysis")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(r.stdout)["command"], "compatibility-analysis")

    def test_unknown_command_is_refused_by_begin(self):
        ws = Ws()
        self.addCleanup(ws.close)
        r = run_script("fm.py", "--mixer", ws.mixer, "begin", "deploy-everything")
        self.assertEqual(r.returncode, 2)
        self.assertIn("unknown command", r.stdout)


# ---------------------------------------------------------------------------------------------------------
# 2. prerequisites
# ---------------------------------------------------------------------------------------------------------

class PrerequisiteTest(unittest.TestCase):
    def setUp(self):
        self.ws = Ws()
        self.addCleanup(self.ws.close)

    def test_a_later_step_is_refused_with_the_command_to_run(self):
        with self.assertRaises(fm.Refused) as e:
            fm.begin(self.ws.mixer, "compatibility-analysis")
        self.assertIn("needs reconnaissance first", str(e.exception))
        self.assertIn("Next: /feature-mixer reconnaissance", str(e.exception))

    def test_status_names_the_next_command(self):
        sts = fm.statuses(self.ws.mixer, self.ws.project())
        self.assertEqual(fm.next_command(sts), "reconnaissance")
        self.assertEqual(dict((n, s) for n, s, _ in sts)["feature-extraction"], "blocked")
        self.ws.mark_done("reconnaissance", "feature-extraction")
        self.assertEqual(fm.next_command(fm.statuses(self.ws.mixer, self.ws.project())), "feature-selection")

    def test_begin_records_in_progress_and_logs(self):
        fm.begin(self.ws.mixer, "reconnaissance")
        self.assertEqual(self.ws.status()["reconnaissance"][0], "in-progress")
        with open(self.ws.path("fm-log.jsonl")) as f:
            self.assertIn('"event": "begin"', f.read())

    def test_a_done_step_is_not_redone_without_redo(self):
        self.ws.mark_done("reconnaissance")
        with self.assertRaises(fm.Refused) as e:
            fm.begin(self.ws.mixer, "reconnaissance")
        self.assertIn("--redo", str(e.exception))
        fm.begin(self.ws.mixer, "reconnaissance", redo=True)
        self.assertTrue(self.ws.project()["stages"]["reconnaissance"]["redo"])

    def test_waiting_for_approval_blocks_the_next_step(self):
        self.ws.mark_done("reconnaissance", "feature-extraction", "feature-selection")
        self.ws.edit(lambda p: p["phases"]["selection"].update(approved=False))
        self.assertEqual(self.ws.status()["feature-selection"][0], "waiting-approval")
        with self.assertRaises(fm.Refused) as e:
            fm.begin(self.ws.mixer, "compatibility-analysis")
        self.assertIn("waiting for the user's approval", str(e.exception))

    def test_a_failed_step_blocks_with_its_reason(self):
        self.ws.mark_done("reconnaissance")
        fm.fail(self.ws.mixer, "feature-extraction", "menu does not load")
        p = self.ws.project()
        p["phases"]["extraction"] = {"status": "in-progress"}
        fm.save_project(self.ws.mixer, p)
        self.assertEqual(self.ws.status()["feature-extraction"], ("failed", "menu does not load"))
        with self.assertRaises(fm.Refused) as e:
            fm.begin(self.ws.mixer, "feature-selection")
        self.assertIn("menu does not load", str(e.exception))

    def test_verification_may_run_before_the_audit_and_the_final_report_says_what_is_missing(self):
        self.ws.merge_plan()
        self.ws.write("implementation-plan.json", good_plan())
        self.ws.approve_plan()
        self.ws.mark_done(*fm.NAMES[:fm.NAMES.index("implementation") + 1])
        fm.check_prereqs(self.ws.mixer, self.ws.project(), "verification")
        fm.check_prereqs(self.ws.mixer, self.ws.project(), "final-report")
        text = fm.render(self.ws.mixer, "final-report")
        self.assertIn("security-audit: pending", text)
        self.assertIn("verification: pending", text)

    def test_complete_records_the_failure_reason(self):
        self.ws.mark_done(*fm.NAMES[:fm.NAMES.index("architecture-design") + 1])
        fm.begin(self.ws.mixer, "implementation-plan")
        ok, problems = fm.complete(self.ws.mixer, "implementation-plan")
        self.assertFalse(ok)
        self.assertIn("no mixer/implementation-plan.json", problems[0])
        self.assertEqual(self.ws.status()["implementation-plan"][0], "failed")


# ---------------------------------------------------------------------------------------------------------
# 3. feature ids are never reused
# ---------------------------------------------------------------------------------------------------------

class FeatureIdTest(unittest.TestCase):
    def setUp(self):
        self.ws = Ws(features_a=[], features_b=[])
        self.addCleanup(self.ws.close)

    def test_ids_count_up_per_app_with_three_digits(self):
        self.assertEqual(fm.ids_new(self.ws.mixer, "A", "Sign in"), "A-F001")
        self.assertEqual(fm.ids_new(self.ws.mixer, "A", "Boards"), "A-F002")
        self.assertEqual(fm.ids_new(self.ws.mixer, "B", "Approve"), "B-F001")
        with self.assertRaises(fm.Refused):
            fm.ids_new(self.ws.mixer, "Z", "Nothing")

    def test_a_removed_feature_is_retired_and_its_id_is_never_given_again(self):
        a1 = fm.ids_new(self.ws.mixer, "A", "Sign in")
        a2 = fm.ids_new(self.ws.mixer, "A", "Boards")
        self.ws.source("A", [feature(a1, "Sign in"), feature(a2, "Boards")])
        self.assertEqual(fm.ids_sync(self.ws.mixer)["errors"], [])
        self.ws.source("A", [feature(a1, "Sign in")])
        self.assertEqual(fm.ids_sync(self.ws.mixer)["retired"], [a2])
        self.assertEqual(fm.ids_new(self.ws.mixer, "A", "Labels"), "A-F003")
        self.ws.source("A", [feature(a1, "Sign in"), feature(a2, "Labels")])
        errs = fm.ids_sync(self.ws.mixer)["errors"]
        self.assertTrue(any(a2 in e and "cannot be reused" in e for e in errs), errs)

    def test_a_retired_feature_may_come_back_under_its_own_name(self):
        a1 = fm.ids_new(self.ws.mixer, "A", "Sign in")
        self.ws.source("A", [])
        fm.ids_sync(self.ws.mixer)
        self.ws.source("A", [feature(a1, "Sign in")])
        r = fm.ids_sync(self.ws.mixer)
        self.assertEqual(r["errors"], [])
        self.assertEqual(fm._load_ids(self.ws.mixer)["apps"]["A"]["features"][a1]["status"], "active")

    def test_an_id_the_registry_never_assigned_below_the_counter_is_refused(self):
        fm.ids_new(self.ws.mixer, "A", "Sign in")
        fm.ids_new(self.ws.mixer, "A", "Boards")
        self.ws.source("A", [feature("A-F001", "Sign in"), feature("A-F002", "Boards")])
        fm.ids_sync(self.ws.mixer)
        self.ws.source("A", [feature("A-F001", "Sign in")])
        fm.ids_sync(self.ws.mixer)  # A-F002 retired
        reg = fm._load_ids(self.ws.mixer)
        del reg["apps"]["A"]["features"]["A-F002"]  # someone edits the registry by hand
        fm._save_ids(self.ws.mixer, reg)
        self.ws.source("A", [feature("A-F001", "Sign in"), feature("A-F002", "Something else")])
        errs = fm.ids_sync(self.ws.mixer)["errors"]
        self.assertTrue(any("never assigned" in e for e in errs), errs)

    def test_bad_and_duplicate_ids_are_errors(self):
        self.ws.source("A", [feature("A-F001", "Sign in"), feature("A-F001", "Boards"),
                             dict(feature("A-F009", "x"), id="feature-1")])
        errs = fm.ids_sync(self.ws.mixer)["errors"]
        self.assertTrue(any("used twice" in e for e in errs), errs)
        self.assertTrue(any("not APP-F###" in e for e in errs), errs)

    def test_feature_extraction_cannot_complete_with_an_id_error(self):
        self.ws.source("A", [feature("A-F001", "Sign in"), feature("A-F001", "Boards")])
        self.assertTrue(fm.stage_checks(self.ws.mixer, self.ws.project(), "feature-extraction"))


# ---------------------------------------------------------------------------------------------------------
# 4. selection
# ---------------------------------------------------------------------------------------------------------

class SelectionTest(unittest.TestCase):
    def setUp(self):
        self.ws = Ws(features_a=[feature("A-F001", "Sign in"), feature("A-F002", "Boards", ["A-F001"]),
                                 feature("A-F003", "Labels", ["A-F002"])],
                     features_b=[feature("B-F001", "Approve", ["A-F001"]), feature("B-F002", "Audit log")])
        self.addCleanup(self.ws.close)
        write_csv(self.ws.path("feature-menu.csv"), MENU_HEADER, [
            row("M01", "Sign in", source_features="A-F001", pick=""),
            row("M02", "Boards", source_features="A-F002", pick=""),
            row("M03", "Labels", source_features="A-F003", pick=""),
            row("M04", "Approve", source_features="B-F001", source_app="B", pick=""),
            row("M05", "Audit log", source_features="B-F002", source_app="B", pick="")])

    def picks(self):
        return {r["id"]: r["pick"] for r in fm._menu_rows(self.ws.mixer)}

    def test_a_kept_feature_whose_dependency_is_excluded_is_warned_and_not_added(self):
        r = fm.select(self.ws.mixer, include=["A-F002", "B-F001"], exclude=["A-F001"])
        self.assertTrue(any(w.startswith("A-F002") and "A-F001" in w and "excluded" in w for w in r["warnings"]),
                        r["warnings"])
        self.assertEqual(r["state"]["A-F001"], "excluded")
        self.assertEqual(self.picks()["M01"], "drop")

    def test_an_undecided_dependency_is_warned(self):
        r = fm.select(self.ws.mixer, include=["A-F003"])
        self.assertTrue(any("A-F003" in w and "A-F002, which is undecided" in w for w in r["warnings"]), r["warnings"])

    def test_selection_never_adds_a_feature(self):
        r = fm.select(self.ws.mixer, include=["A-F002"])
        self.assertEqual([f for f, s in r["state"].items() if s.startswith("included")], ["A-F002"])
        with self.assertRaises(fm.Refused):
            fm.select(self.ws.mixer, include=["A-F999"])
        with self.assertRaises(fm.Refused):
            fm.select(self.ws.mixer, include=["A-F001"], exclude=["A-F001"])

    def test_defer_and_conditional_rules(self):
        fm.select(self.ws.mixer, include=["A-F001"], defer=["B-F002"], conditional=["A-F003:A-F002"])
        r = fm.evaluate_selection(self.ws.mixer, self.ws.project())
        self.assertEqual(r["state"]["B-F002"], "deferred")
        self.assertEqual(r["state"]["A-F003"], "excluded (condition not met)")
        self.assertEqual(self.picks()["M05"], "later")
        fm.select(self.ws.mixer, include=["A-F002"], note="the user changed their mind")
        r = fm.evaluate_selection(self.ws.mixer, self.ws.project())
        self.assertEqual(r["state"]["A-F003"], "included (condition met)")
        self.assertEqual(self.picks()["M03"], "keep")
        sel = self.ws.project()["feature_selection"]
        self.assertEqual(len(sel["revisions"]), 2)
        self.assertEqual(sel["revisions"][1]["note"], "the user changed their mind")

    def test_a_menu_row_mixing_kept_and_excluded_features_is_an_error(self):
        write_csv(self.ws.path("feature-menu.csv"), MENU_HEADER, [
            row("M01", "Sign in and approve", source_features="A-F001;B-F001", pick="")])
        r = fm.select(self.ws.mixer, include=["A-F001"], exclude=["B-F001"])
        self.assertTrue(any("M01" in e for e in r["errors"]), r["errors"])
        self.assertTrue(fm.stage_checks(self.ws.mixer, self.ws.project(), "feature-selection"))

    def test_menu_picks_decide_when_no_rules_were_recorded(self):
        write_csv(self.ws.path("feature-menu.csv"), MENU_HEADER, [
            row("M01", "Sign in", source_features="A-F001", pick="keep"),
            row("M02", "Boards", source_features="A-F002", pick="drop"),
            row("M05", "Audit log", source_features="B-F002", source_app="B", pick="later")])
        r = fm.evaluate_selection(self.ws.mixer, self.ws.project())
        self.assertEqual(r["basis"], "menu picks")
        self.assertEqual((r["state"]["A-F001"], r["state"]["A-F002"], r["state"]["B-F002"]),
                         ("included", "excluded", "deferred"))

    def test_the_selection_report_lists_decisions_warnings_and_revisions(self):
        fm.select(self.ws.mixer, include=["A-F002"], exclude=["A-F001"], note="first pass")
        text = fm.render(self.ws.mixer, "feature-selection")
        for part in ("## Decisions", "A-F002 | Boards | included", "## Missing dependency warnings",
                     "first pass", "never added"):
            self.assertIn(part, text)


# ---------------------------------------------------------------------------------------------------------
# 5. confirmed vs hypothetical conflicts (and defect 1: the report crashed)
# ---------------------------------------------------------------------------------------------------------

def matrix(conflicts):
    return {"verdict": "COMPATIBLE_WITH_CHANGES", "risk": {"score": 3.5, "band": "medium"}, "conflicts": conflicts,
            "not_applicable": [{"id": "dependency:circular-package:B:x", "reason": "inside a rebuilt source"}]}


CODE_CONFLICT = {"id": "api:duplicate-endpoint:GET /tasks", "category": "api", "kind": "duplicate-endpoint",
                 "subject": "GET /tasks", "apps": ["A", "B"], "severity": "high", "status": "open",
                 "detail": "both sources serve GET /tasks", "where": ["A:server/routes.js:4", "B:src/routes.js:9"],
                 "source": "code"}
REPORT_CONFLICT = {"id": "business:invariant:approval", "category": "business", "kind": "invariant-conflict",
                   "subject": "approval", "apps": ["A", "B"], "severity": "medium", "status": "open",
                   "detail": "A lets the author approve; B forbids it", "where": [], "source": "source-reports"}


class ConflictEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.ws = Ws()
        self.addCleanup(self.ws.close)

    def test_code_conflicts_are_confirmed_and_reasoned_ones_hypothetical(self):
        self.assertTrue(fm.conflict_is_confirmed(CODE_CONFLICT))
        self.assertFalse(fm.conflict_is_confirmed(REPORT_CONFLICT))
        self.assertTrue(fm.conflict_is_confirmed(dict(REPORT_CONFLICT, corroborated_by_code=["x"])))
        self.assertTrue(fm.conflict_is_confirmed(dict(REPORT_CONFLICT, source="dep_graph")))

    def test_report_without_stored_options_does_not_crash(self):
        # 3.3.0-wip: `fm.py report compatibility-analysis` read resolve_conflicts.options() as a list.
        self.ws.write("compat/compatibility-matrix.json", matrix([copy.deepcopy(CODE_CONFLICT),
                                                                  copy.deepcopy(REPORT_CONFLICT)]))
        text = fm.render(self.ws.mixer, "compatibility-analysis")
        self.assertIn("## api:duplicate-endpoint:GET /tasks\n\n- Confirmed (read from code)", text)
        self.assertIn("## business:invariant:approval\n\n- Hypothetical (from reports or reasoning)", text)
        self.assertIn("risk 3.5 (medium)", text)
        self.assertIn("A:server/routes.js:4", text)
        self.assertNotIn("Keep both behind an adapter", text.split("## business:invariant:approval")[1])
        self.assertIn("## Not applicable to this merge", text)

    def test_report_uses_the_matrix_options_and_the_recorded_decision(self):
        c = dict(copy.deepcopy(CODE_CONFLICT), options=[
            {"id": "namespace", "title": "Rename one side", "risk": "low", "data_loss": "none", "reversibility": "easy"}],
            safest_option="namespace")
        self.ws.write("compat/compatibility-matrix.json", matrix([c]))
        self.ws.write("compat/resolutions.json", {c["id"]: {"decision": "B's list moves to /approvals/tasks",
                                                            "approved": True, "by": "user", "date": "2026-11-14"}})
        text = fm.render(self.ws.mixer, "compatibility-analysis")
        self.assertIn("  - Rename one side: risk low", text)
        self.assertIn("- Recommended: Rename one side", text)
        self.assertIn("- Decided: B's list moves to /approvals/tasks (by user, 2026-11-14)", text)

    def test_cli_report_compatibility_analysis_exits_cleanly(self):
        self.ws.write("compat/compatibility-matrix.json", matrix([copy.deepcopy(CODE_CONFLICT)]))
        r = run_script("fm.py", "--mixer", self.ws.mixer, "report", "compatibility-analysis")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(self.ws.path("compatibility-report.md")))


# ---------------------------------------------------------------------------------------------------------
# 6. architecture decision records cite the conflicts they settle
# ---------------------------------------------------------------------------------------------------------

class DecisionRecordTest(unittest.TestCase):
    def setUp(self):
        self.ws = Ws()
        self.addCleanup(self.ws.close)
        self.ws.write("compat/compatibility-matrix.json", matrix([CODE_CONFLICT, REPORT_CONFLICT]))

    def arch(self, decisions):
        self.ws.write("design/architecture.json", {"style": {"selected": "modular-monolith"}, "decisions": decisions})
        return fm.adr_problems(self.ws.mixer)

    def test_a_decision_without_a_citation_is_a_problem(self):
        probs = self.arch([{"id": "D01", "decision": "One router", "reason": "simpler"}])
        self.assertTrue(any("D01" in p and "cite" in p for p in probs), probs)

    def test_cited_or_explained_decisions_pass(self):
        self.assertEqual(self.arch([
            {"id": "D01", "decision": "B's list moves", "conflicts": [CODE_CONFLICT["id"]], "reason": "keeps both"},
            {"id": "D02", "decision": "SQLite", "not_from_a_conflict": "the user's hosting", "reason": "hosting"}]), [])

    def test_citations_in_the_reason_text_count(self):
        self.assertEqual(self.arch([{"id": "D01", "decision": "Only reviewers approve",
                                     "reason": "settles business:invariant:approval"}]), [])

    def test_an_unknown_conflict_id_is_a_problem(self):
        probs = self.arch([{"id": "D01", "decision": "x", "conflicts": ["api:duplicate-endpoint:GET /nope"]}])
        self.assertTrue(any("not a conflict" in p for p in probs), probs)

    def test_two_decisions_may_not_settle_one_conflict_differently(self):
        probs = self.arch([{"id": "D01", "decision": "rename A", "conflicts": [CODE_CONFLICT["id"]]},
                           {"id": "D02", "decision": "rename B", "conflicts": [CODE_CONFLICT["id"]]}])
        self.assertTrue(any("D01 and D02" in p for p in probs), probs)

    def test_architecture_design_cannot_complete_with_an_uncited_decision(self):
        self.arch([{"id": "D01", "decision": "One router"}])
        self.assertTrue(fm.stage_checks(self.ws.mixer, self.ws.project(), "architecture-design"))


# ---------------------------------------------------------------------------------------------------------
# 7. the implementation plan: schema, approval, unit scope, and the validator gate
# ---------------------------------------------------------------------------------------------------------

class PlanTest(unittest.TestCase):
    def setUp(self):
        self.ws = Ws()
        self.addCleanup(self.ws.close)
        self.ws.merge_plan()
        self.ws.mark_done(*fm.NAMES[:fm.NAMES.index("architecture-design") + 1])

    def test_the_template_parses_and_is_refused_until_filled_in(self):
        with open(os.path.join(SKILL, "templates", "implementation-plan.json")) as f:
            tpl = json.load(f)
        self.ws.write("implementation-plan.json", tpl)
        probs = fm.plan_problems(self.ws.mixer)
        self.assertTrue(any("placeholders" in p for p in probs), probs)
        self.assertFalse([p for p in probs if "implementation-plan.json $" in p], probs)  # schema-valid shape

    def test_a_good_plan_has_no_problems(self):
        self.ws.write("implementation-plan.json", good_plan())
        self.assertEqual(fm.plan_problems(self.ws.mixer), [])

    def test_plan_problems(self):
        units = good_plan()["units"]
        cases = [
            ([dict(units[0], id="U1")], "IU001"),
            ([units[0], dict(units[1], files={"create": [], "modify": [], "remove": []})], "list the files"),
            ([units[0], dict(units[1], tests=[])], "tests"),
            ([units[0], dict(units[1], depends_on=["IU009"])], "unknown unit IU009"),
            ([dict(units[0], depends_on=["IU002"]), units[1]], "cycle"),
            ([units[0]], "no unit implements U02"),
            ([units[0], dict(units[1], features=["U02", "U07"])], "U07 not in merge-plan.json"),
            ([units[0], dict(units[1], files={"remove": ["old.py"]})], "destructive"),
            ([units[0], dict(units[1], migration={"risk": "high", "rollback": "down.sql"})], "\"migration\""),
            ([units[0], dict(units[1], extra=True)], "unexpected 'extra'"),
        ]
        for us, expect in cases:
            self.ws.write("implementation-plan.json", good_plan(units=us))
            probs = fm.plan_problems(self.ws.mixer)
            self.assertTrue(any(expect in p for p in probs), (expect, probs))

    def test_approval_is_bound_to_the_plan_as_it_is(self):
        self.ws.write("implementation-plan.json", good_plan())
        rec = self.ws.approve_plan()
        self.assertEqual(rec["action"], "approve-plan")
        self.assertEqual(fm.plan_approval(self.ws.mixer), rec["id"])
        with self.assertRaises(ValueError):
            self.ws.approve_plan()  # already approved
        # progress fields do not need a new yes
        plan = good_plan()
        plan["units"][0].update(status="done", done=True, patches=["P01"])
        self.ws.write("implementation-plan.json", plan)
        self.assertEqual(fm.plan_approval(self.ws.mixer), rec["id"])
        # anything else does
        plan["units"][0]["files"]["create"].append("pkg/admin.py")
        self.ws.write("implementation-plan.json", plan)
        self.assertIsNone(fm.plan_approval(self.ws.mixer))

    def test_a_plan_with_problems_cannot_be_approved(self):
        self.ws.write("implementation-plan.json", good_plan(units=good_plan()["units"][:1]))
        with self.assertRaises(ValueError):
            self.ws.approve_plan()
        r = run_script("approvals.py", "approve-plan", "--mixer", self.ws.mixer, "--granted-by", "u")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--user-confirmed", r.stdout)

    def test_the_step_waits_for_approval_then_completes(self):
        self.ws.write("implementation-plan.json", good_plan())
        fm.begin(self.ws.mixer, "implementation-plan")
        ok, probs = fm.complete(self.ws.mixer, "implementation-plan")
        self.assertFalse(ok)
        self.assertIn("waiting for the user's approval", probs[0])
        with self.assertRaises(fm.Refused):
            fm.begin(self.ws.mixer, "implementation")
        self.ws.approve_plan()
        ok, info = fm.complete(self.ws.mixer, "implementation-plan")
        self.assertTrue(ok, info)
        with open(info[0]) as f:
            self.assertIn("Approval: approved", f.read())
        fm.begin(self.ws.mixer, "implementation")
        # a change after the approval puts the plan back to waiting, and implementation is refused again
        plan = good_plan()
        plan["units"][1]["behaviour"] = "A member can write and delete posts"
        self.ws.write("implementation-plan.json", plan)
        self.assertEqual(self.ws.status()["implementation-plan"][0], "waiting-approval")

    def unit_patch(self, unit, *changes):
        return {"id": "P01", "unit": unit, "target": "app",
                "changes": [{"action": a, "path": p, "features": []} for a, p in changes]}

    def test_a_patch_may_change_only_its_units_files(self):
        self.ws.write("implementation-plan.json", good_plan())
        self.assertTrue(patches.unit_problems(self.ws.mixer, self.unit_patch("IU001", ("add", "pkg/auth.py"))))
        self.ws.approve_plan()
        ok = self.unit_patch("IU001", ("add", "pkg/auth.py"), ("add", "tests/test_auth.py"),
                             ("modify", "pkg/__init__.py"))
        self.assertEqual(patches.unit_problems(self.ws.mixer, ok), [])
        for bad, expect in ((("add", "pkg/posts.py"), "does not list it under 'create'"),
                            (("modify", "pkg/auth.py"), "under 'modify'"),
                            (("delete", "pkg/__init__.py"), "under 'remove'")):
            probs = patches.unit_problems(self.ws.mixer, self.unit_patch("IU001", bad))
            self.assertTrue(any(expect in p for p in probs), (bad, probs))
        self.assertTrue(any("not in the implementation plan" in p for p in
                            patches.unit_problems(self.ws.mixer, self.unit_patch("IU009", ("add", "x")))))
        self.assertTrue(any("no unit" in p for p in
                            patches.unit_problems(self.ws.mixer, self.unit_patch(None, ("add", "pkg/auth.py")))))

    def test_plan_files_may_be_written_with_the_target_in_front(self):
        plan = good_plan()
        plan["units"][0]["files"]["create"] = ["app/pkg/auth.py", "./tests/"]
        self.ws.write("implementation-plan.json", plan)
        self.ws.approve_plan()
        ok = self.unit_patch("IU001", ("add", "pkg/auth.py"), ("add", "tests/test_auth.py"))
        self.assertEqual(patches.unit_problems(self.ws.mixer, ok), [])

    def test_patch_features_must_belong_to_the_unit(self):
        self.ws.write("implementation-plan.json", good_plan())
        self.ws.approve_plan()
        p = self.unit_patch("IU001", ("add", "pkg/auth.py"))
        p["changes"][0]["features"] = ["U02"]
        self.assertTrue(any("not part of unit IU001" in x for x in patches.unit_problems(self.ws.mixer, p)))

    def test_patches_cli_refuses_a_unit_of_an_unapproved_plan(self):
        self.ws.write("implementation-plan.json", good_plan())
        args = ("new", "--mixer", self.ws.mixer, "--target", "app", "--id", "P01", "--title", "Accounts")
        r = run_script("patches.py", *args, "--unit", "IU001")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not approved", r.stdout + r.stderr)
        r = run_script("patches.py", *args)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no unit", r.stdout + r.stderr)
        self.ws.approve_plan()
        r = run_script("patches.py", *args, "--unit", "IU001")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def gate(self):
        return vp.check_v33(self.ws.mixer, self.ws.project(), "implementation").errors

    def test_validator_gate(self):
        errs = self.gate()
        self.assertTrue(any("no mixer/implementation-plan.json" in e for e in errs), errs)
        self.ws.write("implementation-plan.json", good_plan())
        self.assertTrue(any("not approved" in e for e in self.gate()))
        self.ws.approve_plan()
        self.assertEqual(self.gate(), [])
        self.ws.write("patches/P01/plan.json", dict(self.unit_patch("IU001", ("add", "pkg/posts.py")),
                                                    status="applied"))
        self.assertTrue(any("P01" in e and "pkg/posts.py" in e for e in self.gate()), self.gate())
        self.ws.write("patches/P01/plan.json", dict(self.unit_patch("IU001", ("add", "pkg/auth.py")),
                                                    status="applied"))
        self.assertEqual(self.gate(), [])
        self.ws.edit(lambda p: p["phases"].setdefault("implementation", {}).update(status="done"))
        self.assertTrue(any("IU002 has no applied change plan" in e for e in self.gate()), self.gate())

    def test_the_gate_runs_inside_validate_project(self):
        self.ws.edit(lambda p: p["phases"].setdefault("implementation", {}).update(status="in-progress"))
        rep, _ = vp.run(self.ws.mixer, "implementation")
        self.assertTrue(any("implementation-plan.json" in e for e in rep.errors), rep.errors)

    def test_older_workspaces_are_not_gated(self):
        self.ws.edit(lambda p: p.update(format=5))
        self.assertEqual(self.gate(), [])


# ---------------------------------------------------------------------------------------------------------
# 8. stale steps
# ---------------------------------------------------------------------------------------------------------

class StaleStepTest(unittest.TestCase):
    def setUp(self):
        self.ws = Ws(features_a=[feature("A-F001", "Sign in"), feature("A-F002", "Boards")])
        self.addCleanup(self.ws.close)
        write_csv(self.ws.path("feature-menu.csv"), MENU_HEADER, [
            row("M01", "Sign in", source_features="A-F001", pick=""),
            row("M02", "Boards", source_features="A-F002", pick="")])
        fm.select(self.ws.mixer, include=["A-F001", "A-F002"])
        self.ws.write("compat/resolutions.json", {})
        self.ws.write("compat/compatibility-matrix.json", matrix([CODE_CONFLICT]))
        self.ws.write("design/architecture.json", {"style": {"selected": "modular-monolith"}, "decisions": []})
        self.ws.mark_done(*fm.NAMES[:fm.NAMES.index("architecture-design") + 1])

    def test_nothing_is_stale_after_finishing_in_order(self):
        self.assertFalse([n for n, (s, _) in self.ws.status().items() if s == "stale"])

    def test_a_changed_selection_makes_the_later_steps_stale_and_keeps_their_results(self):
        fm.select(self.ws.mixer, exclude=["A-F002"], note="drop boards")
        st = self.ws.status()
        self.assertEqual(st["feature-selection"][0], "done")
        self.assertEqual(st["compatibility-analysis"], ("stale", "feature-selection changed after this finished"))
        self.assertEqual(st["architecture-design"][0], "stale")
        self.assertTrue(os.path.exists(self.ws.path("design", "architecture.json")))
        with self.assertRaises(fm.Refused) as e:
            fm.begin(self.ws.mixer, "implementation-plan")
        self.assertIn("compatibility-analysis is stale", str(e.exception))
        self.assertEqual(fm.next_command(fm.statuses(self.ws.mixer, self.ws.project())), "compatibility-analysis")

    def test_a_changed_resolution_makes_only_what_follows_stale(self):
        self.ws.write("compat/resolutions.json", {CODE_CONFLICT["id"]: {"decision": "rename", "approved": True}})
        st = self.ws.status()
        self.assertEqual(st["feature-selection"][0], "done")
        self.assertEqual(st["compatibility-analysis"][0], "done")
        self.assertEqual(st["architecture-design"][0], "stale")

    def test_progress_written_by_later_steps_does_not_make_earlier_ones_stale(self):
        with open(self.ws.path("feature-menu.csv")) as f:
            text = f.read()
        self.ws.write("feature-menu.csv", text.replace("Sign in,core,A,must,S,,,keep,,",
                                                        "Sign in,core,A,must,S,,,keep,built in V1,"))
        self.assertFalse([n for n, (s, _) in self.ws.status().items() if s == "stale"])

    def test_redo_keeps_the_old_report(self):
        fm.write_report(self.ws.mixer, "feature-selection")
        fm.select(self.ws.mixer, exclude=["A-F002"])
        fm.write_report(self.ws.mixer, "feature-selection")
        self.assertTrue(os.listdir(self.ws.path("history")))


# ---------------------------------------------------------------------------------------------------------
# 9. no unexecuted test is shown as passed
# ---------------------------------------------------------------------------------------------------------

class NoUnexecutedPassTest(unittest.TestCase):
    def setUp(self):
        self.ws = Ws()
        self.addCleanup(self.ws.close)
        self.ws.merge_plan()
        self.ws.write("implementation-plan.json", good_plan())
        self.ws.write("patches/P01/plan.json", {"id": "P01", "unit": "IU001", "status": "applied", "changes": []})

    def labels(self):
        text = fm.render(self.ws.mixer, "final-report")
        return {line.split("|")[1].strip(): line.split("|")[4].strip() for line in text.splitlines()
                if line.startswith("| U0")}

    def test_labels_follow_the_verified_run_only(self):
        self.assertEqual(self.labels(), {"U01": "implemented, untested", "U02": "not implemented"})
        self.ws.write("test-verification.json", {"run_id": "R1", "verified": False, "features": {"M01": "unverified"}})
        self.assertEqual(self.labels()["U01"], "tested, not verified")
        self.ws.write("test-verification.json", {"run_id": "R1", "verified": True, "features": {"M01": "verified"}})
        self.assertEqual(self.labels()["U01"], "verified")

    def test_without_a_plan_nothing_is_called_implemented(self):
        os.remove(self.ws.path("implementation-plan.json"))
        self.ws.write("test-verification.json", {"run_id": "R1", "verified": True, "features": {"M01": "verified"}})
        self.assertEqual(set(self.labels().values()), {"unverified (no implementation plan)"})

    def test_the_verification_report_lists_what_did_not_run(self):
        self.ws.write("integration-report.json", {
            "summary": {"total": 3, "passed": 1, "failed": 0, "skipped": 1, "not_executed": 1},
            "tests": [{"name": "t_ok", "status": "passed"}, {"name": "t_skip", "status": "skipped"},
                      {"name": "t_never", "status": "not_executed"}]})
        self.ws.write("test-verification.json", {"run_id": "R1", "verified": False, "features": {"M01": "unverified"}})
        text = fm.render(self.ws.mixer, "verification")
        self.assertIn("(not verified); tests 1 passed, 0 failed, 1 skipped, 1 not executed", text)
        self.assertIn("- t_never: not_executed", text)
        self.assertIn("- t_skip: skipped", text)
        self.assertNotIn("- t_ok", text)
        self.assertIn("## Untested or unverified\n\n- M01", text)
        final = fm.render(self.ws.mixer, "final-report")
        self.assertIn("NOT verified by verify_tests.py", final)


# ---------------------------------------------------------------------------------------------------------
# sources
# ---------------------------------------------------------------------------------------------------------

class SourceTest(unittest.TestCase):
    def setUp(self):
        self.ws = Ws()
        self.addCleanup(self.ws.close)

    def test_the_same_folder_twice_is_refused_however_it_is_written(self):
        same = os.path.join(self.ws.root, "src", ".", "taskboard") + os.sep
        with self.assertRaises(fm.Refused) as e:
            fm.source_add(self.ws.mixer, same)
        self.assertIn("already added as A", str(e.exception))

    def test_https_and_ssh_links_to_one_repository_are_one_source(self):
        s = fm.source_add(self.ws.mixer, "https://github.com/Owner/Repo")
        self.assertEqual(s["id"], "C")
        for again in ("git@github.com:owner/repo.git", "https://github.com/owner/repo.git", "github.com/OWNER/repo/"):
            with self.assertRaises(fm.Refused, msg=again):
                fm.source_add(self.ws.mixer, again)

    def test_kinds_and_what_they_allow(self):
        web = fm.source_add(self.ws.mixer, "https://example.com/pricing")
        self.assertEqual((web["access"], web["inputs"][0]["kind"]), ("closed", "website"))
        self.assertIn("live behaviour only", web["inspectable"])
        doc = os.path.join(self.ws.root, "spec.md")
        with open(doc, "w") as f:
            f.write("# spec\n")
        d = fm.source_add(self.ws.mixer, doc)
        self.assertIn("never 'observed'", d["inspectable"])
        with self.assertRaises(fm.Refused):
            fm.source_add(self.ws.mixer, os.path.join(self.ws.root, "does-not-exist"))

    def test_cloning_needs_an_approval_for_the_exact_command(self):
        s = fm.source_add(self.ws.mixer, "https://github.com/owner/repo")
        with self.assertRaises(fm.Refused) as e:
            fm.source_fetch(self.ws.mixer, s["id"])
        self.assertIn("approvals.py grant", str(e.exception))
        self.assertIn("--action network", str(e.exception))
        self.assertFalse(os.path.exists(os.path.join(self.ws.root, s["local_path"])))
        cmd = fm.clone_command(s)
        self.assertIn("core.hooksPath=/dev/null", cmd)
        self.assertIn("--no-recurse-submodules", cmd)
        self.assertEqual(cmd[-2:], ["https://github.com/owner/repo.git", s["local_path"]])
        with self.assertRaises(fm.Refused):
            fm.source_fetch(self.ws.mixer, "A")  # a local folder has nothing to fetch


# ---------------------------------------------------------------------------------------------------------
# migration from 3.2 (and defect 2: implementation done while the plan step was pending)
# ---------------------------------------------------------------------------------------------------------

@unittest.skipUnless(os.path.isdir(BLOGMIX), "benchmarks not present (the claude.ai zip has none)")
class MigrationTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        shutil.copytree(BLOGMIX, os.path.join(self.d, "blogmix"))
        self.mixer = os.path.join(self.d, "blogmix", "mixer")

    def test_a_built_32_workspace_marks_the_plan_step_not_applicable(self):
        self.assertTrue(fm.migrate(self.mixer))
        self.assertFalse(fm.migrate(self.mixer))
        p = fm.load_project(self.mixer)
        self.assertEqual((p["format"], p["migrated_from"]), (6, 5))
        st = {n: (s, d) for n, s, d in fm.statuses(self.mixer, p)}
        self.assertEqual(st["implementation-plan"][0], "not-applicable")
        self.assertIn("built before 3.3", st["implementation-plan"][1])
        self.assertEqual(st["implementation"][0], "done")
        self.assertEqual(st["security-audit"][0], "pending")  # not blocked by the plan step
        self.assertEqual(fm.next_command(fm.statuses(self.mixer, p)), "security-audit")
        self.assertFalse(approvals.plan_required(p))
        self.assertEqual(patches.unit_problems(self.mixer, {"id": "P09", "target": "app", "changes": []}), [])
        rep, _ = vp.run(self.mixer)
        self.assertTrue(rep.ok, rep.errors)

    def test_every_report_renders_on_real_data(self):
        fm.migrate(self.mixer)
        for name in fm.NAMES:
            path = fm.write_report(self.mixer, name)
            with open(path) as f:
                text = f.read()
            self.assertNotIn("Traceback", text)
            self.assertNotIn("{'", text, name)  # no Python dict printed into a report
        with open(os.path.join(self.mixer, "selected-features.md")) as f:
            self.assertIn("B-F05 | Explore all posts | excluded", f.read())

    def test_migrated_steps_go_stale_when_an_earlier_one_changes(self):
        fm.migrate(self.mixer)
        res = os.path.join(self.mixer, "compat", "resolutions.json")
        with open(res) as f:
            data = json.load(f)
        data["matrix:note"] = {"decision": "changed after migration", "approved": True}
        with open(res, "w") as f:
            json.dump(data, f)
        st = {n: s for n, s, _ in fm.statuses(self.mixer, fm.load_project(self.mixer))}
        self.assertEqual(st["feature-selection"], "done")
        self.assertEqual(st["compatibility-analysis"], "waiting-approval")  # a changed decision needs a new yes
        self.assertEqual(st["architecture-design"], "stale")
        self.assertEqual(st["implementation"], "stale")

    def test_a_workspace_that_had_not_reached_implementation_still_gets_the_plan_step(self):
        p = fm.load_project(self.mixer)
        for ph in ("implementation", "integration"):
            p["phases"][ph] = {"status": "pending"}
        fm.save_project(self.mixer, p)
        fm.migrate(self.mixer)
        p = fm.load_project(self.mixer)
        self.assertNotIn("implementation-plan", p["stages"])
        self.assertTrue(approvals.plan_required(p))
        self.assertEqual(fm.next_command(fm.statuses(self.mixer, p)), "implementation-plan")


DEMO = os.path.join(ROOT, "benchmarks", "e2e-commands", "tagnotes")


@unittest.skipUnless(os.path.isdir(DEMO), "benchmarks not present (the claude.ai zip has none)")
class DemoRunTest(unittest.TestCase):
    """The 3.3 demo run (benchmarks/e2e-commands), made only through the commands, stays complete and valid."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        shutil.copytree(DEMO, os.path.join(self.d, "tagnotes"))
        self.mixer = os.path.join(self.d, "tagnotes", "mixer")
        self.project = fm.load_project(self.mixer)

    def approve_again(self):
        """3.3.1: the demo was recorded with 3.3.0, before approvals were signed, so its approve-plan record is
        refused now. Check it covered the plan exactly as it is, then approve that same plan again in the test
        keystore, as a user does after upgrading."""
        fp = approvals.plan_fingerprint(self.mixer)
        recorded = [a for a in self.project["approvals"] if a["action"] == "approve-plan"]
        self.assertEqual([a["plan_fingerprint"] for a in recorded], [fp])
        rec, why = approvals.plan_approval_status(self.project, fp, self.mixer)
        self.assertIsNone(rec)
        self.assertIn("is not signed", why)
        approvals.approve_plan(self.mixer, "test-user")
        self.project = fm.load_project(self.mixer)

    def test_the_recorded_unsigned_plan_approval_is_refused(self):
        self.assertIsNone(fm.plan_approval(self.mixer, self.project))
        self.assertIn("not signed", " ".join(vp.check_v33(self.mixer, self.project, "implementation").errors))

    def test_every_step_is_done_and_the_workspace_is_valid(self):
        self.approve_again()
        sts = fm.statuses(self.mixer, self.project)
        self.assertEqual({s for _, s, _ in sts}, {"done"}, sts)
        rep, target = vp.run(self.mixer)
        self.assertEqual(target, "integration")
        self.assertTrue(rep.ok, rep.errors)
        for name in fm.NAMES:
            self.assertTrue(os.path.exists(os.path.join(self.mixer, fm.REPORT_OF[name])), name)

    def test_it_was_built_from_the_approved_plan_only(self):
        self.approve_again()
        self.assertTrue(fm.plan_approval(self.mixer, self.project))
        self.assertEqual(vp.check_v33(self.mixer, self.project, "implementation").errors, [])
        units = fm.unit_progress(self.mixer)["units"]
        self.assertEqual(units, {"IU001": ["P01"], "IU002": ["P02"], "IU003": ["P03"]})

    def test_the_log_shows_the_refusals_it_was_meant_to_show(self):
        with open(os.path.join(self.mixer, "fm-log.jsonl")) as f:
            events = [json.loads(line) for line in f]
        done = [e["stage"] for e in events if e["event"] == "complete"]
        self.assertEqual(done, fm.NAMES)
        failed = {e["stage"] for e in events if e["event"] == "failed"}
        self.assertIn("implementation-plan", failed)  # the template, then the plan waiting for approval
        with open(os.path.join(ROOT, "benchmarks", "e2e-commands", "commands.md")) as f:
            text = f.read()
        for refusal in ("refused: already added as A", "belongs to no unit of the implementation plan",
                        "does not list it under 'create'", "template placeholders", "waiting for the user's approval"):
            self.assertIn(refusal, text)


class SecurityAuditStepTest(unittest.TestCase):
    def setUp(self):
        self.ws = Ws()
        self.addCleanup(self.ws.close)
        with open(os.path.join(self.ws.root, "app", "main.py"), "w") as f:
            f.write("x = 1\n")

    def audit(self, findings=False):
        r = run_script("security_audit.py", os.path.join(self.ws.root, "app"),
                       "--out", self.ws.path("build", "app-security-audit.json"))
        self.assertEqual(r.returncode, 1 if findings else 0, r.stdout + r.stderr)  # 1: a finding at --fail-on

    def test_the_audit_is_stale_when_the_app_changes(self):
        self.assertIn("no audit", fm.security_problems(self.ws.mixer, self.ws.project())[0])
        self.audit()
        self.assertEqual(fm.security_problems(self.ws.mixer, self.ws.project()), [])
        with open(os.path.join(self.ws.root, "app", "main.py"), "a") as f:
            f.write("y = 2\n")
        self.assertTrue(any("changed after the audit" in p for p in fm.security_problems(self.ws.mixer, self.ws.project())))

    def test_confirmed_high_findings_need_a_fix_or_a_decision(self):
        with open(os.path.join(self.ws.root, "app", "main.py"), "w") as f:
            f.write("password = \"" + "hunter2" * 2 + "\"\n")  # a literal secret: confirmed, high
        self.audit(findings=True)
        with open(self.ws.path("build", "app-security-audit.json")) as f:
            audit = json.load(f)
        high = [x for x in audit["findings"] if x["classification"] == "confirmed" and x["severity"] in ("critical", "high")]
        self.assertTrue(high, audit["findings"])
        probs = fm.security_problems(self.ws.mixer, self.ws.project())
        self.assertTrue(any("confirmed" in p for p in probs), probs)
        self.ws.write("security-decisions.json", {f"{x['rule']}:{x['path']}:{x['line']}": {
            "decision": "accepted: internal tool", "by": "user"} for x in high})
        self.assertEqual(fm.security_problems(self.ws.mixer, self.ws.project()), [])


if __name__ == "__main__":
    unittest.main()

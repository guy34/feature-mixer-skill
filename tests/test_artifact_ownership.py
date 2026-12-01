"""Improvement 04.1: artifact ownership and provenance when several logical artifacts share one physical file.

The artifact registry (capabilities.ARTIFACTS) has three shared files and three co-written files:

    feature-menu.csv        the classified menu (feature-classification: every column but pick and notes)
                            and the selection (feature-selection: the pick column); notes belongs to neither
    sources/*/source.json   the source report (source-reconnaissance) and the feature list (feature-extraction,
                            which reconnaissance may write first)
    merge-plan.json         the plan (feature-selection), each unified feature's compatibility
                            (compatibility-analysis) and its validation and tests (build-verification)
    test-verification.json  build-verification's; code-implementation and security-analysis may rewrite it
    traceability.json       build-verification's; final-reporting may rewrite it
    feature-ids.json        feature-extraction's; source-reconnaissance may write it (`ids new`)

Every test runs real capability runs (`capabilities.begin` / `complete` / `cancel`, which go through `fm.begin`
and `fm.complete`) on copies of the 3.3 demo workspace. The numbers are the Improvement 04.1 brief's.
"""

import csv
import json
import os
import subprocess
import sys
import time
import unittest

import _helpers  # noqa: F401
import approvals  # noqa: E402
import capabilities as C  # noqa: E402
import fm  # noqa: E402
from test_capabilities import FM, Demo  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def menu(m):
    with open(os.path.join(m, "feature-menu.csv"), encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_menu(m, rows):
    with open(os.path.join(m, "feature-menu.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def set_cell(m, rid, col, value):
    rows = menu(m)
    for r in rows:
        if r["id"] == rid:
            r[col] = value
    write_menu(m, rows)


def edit_json(m, rel, fn):
    path = os.path.join(m, rel)
    data = fm.load_json(path)
    fn(data)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)


def source_json(m):
    return [x for x in C.ARTIFACTS["feature-inventory"].existing(m) if x.endswith("source.json")][0]


def art(m, cap, aid):
    st = C.status(m, cap)["capabilities"][0]
    return next(a for a in st["artifacts"] if a["artifact"] == aid)


def state(m, cap):
    return C.status(m, cap)["capabilities"][0]["state"]


def run(m, cap, change=None, redo=None):
    """One real run of a capability: begin, the change it makes (if any), complete."""
    C.begin(m, cap, redo=(C.REG[cap].kind == "step") if redo is None else redo)
    if change:
        change(m)
    try:
        return C.complete(m, cap)
    except fm.Refused as e:
        return "refused", [str(e)]


def approve_phase(m, phase):
    rid = approvals.record_request(m, "phase", phase=phase)["id"]
    out = subprocess.run([sys.executable, os.path.join(os.path.dirname(FM), "approvals.py"), "approve-phase",
                          "--mixer", m, "--phase", phase, "--request", rid, "--granted-by", "tester",
                          "--user-confirmed"], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr


class Base(unittest.TestCase):
    def demo(self):
        d = Demo()
        self.addCleanup(d.close)
        return d.mixer

    def recorded(self, m, *caps):
        """Run each capability once so its step records what it produced (the demo predates 3.7.1)."""
        for cap in caps:
            ok, info = run(m, cap)
            self.assertEqual(ok, "done", info)

    def selection_run(self, m, change):
        C.begin(m, "feature-selection", redo=True)
        change(m)
        approve_phase(m, "selection")
        return C.complete(m, "feature-selection")


class RegistryTest(unittest.TestCase):
    def test_every_shared_file_is_declared_part_by_part(self):
        shared = C.shared_files()
        self.assertEqual(set(shared), {"feature-menu.csv", "sources/*/source.json", "merge-plan.json"})
        for pat, arts in shared.items():
            parts = [p for _, _, p in arts]
            self.assertTrue(all(parts), f"every artifact names its part of {pat}")
            self.assertEqual(len(set(parts)), len(parts), f"no two artifacts claim the same part of {pat}")
        self.assertEqual([a for a, _, _ in shared["feature-menu.csv"]], ["feature-menu", "selection"])
        self.assertEqual(shared["feature-menu.csv"][0][1], "feature-classification", "the file's first maker")
        self.assertEqual([a for a, _, _ in shared["merge-plan.json"]], ["merge-plan", "compatibility",
                                                                          "verified-tests"])
        self.assertEqual([a for a, _, _ in shared["sources/*/source.json"]], ["source-reports", "feature-inventory"])
        for a in C.ARTIFACTS.values():  # every writer is a capability, and never the artifact's own producer
            for pat, ws in a.writers.items():
                self.assertIn(pat, a.paths)
                for w in ws:
                    self.assertIn(w, C.REG)
                    self.assertNotEqual(C.REG[w].stage, a.stage)

    def test_the_parts_of_a_shared_file_change_independently(self):
        m = Demo()
        self.addCleanup(m.close)
        m = m.mixer
        parts = {p: C.part_value(m, "feature-menu.csv", p) for p in ("menu-classification", "menu-picks")}
        set_cell(m, "M07", "pick", "drop")
        self.assertEqual(C.part_value(m, "feature-menu.csv", "menu-classification"), parts["menu-classification"])
        self.assertNotEqual(C.part_value(m, "feature-menu.csv", "menu-picks"), parts["menu-picks"])
        set_cell(m, "M07", "notes", "free text belongs to neither part")
        self.assertEqual(C.part_value(m, "feature-menu.csv", "menu-classification"), parts["menu-classification"])
        mp = {p: C.part_value(m, "merge-plan.json", p) for p in ("merge-plan-decisions", "merge-plan-compatibility",
                                                                 "merge-plan-validation")}
        edit_json(m, "merge-plan.json", lambda d: d["unified_features"][1].update(compatibility="compatible"))
        now = {p: C.part_value(m, "merge-plan.json", p) for p in mp}
        self.assertEqual([p for p in mp if mp[p] != now[p]], ["merge-plan-compatibility"])


class OwnershipTest(Base):
    # 1 ---------------------------------------------------------------------------------------------------------
    def test_01_classification_creates_the_feature_menu(self):
        m = self.demo()
        path = os.path.join(m, "feature-menu.csv")
        content = open(path, encoding="utf-8").read()
        os.remove(path)  # the classification run writes the menu afresh
        C.begin(m, "feature-classification")
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        self.assertEqual(C.complete(m, "feature-classification")[0], "done")
        a = art(m, "feature-classification", "feature-menu")
        self.assertEqual((a["made_by"], a["last_written_by"], a["state"]),
                         ("feature-classification", "feature-classification", "current"))
        self.assertEqual(a["parts"], {"feature-menu.csv": "every column but pick and notes"})
        self.assertEqual(a["shares"]["feature-menu.csv"], [{"artifact": "selection", "made_by": "feature-selection",
                                                             "part": "the pick column"}])
        rec = fm.stage_record(fm.load_project(m), "feature-extraction")
        self.assertIn("feature-menu", rec["artifacts"])
        self.assertNotIn("selection", rec["artifacts"], "classification never records the selection as its own")

    # 2 and 5 ---------------------------------------------------------------------------------------------------
    def test_02_05_the_selection_changes_the_same_file_without_touching_the_classification(self):
        m = self.demo()
        self.recorded(m, "feature-classification")
        menu_before = art(m, "feature-classification", "feature-menu")
        ok, info = self.selection_run(m, lambda m: set_cell(m, "M07", "pick", "drop"))
        self.assertEqual(ok, "done", info)
        self.assertEqual(state(m, "feature-classification"), "completed", "a pick is not a classification change")
        self.assertEqual(state(m, "feature-extraction"), "completed")
        a = art(m, "feature-classification", "feature-menu")
        self.assertEqual((a["state"], a["last_written_by"], a["last_written_at"]),
                         ("current", "feature-classification", menu_before["last_written_at"]))
        s = art(m, "feature-selection", "selection")
        self.assertEqual((s["state"], s["made_by"], s["last_written_by"]),
                         ("current", "feature-selection", "feature-selection"))

    # 3 ---------------------------------------------------------------------------------------------------------
    def test_03_both_logical_artifacts_keep_their_owner(self):
        m = self.demo()
        self.recorded(m, "feature-classification")
        self.assertEqual(self.selection_run(m, lambda m: set_cell(m, "M07", "pick", "drop"))[0], "done")
        recs = fm.load_project(m)["stages"]
        self.assertEqual(sorted(recs["feature-extraction"]["artifacts"]), ["feature-inventory", "feature-menu"])
        self.assertEqual(sorted(recs["feature-selection"]["artifacts"]), ["merge-plan", "selection"])
        self.assertNotIn("feature-menu", recs["feature-selection"].get("modified", {}))
        for cap, aid, owner in (("feature-classification", "feature-menu", "feature-classification"),
                                ("feature-selection", "selection", "feature-selection"),
                                ("feature-selection", "merge-plan", "feature-selection"),
                                ("compatibility-analysis", "compatibility", "compatibility-analysis"),
                                ("build-verification", "verified-tests", "build-verification"),
                                ("source-reconnaissance", "source-reports", "source-reconnaissance"),
                                ("feature-extraction", "feature-inventory", "feature-extraction")):
            with self.subTest(artifact=aid):
                self.assertEqual(art(m, cap, aid)["made_by"], owner)

    # 4 and 11 --------------------------------------------------------------------------------------------------
    def test_04_11_producers_and_consumers(self):
        m = self.demo()
        st = {c["id"]: c for c in C.status(m)["capabilities"]}
        produced = {a["artifact"]: (c["id"], a) for c in st.values() for a in c["artifacts"]}
        for aid, a in C.ARTIFACTS.items():
            with self.subTest(artifact=aid):
                cap, entry = produced[aid]
                self.assertEqual((cap, entry["made_by"]), (a.producer, a.producer), "listed once, under its producer")
                consumers = sorted(x.id for x in C.CAPS if aid in x.needs or aid in x.optional)
                self.assertEqual(sorted(entry["used_by"]), consumers)
        self.assertGreaterEqual(len(produced["feature-inventory"][1]["used_by"]), 2, "one artifact, several consumers")
        # several consumers use it; none of them becomes its writer
        self.recorded(m, "feature-extraction")
        before = art(m, "feature-extraction", "feature-inventory")
        time.sleep(1.1)  # later completions happen at a later second: a stage time would show it (3.7.1 did)
        self.assertEqual(subprocess.run([sys.executable, FM, "--mixer", m, "compare", "notes"],
                                        capture_output=True).returncode, 0)
        self.recorded(m, "feature-classification")
        self.assertEqual(self.selection_run(m, lambda m: None)[0], "done")
        after = art(m, "feature-extraction", "feature-inventory")
        self.assertEqual((after["state"], after["made_by"], after["last_written_by"], after["last_written_at"],
                          after["last_written_seq"]),
                         ("current", "feature-extraction", "feature-extraction", before["last_written_at"],
                          before["last_written_seq"]))
        self.assertGreater(fm.stage_record(fm.load_project(m), "feature-extraction")["seq"],
                           before["last_written_seq"], "its step completed again; the inventory was not written")

    # 6 and 7 ---------------------------------------------------------------------------------------------------
    def test_06_07_an_unauthorised_change_is_refused_and_names_the_right_owner(self):
        cases = [
            ("feature-selection", lambda m: set_cell(m, "M02", "area", "edited by the selection run"),
             'feature-menu.csv (every column but pick and notes) was changed during this run; it is "the classified '
             'feature menu" (feature-menu), made by "Group and classify the features" (feature-classification)'),
            ("feature-classification", lambda m: set_cell(m, "M07", "pick", "drop"),
             'feature-menu.csv (the pick column) was changed during this run; it is "your feature choices" '
             '(selection), made by "Choose the features" (feature-selection)'),
            ("architecture-design",
             lambda m: edit_json(m, "merge-plan.json", lambda d: d["unified_features"][0].update(validation="untested")),
             'merge-plan.json (each unified feature\'s validation and tests) was changed during this run; it is "the '
             'verified test results" (verified-tests), made by "Test and verify" (build-verification)'),
            ("architecture-design",
             lambda m: edit_json(m, "merge-plan.json", lambda d: d["unified_features"][0].update(rationale="edited")),
             'merge-plan.json (the plan: everything but each feature\'s compatibility, validation and tests) was '
             'changed during this run; it is "the list of features the app will have" (merge-plan), made by "Choose '
             'the features" (feature-selection)'),
            ("feature-extraction",
             lambda m: edit_json(m, source_json(m), lambda d: d.update(stack={"edited": "by the extraction run"})),
             'source.json (the report: everything but the feature list) was changed during this run; it is "the '
             'source reports" (source-reports), made by "Study the source apps" (source-reconnaissance)'),
        ]
        for cap, change, message in cases:
            with self.subTest(capability=cap, expected=message[:40]):
                m = self.demo()
                ok, info = run(m, cap, change)
                self.assertIn(ok, ("not-done", "refused"))
                self.assertTrue(any(message in x for x in info), info)
                self.assertNotEqual(state(m, cap), "completed")

    def test_06_a_permitted_downstream_change_is_not_called_an_overwrite(self):
        """3.7.0 refused these: the merge plan's progress fields are written by the steps that own them."""
        m = self.demo()
        ok, info = run(m, "compatibility-analysis",
                       lambda m: edit_json(m, "merge-plan.json",
                                           lambda d: d["unified_features"][1].update(compatibility="compatible")))
        self.assertEqual(ok, "done", info)
        self.assertEqual(art(m, "compatibility-analysis", "compatibility")["last_written_by"], "compatibility-analysis")
        self.assertEqual(state(m, "feature-selection"), "completed", "the plan itself did not change")
        # a writer of another artifact's part may change it; the change is recorded, never hidden
        m = self.demo()
        self.recorded(m, "feature-extraction")
        ok, info = run(m, "source-reconnaissance",
                       lambda m: edit_json(m, source_json(m), lambda d: d["features"][0].update(
                           name=d["features"][0]["name"] + " (renamed on a new scan)")))
        self.assertEqual(ok, "done", info)
        inv = art(m, "feature-extraction", "feature-inventory")
        self.assertEqual((inv["state"], inv["made_by"], inv["last_written_by"]),
                         ("stale", "feature-extraction", "source-reconnaissance"))
        self.assertIn("was changed by source-reconnaissance (which may change it) after feature-extraction made it",
                      inv["detail"])
        self.assertEqual(state(m, "feature-extraction"), "stale")
        self.assertEqual(state(m, "source-reconnaissance"), "completed")

    # 8 ---------------------------------------------------------------------------------------------------------
    def test_08_cancelling_keeps_the_changes_other_capabilities_may_make(self):
        m = self.demo()
        self.recorded(m, "feature-extraction")
        C.begin(m, "source-reconnaissance", redo=True)
        edit_json(m, source_json(m), lambda d: d["features"][0].update(name="renamed during the scan"))
        r = C.cancel(m, "source-reconnaissance")
        self.assertEqual(r["outcome"], "restored", "its own report did not change: back to done")
        self.assertEqual(fm.load_json(os.path.join(m, source_json(m)))["features"][0]["name"],
                         "renamed during the scan", "the feature list change is not undone or deleted")
        self.assertTrue(any("the feature list" in x and "is out of date until it is made again" in x
                            for x in r["left_changes"]), r["left_changes"])
        self.assertEqual(state(m, "feature-extraction"), "stale", "and it is not called current")
        # a selection run whose picks did not change goes back to done; a change to the classification part during
        # it is named with its owner and left as it is (3.7.0 marked the selection not done and named nothing)
        m = self.demo()
        C.begin(m, "feature-selection", redo=True)
        set_cell(m, "M02", "area", "edited during the selection run")
        r = C.cancel(m, "feature-selection")
        self.assertEqual(r["outcome"], "restored")
        self.assertTrue(any("(feature-menu), made by \"Group and classify the features\" (feature-classification)" in x
                            for x in r["left_changes"]), r["left_changes"])
        self.assertEqual([x["area"] for x in menu(m) if x["id"] == "M02"], ["edited during the selection run"])

    # 9 ---------------------------------------------------------------------------------------------------------
    def test_09_a_failed_run_does_not_corrupt_another_capabilitys_record(self):
        m = self.demo()
        self.recorded(m, "build-verification")
        stages = json.dumps({k: v for k, v in fm.load_project(m)["stages"].items() if k != "architecture-design"},
                            sort_keys=True)
        ok, info = run(m, "architecture-design", lambda m: edit_json(
            m, "merge-plan.json", lambda d: d["unified_features"][0].update(validation="untested")))
        self.assertEqual(ok, "not-done")
        after = fm.load_project(m)["stages"]
        self.assertEqual(json.dumps({k: v for k, v in after.items() if k != "architecture-design"}, sort_keys=True),
                         stages, "no other step's record changed")
        self.assertNotIn("modified", after["architecture-design"], "a failed run records no change to others")
        vt = art(m, "build-verification", "verified-tests")
        self.assertEqual(vt["state"], "stale", "the file was changed, so it is not called current")
        self.assertIn("by no recorded run", vt["detail"])
        self.assertEqual(vt["last_written_by"], "build-verification")

    # 10 --------------------------------------------------------------------------------------------------------
    def test_10_a_stale_artifact_is_never_reported_current(self):
        m = self.demo()
        self.recorded(m, "feature-classification", "build-verification")
        set_cell(m, "M02", "area", "edited by hand")  # no run recorded this
        a = art(m, "feature-classification", "feature-menu")
        self.assertEqual(a["state"], "stale")
        self.assertIn("by no recorded run", a["detail"])
        self.assertEqual(state(m, "feature-classification"), "stale")
        self.assertEqual(art(m, "feature-selection", "selection")["state"], "stale",
                         "the picks are unchanged, but they were made from the menu as it was")
        # a writer's recorded change: the producer is out of date until it runs again
        m = self.demo()
        self.recorded(m, "build-verification")
        ok, info = run(m, "code-implementation", lambda m: edit_json(
            m, "test-verification.json", lambda d: d.update(rerun_note="re-run during the build")), redo=True)
        vt = art(m, "build-verification", "verified-tests")
        self.assertEqual((vt["state"], vt["last_written_by"]), ("stale", "code-implementation"), (ok, info))
        self.assertEqual(state(m, "build-verification"), "stale")
        self.assertEqual(C.plan(m, "build-verification")["steps"][-1]["action"], "redo")

    # 12 --------------------------------------------------------------------------------------------------------
    def test_12_the_approval_and_execution_tests_still_pass(self):
        out = subprocess.run([sys.executable, "-m", "unittest", "test_approval_binding", "test_signed_approvals",
                              "test_capability_execution", "test_compound_requests"], cwd=HERE,
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr[-2000:])
        self.assertIn("OK", out.stderr.splitlines()[-1])


class CompatibilityTest(Base):
    def test_a_run_begun_with_3_7_0_is_checked_as_3_7_0_checked_it(self):
        m = self.demo()
        C.begin(m, "architecture-design", redo=True)
        p = fm.load_project(m)
        rec = p["stages"]["architecture-design"]
        old = {}
        for a in C.ARTIFACTS.values():  # what 3.7.0 recorded: whole files of other steps
            if a.stage and a.stage != "architecture-design":
                for rel in a.existing(m):
                    if "#" not in rel:
                        old[rel] = fm._file_sha(os.path.join(m, rel))
        rec["guard"] = old
        rec["before"]["own_files"] = {rel: fm._file_sha(os.path.join(m, rel)) for rel in
                                      C.ARTIFACTS["architecture"].existing(m)}
        fm.save_project(m, p)
        self.assertEqual(C.complete(m, "architecture-design")[0], "done", "unchanged: no false alarm")
        C.begin(m, "architecture-design", redo=True)
        p = fm.load_project(m)
        p["stages"]["architecture-design"]["guard"] = old
        fm.save_project(m, p)
        edit_json(m, "implementation-plan.json", lambda d: d.update(note="edited"))
        ok, info = C.complete(m, "architecture-design")
        self.assertEqual(ok, "not-done")
        self.assertTrue(any("(implementation-plan), made by \"Plan the build\"" in x for x in info), info)

    def test_a_workspace_without_provenance_records_reads_as_before(self):
        m = self.demo()
        self.assertTrue(all("artifacts" not in r for r in fm.load_project(m)["stages"].values()))
        self.assertEqual({c["id"]: c["state"] for c in C.status(m)["capabilities"]}["feature-classification"],
                         "completed")
        self.assertIsNone(art(m, "feature-classification", "feature-menu")["last_written_by"])


class WriteTimeTest(Base):
    """Improvement 04.1.1: last_written_at is the time of the last recorded write of that logical artifact, never
    the time its step last completed. fm.now() has one-second resolution, so a test waits a second wherever two
    times must be told apart."""

    def written(self, m, cap, aid):
        a = art(m, cap, aid)
        return a["last_written_at"], a["last_written_seq"], a["last_written_by"]

    def later(self):
        time.sleep(1.1)

    def rename(self, suffix):
        return lambda m: edit_json(m, source_json(m), lambda d: d["features"][0].update(
            name=d["features"][0]["name"] + suffix))

    def step_seq(self, m, stage):
        return fm.stage_record(fm.load_project(m), stage)["seq"]

    # 1 ---------------------------------------------------------------------------------------------------------
    def test_01_another_capability_completing_leaves_an_unchanged_artifact_alone(self):
        m = self.demo()
        self.recorded(m, "feature-extraction", "feature-selection")
        inv = self.written(m, "feature-extraction", "feature-inventory")
        plan = self.written(m, "feature-selection", "merge-plan")
        self.later()
        self.recorded(m, "feature-classification", "compatibility-analysis")  # the same step, then a later one
        self.assertEqual(self.written(m, "feature-extraction", "feature-inventory"), inv)
        self.assertEqual(self.written(m, "feature-selection", "merge-plan"), plan)

    # 2 ---------------------------------------------------------------------------------------------------------
    def test_02_a_producer_run_again_without_a_change_keeps_the_write_time(self):
        m = self.demo()
        self.recorded(m, "feature-extraction")
        inv = self.written(m, "feature-extraction", "feature-inventory")
        self.later()
        self.recorded(m, "feature-extraction")
        self.assertEqual(self.written(m, "feature-extraction", "feature-inventory"), inv)
        self.assertGreater(self.step_seq(m, "feature-extraction"), inv[1], "the step did complete again")
        self.assertEqual(art(m, "feature-extraction", "feature-inventory")["state"], "current")

    # 3 ---------------------------------------------------------------------------------------------------------
    def test_03_a_producer_that_changes_its_artifact_records_a_new_write(self):
        m = self.demo()
        self.recorded(m, "feature-extraction")
        inv = self.written(m, "feature-extraction", "feature-inventory")
        menu_before = self.written(m, "feature-classification", "feature-menu")
        self.later()
        ok, info = run(m, "feature-extraction", self.rename(" (renamed by the extraction)"))
        self.assertEqual(ok, "done", info)
        at, seq, by = self.written(m, "feature-extraction", "feature-inventory")
        rec = fm.stage_record(fm.load_project(m), "feature-extraction")
        self.assertEqual((at, seq, by), (rec["completed_at"], rec["seq"], "feature-extraction"))
        self.assertGreater(at, inv[0])
        self.assertEqual(self.written(m, "feature-classification", "feature-menu"), menu_before,
                         "the menu, made in the same step, was not written")

    # 4 ---------------------------------------------------------------------------------------------------------
    def test_04_a_registered_writer_records_its_write(self):
        m = self.demo()
        self.recorded(m, "feature-extraction")
        inv = self.written(m, "feature-extraction", "feature-inventory")
        self.later()
        ok, info = run(m, "source-reconnaissance", self.rename(" (renamed on a new scan)"))
        self.assertEqual(ok, "done", info)
        rec = fm.stage_record(fm.load_project(m), "reconnaissance")
        self.assertEqual(self.written(m, "feature-extraction", "feature-inventory"),
                         (rec["completed_at"], rec["seq"], "source-reconnaissance"))
        self.assertGreater(rec["seq"], inv[1])
        self.assertEqual(art(m, "feature-extraction", "feature-inventory")["made_by"], "feature-extraction")
        reports = art(m, "source-reconnaissance", "source-reports")
        self.assertEqual(reports["last_written_by"], "source-reconnaissance")

    # 5 ---------------------------------------------------------------------------------------------------------
    def test_05_a_change_to_one_part_of_a_shared_file_leaves_the_other_parts_times(self):
        m = self.demo()
        self.recorded(m, "feature-classification")
        self.assertEqual(self.selection_run(m, lambda m: None)[0], "done")
        self.recorded(m, "compatibility-analysis")
        menu_before = self.written(m, "feature-classification", "feature-menu")
        plan_before = self.written(m, "feature-selection", "merge-plan")
        self.later()
        ok, info = self.selection_run(m, lambda m: set_cell(m, "M07", "pick", "drop"))
        self.assertEqual(ok, "done", info)
        self.assertEqual(self.written(m, "feature-classification", "feature-menu"), menu_before)
        self.assertIsNotNone(menu_before[0])
        rec = fm.stage_record(fm.load_project(m), "feature-selection")
        self.assertEqual(self.written(m, "feature-selection", "selection"),
                         (rec["completed_at"], rec["seq"], "feature-selection"), "the picks were written")
        plan_after = self.written(m, "feature-selection", "merge-plan")
        self.assertEqual(plan_after, plan_before, "a pick of a feature not in the plan does not write the plan")
        compat = self.written(m, "compatibility-analysis", "compatibility")
        self.later()
        ok, info = run(m, "compatibility-analysis", lambda m: edit_json(
            m, "merge-plan.json", lambda d: d["unified_features"][1].update(compatibility="compatible")))
        self.assertEqual(ok, "done", info)
        self.assertGreater(self.written(m, "compatibility-analysis", "compatibility")[1], compat[1])
        self.assertEqual(self.written(m, "feature-selection", "merge-plan"), plan_after,
                         "the plan part of merge-plan.json was not written")

    # 6 ---------------------------------------------------------------------------------------------------------
    def test_06_reading_or_consuming_never_writes(self):
        m = self.demo()
        self.recorded(m, "feature-extraction")
        inv = self.written(m, "feature-extraction", "feature-inventory")
        self.later()
        for args in (["compare", "notes"], ["show", "feature-extraction"], ["capability", "status"],
                     ["capability", "history", "feature-extraction"], ["capability", "plan", "feature-comparison"]):
            self.assertEqual(subprocess.run([sys.executable, FM, "--mixer", m, *args], capture_output=True).returncode,
                             0, args)
        self.recorded(m, "feature-classification")  # a consumer of the inventory, in the same step
        self.assertEqual(self.written(m, "feature-extraction", "feature-inventory"), inv)

    # 7 ---------------------------------------------------------------------------------------------------------
    def test_07_a_failed_run_records_no_write(self):
        m = self.demo()
        self.recorded(m, "feature-extraction")
        inv = self.written(m, "feature-extraction", "feature-inventory")
        reports = self.written(m, "source-reconnaissance", "source-reports")
        self.later()

        def both(m):  # its own part, and a part that is reconnaissance's: the run is refused
            self.rename(" (renamed in a refused run)")(m)
            edit_json(m, source_json(m), lambda d: d.update(stack={"edited": "by the extraction run"}))
        ok, info = run(m, "feature-extraction", both)
        self.assertEqual(ok, "not-done")
        self.assertEqual(self.written(m, "feature-extraction", "feature-inventory"), inv)
        self.assertEqual(self.written(m, "source-reconnaissance", "source-reports"), reports)
        rec = fm.stage_record(fm.load_project(m), "feature-extraction")
        self.assertEqual(rec["status"], "failed")
        self.assertEqual(rec["artifacts"]["feature-inventory"]["written_seq"], inv[1], "nothing new recorded")

    # 8 ---------------------------------------------------------------------------------------------------------
    def test_08_cancelling_records_no_write(self):
        m = self.demo()
        self.recorded(m, "feature-extraction", "feature-selection")
        before = {aid: self.written(m, cap, aid) for cap, aid in (("feature-extraction", "feature-inventory"),
                                                                  ("feature-classification", "feature-menu"),
                                                                  ("feature-selection", "selection"))}
        self.later()
        C.begin(m, "feature-extraction", redo=True)
        self.assertEqual(C.cancel(m, "feature-extraction")["outcome"], "restored")
        C.begin(m, "source-reconnaissance", redo=True)
        self.rename(" (renamed, then the scan was cancelled)")(m)
        C.cancel(m, "source-reconnaissance")
        after = {aid: self.written(m, cap, aid) for cap, aid in (("feature-extraction", "feature-inventory"),
                                                                 ("feature-classification", "feature-menu"),
                                                                 ("feature-selection", "selection"))}
        self.assertEqual(after, before, "a cancelled run wrote nothing on record")
        self.assertEqual(art(m, "feature-extraction", "feature-inventory")["state"], "stale",
                         "the file did change, so it is not called current")

    # 9 ---------------------------------------------------------------------------------------------------------
    def test_09_the_order_of_writes_and_the_last_writer(self):
        m = self.demo()
        self.recorded(m, "feature-extraction")
        first = self.written(m, "feature-extraction", "feature-inventory")
        self.later()
        # a field of the feature list the id registry does not mirror (a renamed feature is also renamed in
        # feature-ids.json when the extraction completes: that is a write of the extraction's own)
        self.assertEqual(run(m, "source-reconnaissance", lambda m: edit_json(m, source_json(m), lambda d: d[
            "features"][0].update(description="seen on a new scan")))[0], "done")
        by_scan = self.written(m, "feature-extraction", "feature-inventory")
        self.assertEqual(by_scan[2], "source-reconnaissance")
        self.assertEqual(art(m, "feature-extraction", "feature-inventory")["state"], "stale")
        self.later()
        self.recorded(m, "feature-extraction")  # the producer takes the new list as it is
        checked = art(m, "feature-extraction", "feature-inventory")
        self.assertEqual((checked["last_written_by"], checked["last_written_at"], checked["last_written_seq"]),
                         (by_scan[2], by_scan[0], by_scan[1]), "the last write is still the scan's")
        self.assertEqual(checked["state"], "current", "its producer completed on it since")
        self.later()
        self.assertEqual(run(m, "feature-extraction", self.rename(" (edited by the extraction)"))[0], "done")
        last = self.written(m, "feature-extraction", "feature-inventory")
        self.assertEqual(last[2], "feature-extraction")
        self.assertTrue(first[1] < by_scan[1] < last[1])
        self.assertTrue(first[0] < by_scan[0] < last[0])

    # 10 --------------------------------------------------------------------------------------------------------
    def test_10_records_from_3_7_1_and_3_7_0_are_read(self):
        m = self.demo()
        self.recorded(m, "feature-extraction")
        p = fm.load_project(m)
        rec = p["stages"]["feature-extraction"]
        rec["artifacts"] = {k: v["fingerprint"] for k, v in rec["artifacts"].items()}  # 3.7.1 kept bare fingerprints
        fm.save_project(m, p)
        a = art(m, "feature-extraction", "feature-inventory")
        self.assertEqual((a["last_written_at"], a["last_written_seq"], a["state"]),
                         (rec["completed_at"], rec["seq"], "current"))
        self.later()
        self.recorded(m, "feature-classification")  # unchanged: the 3.7.1 record's time stays
        self.assertEqual(self.written(m, "feature-extraction", "feature-inventory")[:2],
                         (rec["completed_at"], rec["seq"]))
        # a 3.7.1 writer record (a bare fingerprint) keeps its writer and time when its step completes again
        self.later()
        self.assertEqual(run(m, "source-reconnaissance", lambda m: edit_json(m, source_json(m), lambda d: d[
            "features"][0].update(description="seen on a new scan")))[0], "done")
        p = fm.load_project(m)
        rr = p["stages"]["reconnaissance"]
        rr["modified"] = {k: v["fingerprint"] for k, v in rr["modified"].items()}
        fm.save_project(m, p)
        scan = (rr["completed_at"], rr["seq"], "source-reconnaissance")
        self.assertEqual(self.written(m, "feature-extraction", "feature-inventory"), scan)
        self.later()
        self.recorded(m, "source-reconnaissance")  # again, changing nothing
        self.assertEqual(self.written(m, "feature-extraction", "feature-inventory"), scan)
        # a workspace with no records at all, and a run begun with 3.7.0, are read as before
        m = self.demo()
        self.assertIsNone(art(m, "feature-extraction", "feature-inventory")["last_written_at"])
        self.assertEqual(state(m, "feature-extraction"), "completed")


if __name__ == "__main__":
    unittest.main()

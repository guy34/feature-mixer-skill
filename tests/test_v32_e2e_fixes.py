"""3.2: workflow defects found by the end-to-end run (flaskr + microblog -> BlogMix)."""

import json
import os

from _helpers import run_script
from test_v3_execution import Workspace, write

import patches as P


class MergePlanTagsTest(Workspace):
    def test_tests_listed_in_the_merge_plan_prove_their_features(self):
        with open(os.path.join(self.mixer, "merge-plan.json"), "w") as f:
            json.dump({"unified_features": [{"id": "U01", "name": "Add", "menu_ids": ["M01", "M02"],
                                             "tests": ["tests.test_calc.T.test_add",
                                                       "tests.test_calc.T.test_gone"]}]}, f)
        self.grant("run-tests", os.path.join(self.d, "app"), unittest_dir="tests")
        r = run_script("run_tests.py", "--mixer", self.mixer, "--cwd", os.path.join(self.d, "app"), "--unittest",
                       "tests", "--approval", "A01")
        with open(os.path.join(self.mixer, "integration-report.json")) as f:
            tests = {t["name"]: t for t in json.load(f)["tests"]}
        add = tests["tests.test_calc.T.test_add"]
        self.assertEqual(add["features"], ["M01", "M02"])
        self.assertIn("merge-plan.json", add["features_from"])
        gone = tests["tests.test_calc.T.test_gone"]  # listed, never ran: reported, not forgotten
        self.assertEqual(gone["status"], "not-executed")
        self.assertNotEqual(r.returncode, 0)  # a listed test that did not run is not a pass

    def test_docstring_tags_win_over_the_merge_plan(self):
        write(os.path.join(self.d, "app", "tests", "test_calc.py"),
              "import unittest\nfrom calc import add\n\n\nclass T(unittest.TestCase):\n    def test_add(self):\n"
              "        \"\"\"features: M09\"\"\"\n        self.assertEqual(add(2, 3), 5)\n")
        with open(os.path.join(self.mixer, "merge-plan.json"), "w") as f:
            json.dump({"unified_features": [{"id": "U01", "menu_ids": ["M01"],
                                             "tests": ["tests.test_calc.T.test_add"]}]}, f)
        self.grant("run-tests", os.path.join(self.d, "app"), unittest_dir="tests")
        run_script("run_tests.py", "--mixer", self.mixer, "--cwd", os.path.join(self.d, "app"), "--unittest",
                   "tests", "--approval", "A01")
        with open(os.path.join(self.mixer, "integration-report.json")) as f:
            t = json.load(f)["tests"][0]
        self.assertEqual(t["features"], ["M09"])
        self.assertNotIn("features_from", t)


class PatchPathsTest(Workspace):
    def test_scope_shows_where_files_land_and_stage_warns_on_a_repeated_target(self):
        P.cmd_new(self.mixer, "P01", os.path.join(self.d, "app"), "t")
        draft = os.path.join(self.d, "draft.py")
        write(draft, "X = 1\n")
        P.cmd_stage(self.mixer, "P01", "app/x.py", src=draft, reason="r", features=["U01"])
        r = run_script("patches.py", "stage", "--mixer", self.mixer, "--id", "P01", "--path", "app/y.py", "--from",
                       draft, "--reason", "r", "--features", "U01")
        self.assertIn("will be written to app/app/y.py", r.stdout)
        P.cmd_stage(self.mixer, "P01", "z.py", src=draft, reason="r", features=["U01"])
        P.cmd_build(self.mixer, "P01")
        r = run_script("patches.py", "validate", "--mixer", self.mixer, "--id", "P01")
        self.assertEqual(r.returncode, 0, r.stdout)
        text = run_script("patches.py", "scope", "--mixer", self.mixer, "--id", "P01").stdout
        self.assertIn("add app/app/x.py", text)
        self.assertIn("add app/z.py", text)


class EntityEvidenceTest(Workspace):
    def test_entity_evidence_checks_the_class_name_not_the_derived_table(self):
        import evidence_registry as ER
        write(os.path.join(self.d, "src", "A", "models.py"),
              "from app import db\n\n\nclass Notification(db.Model):\n    id = db.Column(db.Integer, primary_key=True)\n")
        intel = os.path.join(self.mixer, "sources", "A-a", "intel.json")
        os.makedirs(os.path.dirname(intel), exist_ok=True)
        r = run_script("code_intel.py", "scan", os.path.join(self.d, "src", "A"), "--out", intel)
        self.assertEqual(r.returncode, 0, r.stdout)
        n, refused = ER.import_all(self.mixer)
        self.assertFalse([x for x in refused if "entity" in str(x)], refused)
        subjects = {c["subject"]: c["status"] for c in ER.verify(self.mixer)["claims"]}
        self.assertEqual(subjects.get("A:entity:notification"), "VERIFIED")

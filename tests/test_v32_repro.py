"""3.2: repro.py - recorded analysis runs re-run and compared."""

import json
import os
import shutil
import tempfile
import unittest

from _helpers import EXAMPLE, run_script


class ReproTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        shutil.copytree(os.path.join(EXAMPLE, "sources", "taskboard"), os.path.join(self.d, "src"))
        self.m = os.path.join(self.d, "mixer", "repro.json")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def repro(self, *args):
        return run_script("repro.py", *args, cwd=self.d)

    def record_scan(self):
        r = self.repro("run", "--manifest", self.m, "--", "code_intel.py", "scan", "src", "--out", "out/intel.json",
                       "--md", "out/intel.md")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def entries(self):
        with open(self.m) as f:
            return json.load(f)["entries"]

    def test_record_and_check_identical(self):
        self.record_scan()
        r = self.repro("run", "--manifest", self.m, "--", "security_audit.py", "src", "--out", "out/sec.json")
        self.assertEqual(r.returncode, 0, r.stdout)
        e = self.entries()
        self.assertEqual([x["id"] for x in e], ["R001", "R002"])
        self.assertEqual(e[0]["inputs"][0]["path"], "src")
        self.assertEqual(len(e[0]["outputs"]), 2)  # json and md
        self.assertIn("extractor", e[0]["versions"])
        r = self.repro("check", "--manifest", self.m)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("2 identical", r.stdout)

    def test_rerecording_replaces_the_entry(self):
        self.record_scan()
        self.record_scan()
        self.assertEqual(len(self.entries()), 1)

    def test_input_changed(self):
        self.record_scan()
        with open(os.path.join(self.d, "src", "db", "schema.sql"), "a") as f:
            f.write("\n-- changed\n")
        r = self.repro("check", "--manifest", self.m)
        self.assertEqual(r.returncode, 0)  # not comparable is not a reproducibility failure
        self.assertIn("input-changed", r.stdout)

    def test_tool_changed(self):
        self.record_scan()
        with open(self.m) as f:
            data = json.load(f)
        data["entries"][0]["versions"]["extractor"] = "0.0.1"
        with open(self.m, "w") as f:
            json.dump(data, f)
        self.assertIn("tool-changed", self.repro("check", "--manifest", self.m).stdout)

    def test_report_that_does_not_match_the_tool_differs(self):
        self.record_scan()
        p = os.path.join(self.d, "out", "intel.json")
        with open(p) as f:
            intel = json.load(f)
        intel["routes"] = intel["routes"][1:]  # someone edited the report
        with open(p, "w") as f:
            json.dump(intel, f)
        with open(self.m) as f:
            data = json.load(f)
        data["entries"][0]["outputs"][0]["sha256"] = "0" * 64  # and the manifest no longer matches the rerun
        with open(self.m, "w") as f:
            json.dump(data, f)
        r = self.repro("check", "--manifest", self.m)
        self.assertEqual(r.returncode, 1)
        self.assertIn("differs", r.stdout)
        self.assertIn("$.routes", r.stdout)

    def test_only_analysis_scripts_run(self):
        for cmd in (["run_tests.py", "--mixer", "x"], ["bash", "-c", "true"], ["patches.py", "apply"]):
            r = self.repro("run", "--manifest", self.m, "--", *cmd)
            self.assertEqual(r.returncode, 2, cmd)
            self.assertIn("not an analysis script", r.stdout)
        self.assertFalse(os.path.exists(self.m))

    def test_failed_run_is_not_recorded(self):
        r = self.repro("run", "--manifest", self.m, "--", "dep_graph.py", "src", "--out", "out/d.json")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not recorded", r.stdout)
        self.assertFalse(os.path.exists(self.m))

    def test_multi_output_script(self):
        a = os.path.join(self.d, "a.json")
        r = run_script("code_intel.py", "scan", os.path.join(self.d, "src"), "--out", a)
        self.assertEqual(r.returncode, 0)
        r = self.repro("run", "--manifest", self.m, "--", "plan_migration.py", "--source", "A=a.json:tasks",
                       "--target", "A=a.json:tasks", "--out", "mig/0001", "--verify")
        self.assertEqual(r.returncode, 0, r.stdout)
        outs = sorted(o["path"] for o in self.entries()[0]["outputs"])
        self.assertEqual(outs, ["mig/0001.down.sql", "mig/0001.json", "mig/0001.up.sql"])
        self.assertIn("1 identical", self.repro("check", "--manifest", self.m).stdout)

    def test_tools_writing_paths_relative_to_their_output(self):
        for cmd in (["scan_source.py", "src", "--out", "mixer/sources/A/security-scan.json"],
                    ["index_repo.py", "src", "--out", "mixer/sources/A/index.json"]):
            r = self.repro("run", "--manifest", self.m, "--", *cmd)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.repro("check", "--manifest", self.m)
        self.assertIn("2 identical", r.stdout, r.stdout)

    def test_ids_stay_stable_and_unique_when_entries_are_recorded_again(self):
        self.record_scan()  # R001
        self.repro("run", "--manifest", self.m, "--", "security_audit.py", "src", "--out", "out/sec.json")  # R002
        self.repro("run", "--manifest", self.m, "--", "index_repo.py", "src", "--out", "out/index.json")  # R003
        self.record_scan()  # again: keeps R001
        self.repro("run", "--manifest", self.m, "--", "scan_source.py", "src", "--out", "out/scan.json")
        ids = [e["id"] for e in self.entries()]
        self.assertEqual(ids, ["R001", "R002", "R003", "R004"])


    def test_workspace_input_tracks_reports_but_not_phase_status(self):
        os.makedirs(os.path.join(self.d, "mixer", "compat"))
        with open(os.path.join(self.d, "mixer", "project.json"), "w") as f:
            json.dump({"sources": [{"id": "A", "local_path": "src"}], "phases": {}}, f)
        r = self.repro("run", "--manifest", self.m, "--", "dep_graph.py", "--mixer", "mixer/", "--out",
                       "mixer/compat/deps.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("1 identical", self.repro("check", "--manifest", self.m).stdout)
        with open(os.path.join(self.d, "mixer", "project.json"), "w") as f:  # a phase status changes
            json.dump({"sources": [{"id": "A", "local_path": "src"}], "phases": {"recon": {"status": "done"}}}, f)
        self.assertIn("1 identical", self.repro("check", "--manifest", self.m).stdout)
        with open(os.path.join(self.d, "mixer", "compat", "resolutions.json"), "w") as f:  # a decision changes
            f.write("{}")
        self.assertIn("input-changed", self.repro("check", "--manifest", self.m).stdout)

    def test_input_outside_the_working_folder(self):
        # found by the 3.2 package smoke test: an absolute input path inside its own placeholder was rewritten
        # again on check, so a freshly recorded entry "differed"
        other = tempfile.mkdtemp()
        try:
            shutil.copytree(os.path.join(self.d, "src"), os.path.join(other, "src"))
            r = self.repro("run", "--manifest", self.m, "--", "code_intel.py", "scan", os.path.join(other, "src"),
                           "--out", "a.json")
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("1 identical", self.repro("check", "--manifest", self.m).stdout)
        finally:
            shutil.rmtree(other, ignore_errors=True)

if __name__ == "__main__":
    unittest.main()

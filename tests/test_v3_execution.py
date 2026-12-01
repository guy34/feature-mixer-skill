"""3.0: evidence registry, traceability, patches, security audit, build verification, engine benchmark."""

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from _helpers import ISOLATION, KEYSTORE, ROOT, SCRIPTS, run_script

sys.path.insert(0, SCRIPTS)

import approvals  # noqa: E402
import evidence_registry as ER  # noqa: E402
import patches as P  # noqa: E402
import security_audit as SA  # noqa: E402
import traceability  # noqa: E402
import verify_build as VB  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Workspace(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.mixer = os.path.join(self.d, "mixer")
        os.makedirs(self.mixer)
        self.project = {"name": "t", "format": 4, "mode": "full", "selection": "manual",
                        "sources": [{"id": "A", "name": "A", "slug": "a", "local_path": "src/A"}],
                        "phases": {}, "checkpoints": [], "approvals": []}
        with open(os.path.join(self.mixer, "project.json"), "w") as f:
            json.dump(self.project, f)
        write(os.path.join(self.d, "src", "A", "app.py"), "def handler():\n    return 1\n\n\ndef other():\n    pass\n")
        write(os.path.join(self.d, "app", "calc.py"), "def add(a, b):\n    return a + b\n")
        write(os.path.join(self.d, "app", "main.py"), "from calc import add\nprint(add(1, 2))\n")
        write(os.path.join(self.d, "app", "tests", "__init__.py"), "")
        write(os.path.join(self.d, "app", "tests", "test_calc.py"),
              "import unittest\nfrom calc import add\n\n\nclass T(unittest.TestCase):\n    def test_add(self):\n"
              "        self.assertEqual(add(2, 3), 5)\n")
        with open(os.path.join(self.mixer, "merge-plan.json"), "w") as f:
            json.dump({"unified_features": [{"id": "U01", "name": "Add", "behaviour": "adds two numbers correctly",
                                             "tests": ["tests.test_calc.T.test_add"]}]}, f)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def grant(self, action, cwd, command=None, aid="A01", unittest_dir=None, uses=None):
        args = ["grant", "--mixer", self.mixer, "--action", action, "--cwd", cwd, "--granted-by", "test",
                "--user-confirmed", "--id", aid]
        if command:
            args += ["--command-json", json.dumps(command)]
        if unittest_dir:
            args += ["--unittest", unittest_dir]
        if uses:
            args += ["--uses", str(uses)]
        r = run_script("approvals.py", *args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class EvidenceRegistryTest(Workspace):
    def add(self, **claim):
        return ER.add_claim(self.mixer, claim)

    def status(self, cid):
        return next(c for c in ER.verify(self.mixer)["claims"] if c["id"] == cid)

    def test_refuses_evidence_that_does_not_exist(self):
        cases = [({"kind": "source-code", "root": "src/A", "path": "app.py", "lines": [99, 99]}, "outside"),
                 ({"kind": "source-code", "root": "src/A", "path": "app.py", "lines": [1, 2], "symbol": "nothere"},
                  "not in lines"),
                 ({"kind": "source-code", "root": "src/A", "path": "../../etc/passwd", "lines": [1, 1]}, "relative"),
                 ({"kind": "source-code", "root": "src/A", "path": "missing.py", "lines": [1, 1]}, "no such file"),
                 ({"kind": "execution", "run_id": "nope", "test": "t"}, "not recorded"),
                 ({"kind": "inference", "description": " "}, "reason")]
        for item, msg in cases:
            with self.assertRaises(ER.Refused) as cm:
                self.add(statement="x", type="existence", evidence=[item])
            self.assertIn(msg, str(cm.exception))
        with self.assertRaises(ER.Refused):
            self.add(statement="x", type="existence", status="VERIFIED",
                     evidence=[{"kind": "inference", "description": "r"}])

    def test_statuses_are_derived(self):
        code = {"kind": "source-code", "root": "src/A", "path": "app.py", "lines": [1, 2], "symbol": "handler"}
        loc = {"kind": "source-code", "root": "src/A", "path": "app.py", "lines": [1, 2]}
        doc = {"kind": "documentation", "root": "src/A", "path": "app.py", "lines": [1, 1]}
        inf = {"kind": "inference", "description": "probably"}
        c1 = self.add(statement="handler exists", type="existence", evidence=[code])
        c2 = self.add(statement="loc only", type="existence", evidence=[loc])
        c3 = self.add(statement="doc only", type="existence", evidence=[doc])
        c4 = self.add(statement="guess", type="existence", evidence=[inf])
        c5 = self.add(statement="behaviour", type="behaviour", evidence=[code])
        c6 = self.add(statement="disputed", type="existence", evidence=[doc, dict(code, polarity="refutes")])
        self.assertEqual(self.status(c1["id"])["status"], "VERIFIED")
        self.assertEqual(self.status(c2["id"])["status"], "PARTIALLY_VERIFIED")
        self.assertEqual(self.status(c3["id"])["status"], "UNVERIFIED")
        self.assertEqual(self.status(c4["id"])["status"], "INFERRED")
        self.assertEqual(self.status(c5["id"])["status"], "PARTIALLY_VERIFIED")  # code, but never executed
        self.assertEqual(self.status(c6["id"])["status"], "CONFLICTING")
        write(os.path.join(self.d, "src", "A", "app.py"), "def handler():\n    return 2\n")
        self.assertEqual(self.status(c1["id"])["status"], "OUTDATED")
        os.remove(os.path.join(self.d, "src", "A", "app.py"))
        self.assertEqual(self.status(c2["id"])["status"], "OUTDATED")

    def test_execution_evidence_verifies_behaviour(self):
        self.grant("run-tests", os.path.join(self.d, "app"), unittest_dir="tests")
        r = run_script("run_tests.py", "--mixer", self.mixer, "--cwd", os.path.join(self.d, "app"), "--unittest",
                       "tests", "--approval", "A01")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        run_script("verify_tests.py", self.mixer)
        n, _ = ER.import_all(self.mixer)
        self.assertGreaterEqual(n, 1)
        st = {c["subject"]: c["status"] for c in ER.verify(self.mixer)["claims"]}
        self.assertEqual(st["U01"], "VERIFIED")
        t = traceability.build(self.mixer)
        self.assertEqual(t["features"][0]["status"], "verified")


class TraceabilityTest(Workspace):
    def test_gaps(self):
        with open(os.path.join(self.mixer, "merge-plan.json"), "w") as f:
            json.dump({"unified_features": [{"id": "U01", "name": "A", "behaviour": "", "tests": [],
                                             "source_features": ["A-F01"]}]}, f)
        t = traceability.build(self.mixer)
        self.assertEqual(t["features"][0]["status"], "untraceable")
        self.assertIn("no-test", t["features"][0]["gaps"])
        self.assertIn("ambiguous-requirement", t["features"][0]["gaps"])
        self.assertIn("no-source-implementation", t["features"][0]["gaps"])


class PatchesTest(Workspace):
    def stage(self, rel, text, features="U01", delete=False):
        draft = os.path.join(self.d, "draft-" + rel.replace("/", "_"))
        write(draft, text)
        return P.cmd_stage(self.mixer, "P01", rel, None if delete else draft, delete, "because", [features], ["t"])

    def ready(self, text="def add(a, b):\n    return a - b\n"):
        P.cmd_new(self.mixer, "P01", "app", "t")
        self.stage("calc.py", text)
        self.stage("util.py", "X = 1\n")
        P.cmd_build(self.mixer, "P01")
        errors, _, plan = P.validate(self.mixer, "P01")
        self.assertEqual(errors, [])
        return plan

    def test_refusals(self):
        P.cmd_new(self.mixer, "P01", "app", "t")
        for bad in ("../src/A/app.py", "/etc/passwd", ".git/config", "a/../../x"):
            with self.assertRaises(P.Refused):
                self.stage(bad, "x")
        with self.assertRaises(P.Refused):
            P.cmd_new(self.mixer, "P02", "src/A", "t")  # sources stay untouched
        with self.assertRaises(P.Refused):
            P.cmd_new(self.mixer, "P03", "mixer", "t")
        self.stage("calc.py", "def add(a, b):\n    return 0\n")
        P.cmd_build(self.mixer, "P01")
        write(os.path.join(self.mixer, "patches", "P01", "proposed", "sneaky.py"), "x = 1\n")
        errors, _, _ = P.validate(self.mixer, "P01")
        self.assertTrue(any("not in the plan" in e for e in errors))
        os.remove(os.path.join(self.mixer, "patches", "P01", "proposed", "sneaky.py"))
        write(os.path.join(self.d, "app", "calc.py"), "def add(a, b):\n    return b + a\n")
        errors, _, _ = P.validate(self.mixer, "P01")
        self.assertTrue(any("drift" in e for e in errors))

    def test_validation_catches_syntax_secrets_and_unknown_features(self):
        P.cmd_new(self.mixer, "P01", "app", "t")
        self.stage("bad.py", "def f(:\n")
        self.stage("key.py", "K = 'AKIA" + "Q" * 16 + "'\n")
        self.stage("x.py", "x = 1\n", features="U99")
        P.cmd_build(self.mixer, "P01")
        errors, _, _ = P.validate(self.mixer, "P01")
        text = " ".join(errors)
        self.assertIn("syntax", text)
        self.assertIn("credential", text)
        self.assertIn("U99", text)

    def test_apply_needs_exact_approval_and_rollback_restores_bytes(self):
        before = sha(os.path.join(self.d, "app", "calc.py"))
        plan = self.ready()
        with self.assertRaises(P.Refused):
            P.cmd_apply(self.mixer, "P01", "A01")
        self.grant("apply-patch", os.path.join(self.d, "app"), ["patches.py", "apply", "P01", "0" * 64], "A01")
        with self.assertRaises(P.Refused):  # approval names another patch fingerprint
            P.cmd_apply(self.mixer, "P01", "A01")
        self.grant("apply-patch", os.path.join(self.d, "app"), ["patches.py", "apply", "P01", plan["patch_sha256"]],
                   "A02", uses=1)
        rec = P.cmd_apply(self.mixer, "P01", "A02")
        self.assertEqual({x["path"] for x in rec["files"]}, {"calc.py", "util.py"})
        plan = P.load_plan(self.mixer, "P01")
        self.grant("apply-patch", os.path.join(self.d, "app"),
                   ["patches.py", "rollback", "P01", plan["applied_sha256"]], "A03")
        P.cmd_rollback(self.mixer, "P01", "A03")
        self.assertEqual(sha(os.path.join(self.d, "app", "calc.py")), before)
        self.assertFalse(os.path.exists(os.path.join(self.d, "app", "util.py")))
        self.assertEqual(P.check_history(self.mixer), (True, "intact"))

    def test_rollback_refuses_to_destroy_later_edits_and_tampering_is_detected(self):
        plan = self.ready()
        self.grant("apply-patch", os.path.join(self.d, "app"), ["patches.py", "apply", "P01", plan["patch_sha256"]],
                   "A01")
        P.cmd_apply(self.mixer, "P01", "A01")
        plan = P.load_plan(self.mixer, "P01")
        self.grant("apply-patch", os.path.join(self.d, "app"),
                   ["patches.py", "rollback", "P01", plan["applied_sha256"]], "A02")
        write(os.path.join(self.d, "app", "util.py"), "X = 2  # edited later\n")
        with self.assertRaises(P.Refused) as cm:
            P.cmd_rollback(self.mixer, "P01", "A02")
        self.assertIn("changed after", str(cm.exception))
        hist = P.history_path(self.mixer)
        rows = open(hist).read().replace('"event": "applied"', '"event": "forged"')
        with open(hist, "w") as f:
            f.write(rows)
        self.assertFalse(P.check_history(self.mixer)[0])

    def test_failed_write_restores_everything(self):
        before = sha(os.path.join(self.d, "app", "calc.py"))
        plan = self.ready()
        self.grant("apply-patch", os.path.join(self.d, "app"), ["patches.py", "apply", "P01", plan["patch_sha256"]],
                   "A01")
        real = os.replace
        calls = {"n": 0}

        def flaky(a, b):
            if os.path.realpath(b).startswith(os.path.realpath(KEYSTORE)):
                return real(a, b)  # 3.3.1: the keystore records the use; count only the workspace's writes
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("disk full")
            return real(a, b)
        with mock.patch.object(P.os, "replace", side_effect=flaky):
            with self.assertRaises(P.Refused):
                P.cmd_apply(self.mixer, "P01", "A01")
        self.assertEqual(sha(os.path.join(self.d, "app", "calc.py")), before)
        self.assertFalse(os.path.exists(os.path.join(self.d, "app", "util.py")))
        self.assertEqual(P.load_plan(self.mixer, "P01")["status"], "failed-rolled-back")


class SecurityAuditTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def audit(self, files):
        for rel, text in files.items():
            write(os.path.join(self.d, rel), text)
        return {(f["classification"], f["rule"], f["line"]) for f in SA.audit(self.d)["findings"]}

    def test_python_confirmed_potential_and_safe(self):
        got = self.audit({"a.py": (
            "import os, subprocess, pickle\nfrom flask import request\n"
            "def f(cur):\n    q = request.args['q']\n    cur.execute(f'SELECT {q}')\n"          # 5 confirmed
            "def g(cur, x):\n    cur.execute(f'SELECT {x}')\n"                                  # 7 potential
            "def h(cur, x):\n    cur.execute('SELECT ?', (x,))\n"                               # 9 safe
            "def k():\n    subprocess.run(request.form['c'], shell=True)\n"                     # 11 confirmed
            "def m(b):\n    return pickle.loads(b)\n"                                           # 13 potential
            "API_KEY = 'changeme'\nSECRET_KEY = 'q8w7e6r5t4y3'\n")})                             # 14 placeholder, 15
        self.assertIn(("confirmed", "sql-injection", 5), got)
        self.assertIn(("potential", "sql-injection", 7), got)
        self.assertFalse(any(r == "sql-injection" and ln == 9 for _, r, ln in got))
        self.assertIn(("confirmed", "command-injection", 11), got)
        self.assertIn(("potential", "insecure-deserialization", 13), got)
        self.assertIn(("confirmed", "hardcoded-secret", 15), got)

    def test_false_positives_found_on_real_code_stay_fixed(self):
        got = self.audit({"fp.py": (
            "import yaml, numpy\nfrom yaml import SafeLoader\n"
            "def a(f):\n    return yaml.load(f, SafeLoader)\n"                       # 4: safe loader, positional
            "def b(x):\n    return dispatch(x, verify=False)\n"                        # 6: not an HTTP call
            "class T:\n    def c(self):\n        self.pad_token = '[PAD]'\n"          # 9: tokenizer marker
            "def d(s, u):\n    return s.get(u, verify=False)\n"),                    # 11: HTTP session: real
            "v.js": "var render = new Function(settings.variable || 'obj', source);\n"})
        rules = {(c, r, ln) for c, r, ln in got}
        self.assertFalse(any(r == "unsafe-yaml" for _, r, _ in rules))
        self.assertFalse(any(r == "tls-verify-off" and ln == 6 for _, r, ln in rules))
        self.assertIn(("confirmed", "tls-verify-off", 11), rules)
        self.assertFalse(any(r == "hardcoded-secret" for _, r, _ in rules))
        self.assertIn(("potential", "code-injection", 1), rules)

    def test_more_real_world_false_positives(self):
        got = self.audit({"lexer.py": "jsonnet_token = r'[^\\W\\d]\\w*'\n",
                          "cv2/__init__.py": "DEBUG = True\n",
                          "settings.py": "DEBUG = True\n",
                          "lib/coreBundle.js": "const c = {\n  httpOnly: false,\n};\n",
                          "app.js": "app.use(session({ secret: process.env.S, cookie: { secure: false } }));\n",
                          "dist/app.min.js": "eval(req.query.x)\n"})
        self.assertFalse(any(r == "hardcoded-secret" for _, r, _ in got))
        self.assertEqual({ln for c, r, ln in got if r == "debug-enabled"}, {1})
        self.assertEqual({(c, ln) for c, r, ln in got if r == "insecure-cookie"}, {("confirmed", 1), ("potential", 2)})
        self.assertFalse(any(r == "code-injection" for _, r, _ in got))

    def test_phrase_and_fallback_secrets(self):
        got = self.audit({"s.js": "app.use(session({ secret: 'keyboard cat' }));\n"
                                  "const k = process.env.JWT_SECRET || 'superSecret';\n",
                          "config.py": "import os\nclass C:\n    SECRET_KEY = os.environ.get('SECRET_KEY') or 'you-will-guess'\n"
                                       "K = os.getenv('API_KEY', 'abc123def456')\n"})
        self.assertIn(("confirmed", "hardcoded-secret", 1), got)
        self.assertIn(("confirmed", "fallback-secret", 2), got)
        self.assertIn(("confirmed", "fallback-secret", 3), got)
        self.assertIn(("confirmed", "fallback-secret", 4), got)

    def test_local_input_is_potential_not_confirmed(self):
        got = self.audit({"cli.py": "import os, sys\ndef main():\n    os.system('ls ' + sys.argv[1])\n"
                                    "    exec(os.environ.get('STARTUP'))\n"})
        self.assertIn(("potential", "command-injection", 3), got)
        self.assertIn(("potential", "code-injection", 4), got)

    def test_javascript_and_config(self):
        got = self.audit({"s.js": "app.get('/x', (req, res) => { eval(req.query.code); });\n"
                                  "db.query(`SELECT * FROM t WHERE id = ${req.params.id}`);\n"
                                  "app.use(cors({ origin: '*', credentials: true }));\n",
                          "Dockerfile": "FROM node:20\nRUN chmod 777 /app\n",
                          ".github/workflows/ci.yml": "permissions: write-all\n"})
        rules = {(c, r) for c, r, _ in got}
        for want in (("confirmed", "code-injection"), ("confirmed", "sql-injection"),
                     ("confirmed", "cors-any-with-credentials"), ("potential", "container-root"),
                     ("confirmed", "world-writable"), ("confirmed", "ci-write-all")):
            self.assertIn(want, rules)


class VerifyBuildTest(Workspace):
    def test_honest_statuses(self):
        app = os.path.join(self.d, "app")
        rep = VB.verify(self.mixer, app)
        self.assertEqual(rep["checks"]["syntax"]["status"], "passed")
        self.assertEqual(rep["checks"]["tests"]["status"], "not-run")
        self.assertEqual(rep["overall"], "incomplete")
        self.assertTrue(all(c["status"] in ("refused-no-approval", "skipped-unavailable") for k, c in
                            rep["checks"].items() if k in ("ruff", "bandit")))
        write(os.path.join(app, "broken.py"), "def f(:\n")
        write(os.path.join(app, "pkg", "__init__.py"), "")
        write(os.path.join(app, "pkg", "m.py"), "from .missing import x\n")
        rep = VB.verify(self.mixer, app)
        self.assertEqual(rep["checks"]["syntax"]["status"], "failed")
        self.assertEqual(rep["checks"]["imports"]["status"], "failed")
        self.assertEqual(rep["overall"], "failed")

    def test_external_tools_need_the_planned_approval(self):
        app = os.path.join(self.d, "app")
        plan = VB.plan_external(app)
        fp = VB.plan_fingerprint(app, plan)
        self.grant("run-checks", app, ["verify_build.py", "plan", "f" * 64], "A01")
        rep = VB.verify(self.mixer, app, approval="A01", isolation=ISOLATION)
        self.assertTrue(any(c["status"] == "refused-no-approval" for c in rep["checks"].values()))
        self.grant("run-checks", app, ["verify_build.py", "plan", fp], "A02")
        rep = VB.verify(self.mixer, app, approval="A02", isolation=ISOLATION)
        self.assertFalse(any(c["status"] == "refused-no-approval" for c in rep["checks"].values()))


class FormatFiveGatesTest(unittest.TestCase):
    def test_v3_tools_are_phase_gates_in_format_5(self):
        import validate_project as VP
        d = tempfile.mkdtemp()
        try:
            ex = os.path.join(d, "team-hub")
            shutil.copytree(os.path.join(ROOT, "examples", "team-hub"), ex)
            mixer = os.path.join(ex, "mixer")
            pj = os.path.join(mixer, "project.json")
            project = json.load(open(pj))
            project["format"] = 5
            json.dump(project, open(pj, "w"), indent=1)
            errors = lambda phase: [e for e in VP.check_v3(mixer, project, phase).errors]  # noqa: E731
            self.assertTrue(any("intel.json" in e for e in errors("recon")))
            for s in project["sources"]:
                if s.get("local_path"):
                    out = os.path.join(mixer, "sources", f"{s['id']}-{s['slug']}")
                    run_script("code_intel.py", "scan", os.path.join(ex, s["local_path"]), "--out",
                               os.path.join(out, "intel.json"))
                    run_script("security_audit.py", os.path.join(ex, s["local_path"]), "--out",
                               os.path.join(out, "security-audit.json"))
            self.assertEqual(errors("recon"), [])
            self.assertTrue(any("compatibility-matrix.json" in e for e in errors("compatibility")))
            run_script("compat_matrix.py", "--mixer", mixer, "--write")
            self.assertTrue(any("primary-key:comment" in e for e in errors("compatibility")))  # found from code
            self.assertTrue(any("change plans" in e for e in errors("implementation")))
            self.assertEqual(errors("integration"), [])  # every feature verified by the recorded run
            project["format"] = 4
            self.assertEqual(VP.check_v3(mixer, project, "recon").errors, [])  # older formats unchanged
        finally:
            shutil.rmtree(d, ignore_errors=True)


class ExternalCheckToolsTest(Workspace):
    """tsc, mypy and go inside verify_build.py: one clean and one broken project each (skipped if not installed)."""

    def check(self, files, tool_id):
        app = os.path.join(self.d, "proj-" + tool_id)
        for rel, text in files.items():
            write(os.path.join(app, rel), text)
        plan = VB.plan_external(app)
        self.assertIn(tool_id, [p["id"] for p in plan])
        aid = f"A{abs(hash((app, json.dumps(files)))) % 900 + 100}"
        self.grant("run-checks", app, ["verify_build.py", "plan", VB.plan_fingerprint(app, plan)], aid)
        return VB.verify(self.mixer, app, approval=aid, isolation=ISOLATION)["checks"][tool_id]["status"]

    @unittest.skipUnless(shutil.which("tsc"), "tsc not installed")
    def test_tsc(self):
        cfg = json.dumps({"compilerOptions": {"strict": True, "noEmit": True, "target": "es2019"},
                          "include": ["*.ts"]})
        self.assertEqual(self.check({"tsconfig.json": cfg, "a.ts": "export const n: number = 1;\n"}, "tsc"), "passed")
        self.assertEqual(self.check({"tsconfig.json": cfg, "a.ts": "export const n: number = 'x';\n"}, "tsc"),
                         "failed")

    @unittest.skipUnless(shutil.which("mypy"), "mypy not installed")
    def test_mypy(self):
        ini = "[mypy]\nignore_missing_imports = True\n"
        self.assertEqual(self.check({"mypy.ini": ini, "m.py": "def f(x: int) -> int:\n    return x\n"}, "mypy"),
                         "passed")
        self.assertEqual(self.check({"mypy.ini": ini, "m.py": "def f(x: int) -> int:\n    return 'no'\n"}, "mypy"),
                         "failed")

    @unittest.skipUnless(shutil.which("go"), "go not installed")
    def test_go(self):
        mod = "module example.com/t\n\ngo 1.21\n"
        self.assertEqual(self.check({"go.mod": mod, "main.go": "package main\n\nfunc main() {}\n"}, "go-build"),
                         "passed")
        self.assertEqual(self.check({"go.mod": mod, "main.go": "package main\n\nfunc main() { x := 1 }\n"},
                                    "go-build"), "failed")


class EngineBenchmarkTest(unittest.TestCase):
    def test_benchmark_passes(self):
        out = tempfile.mkdtemp()
        try:
            import subprocess
            r = subprocess.run([sys.executable, os.path.join(ROOT, "benchmarks", "engine", "run_engine_bench.py"),
                                "--out", os.path.join(out, "r.json"), "--md", os.path.join(out, "r.md")],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout[-2000:])
            res = json.load(open(os.path.join(out, "r.json")))
            self.assertEqual(res["summary"]["passed"], res["summary"]["scenarios"])
            self.assertGreaterEqual(res["summary"]["scenarios"], 19)
        finally:
            shutil.rmtree(out, ignore_errors=True)


class ApprovalActionsTest(unittest.TestCase):
    def test_new_actions_in_schema_and_library(self):
        schema = json.load(open(os.path.join(ROOT, "feature-mixer", "schemas", "project.schema.json")))
        enum = json.dumps(schema)
        for action in ("apply-patch", "run-checks"):
            self.assertIn(action, approvals.APPROVAL_ACTIONS)
            self.assertIn(f'"{action}"', enum)


if __name__ == "__main__":
    unittest.main()

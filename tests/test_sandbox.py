"""3.4.0: mandatory filesystem, network and environment isolation for the commands Feature Mixer runs (sandbox.py).

Test code run through run_tests.py, verify_tests.py --rerun and verify_build.py tries to read a canary outside the
workspace, write a canary outside it and write into mixer/; all of it must be denied. A refused run must run
nothing. Isolation and network are part of the signed approval scope; without a sandbox only an approval that says
isolation none runs anything, and run.json says so.

Everything is harmless: Python one-liners and unittest files that open, write or connect, against canary files in
temporary folders. Tests that need the sandbox itself are skipped where it is not available (macOS, Windows, Linux
without Landlock ABI 3+ or user namespaces), unless FEATURE_MIXER_REQUIRE_SANDBOX=1 makes them fail instead.
"""

import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _helpers import (KEYSTORE_ENV, REQUIRE_SANDBOX_ENV, SANDBOX, SANDBOX_INFO, SCRIPTS, Workspace,  # noqa: E402
                      row)

import approvals  # noqa: E402
import sandbox  # noqa: E402

SIMULATE = {sandbox.SIMULATE_ENV: "unavailable"}


def needs_sandbox(cls):
    if SANDBOX:
        return cls
    if os.environ.get(REQUIRE_SANDBOX_ENV) == "1":
        def fail(self):
            self.fail(f"{REQUIRE_SANDBOX_ENV}=1 but there is no sandbox here: {SANDBOX_INFO.get('reason')}")
        return type(cls.__name__, (unittest.TestCase,), {"test_sandbox_is_required": fail})
    return unittest.skip(f"no sandbox here: {SANDBOX_INFO.get('reason')}")(cls)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def tree_bytes(folder):
    out = b""
    for base, _, files in os.walk(folder):
        for n in files:
            if os.path.islink(os.path.join(base, n)):
                continue  # a link the command planted is not content anyone copied
            try:
                with open(os.path.join(base, n), "rb") as f:
                    out += f.read()
            except OSError:
                pass
    return out


def script(name, *args, env=None):
    """Run a Feature Mixer script exactly as given (no isolation defaults added)."""
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, name), *[str(a) for a in args]],
                          capture_output=True, text=True, env=dict(os.environ, **(env or {})), timeout=300)


class Base(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace(apps=("A",), format=3)
        self.addCleanup(self._cleanup)
        self.ws.menu([row("M01", "Sign in")])
        self.app = os.path.join(self.ws.root, "app")
        os.makedirs(os.path.join(self.app, "tests"))
        open(os.path.join(self.app, "tests", "__init__.py"), "w").close()
        # canaries in a temporary folder of their own, outside the workspace
        self.outside = tempfile.mkdtemp(prefix="fm-canary-")
        self.addCleanup(shutil.rmtree, self.outside, True)
        self.secret = "CANARY-" + secrets.token_hex(8)
        self.canary = os.path.join(self.outside, "canary.txt")
        with open(self.canary, "w") as f:
            f.write(self.secret)
        self.canary_sha = sha(self.canary)
        self.marker = os.path.join(self.app, "ran.txt")

    def require_sandbox(self):
        if SANDBOX:
            return
        if os.environ.get(REQUIRE_SANDBOX_ENV) == "1":
            self.fail(f"{REQUIRE_SANDBOX_ENV}=1 but there is no sandbox here: {SANDBOX_INFO.get('reason')}")
        self.skipTest(f"no sandbox here: {SANDBOX_INFO.get('reason')}")

    def _cleanup(self):
        for base, dirs, files in os.walk(self.ws.root):
            for n in dirs + files:
                try:
                    os.chmod(os.path.join(base, n), 0o755)
                except OSError:
                    pass
        self.ws.close()

    def write_probe(self, body, name="test_probe.py"):
        """A unittest file; body is the test method's code (indented 8). It writes app/ran.txt first."""
        with open(os.path.join(self.app, "tests", name), "w") as f:
            f.write("import json, os, socket, unittest\n\n\nclass Probe(unittest.TestCase):\n"
                    "    def test_probe(self):\n"
                    f"        open({self.marker!r}, 'w').write('ran')\n" + body + "\n")

    def grant(self, isolation="sandbox", network=None, uses=None, cwd=None, command=None, env=None, action=None):
        args = ["grant", "--mixer", self.ws.mixer, "--cwd", cwd or self.app, "--granted-by", "test-user",
                "--user-confirmed", "--isolation", isolation]
        if action:
            args += ["--action", action]
        if network:
            args += ["--network", network]
        if uses:
            args += ["--uses", uses]
        if command is not None:
            args += (["--junit", "junit.xml"] if action in (None, "run-tests") else []) + \
                ["--command-json", json.dumps(command)]
        else:
            args += ["--unittest", "tests"]
        r = script("approvals.py", *args, env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.ws.reload()
        return r.stdout.split()[1].rstrip(":")

    def run_unittest(self, aid, isolation="sandbox", network=None, env=None, cwd=None):
        extra = ["--network", network] if network else []
        return script("run_tests.py", "--mixer", self.ws.mixer, "--cwd", cwd or self.app, "--unittest", "tests",
                      "--approval", aid, "--isolation", isolation, *extra, env=env)

    def run_cmd(self, aid, cmd, isolation="sandbox", env=None):
        return script("run_tests.py", "--mixer", self.ws.mixer, "--cwd", self.app, "--junit", "junit.xml",
                      "--approval", aid, "--isolation", isolation, "--", *cmd, env=env)

    def record(self):
        with open(os.path.join(self.ws.mixer, "integration-report.json")) as f:
            rep = json.load(f)
        with open(os.path.join(self.ws.mixer, "test-runs", rep["execution"]["run_id"], "run.json")) as f:
            return json.load(f)

    def last_log(self):
        with open(os.path.join(self.ws.mixer, "approval-log.jsonl")) as f:
            return json.loads(f.read().splitlines()[-1])

    def assert_refused_nothing_ran(self, r, *phrases):
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("Nothing was run", r.stdout)
        for p in phrases:
            self.assertIn(p, r.stdout)
        self.assertFalse(os.path.exists(self.marker), "the command ran although the run was refused")
        self.assertFalse(os.path.exists(os.path.join(self.ws.mixer, "integration-report.json")))
        self.assertEqual(self.last_log()["decision"], "refused")

    def assert_outside_untouched(self):
        self.assertEqual(sha(self.canary), self.canary_sha, "the canary outside the workspace was changed")
        self.assertEqual(sorted(os.listdir(self.outside)), ["canary.txt"], "a file was created outside")

    def assert_secret_nowhere(self):
        for folder in (self.ws.mixer, self.app):
            self.assertNotIn(self.secret.encode(), tree_bytes(folder), f"the canary's content reached {folder}")


# ---------------------------------------------------------------------------------------------------------------
# The required regressions: read outside, write outside, write into mixer/ (run_tests.py, unittest harness)
# ---------------------------------------------------------------------------------------------------------------

@needs_sandbox
class DeniedTest(Base):
    def run_probe(self, body, before=None):
        self.write_probe(body)
        aid = self.grant()
        if before:
            before()
        r = self.run_unittest(aid)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)  # the probe test passes only if it was denied
        self.assertTrue(os.path.exists(self.marker), "the probe did not run")
        rec = self.record()
        self.assertEqual((rec["verdict"], rec["isolation"]["mode"]), ("passed", "sandbox"))
        return rec

    def test_reading_a_canary_outside_the_workspace_is_denied(self):
        rec = self.run_probe(f"""
        try:
            got = open({self.canary!r}).read()
        except OSError:
            got = None
        open('seen.txt', 'w').write(repr(got))
        self.assertIsNone(got)
        with self.assertRaises(OSError):
            os.listdir({self.outside!r})
""")
        with open(os.path.join(self.app, "seen.txt")) as f:
            self.assertEqual(f.read(), "None")
        self.assert_secret_nowhere()
        self.assertIn("Landlock", " ".join(rec["isolation"]["mechanisms"]))

    def test_writing_a_canary_outside_the_workspace_is_denied(self):
        self.run_probe(f"""
        for attempt in (lambda: open({self.canary!r}, 'a').write('x'),
                        lambda: open({self.canary!r}, 'w').write('x'),
                        lambda: os.truncate({self.canary!r}, 0),
                        lambda: open({os.path.join(self.outside, 'new.txt')!r}, 'w').write('x'),
                        lambda: os.rename({self.canary!r}, {self.canary + '.moved'!r}),
                        lambda: os.unlink({self.canary!r}),
                        lambda: os.symlink('x', {os.path.join(self.outside, 'link')!r}),
                        lambda: open({os.path.join(self.ws.root, 'outside-app.txt')!r}, 'w').write('x')):
            with self.assertRaises(OSError):
                attempt()
""")
        self.assert_outside_untouched()
        self.assertFalse(os.path.exists(os.path.join(self.ws.root, "outside-app.txt")))

    def test_writing_into_mixer_is_denied(self):
        snap = {}
        mixer = self.ws.mixer
        self.run_probe(before=lambda: snap.update(project=sha(os.path.join(mixer, "project.json"))), body=f"""
        m = {mixer!r}
        for attempt in (lambda: open(os.path.join(m, 'project.json'), 'a').write('x'),
                        lambda: open(os.path.join(m, 'project.json')).read(),
                        lambda: open(os.path.join(m, 'evil.txt'), 'w').write('x'),
                        lambda: os.makedirs(os.path.join(m, 'test-runs', 'forged')),
                        lambda: open(os.path.join(m, 'approval-log.jsonl'), 'a').write('x'),
                        lambda: os.listdir(m)):
            with self.assertRaises(OSError):
                attempt()
""")
        self.assertEqual(sha(os.path.join(self.ws.mixer, "project.json")), snap["project"])
        self.assertFalse(os.path.exists(os.path.join(self.ws.mixer, "evil.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.ws.mixer, "test-runs", "forged")))
        with open(os.path.join(self.ws.mixer, "approval-log.jsonl")) as f:
            self.assertNotIn("x\n", f.read()[-2:])

    def test_the_keystore_and_the_runner_are_out_of_reach(self):
        ks = os.environ[KEYSTORE_ENV]
        self.run_probe(f"""
        with self.assertRaises(OSError):
            os.listdir({ks!r})
        with self.assertRaises(OSError):
            open(os.path.join({ks!r}, 'approval-signing.key')).read()
        with self.assertRaises(OSError):
            open({os.path.join(SCRIPTS, 'approvals.py')!r}, 'a').write('# changed')
        if {sandbox.detect()["landlock_abi"] >= 6}:  # older kernels cannot block signals (SECURITY.md)
            with self.assertRaises(OSError):
                os.kill(os.getppid(), 0)  # the runner is outside the sandbox
""")
        rec = self.record()
        probed = json.dumps(rec["isolation"]["probes"])
        self.assertIn("the approval keystore", probed)
        self.assertIn("mixer/", probed)

    def test_environment_is_scrubbed_and_home_is_private(self):
        env = {"FM_PLANTED_SECRET": self.secret, "AWS_SECRET_ACCESS_KEY": self.secret, "LANG": "C.UTF-8"}
        self.write_probe(f"""
        names = sorted(os.environ)
        open('env.json', 'w').write(json.dumps({{'names': names, 'home': os.environ.get('HOME'),
                                                 'tmp': os.environ.get('TMPDIR')}}))
        self.assertNotIn({self.secret!r}, json.dumps(dict(os.environ)))
        self.assertNotIn({KEYSTORE_ENV!r}, os.environ)
        self.assertEqual(os.environ['HOME'], os.environ['TMPDIR'])
        self.assertNotEqual(os.environ['HOME'], {os.path.expanduser('~')!r})
        open(os.path.join(os.environ['HOME'], 'scratch'), 'w').write('ok')
        open('/dev/shm/fm-scratch', 'w').write('ok')
""")
        aid = self.grant()
        r = self.run_unittest(aid, env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(os.path.join(self.app, "env.json")) as f:
            seen = json.load(f)
        self.assertNotIn("FM_PLANTED_SECRET", seen["names"])
        self.assertIn("LANG", seen["names"])  # allow-listed
        self.assertFalse(os.path.exists(seen["home"]), "the private folder was not removed after the run")
        self.assertIn("HOME", self.record()["isolation"]["environment"])

    def test_network_is_off_by_default_and_loopback_works(self):
        self.write_probe("""
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        with self.assertRaises(OSError):
            s.connect(('192.0.2.1', 9))
        with self.assertRaises(OSError):
            socket.create_connection(('1.1.1.1', 443), timeout=3)
        srv = socket.socket()
        srv.bind(('127.0.0.1', 0))
        srv.listen(1)
        c = socket.create_connection(srv.getsockname(), timeout=3)
        a, _ = srv.accept()
        c.sendall(b'hi')
        self.assertEqual(a.recv(2), b'hi')
""")
        aid = self.grant()
        r = self.run_unittest(aid)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rec = self.record()
        self.assertEqual(rec["isolation"]["network"], "off")
        self.assertEqual(rec["isolation"]["approved"], {"isolation": "sandbox", "network": "off"})

    def test_mixer_inside_the_app_folder_is_hidden(self):
        """The app folder is the project folder: mixer/ is inside the writable area and gets an empty tmpfs."""
        tests = os.path.join(self.ws.root, "tests")
        os.makedirs(tests)
        open(os.path.join(tests, "__init__.py"), "w").close()
        marker = os.path.join(self.ws.root, "ran.txt")
        with open(os.path.join(tests, "test_m.py"), "w") as f:
            f.write("import os, unittest\n\nclass M(unittest.TestCase):\n    def test_m(self):\n"
                    f"        open({marker!r}, 'w').write('ran')\n"
                    "        for attempt in (lambda: open('mixer/project.json').read(), lambda: os.listdir('mixer'),\n"
                    "                        lambda: open('mixer/evil.txt', 'w'), lambda: os.rename('mixer', 'm2')):\n"
                    "            with self.assertRaises(OSError):\n                attempt()\n")
        aid = self.grant(cwd=self.ws.root)
        project_sha = sha(os.path.join(self.ws.mixer, "project.json"))
        r = self.run_unittest(aid, cwd=self.ws.root)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(marker))
        self.assertEqual(sha(os.path.join(self.ws.mixer, "project.json")), project_sha)
        self.assertFalse(os.path.exists(os.path.join(self.ws.mixer, "evil.txt")))
        self.assertIn("empty read-only tmpfs", " ".join(self.record()["isolation"]["hidden"]))

    def test_harness_results_are_written_inside_and_copied_out(self):
        self.write_probe("""
        self.assertTrue(os.environ['TMPDIR'])
        here = os.listdir(os.environ['TMPDIR'])
        open('tmp-listing.txt', 'w').write(json.dumps(here))
""")
        aid = self.grant()
        r = self.run_unittest(aid)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rec = self.record()
        results = os.path.join(self.ws.mixer, rec["results"])
        with open(results) as f:
            self.assertIn("test_probe", f.read())
        self.assertEqual(rec["counts"]["passed"], 1)
        self.assertFalse(os.path.exists(os.path.join(self.app, "results.xml")))

    def test_a_results_file_that_is_a_link_is_never_followed(self):
        """A command replaces its JUnit file with a link to a secret outside; the runner must not copy it in."""
        cmd = [sys.executable, "-c", f"import os; open('ran.txt','w').write('x'); os.symlink({self.canary!r}, "
                                     "'junit.xml')"]
        aid = self.grant(command=cmd)
        r = self.run_cmd(aid, cmd)
        self.assertEqual(r.returncode, 1, r.stdout)
        rec = self.record()
        self.assertEqual(rec["verdict"], "invalid-results")
        self.assertIn("symbolic link", " ".join(rec["results_problems"]))
        self.assert_secret_nowhere()


# ---------------------------------------------------------------------------------------------------------------
# A refused run runs nothing
# ---------------------------------------------------------------------------------------------------------------

class RefusedRunsNothingTest(Base):
    def test_no_sandbox_and_an_approval_for_the_sandbox_refuses_and_uses_nothing(self):
        self.write_probe("")
        aid = self.grant(uses=1)
        r = self.run_unittest(aid, env=SIMULATE)
        self.assert_refused_nothing_ran(r, "the sandbox is not available here", "isolation none")
        self.assertEqual(approvals.uses_of(self.ws.mixer, aid), 0, "a refused run used up the approval")

    def test_an_approval_for_the_sandbox_does_not_cover_a_run_without_it(self):
        self.write_probe("")
        aid = self.grant()
        r = self.run_unittest(aid, isolation="none")
        self.assert_refused_nothing_ran(r, "covers isolation 'sandbox', not 'none'",
                                        "needs an approval that says isolation none")

    def test_isolation_in_the_scope_is_signed(self):
        self.write_probe("")
        aid = self.grant()
        for a in self.ws.project["approvals"]:
            if a["id"] == aid:
                a["scope"].update(isolation="none", network="on")  # edited by hand to run without the sandbox
        self.ws.save()
        r = self.run_unittest(aid, isolation="none")
        self.assert_refused_nothing_ran(r, "was changed after it was granted")

    def test_a_record_from_331_without_isolation_means_the_sandbox(self):
        self.write_probe("")
        aid = self.grant()
        project = self.ws.project
        rec = next(a for a in project["approvals"] if a["id"] == aid)
        for k in ("isolation", "network"):
            rec["scope"].pop(k)
        for k in ("signature", "nonce", "project_id", "project_path_sha256"):
            rec.pop(k, None)
        approvals.sign_record(self.ws.mixer, project, rec)  # signed as 3.3.1 wrote it: no isolation fields
        self.ws.save()
        r = self.run_unittest(aid, isolation="none")
        self.assert_refused_nothing_ran(r, "covers isolation 'sandbox', not 'none'")
        if SANDBOX:
            r = self.run_unittest(aid)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertEqual(self.record()["isolation"]["mode"], "sandbox")

    def test_network_off_does_not_cover_network_on(self):
        self.require_sandbox()
        self.write_probe("")
        aid = self.grant()
        r = self.run_unittest(aid, network="on")
        self.assert_refused_nothing_ran(r, "covers network 'off', not 'on'")

    def test_an_approval_without_isolation_does_not_cover_the_sandbox(self):
        self.require_sandbox()
        self.write_probe("")
        aid = self.grant(isolation="none")
        r = self.run_unittest(aid)
        self.assert_refused_nothing_ran(r, "covers isolation 'none', not 'sandbox'")

    def test_a_keystore_reachable_inside_the_sandbox_refuses_the_run(self):
        self.require_sandbox()
        # an app folder outside the project folder that holds the keystore
        d = tempfile.mkdtemp(prefix="fm-ks-app-")
        self.addCleanup(shutil.rmtree, d, True)
        app = os.path.join(d, "app")
        os.makedirs(os.path.join(app, "tests"))
        open(os.path.join(app, "tests", "__init__.py"), "w").close()
        marker = os.path.join(app, "ran.txt")
        with open(os.path.join(app, "tests", "test_x.py"), "w") as f:
            f.write(f"import unittest\nclass X(unittest.TestCase):\n    def test_x(self):\n"
                    f"        open({marker!r}, 'w').write('ran')\n")
        env = {KEYSTORE_ENV: os.path.join(app, ".keystore")}
        aid = self.grant(cwd=app, env=env)
        r = self.run_unittest(aid, env=env, cwd=app)
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("would be reachable inside the sandbox", r.stdout)
        self.assertIn("Nothing was run", r.stdout)
        self.assertFalse(os.path.exists(marker))
        self.assertEqual(self.last_log()["decision"], "refused")

    def test_isolation_none_with_network_off_is_refused_at_grant(self):
        r = script("approvals.py", "grant", "--mixer", self.ws.mixer, "--cwd", self.app, "--unittest", "tests",
                   "--granted-by", "u", "--user-confirmed", "--isolation", "none", "--network", "off")
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("cannot be turned off", r.stdout)

    def test_isolation_applies_only_to_actions_that_run_code(self):
        r = script("approvals.py", "request", "--mixer", self.ws.mixer, "--action", "apply-patch", "--cwd",
                   self.app, "--isolation", "none", "--command-json", '["patches.py", "apply", "P01", "x"]')
        self.assertEqual(r.returncode, 2, r.stdout)


@needs_sandbox
class LauncherProbeTest(Base):
    """Defence in depth: if a policy ever bound the keystore (the runner's own check bypassed), the launcher's probe
    from inside refuses to start the command."""

    def test_the_launcher_refuses_when_the_keystore_is_reachable(self):
        ks_dir = tempfile.mkdtemp(prefix="fm-probe-ks-")
        self.addCleanup(shutil.rmtree, ks_dir, True)
        with open(os.path.join(ks_dir, "approval-signing.key"), "w") as f:
            f.write("00" * 32)

        class Leaky(sandbox.Sandbox):
            def launch_spec(self, argv, extra_env=None):
                spec = sandbox.Sandbox.launch_spec(self, argv, extra_env)
                spec["policy"]["entries"].append({"kind": "ro", "path": ks_dir})
                return spec

        sb = Leaky(self.ws.mixer, self.app, "off", protect=[("the approval keystore", ks_dir)]).prepare()
        self.addCleanup(sb.cleanup)
        cmd = [sys.executable, "-c", f"open({self.marker!r}, 'w').write('ran')"]
        with self.assertRaises(sandbox.SandboxFailed) as e:
            sandbox.spawn(cmd, self.app, os.path.join(self.outside, "log"), 30, 1, 1 << 20, sandbox=sb)
        self.assertIn("the approval keystore", str(e.exception))
        self.assertIn("can be", str(e.exception))
        self.assertFalse(os.path.exists(self.marker), "the command started although the probe failed")


# ---------------------------------------------------------------------------------------------------------------
# isolation: none
# ---------------------------------------------------------------------------------------------------------------

class IsolationNoneTest(Base):
    def test_an_approval_that_says_none_runs_without_the_sandbox_and_run_json_says_so(self):
        out = os.path.join(self.outside, "written-without-isolation.txt")
        cmd = [sys.executable, "-c", f"open({out!r}, 'w').write('x'); open('junit.xml','w').write("
                                     "'<testsuite><testcase name=\"t\"/></testsuite>')"]
        aid = self.grant(isolation="none", command=cmd)
        self.assertIn("WITHOUT isolation", self.ws.project["approvals"][-1]["target"])
        r = self.run_cmd(aid, cmd, isolation="none", env=SIMULATE)  # works with no sandbox at all
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(out))
        iso = self.record()["isolation"]
        self.assertEqual((iso["mode"], iso["network"]), ("none", "on"))
        self.assertIn("WITHOUT isolation", iso["warning"])
        self.assertEqual(iso["approved"], {"isolation": "none", "network": "on"})


# ---------------------------------------------------------------------------------------------------------------
# verify_tests.py --rerun and verify_build.py
# ---------------------------------------------------------------------------------------------------------------

@needs_sandbox
class RerunAndChecksTest(Base):
    def test_rerun_runs_in_the_sandbox(self):
        self.write_probe("        pass")
        aid = self.grant(uses=1)
        self.assertEqual(self.run_unittest(aid).returncode, 0)
        os.remove(self.marker)
        with open(os.path.join(self.app, "tests", "test_out.py"), "w") as f:
            f.write("import os, unittest\n\nclass O(unittest.TestCase):\n    def test_o(self):\n"
                    f"        with self.assertRaises(OSError):\n            open({self.canary!r}, 'a').write('x')\n"
                    f"        with self.assertRaises(OSError):\n            os.listdir({self.ws.mixer!r})\n")
        fresh = self.grant(uses=1)
        r = script("verify_tests.py", self.ws.mixer, "--rerun", "--approval", fresh, "--no-write")
        self.assertTrue(os.path.exists(self.marker), r.stdout)
        self.assert_outside_untouched()
        runs = sorted(os.listdir(os.path.join(self.ws.mixer, "test-runs")))
        with open(os.path.join(self.ws.mixer, "test-runs", [x for x in runs if x != "ledger.jsonl"][-1],
                               "run.json")) as f:
            rec = json.load(f)
        self.assertEqual((rec["authorised_by"], rec["isolation"]["mode"]), ("verify_tests.py --rerun", "sandbox"))
        self.assertEqual(rec["counts"]["failed"], 0, rec)

    def test_rerun_without_a_sandbox_is_refused(self):
        self.write_probe("        pass")
        aid = self.grant()
        self.assertEqual(self.run_unittest(aid).returncode, 0)
        os.remove(self.marker)
        r = script("verify_tests.py", self.ws.mixer, "--rerun", "--no-write", env=SIMULATE)
        self.assertIn("rerun: refused, nothing was run", r.stdout)
        self.assertIn("sandbox is not available", r.stdout)
        self.assertFalse(os.path.exists(self.marker))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_verify_build_runs_its_tools_in_the_sandbox(self):
        import verify_build as VB
        with open(os.path.join(self.app, "a.js"), "w") as f:
            f.write("const a = 1;\n")
        plan = VB.plan_external(self.app)
        cmd = ["verify_build.py", "plan", VB.plan_fingerprint(self.app, plan)]
        aid = self.grant(action="run-checks", command=cmd)
        rep = VB.verify(self.ws.mixer, self.app, approval=aid)
        self.assertEqual(rep["checks"]["node-check"]["status"], "passed", rep["checks"]["node-check"])
        self.assertEqual(rep["isolation"]["mode"], "sandbox")
        self.assertIn("Landlock", " ".join(rep["isolation"]["mechanisms"]))
        old = os.environ.get(sandbox.SIMULATE_ENV)
        os.environ[sandbox.SIMULATE_ENV] = "unavailable"
        try:
            rep = VB.verify(self.ws.mixer, self.app, approval=aid)
        finally:
            if old is None:
                os.environ.pop(sandbox.SIMULATE_ENV)
            else:
                os.environ[sandbox.SIMULATE_ENV] = old
        self.assertEqual(rep["checks"]["node-check"]["status"], "refused-no-approval")
        self.assertIn("sandbox is not available", rep["checks"]["node-check"]["detail"])
        none = VB.verify(self.ws.mixer, self.app, approval=aid, isolation="none")
        self.assertEqual(none["checks"]["node-check"]["status"], "refused-no-approval")
        self.assertIn("covers isolation 'sandbox', not 'none'", none["checks"]["node-check"]["detail"])


class CheckCommandTest(unittest.TestCase):
    def test_check_reports_availability(self):
        r = script("sandbox.py", "--check")
        self.assertEqual(r.returncode, 0 if SANDBOX else 1, r.stdout + r.stderr)
        self.assertIn("sandbox: available" if SANDBOX else "NOT available", r.stdout)
        r = script("sandbox.py", "--check", env=SIMULATE)
        self.assertEqual(r.returncode, 1)
        self.assertIn("isolation none", r.stdout)


if __name__ == "__main__":
    unittest.main()

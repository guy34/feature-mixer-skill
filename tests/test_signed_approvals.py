"""3.3.1: approvals are signed with a key kept outside the workspace, and use counts and revocations live there too.

Every test here tampers with the workspace the way something that can write it (but not the keystore) could, and
checks that the approval is refused and that the harmless canary command did not run. Processes are harmless
Python one-liners that append to a canary file in a temporary folder.
"""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _helpers import ISOLATION, KEYSTORE, KEYSTORE_ENV, SCRIPTS, Workspace, isolation_args, row, run_script  # noqa: E402,E501

import approvals  # noqa: E402
import fm  # noqa: E402
import keystore  # noqa: E402
import patches as P  # noqa: E402
import test_commands as TC  # noqa: E402  (its Ws and good_plan; its TestCases are not re-run from here)
import verify_build as VB  # noqa: E402

POSIX = os.name == "posix"


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _dump(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def edit_approval(mixer, aid, fn):
    """Change an approval in project.json by hand, as anything that can write the workspace could."""
    pj = os.path.join(mixer, "project.json")
    project = _load(pj)
    for a in project["approvals"]:
        if a["id"] == aid:
            fn(a)
    _dump(pj, project)


def canary_cmd(canary, tag="ran"):
    """A harmless command: appends one line to the canary file and writes a passing JUnit file."""
    return [sys.executable, "-c",
            "import sys; open(sys.argv[1], 'a').write(sys.argv[2] + '\\n'); "
            "open('junit.xml', 'w').write('<testsuite><testcase classname=\"t\" name=\"ok\"/></testsuite>')",
            canary, tag]


def run_with_env(env, script, *args, **kw):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *isolation_args(script, args)],
                          capture_output=True, text=True, env=dict(os.environ, **env), **kw)


class RunTestsBase(unittest.TestCase):
    """A workspace with an app folder; approvals for run-tests run a canary command through run_tests.py."""

    def setUp(self):
        self.ws = self.make_ws()
        # inside the app folder: since 3.4.0 commands run in the sandbox and cannot write anywhere else
        self.canary = os.path.join(self.app(), "canary.txt")

    def make_ws(self):
        ws = Workspace(apps=("A",), format=3)
        self.addCleanup(ws.close)
        ws.menu([row("M01", "Sign in")])
        app = os.path.join(ws.root, "app")
        os.makedirs(os.path.join(app, "tests"))
        open(os.path.join(app, "tests", "__init__.py"), "w").close()
        return ws

    def app(self, ws=None):
        return os.path.join((ws or self.ws).root, "app")

    def run_cmd(self, aid, cmd, ws=None):
        ws = ws or self.ws
        return run_script("run_tests.py", "--mixer", ws.mixer, "--cwd", self.app(ws), "--junit", "junit.xml",
                          "--approval", aid, "--", *cmd)

    def ran(self):
        if not os.path.exists(self.canary):
            return []
        with open(self.canary) as f:
            return f.read().split()

    def assert_refused(self, r, *phrases, ws=None):
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("Nothing was run", r.stdout)
        for p in phrases:
            self.assertIn(p, r.stdout)
        log = os.path.join((ws or self.ws).mixer, "approval-log.jsonl")
        with open(log) as f:
            self.assertEqual(json.loads(f.read().splitlines()[-1])["decision"], "refused")


# ---------------------------------------------------------------------------------------------------------------
# The five regressions asked for, through run_tests.py (run-tests)
# ---------------------------------------------------------------------------------------------------------------

class RequiredRegressionsTest(RunTestsBase):
    def test_1_an_approval_edited_by_hand_is_refused(self):
        aid = self.ws.grant(self.app(), command=canary_cmd(self.canary), uses=1, expires="1h")
        edits = {
            "expiry extended": lambda a: a.update(expires_at="2999-01-01T00:00:00+00:00"),
            "more uses": lambda a: a.update(max_uses=99),
            "use limit removed": lambda a: a.pop("max_uses"),
            "consent upgraded": lambda a: a.update(consent="terminal-confirmed"),
            "granted by someone else": lambda a: a.update(by="the real user"),
        }
        pj = os.path.join(self.ws.mixer, "project.json")
        original = _load(pj)
        for name, fn in edits.items():
            with self.subTest(name):
                _dump(pj, original)
                edit_approval(self.ws.mixer, aid, fn)
                self.assert_refused(self.run_cmd(aid, canary_cmd(self.canary)), "was changed after it was granted",
                                    "grant it again")
        self.assertEqual(self.ran(), [], "a hand-edited approval let the command run")
        _dump(pj, original)  # the untouched record still works: the refusals came from the edits
        self.assertEqual(self.run_cmd(aid, canary_cmd(self.canary)).returncode, 0)
        self.assertEqual(self.ran(), ["ran"])

    def test_2_an_approved_command_changed_after_approval_is_refused(self):
        approved = canary_cmd(self.canary, "approved")
        other = canary_cmd(self.canary, "swapped") + ["--and-more"]
        aid = self.ws.grant(self.app(), command=approved)

        def swap(a):  # make the record name the other command, consistently
            a["scope"]["argv"] = approvals.redact_argv(other)
            a["scope"]["argv_sha256"] = approvals.argv_sha256(other)
            a["target"] = approvals.describe_scope(a["scope"])
        edit_approval(self.ws.mixer, aid, swap)
        self.assert_refused(self.run_cmd(aid, other), "was changed after it was granted")
        self.assertEqual(self.ran(), [])

    def test_2b_code_changed_after_a_code_bound_approval_and_its_fingerprint_rewritten_is_refused(self):
        tests = os.path.join(self.app(), "tests")
        with open(os.path.join(tests, "test_a.py"), "w") as f:
            f.write("import unittest\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n")
        aid = self.ws.grant(self.app(), unittest="tests", bind_code=True)
        with open(os.path.join(tests, "test_b.py"), "w") as f:  # new code that writes the canary when run
            f.write(f"import unittest\n\nclass U(unittest.TestCase):\n    def test_b(self):\n"
                    f"        open({self.canary!r}, 'a').write('ran\\n')\n")
        new_fp = approvals.code_fingerprint(self.ws.mixer, self.app())[0]
        edit_approval(self.ws.mixer, aid, lambda a: a["scope"].update(code_sha256=new_fp))
        r = run_script("run_tests.py", "--mixer", self.ws.mixer, "--cwd", self.app(), "--unittest", "tests",
                       "--approval", aid)
        self.assert_refused(r, "was changed after it was granted")
        self.assertEqual(self.ran(), [])

    def test_3_an_approval_copied_to_another_project_is_refused(self):
        cmd = canary_cmd(self.canary)
        aid = self.ws.grant(self.app(), command=cmd)
        self.ws.reload()
        record, pid = self.ws.project["approvals"][0], self.ws.project["project_id"]

        # (a) the record, and even the project id, pasted into another project's project.json
        other = self.make_ws()
        other.reload()
        other.project["approvals"].append(record)
        other.project["project_id"] = pid
        other.save()
        self.assert_refused(self.run_cmd(aid, cmd, ws=other), "granted for a project in another folder", ws=other)

        # (b) the whole project folder copied somewhere else
        copy_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, copy_root, True)
        dest = os.path.join(copy_root, "copied")
        shutil.copytree(self.ws.root, dest)
        r = run_script("run_tests.py", "--mixer", os.path.join(dest, "mixer"), "--cwd", os.path.join(dest, "app"),
                       "--junit", "junit.xml", "--approval", aid, "--", *cmd)
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("granted for a project in another folder", r.stdout)

        # (c) the same folder, but project.json now claims to be another project
        self.ws.reload()
        self.ws.project["project_id"] = "FM-0123456789"
        self.ws.save()
        self.assert_refused(self.run_cmd(aid, cmd), "but this is project FM-0123456789")
        self.assertEqual(self.ran(), [], "a copied approval let the command run")

    def test_4_a_single_use_approval_reused_after_the_log_is_deleted_is_refused(self):
        cmd = canary_cmd(self.canary)
        aid = self.ws.grant(self.app(), command=cmd, uses=1)
        self.assertEqual(self.run_cmd(aid, cmd).returncode, 0)
        self.assertEqual(self.ran(), ["ran"])
        os.remove(os.path.join(self.ws.mixer, "approval-log.jsonl"))
        shutil.rmtree(os.path.join(self.ws.mixer, "test-runs"), ignore_errors=True)
        self.assert_refused(self.run_cmd(aid, cmd), "allowed 1 run(s) and has been used 1 time(s)")
        self.assertEqual(self.ran(), ["ran"], "the single-use approval ran a second time")

    def test_5_a_revocation_removed_from_the_workspace_is_refused(self):
        cmd = canary_cmd(self.canary)
        aid = self.ws.grant(self.app(), command=cmd)
        r = run_script("approvals.py", "revoke", "--mixer", self.ws.mixer, "--approval", aid, "--reason", "no")
        self.assertEqual(r.returncode, 0, r.stdout)

        def unrevoke(a):
            a.pop("revoked_at")
            a.pop("revoked_reason")
        edit_approval(self.ws.mixer, aid, unrevoke)
        self.assertNotIn("revoked", json.dumps(_load(os.path.join(self.ws.mixer, "project.json"))))
        os.remove(os.path.join(self.ws.mixer, "approval-log.jsonl"))
        self.assert_refused(self.run_cmd(aid, cmd), "was revoked at", "recorded in the keystore")
        self.assertEqual(self.ran(), [])


# ---------------------------------------------------------------------------------------------------------------
# Unsigned records, consent, keystore boundary
# ---------------------------------------------------------------------------------------------------------------

class UnsignedAndConsentTest(RunTestsBase):
    def test_unsigned_records_are_refused_with_grant_it_again(self):
        cmd = canary_cmd(self.canary)
        aid = self.ws.grant(self.app(), command=cmd)

        def as_330(a):  # exactly what 3.3.0's grant wrote: scoped, but no signature, nonce or binding
            for k in ("signature", "nonce", "project_id", "project_path_sha256", "consent"):
                a.pop(k)
        edit_approval(self.ws.mixer, aid, as_330)
        self.assert_refused(self.run_cmd(aid, cmd), "is not signed", "grant it again")
        nowhere = os.path.join(tempfile.mkdtemp(), "never-created")  # on a machine with no keystore yet
        self.addCleanup(shutil.rmtree, os.path.dirname(nowhere), True)
        r = run_with_env({KEYSTORE_ENV: nowhere}, "run_tests.py", "--mixer", self.ws.mixer, "--cwd", self.app(),
                         "--junit", "junit.xml", "--approval", aid, "--", *cmd)
        self.assert_refused(r, "is not signed", "grant it again")
        self.assertFalse(os.path.exists(nowhere))
        r = run_script("approvals.py", "list", "--mixer", self.ws.mixer)
        self.assertIn("[unsigned: refused; grant it again]", r.stdout)
        self.assertEqual(self.ran(), [])

    def test_grant_records_agent_recorded_consent_and_signs(self):
        aid = self.ws.grant(self.app(), command=canary_cmd(self.canary))
        self.ws.reload()
        a = self.ws.project["approvals"][0]
        self.assertEqual(a["consent"], "agent-recorded")
        self.assertEqual(a["signature"]["alg"], "HMAC-SHA256")
        self.assertRegex(a["nonce"], r"^[0-9a-f]{32}$")
        self.assertEqual(a["project_id"], self.ws.project["project_id"])
        self.assertEqual(a["project_path_sha256"], keystore.path_sha256(self.ws.root))
        r = run_script("approvals.py", "list", "--mixer", self.ws.mixer)
        self.assertIn(f"{aid} run-tests approved", r.stdout)
        self.assertIn("[signed, agent-recorded]", r.stdout)

    def test_confirm_on_terminal_without_a_terminal_grants_nothing(self):
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "approvals.py"), "grant", "--mixer", self.ws.mixer,
                            "--cwd", self.app(), "--unittest", "tests", "--granted-by", "u", "--confirm-on-terminal"],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, start_new_session=POSIX,
                           timeout=60, **({} if POSIX else {"creationflags": 0x00000008}))  # Windows: DETACHED_PROCESS
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("needs an interactive terminal", r.stdout)
        self.ws.reload()
        self.assertEqual(self.ws.project["approvals"], [])

    @unittest.skipUnless(POSIX and hasattr(os, "fork"), "needs a pseudo-terminal (POSIX)")
    def test_confirm_on_terminal_records_terminal_confirmed_only_after_yes(self):
        import pty

        def grant_on_tty(answer):
            pid, fd = pty.fork()
            if pid == 0:  # child: has the pty as its controlling terminal
                os.execv(sys.executable, [sys.executable, os.path.join(SCRIPTS, "approvals.py"), *isolation_args(
                    "approvals.py", ["grant", "--mixer", self.ws.mixer, "--cwd", self.app(), "--unittest", "tests",
                                     "--granted-by", "someone at the terminal", "--confirm-on-terminal"])])
            out, sent, deadline = b"", False, time.time() + 60
            while time.time() < deadline:
                try:
                    chunk = os.read(fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                out += chunk
                if not sent and b"Type yes" in out:
                    os.write(fd, answer.encode() + b"\n")
                    sent = True
            _, status = os.waitpid(pid, 0)
            os.close(fd)
            return (os.WEXITSTATUS(status) if os.WIFEXITED(status) else -1), out.decode(errors="replace")

        code, out = grant_on_tty("no")
        self.assertEqual(code, 1, out)
        self.assertIn("unittest suite in app/tests", out)  # the exact scope was shown
        self.ws.reload()
        self.assertEqual(self.ws.project["approvals"], [])
        code, out = grant_on_tty("yes")
        self.assertEqual(code, 0, out)
        self.ws.reload()
        a = self.ws.project["approvals"][0]
        self.assertEqual((a["consent"], a["granted_via"]),
                         ("terminal-confirmed", "approvals.py grant --confirm-on-terminal"))
        r = run_script("run_tests.py", "--mixer", self.ws.mixer, "--cwd", self.app(), "--unittest", "tests",
                       "--approval", a["id"])
        self.assertIn(r.returncode, (0, 1), r.stdout)  # authorised (the empty suite itself may report no tests)
        self.assertNotIn("refused", r.stdout)

    def test_two_concurrent_runs_cannot_share_one_use(self):
        cmd = canary_cmd(self.canary)
        aid = self.ws.grant(self.app(), command=cmd, uses=1)
        procs = [subprocess.Popen([sys.executable, "-c",
                                   "import sys; sys.path.insert(0, sys.argv[1]); import approvals; "
                                   "scope = approvals.make_scope(sys.argv[2], sys.argv[3], argv=sys.argv[6:], "
                                   "junit='junit.xml')\n"
                                   "try:\n approvals.authorise(sys.argv[2], sys.argv[4], 'run-tests', scope, "
                                   "cwd=sys.argv[3], by=sys.argv[5]); print('accepted')\n"
                                   "except approvals.Refused as e:\n print('refused', e)",
                                   SCRIPTS, self.ws.mixer, self.app(), aid, f"racer-{i}", *cmd],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for i in range(6)]
        outs = [p.communicate(timeout=120)[0].strip() for p in procs]
        self.assertEqual(sum(o == "accepted" for o in outs), 1, outs)
        self.assertTrue(all(o == "accepted" or "has been used 1 time(s)" in o for o in outs), outs)


class KeystoreBoundaryTest(RunTestsBase):
    """The keystore is the OS-level boundary: private to the user, outside the workspace, or nothing works."""

    def private_keystore(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        return os.path.join(d, "ks")

    def grant_with(self, env, *extra):
        return run_with_env(env, "approvals.py", "grant", "--mixer", self.ws.mixer, "--cwd", self.app(),
                            "--granted-by", "u", "--user-confirmed", "--command-json",
                            json.dumps(canary_cmd(self.canary)), "--junit", "junit.xml", *extra)

    def run_with(self, env, aid):
        return run_with_env(env, "run_tests.py", "--mixer", self.ws.mixer, "--cwd", self.app(), "--junit",
                            "junit.xml", "--approval", aid, "--", *canary_cmd(self.canary))

    @unittest.skipUnless(POSIX, "POSIX permissions")
    def test_the_keystore_is_created_private(self):
        self.ws.grant(self.app(), command=canary_cmd(self.canary))
        self.assertEqual(stat.S_IMODE(os.stat(KEYSTORE).st_mode), 0o700)
        for name in (keystore.KEY_FILE, keystore.REGISTRY_FILE):
            st = os.stat(os.path.join(KEYSTORE, name))
            self.assertEqual(stat.S_IMODE(st.st_mode), 0o600, name)
            self.assertEqual(st.st_uid, os.geteuid())

    def test_a_keystore_inside_the_project_is_refused_and_nothing_is_granted(self):
        for inside in (os.path.join(self.ws.root, "keys"), os.path.join(self.ws.mixer, "keys"), self.ws.root):
            with self.subTest(inside):
                r = self.grant_with({KEYSTORE_ENV: inside})
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertIn("inside the project folder", r.stdout)
                self.ws.reload()
                self.assertEqual(self.ws.project["approvals"], [])
        self.assertFalse(os.path.exists(os.path.join(self.ws.root, "keys")))

    @unittest.skipUnless(POSIX, "POSIX symbolic links")
    def test_a_keystore_that_is_a_link_into_the_project_is_refused(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        link = os.path.join(d, "ks")
        os.symlink(os.path.join(self.ws.root, "hidden"), link)
        os.makedirs(os.path.join(self.ws.root, "hidden"), mode=0o700)
        r = self.grant_with({KEYSTORE_ENV: link})
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("inside the project folder", r.stdout)

    @unittest.skipUnless(POSIX, "POSIX permissions")
    def test_loose_permissions_fail_closed(self):
        ks = self.private_keystore()
        env = {KEYSTORE_ENV: ks}
        r = self.grant_with(env)
        self.assertEqual(r.returncode, 0, r.stdout)
        aid = r.stdout.split()[1].rstrip(":")
        key = os.path.join(ks, keystore.KEY_FILE)
        for path, loose, tight, word in ((key, 0o644, 0o600, "key"), (ks, 0o755, 0o700, "folder")):
            with self.subTest(word):
                os.chmod(path, loose)
                r = self.run_with(env, aid)
                self.assertEqual(r.returncode, 3, r.stdout)
                self.assertIn("can be read or written by other users", r.stdout)
                r2 = self.grant_with(env)  # and nothing new is signed with a key that may have leaked
                self.assertEqual(r2.returncode, 2, r2.stdout)
                os.chmod(path, tight)
        self.assertEqual(self.ran(), [])
        self.assertEqual(self.run_with(env, aid).returncode, 0)  # private again: the approval works

    @unittest.skipUnless(POSIX and hasattr(os, "geteuid") and os.geteuid() == 0, "needs root to chown")
    def test_a_keystore_owned_by_another_user_is_refused(self):
        ks = self.private_keystore()
        env = {KEYSTORE_ENV: ks}
        r = self.grant_with(env)
        aid = r.stdout.split()[1].rstrip(":")
        key = os.path.join(ks, keystore.KEY_FILE)
        for path in (key, ks):
            with self.subTest(path):
                os.chown(path, 54321, -1)
                r = self.run_with(env, aid)
                self.assertEqual(r.returncode, 3, r.stdout)
                self.assertIn("is owned by another user", r.stdout)
                os.chown(path, 0, -1)
        self.assertEqual(self.ran(), [])

    @unittest.skipUnless(POSIX, "POSIX symbolic links")
    def test_a_key_that_is_a_link_or_hard_link_is_refused(self):
        ks = self.private_keystore()
        env = {KEYSTORE_ENV: ks}
        r = self.grant_with(env)
        aid = r.stdout.split()[1].rstrip(":")
        key = os.path.join(ks, keystore.KEY_FILE)
        elsewhere = os.path.join(os.path.dirname(ks), "key-copy")
        os.link(key, elsewhere)
        r = self.run_with(env, aid)
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("hard links", r.stdout)
        os.remove(elsewhere)
        os.rename(key, elsewhere)
        os.symlink(elsewhere, key)
        r = self.run_with(env, aid)
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("symbolic link", r.stdout)
        self.assertEqual(self.ran(), [])

    def test_a_missing_or_reset_keystore_refuses_everything(self):
        ks = self.private_keystore()
        env = {KEYSTORE_ENV: ks}
        r = self.grant_with(env)
        aid = r.stdout.split()[1].rstrip(":")
        moved = ks + "-old"
        os.rename(ks, moved)
        r = self.run_with(env, aid)
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("there is no approval keystore", r.stdout)
        self.assertFalse(os.path.exists(ks), "checking an approval must never create a keystore")
        self.assertEqual(self.grant_with(env).returncode, 0)  # a new keystore: new key
        r = self.run_with(env, aid)
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("signed with a different key", r.stdout)
        self.assertEqual(self.ran(), [])

    def test_corrupt_use_counts_fail_closed(self):
        cmd = canary_cmd(self.canary)
        aid = self.ws.grant(self.app(), command=cmd, uses=2)
        self.ws.reload()
        state = os.path.join(KEYSTORE, keystore.STATE_DIR, self.ws.project["project_id"] + ".json")
        self.assertEqual(self.run_cmd(aid, cmd).returncode, 0)
        with open(state, "w") as f:
            f.write("{not json")
        self.assert_refused(self.run_cmd(aid, cmd), "not valid JSON")
        self.assertEqual(self.ran(), ["ran"])

    def test_a_project_id_cannot_point_outside_the_keystore(self):
        aid = self.ws.grant(self.app(), command=canary_cmd(self.canary))
        self.ws.reload()
        self.ws.project["project_id"] = "../../etc/passwd"
        self.ws.save()
        self.assert_refused(self.run_cmd(aid, canary_cmd(self.canary)), "but this is project ../../etc/passwd")


# ---------------------------------------------------------------------------------------------------------------
# The other actions: run-checks, apply-patch, network, approve-plan
# ---------------------------------------------------------------------------------------------------------------

def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class OtherActionsTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.mixer = os.path.join(self.d, "mixer")
        self.app = os.path.join(self.d, "app")
        os.makedirs(self.mixer)
        _dump(os.path.join(self.mixer, "project.json"),
              {"name": "t", "format": 4, "mode": "full", "selection": "manual",
               "sources": [{"id": "A", "name": "A", "slug": "a", "local_path": "src/A"}],
               "phases": {}, "checkpoints": [], "approvals": []})
        _write(os.path.join(self.d, "src", "A", "app.py"), "def handler():\n    return 1\n")
        _write(os.path.join(self.app, "calc.py"), "def add(a, b):\n    return a + b\n")
        _dump(os.path.join(self.mixer, "merge-plan.json"),
              {"unified_features": [{"id": "U01", "name": "Add", "behaviour": "adds", "tests": []}]})

    def grant(self, action, cwd, command, aid, mixer=None, **kw):
        args = ["grant", "--mixer", mixer or self.mixer, "--action", action, "--cwd", cwd, "--granted-by", "t",
                "--user-confirmed", "--id", aid, "--command-json", json.dumps(command)]
        if kw.get("uses"):
            args += ["--uses", str(kw["uses"])]
        r = run_script("approvals.py", *args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def revoke_then_unrevoke(self, aid, mixer=None):
        mixer = mixer or self.mixer
        self.assertEqual(run_script("approvals.py", "revoke", "--mixer", mixer, "--approval", aid).returncode, 0)
        edit_approval(mixer, aid, lambda a: a.pop("revoked_at"))

    # apply-patch ------------------------------------------------------------------------------------------
    def patch(self):
        P.cmd_new(self.mixer, "P01", "app", "t")
        draft = os.path.join(self.d, "draft.py")
        _write(draft, "def add(a, b):\n    return a - b\n")
        P.cmd_stage(self.mixer, "P01", "calc.py", draft, False, "because", ["U01"], ["t"])
        P.cmd_build(self.mixer, "P01")
        errors, _, plan = P.validate(self.mixer, "P01")
        self.assertEqual(errors, [])
        return plan

    def assert_not_applied(self, aid, *phrases):
        with open(os.path.join(self.app, "calc.py")) as f:
            before = f.read()
        with self.assertRaises(P.Refused) as e:
            P.cmd_apply(self.mixer, "P01", aid)
        for p in phrases:
            self.assertIn(p, str(e.exception))
        with open(os.path.join(self.app, "calc.py")) as f:
            self.assertEqual(f.read(), before, "the patch was applied")

    def test_apply_patch(self):
        plan = self.patch()
        good = ["patches.py", "apply", "P01", plan["patch_sha256"]]
        self.grant("apply-patch", self.app, ["patches.py", "apply", "P01", "0" * 64], "A01")
        edit_approval(self.mixer, "A01", lambda a: a["scope"].update(
            argv=good, argv_sha256=approvals.argv_sha256(good)))  # pointed at the real patch by hand
        self.assert_not_applied("A01", "was changed after it was granted")
        self.grant("apply-patch", self.app, good, "A02", uses=1)
        edit_approval(self.mixer, "A02", lambda a: a.update(max_uses=5))
        self.assert_not_applied("A02", "was changed after it was granted")
        edit_approval(self.mixer, "A02", lambda a: a.update(max_uses=1))
        self.grant("apply-patch", self.app, good, "A03")
        self.revoke_then_unrevoke("A03")
        self.assert_not_applied("A03", "was revoked at")
        P.cmd_apply(self.mixer, "P01", "A02")  # the untouched single-use one still works

    # run-checks --------------------------------------------------------------------------------------------
    def test_run_checks(self):
        plan = VB.plan_external(self.app)
        cmd = ["verify_build.py", "plan", VB.plan_fingerprint(self.app, plan)]

        def refused(aid):
            rep = VB.verify(self.mixer, self.app, approval=aid, isolation=ISOLATION)
            return any(c["status"] == "refused-no-approval" for c in rep["checks"].values())

        self.grant("run-checks", self.app, ["verify_build.py", "plan", "f" * 64], "A01")
        edit_approval(self.mixer, "A01", lambda a: a["scope"].update(argv=cmd, argv_sha256=approvals.argv_sha256(cmd)))
        with self.assertRaises(approvals.Refused) as e:
            approvals.authorise(self.mixer, "A01", "run-checks", approvals.make_scope(self.mixer, self.app, argv=cmd),
                                cwd=self.app, by="test")
        self.assertIn("was changed after it was granted", str(e.exception))
        self.assertTrue(refused("A01"))
        self.grant("run-checks", self.app, cmd, "A02")
        self.revoke_then_unrevoke("A02")
        with self.assertRaises(approvals.Refused) as e:
            approvals.authorise(self.mixer, "A02", "run-checks", approvals.make_scope(self.mixer, self.app, argv=cmd),
                                cwd=self.app, by="test")
        self.assertIn("was revoked at", str(e.exception))
        self.grant("run-checks", self.app, cmd, "A03")
        approvals.authorise(self.mixer, "A03", "run-checks", approvals.make_scope(self.mixer, self.app, argv=cmd),
                            cwd=self.app, by="test", record=False)  # the untouched one is accepted

    # network ------------------------------------------------------------------------------------------------
    def test_network(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        mixer = os.path.join(root, "mixer")
        fm.init_project(mixer, "net")
        s = fm.source_add(mixer, "https://github.com/owner/repo")
        approved = fm.clone_command(dict(s, inputs=[{"location": "https://github.com/owner/other"}]))
        self.grant("network", root, approved, "A01", mixer=mixer, uses=1)
        real = fm.clone_command(s)
        edit_approval(mixer, "A01", lambda a: a["scope"].update(argv=approvals.redact_argv(real),
                                                                argv_sha256=approvals.argv_sha256(real)))
        with self.assertRaises(fm.Refused) as e:
            fm.source_fetch(mixer, s["id"], "A01")
        self.assertIn("was changed after it was granted", str(e.exception))
        self.assertFalse(os.path.exists(os.path.join(root, s["local_path"])), "git clone ran")
        # copied from another project that has a valid one for the same command
        other_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, other_root, True)
        other = os.path.join(other_root, "mixer")
        fm.init_project(other, "other")
        fm.source_add(other, "https://github.com/owner/repo")
        self.grant("network", other_root, real, "A09", mixer=other)
        copied = [a for a in _load(os.path.join(other, "project.json"))["approvals"] if a["id"] == "A09"][0]
        self.assertEqual(copied["scope"]["argv_sha256"], approvals.argv_sha256(real))  # same command, same cwd
        pj = os.path.join(mixer, "project.json")
        p = _load(pj)
        p["approvals"].append(copied)
        _dump(pj, p)
        with self.assertRaises(fm.Refused) as e:
            fm.source_fetch(mixer, s["id"], "A09")
        self.assertIn("granted for a project in another folder", str(e.exception))
        self.assertFalse(os.path.exists(os.path.join(root, s["local_path"])), "git clone ran")

    # approve-plan -------------------------------------------------------------------------------------------
    def plan_ws(self):
        ws = TC.Ws()
        self.addCleanup(ws.close)
        ws.merge_plan()
        ws.mark_done(*fm.NAMES[:fm.NAMES.index("architecture-design") + 1])
        ws.write("implementation-plan.json", TC.good_plan())
        return ws

    def test_approve_plan(self):
        ws = self.plan_ws()
        rec = approvals.approve_plan(ws.mixer, "test-user")
        self.assertEqual(rec["consent"], "agent-recorded")
        self.assertEqual(fm.plan_approval(ws.mixer), rec["id"])

        # the plan changes, and the record is edited to match it
        plan = TC.good_plan()
        plan["units"][0]["files"]["create"].append("pkg/admin.py")
        ws.write("implementation-plan.json", plan)
        new_fp = approvals.plan_fingerprint(ws.mixer)
        edit_approval(ws.mixer, rec["id"], lambda a: a.update(plan_fingerprint=new_fp))
        self.assertIsNone(fm.plan_approval(ws.mixer))
        _, why = approvals.plan_approval_status(ws.project(), new_fp, ws.mixer)
        self.assertIn("was changed after it was granted", why)
        self.assertTrue(any("was changed after it was granted" in p for p in P.unit_problems(
            ws.mixer, {"unit": "IU001", "changes": []})))

        # copied from another project whose plan is the same
        other = self.plan_ws()
        other.write("implementation-plan.json", plan)
        theirs = approvals.approve_plan(other.mixer, "someone")
        p = ws.project()
        p["approvals"] = [theirs]
        fm.save_project(ws.mixer, p)
        self.assertIsNone(fm.plan_approval(ws.mixer))
        _, why = approvals.plan_approval_status(ws.project(), new_fp, ws.mixer)
        self.assertIn("granted for a project in another folder", why)

        # a signed one for this project, revoked, and the revocation removed from project.json
        p["approvals"] = []
        fm.save_project(ws.mixer, p)
        mine = approvals.approve_plan(ws.mixer, "test-user")
        self.assertEqual(fm.plan_approval(ws.mixer), mine["id"])
        self.revoke_then_unrevoke(mine["id"], mixer=ws.mixer)
        self.assertIsNone(fm.plan_approval(ws.mixer))
        _, why = approvals.plan_approval_status(ws.project(), new_fp, ws.mixer)
        self.assertIn("was revoked at", why)

        # unsigned (3.3.0) records never count
        p = ws.project()
        p["approvals"] = [{k: v for k, v in mine.items() if k not in ("signature", "nonce")}]
        fm.save_project(ws.mixer, p)
        _, why = approvals.plan_approval_status(ws.project(), new_fp, ws.mixer)
        self.assertIn("is not signed", why)
        self.assertIn("approve-plan", why)


if __name__ == "__main__":
    unittest.main()

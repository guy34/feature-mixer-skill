"""3.2: gen_tests.py - generated route-surface and auth-boundary tests, run against a live stdlib server."""

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from _helpers import SCRIPTS, run_script

sys.path.insert(0, SCRIPTS)

import gen_tests as GT  # noqa: E402


def route(method, path, auth="none-detected", raw=None, fw="express", line=1):
    return {"method": method, "path": raw or path, "path_normalized": path, "auth": auth, "framework": fw,
            "path_file": "app.js", "line": line}


INTEL = {"app": "demo", "routes": [
    route("GET", "/"), route("GET", "/", line=2),  # duplicate: one test
    route("GET", "/login"), route("POST", "/login"),
    route("GET", "/account", "required"), route("POST", "/posts/{}", "required", raw="/posts/:id"),
    route("GET", "/files/{}", raw="/files/<uuid:fid>", fw="flask"), route("ANY", "/health"),
    route("GET", "/odd", "optional"), route("GET", "/items/{}", raw="/items/:id")]}


class Handler(BaseHTTPRequestHandler):
    """A tiny app: what the generated tests expect, unless MUTATION says otherwise."""
    mutation = None

    def log_message(self, *a):
        pass

    def answer(self):
        path, m, mut = self.path, self.command, Handler.mutation
        if path == "/account" and m == "GET":
            if mut == "account-open":
                return self.reply(200)
            return self.reply(302, {"Location": "/login?next=/account"})
        if path.startswith("/posts/") and m == "POST":
            return self.reply(401)
        if path == "/posts/1" and m == "GET":
            return self.reply(405)
        if path in ("/", "/login", "/health", "/odd", "/files/00000000-0000-4000-8000-000000000001"):
            if path == "/login" and mut == "login-gone":
                return self.reply(404)
            if path == "/" and mut == "root-locked":
                return self.reply(401)
            return self.reply(200)
        return self.reply(404)

    def reply(self, code, headers=None):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = answer


class CollectTest(unittest.TestCase):
    def test_rows(self):
        rows = {(r["method"], r["path"]): r for r in GT.collect(INTEL)}
        self.assertEqual(len(rows), 9)  # duplicate GET / folded
        self.assertEqual(rows[("POST", "/posts/{}")]["url"], "/posts/1")
        self.assertEqual(rows[("GET", "/files/{}")]["url"], "/files/00000000-0000-4000-8000-000000000001")
        self.assertEqual(rows[("GET", "/account")]["auth"], "required")
        self.assertEqual(rows[("GET", "/odd")]["auth"], "unknown")
        self.assertIn(("GET", "/health"), rows)  # ANY becomes GET
        self.assertEqual(len({r["id"] for r in rows.values()}), len(rows))

    def test_mode(self):
        self.assertEqual(GT.pick_mode(INTEL), "http")
        self.assertEqual(GT.pick_mode({"routes": [route("GET", "/", fw="flask")]}), "flask")


class GeneratedHttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        intel = os.path.join(cls.d, "intel.json")
        with open(intel, "w") as f:
            json.dump(INTEL, f)
        cls.out = os.path.join(cls.d, "t", "test_fm_routes.py")
        r = run_script("gen_tests.py", "--intel", intel, "--out", cls.out)
        assert r.returncode == 0, r.stdout + r.stderr
        cls.gen_stdout = r.stdout
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        shutil.rmtree(cls.d, ignore_errors=True)

    def run_generated(self, mutation=None):
        Handler.mutation = mutation
        env = dict(os.environ, BASE_URL=self.base)
        p = subprocess.run([sys.executable, "-m", "unittest", "-v", "test_fm_routes"], cwd=os.path.dirname(self.out),
                           env=env, capture_output=True, text=True, timeout=120)
        failing = sorted(ln.split(" ")[1] for ln in p.stderr.splitlines() if ln.startswith(("FAIL:", "ERROR:")))
        return p.returncode, failing, p.stderr

    def test_file_is_valid_python_and_reports_counts(self):
        with open(self.out) as f:
            ast.parse(f.read())
        self.assertIn("9 surface tests", self.gen_stdout)
        self.assertIn("unknown auth", self.gen_stdout)

    def test_unchanged_app_passes_with_ambiguous_404_skipped(self):
        code, failing, err = self.run_generated()
        self.assertEqual(code, 0, err)
        self.assertEqual(failing, [])
        # GET /items/1 answers 404: the route may exist and record 1 not; skipped, not passed
        self.assertIn("test_surface_GET_items", err)
        self.assertRegex(err, r"test_surface_GET_items .*skipped '404 on /items/1 is ambiguous")

    def test_auth_removed_is_caught(self):
        code, failing, _ = self.run_generated("account-open")
        self.assertEqual(failing, ["test_auth_GET_account"])

    def test_route_removed_is_caught(self):
        code, failing, _ = self.run_generated("login-gone")
        self.assertIn("test_surface_GET_login", failing)
        self.assertNotEqual(code, 0)

    def test_public_route_that_now_asks_for_login_is_caught(self):
        _, failing, _ = self.run_generated("root-locked")
        self.assertEqual(failing, ["test_auth_GET_root"])

    def test_without_base_url_everything_skips(self):
        env = {k: v for k, v in os.environ.items() if k != "BASE_URL"}
        p = subprocess.run([sys.executable, "-m", "unittest", "test_fm_routes"], cwd=os.path.dirname(self.out),
                           env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0)
        self.assertIn("skipped", p.stderr)


@unittest.skipUnless(__import__("importlib").util.find_spec("flask"), "Flask not installed")
class GeneratedFlaskTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, "demo"))
        with open(os.path.join(self.d, "demo", "__init__.py"), "w") as f:
            f.write("from flask import Flask, abort, redirect\n\n\ndef create_app():\n    app = Flask(__name__)\n\n"
                    "    @app.route('/')\n    def index():\n        return 'hi'\n\n"
                    "    @app.route('/admin', methods=['GET', 'POST'])\n    def admin():\n"
                    "        return redirect('/login')\n\n    return app\n")
        self.intel = os.path.join(self.d, "intel.json")
        with open(self.intel, "w") as f:
            json.dump({"routes": [route("GET", "/", fw="flask"), route("POST", "/admin", "required", fw="flask"),
                                  route("GET", "/admin", "required", fw="flask")]}, f)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_flask_mode(self):
        out = os.path.join(self.d, "fmtests", "test_fm_routes.py")
        r = run_script("gen_tests.py", "--intel", self.intel, "--out", out, "--app", "demo:create_app", "--factory")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue(os.path.exists(os.path.join(self.d, "fmtests", "fm_setup.py")))
        p = subprocess.run([sys.executable, "-m", "unittest", "fmtests.test_fm_routes"], cwd=self.d,
                           env=dict(os.environ, PYTHONPATH=self.d), capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Ran 6 tests", p.stderr)  # 3 surface + 3 auth
        with open(os.path.join(self.d, "demo", "__init__.py")) as f:
            src = f.read()
        with open(os.path.join(self.d, "demo", "__init__.py"), "w") as f:
            f.write(src.replace("methods=['GET', 'POST']", "methods=['GET']"))
        p = subprocess.run([sys.executable, "-m", "unittest", "fmtests.test_fm_routes"], cwd=self.d,
                           env=dict(os.environ, PYTHONPATH=self.d), capture_output=True, text=True, timeout=120)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("no longer accepts POST", p.stderr)


if __name__ == "__main__":
    unittest.main()

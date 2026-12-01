#!/usr/bin/env python3
"""Do the tests gen_tests.py writes catch real regressions? Mutation check on real apps.

Usage:
    python3 benchmarks/engine/gen_tests_validation.py --repos DIR [--fastapi-python PY] [--out RESULTS.json]

DIR holds the pinned checkouts realworld.py uses (flask, express, full-stack-fastapi-template). For each app:
copy it to a temporary directory (the checkout is never changed), scan it with code_intel.py, generate tests
with gen_tests.py, run them on the unchanged copy (must pass), then apply each mutation to a fresh copy and
run them again. A mutation that changes routes or the login boundary must make at least one test fail; a
control mutation that changes neither must leave them passing.

Needs: Flask importable by this Python (flaskr); node + `npm install` in the express checkout's copy (done here,
from the npm registry); for the FastAPI template a Python 3.14 interpreter with the template installed
(--fastapi-python; skipped when not given). Apps are skipped, never counted as passed, when a need is missing.
"""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(ROOT, "feature-mixer", "scripts")

FLASKR_SETUP = '''import os
import tempfile

from flaskr import create_app
from flaskr.db import init_db


def make_app():
    fd, path = tempfile.mkstemp()
    os.close(fd)
    app = create_app({"TESTING": True, "DATABASE": path})
    with app.app_context():
        init_db()
    return app
'''

FSFT_SETUP = '''import os

HERE = os.path.dirname(os.path.abspath(__file__))


def make_app():
    front = os.path.join(HERE, "..", "app", "frontend")
    os.makedirs(front, exist_ok=True)
    index = os.path.join(front, "index.html")
    if not os.path.exists(index):
        with open(index, "w") as f:
            f.write("<!doctype html><title>stand-in</title>")
    from app.main import app
    return app
'''

# (name, file, [(old, new), ...], expected: "caught" | "passes")
FLASKR = [
    ("login removed from /create", "flaskr/blog.py",
     [('@bp.route("/create", methods=("GET", "POST"))\n@login_required', '@bp.route("/create", methods=("GET", "POST"))')],
     "caught"),
    ("/<id>/update renamed to /<id>/edit", "flaskr/blog.py", [('"/<int:id>/update"', '"/<int:id>/edit"')], "caught"),
    ("delete accepts GET instead of POST", "flaskr/blog.py", [('methods=("POST",)', 'methods=("GET",)')], "caught"),
    ("/hello now refuses strangers", "flaskr/__init__.py",
     [('    def hello():\n        return "Hello, World!"',
       '    def hello():\n        from flask import abort\n        abort(401)')], "caught"),
    ("control: a validation message reworded", "flaskr/blog.py", [('"Title is required."', '"A title is required."')],
     "passes"),
]
FSFT = [
    ("/users/me no longer needs a login", "app/api/routes/users.py",
     [('def read_user_me(current_user: CurrentUser) -> Any:\n    """\n    Get current user.\n    """\n    return current_user',
       'def read_user_me() -> Any:\n    """\n    Get current user.\n    """\n    return {"id": "00000000-0000-4000-8000-'
       '000000000001", "email": "a@b.co", "is_active": True, "is_superuser": False, "full_name": None}')], "caught"),
    ("health-check moved", "app/api/routes/utils.py", [('@router.get("/health-check/")', '@router.get("/health/")')],
     "caught"),
    ("create item is PUT instead of POST", "app/api/routes/items.py",
     [('@router.post("/", response_model=ItemPublic)', '@router.put("/", response_model=ItemPublic)')], "caught"),
    ("health-check now needs a login", "app/api/routes/utils.py",
     [("from app.api.deps import get_current_active_superuser",
       "from app.api.deps import CurrentUser, get_current_active_superuser"),
      ("async def health_check() -> bool:", "async def health_check(current_user: CurrentUser) -> bool:")], "caught"),
    ("control: a docstring reworded", "app/api/routes/users.py", [("    Get current user.", "    Return the current user.")],
     "passes"),
]
EXPRESS = [
    ("restrict middleware removed", "index.js", [("app.get('/restricted', restrict,", "app.get('/restricted',")],
     "caught"),
    ("/restricted renamed", "index.js", [("app.get('/restricted'", "app.get('/members'")], "caught"),
    ("control: page text changed", "index.js", [("Wahoo! restricted area", "Restricted area")], "passes"),
]


def run(cmd, cwd, env=None, timeout=600):
    e = dict(os.environ, **(env or {}))
    return subprocess.run(cmd, cwd=cwd, env=e, capture_output=True, text=True, timeout=timeout)


def apply(root, file, edits):
    p = os.path.join(root, file)
    with open(p, encoding="utf-8") as f:
        s = f.read()
    for old, new in edits:
        if old not in s:
            raise RuntimeError(f"mutation text not found in {file}: {old[:60]!r}")
        s = s.replace(old, new, 1)
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)


def unittest_result(proc):
    out = proc.stdout + proc.stderr
    failing = [ln.split("(")[0].replace("FAIL: ", "").replace("ERROR: ", "").strip()
               for ln in out.splitlines() if ln.startswith(("FAIL: ", "ERROR: "))]
    ran = next((ln for ln in out.splitlines() if ln.startswith("Ran ")), "Ran ? tests")
    return {"ok": proc.returncode == 0, "ran": ran, "failing": failing}


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def python_app(name, src, sub, setup, app_spec, python, mutations):
    """src is copied whole; sub is the app root inside it (where the package and the tests live)."""
    tmp = tempfile.mkdtemp(prefix=f"fm-gt-{name}-")
    try:
        top = os.path.join(tmp, "base")
        shutil.copytree(src, top, symlinks=True, ignore=shutil.ignore_patterns(".git", "node_modules"))
        base = os.path.join(top, sub)
        tests_dir = "fmtests"
        intel = os.path.join(tmp, "intel.json")
        r = run([sys.executable, os.path.join(SCRIPTS, "code_intel.py"), "scan", base, "--out", intel], ROOT)
        if not os.path.exists(intel):
            return {"app": name, "status": "error", "reason": r.stdout + r.stderr}
        out = os.path.join(base, tests_dir, "test_fm_routes.py")
        r = run([sys.executable, os.path.join(SCRIPTS, "gen_tests.py"), "--intel", intel, "--out", out, "--app",
                 app_spec], ROOT)
        gen = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr
        with open(os.path.join(base, tests_dir, "fm_setup.py"), "w") as f:
            f.write(setup)
        open(os.path.join(base, tests_dir, "__init__.py"), "a").close()
        mod = "fmtests.test_fm_routes"

        def test(root):
            return unittest_result(run([python, "-m", "unittest", mod], root, {"PYTHONPATH": root}))

        res = {"app": name, "generated": gen, "unchanged": test(base), "mutations": []}
        for mname, file, edits, expected in mutations:
            mtop = os.path.join(tmp, "m")
            shutil.rmtree(mtop, ignore_errors=True)
            shutil.copytree(top, mtop, symlinks=True)
            m = os.path.join(mtop, sub)
            apply(m, file, edits)
            t = test(m)
            got = "passes" if t["ok"] else "caught"
            res["mutations"].append({"mutation": mname, "expected": expected, "got": got, "ok": got == expected,
                                     "failing_tests": t["failing"], "ran": t["ran"]})
        return res
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def express_app(src):
    if not shutil.which("node") or not shutil.which("npm"):
        return {"app": "express examples/auth", "status": "skipped", "reason": "node / npm not found"}
    tmp = tempfile.mkdtemp(prefix="fm-gt-express-")
    try:
        repo = os.path.join(tmp, "express")
        shutil.copytree(src, repo, ignore=shutil.ignore_patterns("node_modules", ".git"))
        r = run(["npm", "install", "--no-audit", "--no-fund", "--ignore-scripts"], repo, timeout=900)
        if r.returncode:
            return {"app": "express examples/auth", "status": "skipped", "reason": "npm install failed: " + r.stderr[-300:]}
        app = os.path.join(repo, "examples", "auth")
        intel = os.path.join(tmp, "intel.json")
        run([sys.executable, os.path.join(SCRIPTS, "code_intel.py"), "scan", app, "--out", intel], ROOT)
        tdir = os.path.join(tmp, "tests")
        r = run([sys.executable, os.path.join(SCRIPTS, "gen_tests.py"), "--intel", intel, "--out",
                 os.path.join(tdir, "test_fm_routes.py")], ROOT)
        gen = r.stdout.strip().splitlines()[-1]

        def test(appdir):
            port = free_port()
            server = subprocess.Popen(["node", "-e", f"require('./index.js').listen({port})"], cwd=appdir,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            try:
                for _ in range(100):
                    try:
                        urllib.request.urlopen(f"http://127.0.0.1:{port}/login", timeout=1)
                        break
                    except Exception:
                        if server.poll() is not None:
                            return {"ok": False, "ran": "server did not start", "failing": [],
                                    "server_error": server.stderr.read().decode()[-300:]}
                        time.sleep(0.1)
                return unittest_result(run([sys.executable, "-m", "unittest", "test_fm_routes"], tdir,
                                           {"BASE_URL": f"http://127.0.0.1:{port}"}))
            finally:
                server.kill()
                server.wait()

        res = {"app": "express examples/auth", "generated": gen, "unchanged": test(app), "mutations": []}
        for mname, file, edits, expected in EXPRESS:
            m = os.path.join(repo, "examples", "fm-mutant")  # inside the tree so require('../..') resolves
            shutil.rmtree(m, ignore_errors=True)
            shutil.copytree(app, m)
            apply(m, file, edits)
            t = test(m)
            got = "passes" if t["ok"] else "caught"
            if t["ran"] == "server did not start":
                got = "error"
            res["mutations"].append({"mutation": mname, "expected": expected, "got": got, "ok": got == expected,
                                     "failing_tests": t["failing"], "ran": t["ran"]})
        return res
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--repos", required=True)
    ap.add_argument("--fastapi-python")
    ap.add_argument("--out", default=os.path.join(HERE, "RESULTS-gen-tests.json"))
    args = ap.parse_args(argv)
    results = []
    flaskr = os.path.join(args.repos, "flask", "examples", "tutorial")
    try:
        import flask  # noqa: F401
        ok_flask = True
    except ImportError:
        ok_flask = False
    if os.path.isdir(flaskr) and ok_flask:
        results.append(python_app("flaskr", flaskr, ".", FLASKR_SETUP, "flaskr:create_app", sys.executable,
                                  FLASKR))
    else:
        results.append({"app": "flaskr", "status": "skipped", "reason": "checkout or Flask missing"})
    fsft = os.path.join(args.repos, "full-stack-fastapi-template", "backend")
    if os.path.isdir(fsft) and args.fastapi_python:
        results.append(python_app("full-stack-fastapi-template", os.path.dirname(fsft), "backend", FSFT_SETUP,
                                  "app.main:app", args.fastapi_python, FSFT))
    else:
        results.append({"app": "full-stack-fastapi-template", "status": "skipped",
                        "reason": "checkout missing or no --fastapi-python"})
    express = os.path.join(args.repos, "express")
    results.append(express_app(express) if os.path.isdir(express) else
                   {"app": "express examples/auth", "status": "skipped", "reason": "checkout missing"})
    muts = [m for r in results for m in r.get("mutations", [])]
    summary = {"apps_run": sum(1 for r in results if "unchanged" in r),
               "unchanged_apps_pass": sum(1 for r in results if r.get("unchanged", {}).get("ok")),
               "regressions_caught": f"{sum(m['got'] == 'caught' for m in muts if m['expected'] == 'caught')}/"
                                     f"{sum(m['expected'] == 'caught' for m in muts)}",
               "controls_pass": f"{sum(m['got'] == 'passes' for m in muts if m['expected'] == 'passes')}/"
                                f"{sum(m['expected'] == 'passes' for m in muts)}",
               "all_as_expected": all(m["ok"] for m in muts) and all(r.get("unchanged", {}).get("ok", True)
                                                                     for r in results)}
    with open(args.out, "w") as f:
        json.dump({"summary": summary, "results": results}, f, indent=1)
        f.write("\n")
    for r in results:
        if "unchanged" not in r:
            print(f"SKIP {r['app']}: {r.get('reason')}")
            continue
        print(f"{r['app']}: {r['generated']}; unchanged app: {'pass' if r['unchanged']['ok'] else 'FAIL'} "
              f"({r['unchanged']['ran']})")
        for m in r["mutations"]:
            print(f"  {'ok ' if m['ok'] else 'BAD'} {m['mutation']}: expected {m['expected']}, got {m['got']}"
                  + (f" ({', '.join(m['failing_tests'][:3])})" if m["failing_tests"] else ""))
    print(json.dumps(summary))
    return 0 if summary["all_as_expected"] else 1


if __name__ == "__main__":
    sys.exit(main())

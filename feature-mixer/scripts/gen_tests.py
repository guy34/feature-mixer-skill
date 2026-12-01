#!/usr/bin/env python3
"""Generate regression tests for an app's route surface and auth boundary (Feature Mixer 3.2).

Usage:
    python3 gen_tests.py --intel mixer/sources/A-x/intel.json --out app/tests/test_fm_routes.py \
        [--mode flask|fastapi|http] [--app package.module:create_app] [--factory]

From the routes code_intel.py extracted, writes one self-contained unittest file with two kinds of test
per route:

  surface   the route exists for that method. flask / fastapi: asked of the framework's own router
            (url_map.match, starlette route matching), so a missing database record cannot be mistaken
            for a missing route. http: a request to BASE_URL; 405 fails, 404 fails on a path without
            parameters and is skipped (not passed) on one with parameters, where the app may 404 a record
  auth      an anonymous request. Where code_intel found auth required: 401, 403, or a redirect to a
            login page, else the test fails (the route answers strangers). Where it found none: a GET
            must not answer 401 / 403 (the route was public and now asks for a login)

What these are: characterization tests of the surface and the boundary, generated from what the code
said when it was scanned. They catch a route that disappears, changes method, loses its login check or
gains one. What they are not: tests of what a feature does. A passing run does not show the feature works.

The generated file needs only the standard library plus the app's own framework (flask: the app,
fastapi: fastapi.testclient, which needs httpx; http: nothing). It looks for fm_setup.py next to itself:
if that defines make_app(), the tests use it (for config, a test database, ...); --app is the fallback.
gen_tests.py writes a starting fm_setup.py when none exists. It never runs the tests: run them with
run_tests.py (approval-gated) or the project's own runner.

Exit codes: 0 written, 2 bad input. Standard library only, Python 3.8+, no network.
"""

import argparse
import hashlib
import json
import os
import re
import sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from mixerlib import load_json  # noqa: E402

TOOL_VERSION = "3.2.0"
LOGIN_RE = r"(?i)log-?in|sign-?in|/auth|session|sso|oauth"


def _sample(raw_seg, norm_seg):
    """A concrete value for one path parameter, matching the converter where the raw path names one."""
    s = raw_seg.lower()
    if "uuid" in s:
        return "00000000-0000-4000-8000-000000000001"
    if re.search(r"int|\\d|id\b|number|\[0-9\]", s) or s in ("{}",):
        return "1"
    return "1"


def concrete(route):
    """Turn /posts/{}/edit into /posts/1/edit, using the raw path's converters where it has them."""
    norm = route["path_normalized"]
    raw = route.get("path") or norm
    raw_params = re.findall(r"<[^>]+>|\{[^}]*\}|:[A-Za-z_]\w*|\(\?P<[^>]+>[^)]*\)", raw)
    out, k = [], 0
    for seg in norm.split("/"):
        if seg == "{}" or "{}" in seg:
            rp = raw_params[k] if k < len(raw_params) else "{}"
            k += 1
            out.append(seg.replace("{}", _sample(rp, seg)))
        else:
            out.append(seg)
    path = "/".join(out) or "/"
    return path.replace("*", "x")


def _ident(method, path):
    s = re.sub(r"[^0-9A-Za-z]+", "_", path).strip("_") or "root"
    return f"{method}_{s}"[:80]


def pick_mode(intel):
    fws = [r.get("framework") for r in intel.get("routes", [])]
    for fw in ("flask", "fastapi"):
        if fws and fws.count(fw) * 2 >= len(fws):
            return fw
    return "http"


def collect(intel):
    seen, rows = set(), []
    for r in intel.get("routes", []):
        method = (r.get("method") or "GET").upper()
        if method in ("ANY", "ALL", "*", "USE"):
            method = "GET"
        key = (method, r["path_normalized"])
        if key in seen:
            continue
        seen.add(key)
        auth = r.get("auth")
        if isinstance(auth, dict):
            auth = auth.get("required")
        auth = {"required": "required", True: "required", "none-detected": "public", False: "public"}.get(auth,
                                                                                                         "unknown")
        rows.append({"id": _ident(method, r["path_normalized"]), "method": method, "path": r["path_normalized"],
                     "url": concrete(r), "has_params": "{}" in r["path_normalized"], "auth": auth,
                     "source": f"{r.get('path_file')}:{r.get('line')}"})
    rows.sort(key=lambda x: (x["path"], x["method"]))
    ids = {}
    for row in rows:  # identifiers must be unique after sanitising
        n = ids.get(row["id"], 0)
        ids[row["id"]] = n + 1
        if n:
            row["id"] += f"_{n}"
    return rows


TEMPLATES = os.path.join(os.path.dirname(SCRIPTS), "templates", "route_tests")


def template(name):
    """The text of templates/route_tests/<name>.py.tmpl (kept out of this script: the generated tests import
    the app's framework and urllib, this script imports neither)."""
    with open(os.path.join(TEMPLATES, name + ".py.tmpl"), encoding="utf-8") as f:
        return f.read()


def render(intel, intel_path, mode, app_spec, factory):
    rows = collect(intel)
    with open(intel_path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()[:16]
    body = template(mode)
    head = template("header").format(version=TOOL_VERSION, intel=os.path.basename(intel_path), app=intel.get("app") or "",
                         digest=digest, n=len(rows), mode=mode, routes=json.dumps(rows, indent=1),
                         login_re=LOGIN_RE, app_spec=app_spec or "", factory=bool(factory))
    return head + body + template("footer"), rows


def main(argv=None):
    ap = argparse.ArgumentParser(description="Generate route-surface and auth-boundary regression tests.")
    ap.add_argument("--intel", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--mode", choices=("flask", "fastapi", "http"))
    ap.add_argument("--app", help="module:attribute of the app or its factory, e.g. flaskr:create_app")
    ap.add_argument("--factory", action="store_true", help="--app names a factory to call")
    args = ap.parse_args(argv)
    try:
        intel = load_json(args.intel)
    except (OSError, ValueError) as e:
        print(f"error: {e}")
        return 2
    if not intel.get("routes"):
        print("error: no routes in intel.json")
        return 2
    mode = args.mode or pick_mode(intel)
    if mode in ("flask", "fastapi") and not args.app and not os.path.exists(
            os.path.join(os.path.dirname(os.path.abspath(args.out)), "fm_setup.py")):
        print("note: no --app and no fm_setup.py: the tests skip until fm_setup.make_app() exists")
    text, rows = render(intel, args.intel, mode, args.app, args.factory)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(text)
    setup = os.path.join(os.path.dirname(os.path.abspath(args.out)), "fm_setup.py")
    if mode != "http" and args.app and not os.path.exists(setup):
        with open(setup, "w", encoding="utf-8") as f:
            f.write(template("fm_setup").format(app_spec=args.app, factory=bool(args.factory), factory_args=""))
        print(f"wrote {setup} (edit it to configure the app for tests)")
    n_auth = sum(1 for r in rows if r["auth"] == "required" or (r["auth"] == "public" and r["method"] == "GET"))
    print(f"wrote {args.out}: {len(rows)} surface tests, {n_auth} auth-boundary tests, mode {mode}")
    unknown = [r["path"] for r in rows if r["auth"] == "unknown"]
    if unknown:
        print(f"  no auth test for {len(unknown)} route(s) with unknown auth: {', '.join(unknown[:5])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

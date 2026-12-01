#!/usr/bin/env python3
"""Automated verification of the built app: syntax, imports, dependencies, configuration, static analysis,
build, security and tests, each with an honest status (Feature Mixer 3.0).

Usage:
    python3 verify_build.py --mixer mixer/ --cwd app/ --plan          (what would run, and the approval to ask for)
    python3 verify_build.py --mixer mixer/ --cwd app/                 (in-process checks only)
    python3 verify_build.py --mixer mixer/ --cwd app/ --approval A09  (also the external tools in the plan)
    ... [--timeout 600] [--json] [--write]

In-process checks (read files only; nothing from the app is executed, so no approval is needed):
  syntax           every .py parsed with ast (what compiling would reject), every .json / .toml parsed
  imports          Python relative and internal imports, and JS/TS relative imports, resolve to files
  dependencies     dep_graph.py on the app: imports that no manifest declares (missing) fail the check
  configuration    env vars the code reads but .env.example does not list; package.json / Dockerfile basics
  security         security_audit.py: confirmed high or critical findings outside test code fail the check
  tests            the latest test run verified by verify_tests.py, and whether the code changed since

External tools (only with an approval for action run-checks whose command is
["verify_build.py", "plan", <plan fingerprint>] and whose isolation and network match --isolation and
--network; only tools that are installed; never the app's own scripts). Each tool runs in sandbox.py's
sandbox (writes only in the app folder and a private temporary folder, no mixer/, no keystore, allow-listed
environment, network off by default); if the sandbox cannot be set up, no tool runs unless the approval says
isolation none and --isolation none is given:
  node --check     JavaScript syntax, file by file
  tsc --noEmit     TypeScript type check (when a tsconfig.json exists)
  ruff check       Python errors that are not style (syntax, undefined names: E9, F63, F7, F82)
  mypy             when the project configures it
  go vet / go build  with GOFLAGS=-mod=mod and GOPROXY=off (no downloads)
  bandit           Python security linter, merged into the security result

Statuses: passed, warnings, failed, timed-out, error, skipped-unavailable (tool not installed),
skipped-not-applicable, refused-no-approval, not-run. Overall "passed" only when every applicable check
ran and passed; any check that could not run makes it "incomplete"; never "passed" on a check that did
not execute.

Writes mixer/verification/<id>/build-report.json (+ .md and one log per external tool) with --write.
Exit codes: 0 passed, 1 failed or incomplete, 2 bad input. Standard library only, no network.
"""

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import approvals  # noqa: E402
import code_intel  # noqa: E402
import dep_graph  # noqa: E402
import index_repo  # noqa: E402
import security_audit  # noqa: E402
from intel_common import parse_python  # noqa: E402
from mixerlib import load_json  # noqa: E402

TOOL_VERSION = "3.2.0"
SKIP = index_repo.SKIP_DIRS


def _files(root, exts):
    out = []
    for here, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not os.path.islink(os.path.join(here, d)))
        for n in sorted(names):
            if n.lower().endswith(exts) and not os.path.islink(os.path.join(here, n)):
                out.append(os.path.relpath(os.path.join(here, n), root).replace("\\", "/"))
    return out


def _read(root, rel):
    with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as f:
        return f.read()


def check_syntax(root):
    problems, notes, counts = [], [], {"python": 0, "json": 0, "toml": 0}
    for rel in _files(root, (".py",)):
        counts["python"] += 1
        try:
            notes += parse_python(_read(root, rel), rel)[1]
        except SyntaxError as e:
            problems.append(f"{rel}:{e.lineno}: {e.msg}")
    for rel in _files(root, (".json",)):
        if os.path.basename(rel) in ("tsconfig.json", "jsconfig.json") or rel.endswith((".jsonc",)):
            continue  # these allow comments
        counts["json"] += 1
        try:
            json.loads(_read(root, rel))
        except ValueError as e:
            problems.append(f"{rel}: {e}")
    toml_ok = True
    try:
        import tomllib  # novermin
    except ImportError:
        toml_ok = False
    if toml_ok:
        for rel in _files(root, (".toml",)):
            counts["toml"] += 1
            try:
                tomllib.loads(_read(root, rel))
            except Exception as e:  # tomllib.TOMLDecodeError
                problems.append(f"{rel}: {e}")
    detail = ", ".join(f"{v} {k}" for k, v in counts.items()) + " file(s) parsed" + \
        ("" if toml_ok else "; TOML not checked (Python < 3.11)")
    if not any(counts.values()):
        return {"status": "skipped-not-applicable", "detail": "no Python, JSON or TOML files"}
    res = {"status": "failed" if problems else "passed", "detail": detail, "problems": problems}
    if notes:
        res["notes"] = notes
    return res


def check_imports(root):
    idx = index_repo.build(root, max_files=50000)
    files = {f["path"] for f in idx["files"]}
    problems = []
    for f in idx["files"]:
        if f["language"] == "python" and f["path"] in files:
            text = _read(root, f["path"])
            try:
                tree, _ = parse_python(text, f["path"])
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.level:
                    base = os.path.dirname(f["path"])
                    for _ in range(node.level - 1):
                        base = os.path.dirname(base)
                    mod = (node.module or "").replace(".", "/")
                    target = os.path.join(base, mod).replace("\\", "/").strip("/") if mod else base
                    cands = [target + ".py", target + "/__init__.py"] if mod else [target + "/__init__.py"]
                    ok = any(c.lstrip("/") in files for c in cands) or (not mod and True)
                    if mod and not ok:
                        # "from . import x" style handled by not mod; "from .x import y" must resolve
                        problems.append(f"{f['path']}:{node.lineno}: relative import '{'.' * node.level}"
                                        f"{node.module}' does not resolve to a file")
        elif f["language"] in ("javascript", "typescript"):
            specs, _ = index_repo.js_imports(_read(root, f["path"]))
            for spec in specs:
                if spec.startswith("./") or spec.startswith("../"):
                    if not index_repo._resolve_js(f["path"], spec, files) and not re.search(
                            r"\.(css|scss|svg|png|jpe?g|gif|json|html|md|wasm)$", spec):
                        problems.append(f"{f['path']}: import '{spec}' does not resolve to a file")
    return {"status": "failed" if problems else "passed", "detail": f"{len(idx['files'])} file(s) indexed",
            "problems": problems}


def check_dependencies(root, intel):
    facts = dep_graph.app_facts("app", root, intel)
    c = dep_graph.classify_app(facts)
    if not c["direct"] and not facts["index"]["external_imports"]:
        return {"status": "skipped-not-applicable", "detail": "no manifest and no external imports"}
    missing = [m for m in c["missing"] if not m["optional"] and not m["test_only"]]
    problems = [f"'{m['import']}' imported by {', '.join(m['files'][:2])} is not declared" for m in missing]
    warnings = [f"'{m['import']}' arrives only through {', '.join(m['via'])}" for m in c["transitive_only"]] + \
        [f"declared {u['package']} missing from {', '.join(u['lockfiles'])}" for u in c["unlocked"]] + \
        [f"import cycle: {' -> '.join(x)}" for x in c["file_cycles"]]
    return {"status": "failed" if problems else "warnings" if warnings else "passed",
            "detail": f"{len(c['direct'])} declared, {c['imports_satisfied']} import(s) satisfied",
            "problems": problems, "warnings": warnings}


def check_config(root, intel):
    warnings, problems = [], []
    examples = intel["deployment"].get("env_examples") or []
    documented = {k for e in examples for k in e["keys"]}
    used = {e["name"] for e in intel.get("env_vars", [])}
    if examples:
        for name in sorted(used - documented):
            warnings.append(f"env var {name} is read by the code but not listed in {examples[0]['path']}")
    elif used:
        warnings.append(f"the code reads {len(used)} env var(s) and there is no .env.example listing them")
    pkg = os.path.join(root, "package.json")
    if os.path.isfile(pkg):
        try:
            data = json.loads(_read(root, "package.json"))
            for k in ("name", "version"):
                if not data.get(k):
                    warnings.append(f"package.json has no {k}")
        except ValueError as e:
            problems.append(f"package.json: {e}")
    for d in intel["deployment"].get("dockerfiles", []):
        if not d["from"]:
            problems.append(f"{d['path']}: no FROM instruction")
    for s in intel["deployment"].get("compose_services", []):
        if s.get("error"):
            warnings.append(f"{s['path']}: {s['error']}")
    return {"status": "failed" if problems else "warnings" if warnings else "passed",
            "detail": f"{len(used)} env var(s) read, {len(documented)} documented", "problems": problems,
            "warnings": warnings}


def check_security(root, intel, bandit_json=None):
    tools = [("bandit", bandit_json)] if bandit_json else []
    rep = security_audit.audit(root, intel, tools)
    bad = [f for f in rep["findings"] if f["classification"] == "confirmed" and f["severity"] in ("critical", "high")
           and not f["in_test_code"]]
    pot = [f for f in rep["findings"] if f["classification"] == "potential" and not f["in_test_code"]]
    return {"status": "failed" if bad else "warnings" if pot else "passed",
            "detail": f"{len(bad)} confirmed high/critical, {len(pot)} potential" +
            (" (bandit merged)" if bandit_json else ""),
            "problems": [f"{f['path']}:{f['line']}: {f['title']} ({f['rule']})" for f in bad],
            "warnings": [f"{f['path']}:{f['line']}: {f['title']}" for f in pot[:30]]}


def check_tests(mixer_dir, cwd):
    p = os.path.join(mixer_dir, "test-verification.json")
    if not os.path.exists(p):
        return {"status": "not-run", "detail": "no verified test run (run_tests.py then verify_tests.py)"}
    tv = load_json(p)
    run = os.path.join(mixer_dir, "test-runs", tv.get("run_id", ""), "run.json")
    if not os.path.exists(run):
        return {"status": "error", "detail": f"verified run {tv.get('run_id')} has no run.json"}
    rec = load_json(run)
    tests = tv.get("tests") or {}
    failed = sorted(t for t, s in tests.items() if s == "failed")
    passed = sum(1 for s in tests.values() if s == "passed")
    want = rec.get("code_sha256_after") or rec.get("code_sha256_before")
    have = approvals.code_fingerprint(mixer_dir, cwd, rec.get("junit"))[0]
    if want and have != want:
        return {"status": "not-run", "detail": f"verified run {tv['run_id']} tested other code: the files changed "
                "since (re-run the tests)", "problems": []}
    if not tests:
        return {"status": "error", "detail": "the verified run has no test results"}
    return {"status": "failed" if failed else "passed",
            "detail": f"{passed} passed, {len(failed)} failed in verified run {tv['run_id']}"
            + ("" if want else " (run predates code fingerprints)"), "problems": failed}


# ---------------------------------------------------------------------------------------------
# external tools
# ---------------------------------------------------------------------------------------------

def plan_external(cwd):
    root = os.path.realpath(cwd)
    plan = []
    js = [f for f in _files(root, (".js", ".mjs", ".cjs"))]
    py = _files(root, (".py",))
    if js:
        plan.append({"id": "node-check", "category": "syntax", "tool": "node",
                     "argv": ["node", "--check"], "per_file": js[:400], "available": bool(shutil.which("node"))})
    if os.path.isfile(os.path.join(root, "tsconfig.json")):
        plan.append({"id": "tsc", "category": "static-analysis", "tool": "tsc",
                     "argv": ["tsc", "--noEmit", "-p", "tsconfig.json"], "available": bool(shutil.which("tsc"))})
    if py:
        plan.append({"id": "ruff", "category": "static-analysis", "tool": "ruff",
                     "argv": ["ruff", "check", "--no-cache", "--isolated", "--select", "E9,F63,F7,F82",
                              "--output-format", "concise", "."], "available": bool(shutil.which("ruff"))})
        cfg = os.path.isfile(os.path.join(root, "mypy.ini")) or "[tool.mypy]" in (
            _read(root, "pyproject.toml") if os.path.isfile(os.path.join(root, "pyproject.toml")) else "")
        if cfg:
            plan.append({"id": "mypy", "category": "static-analysis", "tool": "mypy",
                         "argv": ["mypy", "."], "available": bool(shutil.which("mypy"))})
        plan.append({"id": "bandit", "category": "security", "tool": "bandit",
                     "argv": ["bandit", "-q", "-r", ".", "-f", "json", "-x", "./tests,./test,./node_modules"],
                     "available": bool(shutil.which("bandit"))})
    if os.path.isfile(os.path.join(root, "go.mod")):
        for sub in (["vet", "./..."], ["build", "./..."]):
            plan.append({"id": "go-" + sub[0], "category": "build" if sub[0] == "build" else "static-analysis",
                         "tool": "go", "argv": ["go"] + sub, "env": {"GOFLAGS": "-mod=mod", "GOPROXY": "off"},
                         "available": bool(shutil.which("go"))})
    return plan


def plan_fingerprint(cwd, plan):
    body = {"cwd": os.path.realpath(cwd), "checks": [{k: p.get(k) for k in ("id", "argv", "per_file", "env")}
                                                     for p in plan]}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def run_external(mixer_dir, cwd, plan, out_dir, timeout, sb=None):
    import run_tests
    import sandbox
    results = {}
    bandit_json = None
    for p in plan:
        if not p["available"]:
            results[p["id"]] = {"status": "skipped-unavailable", "category": p["category"],
                                "detail": f"{p['tool']} is not installed here"}
            continue
        log = os.path.join(out_dir, f"{p['id']}.log")
        env_backup = {}
        for k, v in (p.get("env") or {}).items():
            env_backup[k] = os.environ.get(k)
            os.environ[k] = v
        box = {"sandbox": sb, "extra_env": p.get("env")} if sb is not None else {}
        try:
            if p.get("per_file"):
                bad, total = [], 0
                for rel in p["per_file"]:
                    res = run_tests.spawn(p["argv"] + [rel], cwd, log + ".tmp", timeout, 5, 1 << 20, **box)
                    total += 1
                    if res["outcome"] != "exited":
                        bad.append(f"{rel}: {res['outcome']}")
                    elif res["exit_code"] != 0:
                        with open(log + ".tmp", encoding="utf-8", errors="replace") as f:
                            first = f.read().strip().split("\n")[:3]
                        bad.append(f"{rel}: " + " | ".join(first)[:300])
                    with open(log + ".tmp", "rb") as src, open(log, "ab") as dst:
                        dst.write(f"== {rel} (exit {res.get('exit_code')})\n".encode() + src.read())
                os.remove(log + ".tmp")
                results[p["id"]] = {"status": "failed" if bad else "passed", "category": p["category"],
                                    "detail": f"{total} file(s) checked", "problems": bad,
                                    "command": " ".join(p["argv"]) + " <file>", "log": os.path.relpath(log, mixer_dir)}
            else:
                res = run_tests.spawn(p["argv"], cwd, log, timeout, 5, 4 << 20, **box)
                with open(log, encoding="utf-8", errors="replace") as f:
                    text = f.read()
                if res["outcome"] == "timed_out":
                    status = "timed-out"
                elif res["outcome"] != "exited":
                    status = "error"
                elif p["id"] == "bandit":
                    status = "passed"
                    bandit_json = os.path.join(out_dir, "bandit.json")
                    m = text.find("{")
                    try:
                        json.loads(text[m:])
                        with open(bandit_json, "w", encoding="utf-8") as f:
                            f.write(text[m:])
                    except ValueError:
                        status, bandit_json = "error", None
                else:
                    status = "passed" if res["exit_code"] == 0 else "failed"
                results[p["id"]] = {"status": status, "category": p["category"], "exit_code": res["exit_code"],
                                    "duration_seconds": res.get("duration_seconds"), "command": " ".join(p["argv"]),
                                    "log": os.path.relpath(log, mixer_dir),
                                    "problems": [x for x in text.strip().split("\n") if x.strip()][:20]
                                    if status == "failed" else []}
        except sandbox.SandboxFailed as e:
            results[p["id"]] = {"status": "error", "category": p["category"],
                                "detail": f"the sandbox could not be set up; {p['tool']} was not started ({e})"}
        except OSError as e:
            results[p["id"]] = {"status": "error", "category": p["category"], "detail": str(e)}
        finally:
            for k, v in env_backup.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
    return results, bandit_json


def verify(mixer_dir, cwd, approval=None, timeout=600, write=False, isolation="sandbox", network=None):
    root = os.path.realpath(cwd)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out_dir = os.path.join(mixer_dir, "verification", stamp)
    os.makedirs(out_dir, exist_ok=True)
    intel = code_intel.scan(root, "app")
    checks = {}
    plan = plan_external(root)
    fp = plan_fingerprint(root, plan)
    bandit_json = None
    isolation_record = None
    if plan and approval:
        import run_tests
        scope = approvals.make_scope(mixer_dir, root, argv=["verify_build.py", "plan", fp], isolation=isolation,
                                     network=network)
        sb = None
        try:
            sb = run_tests.prepare_isolation(mixer_dir, root, scope, approval, "verify_build.py")
            a = approvals.authorise(mixer_dir, approval, "run-checks", scope, cwd=root, by="verify_build.py")
            ext, bandit_json = run_external(mixer_dir, root, plan, out_dir, timeout, sb)
            checks.update(ext)
            isolation_record = sb.describe() if sb else run_tests.sandbox.none_record(approval)
            isolation_record["approved"] = dict(zip(("isolation", "network"), approvals.isolation_of(a.get("scope"))))
        except (approvals.Refused, run_tests.Refused) as e:
            for p in plan:
                checks[p["id"]] = {"status": "refused-no-approval", "category": p["category"], "detail": str(e)}
        finally:
            if sb is not None:
                sb.cleanup()
    else:
        for p in plan:
            checks[p["id"]] = {"status": "refused-no-approval" if p["available"] else "skipped-unavailable",
                               "category": p["category"],
                               "detail": "needs an approval for run-checks (see --plan)" if p["available"] else
                               f"{p['tool']} is not installed here"}
    for name, fn in (("syntax", lambda: check_syntax(root)), ("imports", lambda: check_imports(root)),
                     ("dependencies", lambda: check_dependencies(root, intel)),
                     ("configuration", lambda: check_config(root, intel)),
                     ("security", lambda: check_security(root, intel, bandit_json)),
                     ("tests", lambda: check_tests(mixer_dir, root))):
        try:
            checks[name] = dict(fn(), category=name)
        except Exception as e:  # a check crashing is an error, never a pass
            checks[name] = {"status": "error", "category": name, "detail": f"{type(e).__name__}: {e}"}
    statuses = [c["status"] for c in checks.values()]
    if any(s in ("failed", "timed-out", "error") for s in statuses):
        overall = "failed"
    elif any(s in ("refused-no-approval", "not-run", "skipped-unavailable") for s in statuses):
        overall = "incomplete"
    else:
        overall = "passed"
    report = {"tool": "verify_build.py", "version": TOOL_VERSION, "id": stamp, "cwd": os.path.relpath(
        root, approvals.project_root(mixer_dir)), "overall": overall,
              "code_sha256": approvals.code_fingerprint(mixer_dir, root)[0], "plan_sha256": fp,
              "checks": dict(sorted(checks.items())),
              "not_verified": sorted(k for k, c in checks.items() if c["status"] in (
                  "refused-no-approval", "not-run", "skipped-unavailable", "skipped-not-applicable")),
              "isolation": isolation_record,
              "notes": ["passing checks do not prove real-world integration reliability",
                        "in-process checks read files; external tools ran only under approval"]}
    if write:
        with open(os.path.join(out_dir, "build-report.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
            f.write("\n")
        with open(os.path.join(out_dir, "build-report.md"), "w", encoding="utf-8") as f:
            f.write(to_markdown(report))
    elif not os.listdir(out_dir):
        os.rmdir(out_dir)
    return report


def to_markdown(r):
    lines = ["# Build verification", "", f"**Overall: {r['overall']}** ({r['cwd']}, code {r['code_sha256'][:12]}...)",
             "", "| check | category | status | detail |", "|---|---|---|---|"]
    for k, c in r["checks"].items():
        lines.append(f"| {k} | {c.get('category')} | {c['status']} | {c.get('detail', '')} |")
    for k, c in r["checks"].items():
        if c.get("problems"):
            lines += ["", f"## {k}: problems", ""] + [f"- {p}" for p in c["problems"][:40]]
    lines += ["", "Not verified: " + (", ".join(r["not_verified"]) or "nothing"), ""] + [f"- {n}" for n in r["notes"]]
    return "\n".join(lines) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description="Verify the built app.")
    p.add_argument("--mixer", required=True)
    p.add_argument("--cwd", required=True)
    p.add_argument("--plan", action="store_true")
    p.add_argument("--approval")
    p.add_argument("--timeout", type=float, default=600)
    p.add_argument("--write", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--isolation", default="sandbox", choices=approvals.ISOLATION_MODES,
                   help="sandbox (default; no external tool runs without it) or none (only under an approval that "
                        "says isolation none)")
    p.add_argument("--network", choices=approvals.NETWORK_MODES, help="off (default in the sandbox) or on")
    args = p.parse_args(argv)
    if not os.path.isdir(args.cwd) or not os.path.exists(os.path.join(args.mixer, "project.json")):
        print("error: --cwd must be a folder and --mixer must hold project.json")
        return 2
    if args.plan:
        plan = plan_external(args.cwd)
        fp = plan_fingerprint(args.cwd, plan)
        print("In-process checks (no approval needed): syntax, imports, dependencies, configuration, security, tests")
        for x in plan:
            print(f"  external: {' '.join(x['argv'])}" + (f" <each of {len(x['per_file'])} files>" if x.get("per_file")
                                                          else "") + ("" if x["available"] else "  [not installed]"))
        if plan:
            rel = os.path.relpath(os.path.realpath(args.cwd), approvals.project_root(args.mixer))
            print(f"\nAfter the user's yes:\n  python3 approvals.py grant --mixer {args.mixer} --action run-checks "
                  f"--cwd {rel} --command-json '[\"verify_build.py\", \"plan\", \"{fp}\"]' --granted-by \"<name>\" "
                  "--user-confirmed")
            print("  (the tools run in the sandbox with the network off; the approval records that. Add "
                  "--isolation none only if the user agrees to run them with full access to files and network.)")
        return 0
    try:
        approvals.check_isolation(args.isolation, args.network)
    except ValueError as e:
        print(f"error: {e}")
        return 2
    rep = verify(args.mixer, args.cwd, args.approval, args.timeout, args.write, args.isolation, args.network)
    if args.json:
        print(json.dumps(rep, indent=1))
    else:
        for k, c in rep["checks"].items():
            print(f"{c['status']:<22} {k}: {c.get('detail', '')}")
            for x in (c.get("problems") or [])[:5]:
                print(f"{'':<22}   - {x}")
        print(f"overall: {rep['overall']}")
    return 0 if rep["overall"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())

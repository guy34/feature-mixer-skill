#!/usr/bin/env python3
"""Reproducible analysis: record how each report was made, then re-run and compare (Feature Mixer 3.2).

Usage:
    python3 repro.py run --manifest mixer/repro.json -- code_intel.py scan sources/A --out mixer/sources/A/intel.json
    python3 repro.py check --manifest mixer/repro.json [--only ENTRY_ID] [--json]
    python3 repro.py show --manifest mixer/repro.json

run      runs one Feature Mixer analysis script (only scripts in this folder that write reports: see
         ALLOWED) and appends an entry to the manifest: the command, the working directory (relative to the
         manifest), a fingerprint of every input file or folder named on the command line (sha256 of the
         sorted relative paths and file hashes, skipping .git, node_modules and the like), the script's and
         the extractor's version, the Python version, and a sha256 of each output after normalisation
         (timestamps, durations, cache counters and absolute paths removed; JSON keys sorted).
check    re-runs every entry with its outputs redirected to a temporary folder and compares:
           identical       same inputs, same tool, same normalised output
           differs         same inputs and tool, different output: the analysis is not reproducible
                           (the first differing JSON paths are listed)
           input-changed   an input's fingerprint differs: not comparable; record again
           tool-changed    the script or extractor version differs: not comparable; record again
           missing         an input no longer exists
           not-compared    the entry records no outputs (nothing to compare)
         and exits 1 if any entry differs.
show     prints the manifest.

The manifest is plain JSON, so a reviewer can re-run the same commands by hand. Standard library only,
Python 3.8+, no network; the scripts it runs are the local analysis scripts, which make no network calls.
"""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from mixerlib import load_json  # noqa: E402

TOOL_VERSION = "3.2.0"
# how outputs are normalised before hashing; entries recorded with another method are not compared
NORMALISATION = 2
# scripts that read sources and write a report; the flags that name an output
ALLOWED = {"code_intel.py": ("--out", "--md"), "security_audit.py": ("--out", "--md"),
           "dep_graph.py": ("--out", "--md", "--dot", "--mermaid"), "compat_matrix.py": ("--out", "--md"),
           "plan_migration.py": ("--out",), "gen_tests.py": ("--out",), "index_repo.py": ("--out",),
           "scan_source.py": ("--out",), "check_dependencies.py": ("--out",), "resolve_conflicts.py": ("--out",)}
# scripts that write fixed files inside the workspace when given --write: (how the workspace is named, files)
WRITE_OUTPUTS = {"compat_matrix.py": ("--mixer", ("compat/compatibility-matrix.json", "compat/compatibility-matrix.md")),
                 "resolve_conflicts.py": ("positional", ("compat/resolution-options.json",
                                                         "compat/resolution-options.md")),
                 "check_compatibility.py": ("positional", ("compat/compatibility-report.json",
                                                           "compat/compatibility-report.md"))}
ALLOWED.setdefault("check_compatibility.py", ())
# outputs a script writes next to a given --out prefix (plan_migration writes <out>.up.sql etc.)
OUT_SUFFIXES = {"plan_migration.py": (".up.sql", ".down.sql", ".json")}
VOLATILE_KEYS = {"scanned_at", "generated_at", "created_at_run", "timestamp", "duration", "duration_s",
                 "elapsed", "elapsed_s", "seconds", "cache", "recorded_at", "ran_at", "started_at", "finished_at",
                 "indexed_at", "scanned_on", "audited_at"}
# keys whose value is a path written relative to the output file (scan_source.py, index_repo.py: "root")
RELATIVE_PATH_KEYS = {"root", "source_root"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", ".ruff_cache",
             ".tox", "dist", "build", ".next", ".cache"}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


WORKSPACE_SKIP = {"repro.json", "mixer-log.md", "approval-log.jsonl", "project.json"}
WORKSPACE_SKIP_DIRS = {"checkpoints", "test-runs", "cache"}


def fingerprint(path, exclude=()):
    """sha256 over the sorted (relative path, file sha256) pairs of a folder, or of one file.

    A Feature Mixer workspace (a folder with project.json) counts as: the sources listed in project.json (their
    entries and folders) plus every file in the workspace except its logs, checkpoints, test runs, the repro
    manifest and the outputs of the entry itself (exclude). Phase statuses and approvals in project.json are
    not inputs; reports the tools read (menu, source reports, resolutions...) are."""
    exclude = {os.path.abspath(x) for x in exclude}
    if os.path.isfile(path):
        return {"kind": "file", "sha256": sha256_file(path), "files": 1}
    pj = os.path.join(path, "project.json")
    project = None
    if os.path.isfile(pj):
        try:
            project = load_json(pj)
        except (OSError, ValueError):
            project = None
    workspace = isinstance(project, dict) and isinstance(project.get("sources"), list)
    h = hashlib.sha256()
    n = 0
    if workspace:
        h.update(b"project.json:sources\0" + json.dumps(project["sources"], sort_keys=True).encode() + b"\n")
        n += 1
        base = os.path.dirname(os.path.abspath(path))
        for src in project["sources"]:
            lp = src.get("local_path") if isinstance(src, dict) else None
            if lp:
                full = os.path.join(base, lp)
                sub = fingerprint(full) if os.path.exists(full) else {"sha256": "missing", "files": 0}
                h.update(f"{src.get('id')}:{lp}\0{sub['sha256']}\n".encode())
                n += sub["files"]
    for dirpath, dirnames, filenames in os.walk(path):
        top = os.path.abspath(dirpath) == os.path.abspath(path)
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not (
            workspace and top and d in WORKSPACE_SKIP_DIRS))
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            if os.path.islink(full) or not os.path.isfile(full) or os.path.abspath(full) in exclude:
                continue
            if workspace and top and fn in WORKSPACE_SKIP:
                continue
            rel = os.path.relpath(full, path).replace(os.sep, "/")
            h.update(rel.encode() + b"\0" + sha256_file(full).encode() + b"\n")
            n += 1
    return {"kind": "workspace" if workspace else "folder", "sha256": h.hexdigest(), "files": n}


def normalise(obj, roots, out_dir=None):
    """Drop volatile keys, replace absolute input/output paths with placeholders, recursively. A path the
    tool wrote relative to its output file is resolved against out_dir first."""
    if isinstance(obj, dict):
        res = {}
        for k, v in sorted(obj.items()):
            if k in VOLATILE_KEYS:
                continue
            if k in RELATIVE_PATH_KEYS and isinstance(v, str) and out_dir and not os.path.isabs(v):
                v = os.path.normpath(os.path.join(out_dir, v))
            res[k] = normalise(v, roots, out_dir)
        return res
    if isinstance(obj, list):
        return [normalise(v, roots, out_dir) for v in obj]
    if isinstance(obj, str):
        for real, ph in roots:
            if real and real in obj:
                obj = obj.replace(real, ph)
        return obj
    return obj


TEXT_VOLATILE = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?|"
                           r"\b\d+(\.\d+)?\s?(ms|s|seconds)\b")


def output_digest(path, roots):
    # longest paths first, so the result does not depend on the order the roots were listed in
    # (the output's own path must not turn into "<cwd>/x.json" on one run and "<out>" on another)
    roots = sorted({(os.path.normpath(r), ph) for r, ph in roots if r}, key=lambda x: -len(x[0]))
    with open(path, "rb") as f:
        data = f.read()
    if path.endswith(".json"):
        try:
            obj = normalise(json.loads(data.decode("utf-8")), roots, os.path.dirname(os.path.abspath(path)))
            return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest(), obj
        except ValueError:
            pass
    text = data.decode("utf-8", "replace")
    for real, ph in roots:
        if real:
            text = text.replace(real, ph)
    text = TEXT_VOLATILE.sub("<volatile>", text)
    return hashlib.sha256(text.encode()).hexdigest(), None


def _versions(script):
    out = {"python": platform.python_version(), "normalisation": NORMALISATION}
    try:
        with open(os.path.join(SCRIPTS, script), encoding="utf-8") as f:
            m = re.search(r'^TOOL_VERSION = "([^"]+)"', f.read(), re.M)
        out["tool"] = m.group(1) if m else None
        with open(os.path.join(SCRIPTS, "intel_common.py"), encoding="utf-8") as f:
            out["extractor"] = re.search(r'^EXTRACTOR_VERSION = "([^"]+)"', f.read(), re.M).group(1)
        out["script_sha256"] = sha256_file(os.path.join(SCRIPTS, script))
    except (OSError, AttributeError):
        pass
    return out


def split_command(cmd):
    """(script, args, outputs [(index, path)], inputs [paths]) of a command line."""
    if not cmd:
        raise ValueError("no command after --")
    script = os.path.basename(cmd[0])
    if script not in ALLOWED:
        raise ValueError(f"{script} is not an analysis script repro.py runs (allowed: {', '.join(sorted(ALLOWED))})")
    args = list(cmd[1:])
    outs, ins, skip = [], [], set()
    for i, a in enumerate(args):
        flag, eq, val = a.partition("=")
        if flag in ALLOWED[script]:
            if eq:
                outs.append((i, val))
            elif i + 1 < len(args):
                outs.append((i + 1, args[i + 1]))
                skip.add(i + 1)
    if "--write" in args and script in WRITE_OUTPUTS:
        how, files = WRITE_OUTPUTS[script]
        ws = None
        if how == "--mixer" and "--mixer" in args and args.index("--mixer") + 1 < len(args):
            ws = args[args.index("--mixer") + 1]
        elif how == "positional":
            ws = next((a for a in args if not a.startswith("-") and os.path.isdir(a)), None)
        if ws:
            outs += [(-1, os.path.join(ws, f)) for f in files]
    for i, a in enumerate(args):
        if i in skip or a.startswith("-"):
            continue
        for part in re.split(r"[=:]", a) if not os.path.exists(a) else [a]:
            if part and os.path.exists(part) and os.path.abspath(part) not in [os.path.abspath(o) for _, o in outs]:
                ins.append(part)
    return script, args, outs, sorted(set(ins))


def _expand_outputs(script, path):
    sufs = OUT_SUFFIXES.get(script)
    return [path + s for s in sufs] if sufs else [path]


def run_entry(manifest, cmd):
    script, args, outs, ins = split_command(cmd)
    mdir = os.path.dirname(os.path.abspath(manifest))
    cwd = os.getcwd()
    proc = subprocess.run([sys.executable, os.path.join(SCRIPTS, script)] + args, capture_output=True, text=True)
    roots = [(os.path.abspath(p), f"<input{i + 1}>") for i, p in enumerate(ins)] + [(cwd, "<cwd>")]
    outputs = []
    for _, o in outs:
        for f in _expand_outputs(script, o):
            if os.path.exists(f):
                outputs.append({"path": f, "sha256": output_digest(f, roots + [(os.path.abspath(f), "<out>")])[0]})
    if not outputs:
        sys.stdout.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        print(f"not recorded: {script} exited {proc.returncode} and wrote none of its outputs")
        return proc.returncode or 1
    entry = {"id": None, "script": script, "args": args, "cwd": os.path.relpath(cwd, mdir).replace(os.sep, "/"),
             "exit_code": proc.returncode,
             "inputs": [dict(path=p, **fingerprint(p, [o["path"] for o in outputs])) for p in ins],
             "outputs": outputs, "versions": _versions(script),
             "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    data = load_json(manifest) if os.path.exists(manifest) else {"tool": "repro.py", "version": TOOL_VERSION,
                                                                  "entries": []}
    # a re-recording of the same command replaces the older entry and keeps its id; ids are never reused
    key = (script, args, entry["cwd"])
    old = next((e for e in data["entries"] if (e["script"], e["args"], e["cwd"]) == key), None)
    if old is not None:
        entry["id"] = old["id"]
        data["entries"] = [entry if e is old else e for e in data["entries"]]
    else:
        used = [int(e["id"][1:]) for e in data["entries"] if re.match(r"^R\d+$", e.get("id", ""))]
        entry["id"] = f"R{max(used + [data.get('last_id', 0)]) + 1:03d}"
        data["entries"].append(entry)
    data["last_id"] = max(int(e["id"][1:]) for e in data["entries"])
    os.makedirs(mdir, exist_ok=True)
    with open(manifest, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
        f.write("\n")
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    print(f"recorded {entry['id']}: {script}, {len(ins)} input(s), {len(outputs)} output(s), exit {proc.returncode}")
    return proc.returncode


def _json_diff(a, b, path="$", out=None, limit=8):
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append(f"{path}.{k}: {'only in rerun' if k not in a else 'only in recorded'}")
            elif a[k] != b[k]:
                _json_diff(a[k], b[k], f"{path}.{k}", out, limit)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f"{path}: {len(a)} item(s) recorded, {len(b)} in rerun")
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                _json_diff(x, y, f"{path}[{i}]", out, limit)
    elif a != b:
        out.append(f"{path}: {json.dumps(a)[:60]} -> {json.dumps(b)[:60]}")
    return out


def check_entry(manifest, e):
    mdir = os.path.dirname(os.path.abspath(manifest))
    cwd = os.path.normpath(os.path.join(mdir, e["cwd"]))
    res = {"id": e["id"], "script": e["script"]}
    for inp in e["inputs"]:
        p = os.path.join(cwd, inp["path"])
        if not os.path.exists(p):
            return dict(res, status="missing", detail=f"input {inp['path']} no longer exists")
        fp = fingerprint(p, [os.path.join(cwd, o["path"]) for o in e["outputs"]])
        if fp["sha256"] != inp["sha256"]:
            return dict(res, status="input-changed", detail=f"{inp['path']}: {inp['files']} -> {fp['files']} file(s), "
                                                            "content differs")
    now = _versions(e["script"])
    if e["versions"].get("normalisation", 1) != NORMALISATION:
        return dict(res, status="tool-changed", detail=f"recorded with repro.py normalisation "
                                                        f"{e['versions'].get('normalisation', 1)}, now {NORMALISATION}")
    for k in ("tool", "extractor", "script_sha256"):
        if e["versions"].get(k) != now.get(k):
            return dict(res, status="tool-changed", detail=f"{k}: {e['versions'].get(k)} -> {now.get(k)}")
    tmp = tempfile.mkdtemp(prefix="fm-repro-")
    try:
        args = list(e["args"])
        script, _, outs, ins = split_command([e["script"]] + args) if os.getcwd() == cwd else (None, None, None, None)
        if outs is None:
            prev = os.getcwd()
            os.chdir(cwd)
            try:
                script, _, outs, ins = split_command([e["script"]] + args)
            finally:
                os.chdir(prev)
        redirected = {}
        run_cwd = cwd
        if any(i == -1 for i, _ in outs):
            # fixed-path outputs: re-run in a copy of the workspace (sources linked, not copied)
            run_cwd = os.path.join(tmp, "ws")
            os.makedirs(run_cwd)
            for name in os.listdir(cwd):
                src = os.path.join(cwd, name)
                ws_dirs = {os.path.normpath(o).split(os.sep)[0] for i, o in outs if i == -1}
                if name in ws_dirs:
                    shutil.copytree(src, os.path.join(run_cwd, name), symlinks=True,
                                    ignore=shutil.ignore_patterns("checkpoints", "test-runs", "cache"))
                else:
                    try:
                        os.symlink(src, os.path.join(run_cwd, name), target_is_directory=os.path.isdir(src))
                    except (OSError, NotImplementedError):  # Windows without symlink rights: copy instead
                        (shutil.copytree if os.path.isdir(src) else shutil.copy2)(src, os.path.join(run_cwd, name))
            for i, o in outs:
                if i == -1:
                    redirected[o] = os.path.join(run_cwd, o)
        for i, o in outs:
            if i == -1:
                continue
            new = os.path.join(tmp, f"out{i}", os.path.basename(o))
            os.makedirs(os.path.dirname(new), exist_ok=True)
            flag, eq, _ = args[i].partition("=")
            args[i] = f"{flag}={new}" if eq and args[i].startswith(flag + "=") else new
            redirected[o] = new
        proc = subprocess.run([sys.executable, os.path.join(SCRIPTS, e["script"])] + args, cwd=run_cwd,
                              capture_output=True, text=True)
        # placeholders hold no path, so no root can rewrite inside another's placeholder
        roots = [(os.path.abspath(os.path.join(cwd, p)), f"<input{i + 1}>") for i, p in enumerate(ins)] + \
                [(os.path.abspath(os.path.join(run_cwd, p)), f"<input{i + 1}>") for i, p in enumerate(ins)] + \
                [(run_cwd, "<cwd>"), (cwd, "<cwd>")]
        diffs, compared = [], 0
        for rec in e["outputs"]:
            base = next((o for o in redirected if rec["path"].startswith(o)), None)
            if base is None:
                continue
            new = redirected[base] + rec["path"][len(base):]
            if not os.path.exists(new):
                diffs.append(f"{rec['path']}: not written by the rerun")
                continue
            compared += 1
            digest, obj = output_digest(new, roots + [(new, "<out>")])
            if digest != rec["sha256"]:
                old = os.path.join(cwd, rec["path"])
                detail = ""
                if obj is not None and os.path.exists(old):
                    _, old_obj = output_digest(old, roots + [(os.path.abspath(old), "<out>")])
                    if old_obj is not None:
                        detail = "; ".join(_json_diff(old_obj, obj)) or "same content, different normalised hash"
                diffs.append(f"{rec['path']}: {detail or 'content differs'}")
        if proc.returncode != e["exit_code"]:
            diffs.append(f"exit code {e['exit_code']} -> {proc.returncode}")
        if diffs:
            return dict(res, status="differs", detail=" | ".join(diffs), compared=compared)
        if not compared:
            return dict(res, status="not-compared", detail="the entry records no outputs")
        return dict(res, status="identical", compared=compared)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    cmd = []
    if "--" in argv:
        i = argv.index("--")
        argv, cmd = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(description="Record and re-check how analysis reports were made.")
    ap.add_argument("action", choices=("run", "check", "show"))
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--only")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if args.action == "run":
        try:
            return run_entry(args.manifest, cmd)
        except ValueError as e:
            print(f"error: {e}")
            return 2
    try:
        data = load_json(args.manifest)
    except (OSError, ValueError) as e:
        print(f"error: {e}")
        return 2
    if args.action == "show":
        for ent in data["entries"]:
            print(f"{ent['id']} {ent['script']} {' '.join(ent['args'])}  (cwd {ent['cwd']}, "
                  f"{len(ent['inputs'])} input(s), {len(ent['outputs'])} output(s), tool {ent['versions'].get('tool')})")
        return 0
    results = [check_entry(args.manifest, e) for e in data["entries"] if not args.only or e["id"] == args.only]
    if args.json:
        print(json.dumps(results, indent=1))
    else:
        for r in results:
            print(f"{r['status']:13} {r['id']} {r['script']}" + (f"  {r['detail']}" if r.get("detail") else ""))
    counts = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    if not args.json:
        print(", ".join(f"{v} {k}" for k, v in sorted(counts.items())) or "no entries")
    return 1 if counts.get("differs") else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Change plans, patches, approval-gated apply, rollback and change history (Feature Mixer 3.0).

Usage:
    python3 patches.py new      --mixer mixer/ --target app --id P01 --title "Threaded comments" [--unit IU001]
    python3 patches.py stage    --mixer mixer/ --id P01 --path src/comments.py --from draft/comments.py \
                                --reason "..." --features U06 [--risk "..."]
    python3 patches.py stage    --mixer mixer/ --id P01 --path old.py --delete --reason "..." --features U06
    python3 patches.py build    --mixer mixer/ --id P01      (base fingerprints, unified diff, impact)
    python3 patches.py validate --mixer mixer/ --id P01      (independent checks of the plan)
    python3 patches.py scope    --mixer mixer/ --id P01 [--rollback]   (the exact approval to ask for)
    python3 patches.py apply    --mixer mixer/ --id P01 --approval A07
    python3 patches.py rollback --mixer mixer/ --id P01 --approval A08
    python3 patches.py status   --mixer mixer/ [--id P01]
    python3 patches.py history  --mixer mixer/ [--verify]

A patch lives in mixer/patches/<id>/: plan.json (every change with its reason, the features it serves
and the regressions it risks), proposed/ (the new content of each added or modified file), patch.diff,
and after apply backup/ (the original bytes) and applied.json (every file changed, with fingerprints
before and after).

Rules the script enforces:
  - nothing outside the plan is written: a file in proposed/ that the plan does not list is an error,
    and apply writes exactly the listed paths
  - paths stay inside the target folder (no absolute paths, no "..", no symbolic links, never mixer/,
    never a source folder: sources stay untouched)
  - apply needs an approval for action apply-patch whose command is
    ["patches.py", "apply", <id>, <patch fingerprint>]: a plan edited after approval no longer matches
  - files must still be what the plan was built against (base fingerprints); drift is refused
  - originals are backed up before anything is written; if writing fails part-way, everything already
    written is restored and the patch is marked failed-rolled-back
  - rollback needs its own approval, refuses when files changed after apply, and checks that every
    restored file matches its original fingerprint
  - every event is appended to patches/history.jsonl, each entry hash-chained to the previous one
  - 3.3 (format 6 workspaces): every patch belongs to a unit of the approved implementation plan
    (--unit IU001), and may only create, modify or remove the files that unit lists; a plan changed after
    its approval stops every patch until the user approves it again

Validation (independent of whoever wrote the plan): paths, drift, unlisted files, reasons and feature ids,
syntax of proposed Python / JSON / TOML files, secrets in proposed content, deleted files that other
files import, and the files and tests that import a changed file (the regression surface).

Exit codes: 0 ok, 1 refused or validation failed, 2 bad input. Standard library only, no network.
"""

import argparse
import difflib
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
import index_repo  # noqa: E402
from intel_common import parse_python  # noqa: E402
from mixerlib import find_secrets, load_json  # noqa: E402

ACTIONS = ("add", "modify", "delete")
ID = re.compile(r"^P\d{2,}$")


class Refused(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha_file(path):
    with open(path, "rb") as f:
        return sha_bytes(f.read())


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def project_root(mixer_dir):
    return os.path.dirname(os.path.realpath(mixer_dir.rstrip("/\\")))


def pdir(mixer_dir, pid):
    if not ID.match(pid or ""):
        raise Refused(f"patch id must look like P01, got {pid!r}")
    return os.path.join(mixer_dir, "patches", pid)


def load_plan(mixer_dir, pid):
    p = os.path.join(pdir(mixer_dir, pid), "plan.json")
    if not os.path.exists(p):
        raise Refused(f"no patch {pid} (run patches.py new)")
    return load_json(p)


def save_plan(mixer_dir, plan):
    p = os.path.join(pdir(mixer_dir, plan["id"]), "plan.json")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(plan, f, indent=1)
        f.write("\n")
    os.replace(tmp, p)


def target_dir(mixer_dir, plan):
    return os.path.realpath(os.path.join(project_root(mixer_dir), plan["target"]))


# ---------------------------------------------------------------------------------------------
# history (hash chained)
# ---------------------------------------------------------------------------------------------

def history_path(mixer_dir):
    return os.path.join(mixer_dir, "patches", "history.jsonl")


def read_history(mixer_dir):
    p = history_path(mixer_dir)
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def append_history(mixer_dir, entry):
    rows = read_history(mixer_dir)
    entry = dict(entry, seq=len(rows) + 1, at=now(), prev=rows[-1]["hash"] if rows else None)
    entry["hash"] = sha_bytes(canonical({k: v for k, v in entry.items() if k != "hash"}))
    os.makedirs(os.path.dirname(history_path(mixer_dir)), exist_ok=True)
    with open(history_path(mixer_dir), "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry


def check_history(mixer_dir):
    prev = None
    for i, e in enumerate(read_history(mixer_dir), 1):
        if e.get("seq") != i or e.get("prev") != prev:
            return False, f"entry {i} is out of order or its chain link is wrong"
        if sha_bytes(canonical({k: v for k, v in e.items() if k != "hash"})) != e.get("hash"):
            return False, f"entry {i} was edited (hash mismatch)"
        prev = e["hash"]
    return True, "intact"


# ---------------------------------------------------------------------------------------------
# paths
# ---------------------------------------------------------------------------------------------

def _forbidden_roots(mixer_dir):
    roots = [os.path.realpath(mixer_dir)]
    pj = os.path.join(mixer_dir, "project.json")
    if os.path.exists(pj):
        for s in load_json(pj).get("sources", []):
            loc = s.get("local_path")
            if loc:
                roots.append(os.path.realpath(os.path.join(project_root(mixer_dir), loc)))
    return roots


def safe_target_path(mixer_dir, plan, rel):
    """Absolute path for rel inside the target; refuse anything that escapes or touches sources / mixer."""
    if not rel or os.path.isabs(rel) or re.match(r"^[A-Za-z]:", rel):
        raise Refused(f"{rel!r}: must be a relative path inside the target")
    parts = rel.replace("\\", "/").split("/")
    if ".." in parts or ".git" in parts or "" in parts:
        raise Refused(f"{rel}: '..', '.git' and empty parts are not allowed")
    base = target_dir(mixer_dir, plan)
    cur = base
    for part in parts:
        cur = os.path.join(cur, part)
        if os.path.islink(cur):
            raise Refused(f"{rel}: goes through a symbolic link")
    full = os.path.join(base, *parts)
    real = os.path.realpath(full)
    if not (real.startswith(base + os.sep)):
        raise Refused(f"{rel}: resolves outside the target")
    for root in _forbidden_roots(mixer_dir):
        if real == root or real.startswith(root + os.sep):
            raise Refused(f"{rel}: is inside {os.path.relpath(root, project_root(mixer_dir))}, which a patch may "
                          "never change (mixer/ or a source)")
    return full


# ---------------------------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------------------------

def _workspace_format(mixer_dir):
    try:
        return load_json(os.path.join(mixer_dir, "project.json")).get("format", 2)
    except (OSError, ValueError):
        return 2


def _project_or_empty(mixer_dir):
    try:
        return load_json(os.path.join(mixer_dir, "project.json"))
    except (OSError, ValueError):
        return {}


def _plan_path(x):
    x = str(x).replace("\\", "/")
    while x.startswith("./"):
        x = x[2:]
    return x


def unit_problems(mixer_dir, plan):
    """Why this patch is outside the approved implementation plan (3.3), or []."""
    unit = plan.get("unit")
    if not unit:
        if _workspace_format(mixer_dir) >= 6 and approvals.plan_required(_project_or_empty(mixer_dir)):
            return ["the patch belongs to no unit of the implementation plan: create it with --unit IU###"]
        return []
    ip = os.path.join(mixer_dir, approvals.PLAN_FILE)
    if not os.path.exists(ip):
        return [f"unit {unit}: there is no {approvals.PLAN_FILE}"]
    project = load_json(os.path.join(mixer_dir, "project.json"))
    plan_ok, plan_why = approvals.plan_approval_status(project, approvals.plan_fingerprint(mixer_dir), mixer_dir)
    if not plan_ok:
        return ["the implementation plan is not approved, or changed after its approval: show it to the user and "
                "record their yes (approvals.py approve-plan)" + (f" ({plan_why})" if plan_why else "")]
    u = next((x for x in load_json(ip).get("units", []) if x.get("id") == unit), None)
    if u is None:
        return [f"unit {unit} is not in the implementation plan"]
    files = u.get("files") or {}
    allowed = {"add": files.get("create", []), "modify": files.get("modify", []), "delete": files.get("remove", [])}
    word = {"add": "create", "modify": "modify", "delete": "remove"}
    out = []
    for c in plan.get("changes", []):
        shown = _shown(plan, c["path"])
        # Plan files are relative to the target folder (templates/implementation-plan.json); a path written
        # with the target in front (app/x.py) is accepted too.
        listed = [_plan_path(x) for x in allowed.get(c["action"], [])]
        ok = any(p == a or (a.endswith("/") and p.startswith(a)) for p in (_plan_path(c["path"]), shown)
                 for a in listed)
        if not ok:
            out.append(f"{shown}: unit {unit} does not list it under '{word.get(c['action'], c['action'])}' "
                       "(change the plan and have it approved again, or use the unit that does)")
        extra = [f for f in c.get("features", []) if u.get("features") and f not in u["features"]]
        if extra:
            out.append(f"{shown}: features {', '.join(extra)} are not part of unit {unit}")
    return out


def cmd_new(mixer_dir, pid, target, title, unit=None):
    d = pdir(mixer_dir, pid)
    if os.path.exists(d):
        raise Refused(f"patch {pid} exists")
    if unit or _workspace_format(mixer_dir) >= 6:
        why = unit_problems(mixer_dir, {"id": pid, "unit": unit, "target": target, "changes": []})
        if why:
            raise Refused(why[0])
    tdir = os.path.realpath(os.path.join(project_root(mixer_dir), target))
    if not os.path.isdir(tdir):
        raise Refused(f"target {target!r} is not a folder")
    for root in _forbidden_roots(mixer_dir):
        if tdir == root or tdir.startswith(root + os.sep) or root.startswith(tdir + os.sep) and \
                root != os.path.realpath(mixer_dir):
            raise Refused(f"target {target!r} overlaps {os.path.relpath(root, project_root(mixer_dir))}; build in a "
                          "separate folder")
    os.makedirs(os.path.join(d, "proposed"))
    plan = {"id": pid, "title": title, "target": os.path.relpath(tdir, project_root(mixer_dir)).replace("\\", "/"),
            "status": "draft", "created_at": now(), "changes": []}
    if unit:
        plan["unit"] = unit
    save_plan(mixer_dir, plan)
    append_history(mixer_dir, {"patch": pid, "event": "created", "title": title})
    return plan


def _shown(plan, rel):
    """A changed file as the user sees it: from the project folder, target prefix included."""
    return f"{plan['target'].rstrip('/')}/{rel}" if plan.get("target") not in (None, "", ".") else rel


def cmd_stage(mixer_dir, pid, rel, src=None, delete=False, reason="", features=(), risks=()):
    plan = load_plan(mixer_dir, pid)
    first = rel.replace("\\", "/").split("/")[0]
    if first == os.path.basename(plan["target"].rstrip("/")) and not os.path.isdir(
            os.path.join(target_dir(mixer_dir, plan), first)):
        # found by the 3.2 end-to-end run: --path app/x.py with --target app writes app/app/x.py
        print(f"note: --path is relative to the target {plan['target']}/; {rel} will be written to "
              f"{_shown(plan, rel)}. Pass the path without the leading {first}/ if that is not meant.")
    if plan["status"] in ("applied",):
        raise Refused(f"{pid} is applied; roll it back or start a new patch")
    full = safe_target_path(mixer_dir, plan, rel)
    if delete:
        if not os.path.isfile(full):
            raise Refused(f"{rel}: cannot delete a file that does not exist")
        action = "delete"
    else:
        if not src or not os.path.isfile(src):
            raise Refused("--from must name the file holding the new content")
        dest = os.path.join(pdir(mixer_dir, pid), "proposed", *rel.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(src, dest)
        action = "modify" if os.path.exists(full) else "add"
    entry = {"path": rel, "action": action, "reason": reason, "features": list(features),
             "regression_risks": list(risks)}
    plan["changes"] = [c for c in plan["changes"] if c["path"] != rel] + [entry]
    plan["status"] = "draft"
    save_plan(mixer_dir, plan)
    return entry


def _proposed_files(mixer_dir, pid):
    base = os.path.join(pdir(mixer_dir, pid), "proposed")
    out = []
    for here, _dirs, names in os.walk(base):
        for n in names:
            out.append(os.path.relpath(os.path.join(here, n), base).replace("\\", "/"))
    return sorted(out)


def _fingerprint(mixer_dir, plan):
    body = {"id": plan["id"], "target": plan["target"],
            "changes": sorted(({k: c.get(k) for k in ("path", "action", "reason", "features")} for c in
                               plan["changes"]), key=lambda c: c["path"]),
            "base": plan.get("base", {}), "proposed": plan.get("proposed", {})}
    if plan.get("unit"):  # 3.3; left out when absent so older patches keep their fingerprints
        body["unit"] = plan["unit"]
    return sha_bytes(canonical(body))


def impact(mixer_dir, plan):
    """Files (and tests) in the target that import a changed file: the regression surface."""
    tdir = target_dir(mixer_dir, plan)
    idx = index_repo.build(tdir, max_files=50000)
    importers = {}
    for f in idx["files"]:
        for imp in f.get("imports", []):
            importers.setdefault(imp, set()).add(f["path"])
    out = []
    for c in plan["changes"]:
        users = sorted(importers.get(c["path"], ()))
        tests = [u for u in users if re.search(r"(^|/)(tests?|__tests__|spec)/|test_|_test\.|\.test\.|\.spec\.", u)]
        out.append({"path": c["path"], "action": c["action"], "imported_by": users, "tests": tests})
    return out


def cmd_build(mixer_dir, pid):
    plan = load_plan(mixer_dir, pid)
    if not plan["changes"]:
        raise Refused(f"{pid} has no changes")
    base, proposed, diffs = {}, {}, []
    for c in plan["changes"]:
        full = safe_target_path(mixer_dir, plan, c["path"])
        old = b""
        if c["action"] in ("modify", "delete"):
            if not os.path.isfile(full):
                raise Refused(f"{c['path']}: {c['action']} needs an existing file")
            with open(full, "rb") as f:
                old = f.read()
            base[c["path"]] = sha_bytes(old)
        else:
            if os.path.exists(full):
                raise Refused(f"{c['path']}: exists already; stage it again so it becomes a modify")
            base[c["path"]] = None
        new = b""
        if c["action"] != "delete":
            pf = os.path.join(pdir(mixer_dir, pid), "proposed", *c["path"].split("/"))
            if not os.path.isfile(pf):
                raise Refused(f"{c['path']}: no proposed content in proposed/")
            with open(pf, "rb") as f:
                new = f.read()
            proposed[c["path"]] = sha_bytes(new)
        a = old.decode("utf-8", "replace").splitlines(keepends=True)
        b = new.decode("utf-8", "replace").splitlines(keepends=True)
        diffs += difflib.unified_diff(a, b, fromfile="/dev/null" if c["action"] == "add" else f"a/{c['path']}",
                                      tofile="/dev/null" if c["action"] == "delete" else f"b/{c['path']}")
    plan["base"], plan["proposed"] = base, proposed
    with open(os.path.join(pdir(mixer_dir, pid), "patch.diff"), "w", encoding="utf-8") as f:
        f.writelines(x if x.endswith("\n") else x + "\n" for x in diffs)
    plan["impact"] = impact(mixer_dir, plan)
    plan["patch_sha256"] = _fingerprint(mixer_dir, plan)
    plan["status"] = "built"
    plan["built_at"] = now()
    plan.pop("validation", None)
    save_plan(mixer_dir, plan)
    append_history(mixer_dir, {"patch": pid, "event": "built", "patch_sha256": plan["patch_sha256"],
                               "files": [c["path"] for c in plan["changes"]]})
    return plan


def _syntax(path, data):
    low = path.lower()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    try:
        if low.endswith(".py"):
            parse_python(text, path)
        elif low.endswith(".json"):
            json.loads(text)
        elif low.endswith(".toml"):
            try:
                import tomllib  # novermin
                tomllib.loads(text)
            except ImportError:
                return None
    except SyntaxError as e:
        return f"{path}:{e.lineno}: {e.msg}"
    except ValueError as e:
        return f"{path}: {e}"
    return None


def validate(mixer_dir, pid):
    plan = load_plan(mixer_dir, pid)
    errors, warnings = [], []
    if plan["status"] not in ("built", "validated"):
        errors.append(f"status is {plan['status']}: run patches.py build first")
        return errors, warnings, plan
    if _fingerprint(mixer_dir, plan) != plan.get("patch_sha256"):
        errors.append("the plan changed after it was built; build again")
    listed = {c["path"] for c in plan["changes"] if c["action"] != "delete"}
    for extra in sorted(set(_proposed_files(mixer_dir, pid)) - listed):
        errors.append(f"proposed/{extra} is not in the plan: every changed file must be listed with a reason")
    known = set()
    mp = os.path.join(mixer_dir, "merge-plan.json")
    if os.path.exists(mp):
        for u in load_json(mp).get("unified_features", []):
            known.add(u["id"])
            known.update(u.get("menu_ids", []))
            tests = u.get("tests", [])
            if not tests:
                known.add("untested:" + u["id"])
    for c in plan["changes"]:
        try:
            full = safe_target_path(mixer_dir, plan, c["path"])
        except Refused as e:
            errors.append(str(e))
            continue
        if c["action"] not in ACTIONS:
            errors.append(f"{c['path']}: action must be add, modify or delete")
        if not (c.get("reason") or "").strip():
            errors.append(f"{c['path']}: no reason given")
        if not c.get("features"):
            errors.append(f"{c['path']}: not linked to any feature (traceability)")
        elif known:
            for f in c["features"]:
                if f not in known:
                    errors.append(f"{c['path']}: feature {f} is not in merge-plan.json")
                elif "untested:" + f in known:
                    warnings.append(f"{c['path']}: feature {f} has no tests in merge-plan.json")
        want = (plan.get("base") or {}).get(c["path"])
        if c["action"] == "add":
            if os.path.exists(full):
                errors.append(f"{c['path']}: now exists (added by someone else since build)")
        elif not os.path.isfile(full):
            errors.append(f"{c['path']}: no longer exists")
        elif sha_file(full) != want:
            errors.append(f"{c['path']}: changed since the patch was built (drift); rebuild")
        if c["action"] != "delete":
            pf = os.path.join(pdir(mixer_dir, pid), "proposed", *c["path"].split("/"))
            if not os.path.isfile(pf):
                errors.append(f"{c['path']}: proposed content missing")
                continue
            with open(pf, "rb") as f:
                data = f.read()
            if sha_bytes(data) != (plan.get("proposed") or {}).get(c["path"]):
                errors.append(f"{c['path']}: proposed content changed after build")
            bad = _syntax(c["path"], data)
            if bad:
                errors.append(f"syntax: {bad}")
            secrets = [x for x in find_secrets(data.decode("utf-8", "replace")) if not x[2]]
            if secrets:
                errors.append(f"{c['path']}: contains what looks like a credential ({secrets[0][0]})")
    errors += unit_problems(mixer_dir, plan)
    for im in plan.get("impact", []):
        if im["action"] == "delete" and im["imported_by"]:
            others = [u for u in im["imported_by"] if u not in {c["path"] for c in plan["changes"]}]
            if others:
                errors.append(f"{im['path']}: deleted but still imported by {', '.join(others[:5])}")
        if im["imported_by"] and not next((c.get("regression_risks") for c in plan["changes"]
                                           if c["path"] == im["path"]), None):
            warnings.append(f"{im['path']}: imported by {len(im['imported_by'])} file(s) "
                            f"({', '.join(im['imported_by'][:3])}); no regression risk recorded")
    plan["validation"] = {"at": now(), "ok": not errors, "errors": errors, "warnings": warnings,
                          "patch_sha256": plan.get("patch_sha256")}
    if not errors and plan["status"] == "built":
        plan["status"] = "validated"
    save_plan(mixer_dir, plan)
    return errors, warnings, plan


def _scope(mixer_dir, plan, verb):
    tdir = target_dir(mixer_dir, plan)
    ident = plan.get("patch_sha256") if verb == "apply" else plan.get("applied_sha256")
    return approvals.make_scope(mixer_dir, tdir, argv=["patches.py", verb, plan["id"], str(ident)])


def scope_command(mixer_dir, pid, rollback=False):
    plan = load_plan(mixer_dir, pid)
    verb = "rollback" if rollback else "apply"
    if verb == "apply" and plan["status"] != "validated":
        raise Refused(f"{pid} is {plan['status']}; validate it first")
    if verb == "rollback" and plan["status"] != "applied":
        raise Refused(f"{pid} is {plan['status']}; only an applied patch can be rolled back")
    ident = plan.get("patch_sha256") if verb == "apply" else plan.get("applied_sha256")
    cmd = json.dumps(["patches.py", verb, pid, str(ident)])
    files = ", ".join(f"{c['action']} {_shown(plan, c['path'])}" for c in plan["changes"])
    return (f"Approval needed to {verb} {pid} ({plan.get('title', '')}) in {plan['target']}/ (paths below are "
            f"where the files are written, from the project folder): {files}.\n"
            f"After the user's yes:\n  python3 approvals.py grant --mixer {mixer_dir} --action apply-patch "
            f"--cwd {plan['target']} --command-json '{cmd}' --granted-by \"<name>\" --user-confirmed --uses 1")


def cmd_apply(mixer_dir, pid, approval):
    errors, _, plan = validate(mixer_dir, pid)
    if errors:
        raise Refused("validation failed: " + "; ".join(errors[:5]))
    try:
        approvals.authorise(mixer_dir, approval, "apply-patch", _scope(mixer_dir, plan, "apply"),
                            cwd=target_dir(mixer_dir, plan), by="patches.py apply")
    except approvals.Refused as e:
        raise Refused(str(e)) from None
    d = pdir(mixer_dir, pid)
    backup = os.path.join(d, "backup")
    if os.path.exists(backup):
        shutil.rmtree(backup)
    os.makedirs(backup)
    record = {"patch": pid, "approval": approval, "applied_at": now(), "files": [], "created_dirs": []}
    done = []
    try:
        for c in plan["changes"]:
            full = safe_target_path(mixer_dir, plan, c["path"])
            before = None
            if c["action"] in ("modify", "delete"):
                with open(full, "rb") as f:
                    data = f.read()
                before = sha_bytes(data)
                bpath = os.path.join(backup, *c["path"].split("/"))
                os.makedirs(os.path.dirname(bpath), exist_ok=True)
                with open(bpath, "wb") as f:
                    f.write(data)
            if c["action"] == "delete":
                os.remove(full)
                after = None
            else:
                parent = os.path.dirname(full)
                missing = []
                p = parent
                while not os.path.isdir(p):
                    missing.append(p)
                    p = os.path.dirname(p)
                for m in reversed(missing):
                    os.mkdir(m)
                    record["created_dirs"].append(os.path.relpath(m, target_dir(mixer_dir, plan)))
                with open(os.path.join(d, "proposed", *c["path"].split("/")), "rb") as f:
                    data = f.read()
                tmp = full + ".fm-tmp"
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, full)
                after = sha_bytes(data)
            done.append(c)
            record["files"].append({"path": c["path"], "action": c["action"], "before_sha256": before,
                                    "after_sha256": after})
    except OSError as e:
        _restore(mixer_dir, plan, record, done)
        plan["status"] = "failed-rolled-back"
        save_plan(mixer_dir, plan)
        append_history(mixer_dir, {"patch": pid, "event": "apply-failed-restored", "error": str(e),
                                   "approval": approval})
        raise Refused(f"writing failed ({e}); every file already written was restored") from None
    with open(os.path.join(d, "applied.json"), "w", encoding="utf-8") as f:
        json.dump(record, f, indent=1)
        f.write("\n")
    plan["status"] = "applied"
    plan["applied_sha256"] = sha_bytes(canonical(record))
    save_plan(mixer_dir, plan)
    append_history(mixer_dir, {"patch": pid, "event": "applied", "approval": approval,
                               "files": [{"path": x["path"], "action": x["action"], "after": x["after_sha256"]}
                                         for x in record["files"]]})
    return record


def _restore(mixer_dir, plan, record, changes):
    tdir = target_dir(mixer_dir, plan)
    backup = os.path.join(pdir(mixer_dir, plan["id"]), "backup")
    for c in reversed(changes):
        full = os.path.join(tdir, *c["path"].split("/"))
        if c["action"] == "add":
            if os.path.exists(full):
                os.remove(full)
        else:
            with open(os.path.join(backup, *c["path"].split("/")), "rb") as f:
                data = f.read()
            tmp = full + ".fm-tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, full)
    for rel in sorted(record.get("created_dirs", []), key=len, reverse=True):
        p = os.path.join(tdir, rel)
        if os.path.isdir(p) and not os.listdir(p):
            os.rmdir(p)


def cmd_rollback(mixer_dir, pid, approval):
    plan = load_plan(mixer_dir, pid)
    if plan["status"] != "applied":
        raise Refused(f"{pid} is {plan['status']}; nothing to roll back")
    d = pdir(mixer_dir, pid)
    record = load_json(os.path.join(d, "applied.json"))
    if sha_bytes(canonical(record)) != plan.get("applied_sha256"):
        raise Refused("applied.json was edited after apply; refusing to restore from it")
    try:
        approvals.authorise(mixer_dir, approval, "apply-patch", _scope(mixer_dir, plan, "rollback"),
                            cwd=target_dir(mixer_dir, plan), by="patches.py rollback")
    except approvals.Refused as e:
        raise Refused(str(e)) from None
    tdir = target_dir(mixer_dir, plan)
    changed = []
    for x in record["files"]:
        full = os.path.join(tdir, *x["path"].split("/"))
        have = sha_file(full) if os.path.isfile(full) else None
        if have != x["after_sha256"]:
            changed.append(x["path"])
    if changed:
        raise Refused("changed after the patch was applied, so a rollback would destroy later work: " +
                      ", ".join(changed))
    backup = os.path.join(d, "backup")
    for x in record["files"]:
        if x["action"] != "add" and sha_file(os.path.join(backup, *x["path"].split("/"))) != x["before_sha256"]:
            raise Refused(f"backup of {x['path']} does not match its recorded fingerprint")
    changes = [{"path": x["path"], "action": x["action"]} for x in record["files"]]
    _restore(mixer_dir, plan, record, changes)
    bad = []
    for x in record["files"]:
        full = os.path.join(tdir, *x["path"].split("/"))
        have = sha_file(full) if os.path.isfile(full) else None
        if have != x["before_sha256"]:
            bad.append(x["path"])
    plan["status"] = "rolled-back" if not bad else "rollback-incomplete"
    plan["rolled_back_at"] = now()
    save_plan(mixer_dir, plan)
    append_history(mixer_dir, {"patch": pid, "event": plan["status"], "approval": approval,
                               "files": [x["path"] for x in record["files"]], "mismatched": bad})
    if bad:
        raise Refused("rollback finished but these files do not match their originals: " + ", ".join(bad))
    return record


def main(argv=None):
    p = argparse.ArgumentParser(description="Change plans, patches, apply and rollback.")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("new", "stage", "build", "validate", "scope", "apply", "rollback", "status", "history"):
        sp = sub.add_parser(name)
        sp.add_argument("--mixer", required=True)
        if name not in ("history", "status"):
            sp.add_argument("--id", required=True)
        if name == "status":
            sp.add_argument("--id")
        if name == "new":
            sp.add_argument("--target", required=True)
            sp.add_argument("--title", default="")
            sp.add_argument("--unit", help="the implementation-plan unit this patch carries out (IU001)")
        if name == "stage":
            sp.add_argument("--path", required=True)
            sp.add_argument("--from", dest="src")
            sp.add_argument("--delete", action="store_true")
            sp.add_argument("--reason", required=True)
            sp.add_argument("--features", required=True, help="comma-separated unified feature ids")
            sp.add_argument("--risk", action="append", default=[])
        if name in ("apply", "rollback"):
            sp.add_argument("--approval", required=True)
        if name == "scope":
            sp.add_argument("--rollback", action="store_true")
        if name == "history":
            sp.add_argument("--verify", action="store_true")
    args = p.parse_args(argv)
    if not os.path.exists(os.path.join(args.mixer, "project.json")):
        print(f"error: {args.mixer}/project.json does not exist")
        return 2
    try:
        if args.cmd == "new":
            plan = cmd_new(args.mixer, args.id, args.target, args.title, args.unit)
            print(f"created {plan['id']} for {plan['target']}")
        elif args.cmd == "stage":
            e = cmd_stage(args.mixer, args.id, args.path, args.src, args.delete, args.reason,
                          [x.strip() for x in args.features.split(",") if x.strip()], args.risk)
            print(f"staged {e['action']} {e['path']}")
        elif args.cmd == "build":
            plan = cmd_build(args.mixer, args.id)
            hit = sum(len(i["imported_by"]) for i in plan["impact"])
            print(f"built {plan['id']}: {len(plan['changes'])} file(s), fingerprint {plan['patch_sha256'][:12]}..., "
                  f"{hit} importing file(s) in the regression surface")
        elif args.cmd == "validate":
            errors, warnings, plan = validate(args.mixer, args.id)
            for w in warnings:
                print("warning: " + w)
            for e in errors:
                print("error: " + e)
            print(f"{plan['id']}: {'valid' if not errors else 'NOT valid'}")
            return 1 if errors else 0
        elif args.cmd == "scope":
            print(scope_command(args.mixer, args.id, args.rollback))
        elif args.cmd == "apply":
            rec = cmd_apply(args.mixer, args.id, args.approval)
            plan = load_plan(args.mixer, args.id)
            print(f"applied {args.id}: " + ", ".join(f"{x['action']} {_shown(plan, x['path'])}" for x in rec["files"]))
        elif args.cmd == "rollback":
            rec = cmd_rollback(args.mixer, args.id, args.approval)
            print(f"rolled back {args.id}: {len(rec['files'])} file(s) restored and checked")
        elif args.cmd == "status":
            base = os.path.join(args.mixer, "patches")
            ids = [args.id] if args.id else sorted(x for x in os.listdir(base) if ID.match(x)) \
                if os.path.isdir(base) else []
            for pid in ids:
                plan = load_plan(args.mixer, pid)
                print(f"{pid} {plan['status']}: {plan.get('title', '')} - " +
                      ", ".join(f"{c['action']} {c['path']}" for c in plan["changes"]))
        elif args.cmd == "history":
            rows = read_history(args.mixer)
            for r in rows:
                print(f"{r['seq']:>3} {r['at']} {r['patch']} {r['event']}")
            if args.verify:
                ok, why = check_history(args.mixer)
                print(f"history {why}")
                return 0 if ok else 1
        return 0
    except Refused as e:
        print(f"refused: {e}")
        return 1
    except (OSError, ValueError, KeyError) as e:
        print(f"error: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())

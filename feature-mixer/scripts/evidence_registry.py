#!/usr/bin/env python3
"""Evidence registry: technical claims, the evidence behind each, and a status computed from that evidence.

Usage:
    python3 evidence_registry.py add    --mixer mixer/ --statement "..." --type existence --subject U01
            [--code ROOT:PATH:START[-END][:SYMBOL]]... [--doc ROOT:PATH:LINE]... [--exec RUN_ID:TEST]...
            [--infer "reason"]... [--refutes-code ...] [--refutes-doc ...] [--confidence high|medium|low]
    python3 evidence_registry.py add    --mixer mixer/ --json claims.json        (a list of claims)
    python3 evidence_registry.py import --mixer mixer/      (from source.json, intel.json, test-verification.json)
    python3 evidence_registry.py verify --mixer mixer/ [--write] [--strict] [--json]
    python3 evidence_registry.py refresh --mixer mixer/ --id C0003 --confirmed   (re-capture after re-checking)

Claims live in mixer/evidence/claims.json. ROOT is a folder relative to the folder holding mixer/ (use .
for that folder itself). Each evidence item is one of:

  source-code    a file, line range and optionally a symbol, captured with the file's SHA-256
  documentation  a file (README, API spec, help page) and line
  execution      a test in a run recorded by run_tests.py (run id + test name)
  inference      a stated reason; never more than INFERRED

and either supports or refutes the claim. `add` refuses evidence that does not exist: a missing file,
a line beyond the end of the file, a symbol that is not in the line range, a path outside ROOT or
through a symbolic link, or a run / test that is not recorded. Nothing can be registered that the
repository does not show.

Status, recomputed by `verify` (never written by hand):

  CONFLICTING         valid evidence both supports and refutes the claim
  OUTDATED            evidence no longer matches the repository (file changed since capture, file gone,
                      or a test run that is no longer the verified one) and no valid strong evidence remains
  VERIFIED            behaviour / compatibility claims: a valid, passing execution item;
                      other claims: a valid source-code item whose symbol is in the line range, or a
                      passing execution item
  PARTIALLY_VERIFIED  some valid evidence, short of VERIFIED (code without a symbol check, or code for a
                      behaviour claim that has not been executed)
  INFERRED            only inference items
  UNVERIFIED          only documentation, or no valid evidence (refuted-only claims are flagged refuted)

Exit codes: 0 ok, 1 refused (add) or --strict found CONFLICTING / OUTDATED claims, 2 bad input.
Standard library only, Python 3.8+, no network.
"""

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from mixerlib import load_json  # noqa: E402

STATUSES = ("VERIFIED", "PARTIALLY_VERIFIED", "INFERRED", "UNVERIFIED", "CONFLICTING", "OUTDATED")
CLAIM_TYPES = ("existence", "structure", "behaviour", "compatibility", "absence", "security", "other")
BEHAVIOURAL = ("behaviour", "compatibility")
KINDS = ("source-code", "documentation", "execution", "inference")


class Refused(Exception):
    pass


def project_root(mixer_dir):
    return os.path.dirname(os.path.abspath(mixer_dir.rstrip("/\\")))


def registry_path(mixer_dir):
    return os.path.join(mixer_dir, "evidence", "claims.json")


def load(mixer_dir):
    p = registry_path(mixer_dir)
    if not os.path.exists(p):
        return {"format": 1, "claims": []}
    return load_json(p)


def save(mixer_dir, reg):
    p = registry_path(mixer_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, indent=1)
        f.write("\n")
    os.replace(tmp, p)


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_file(mixer_dir, root, path):
    """Absolute path of root/path if it is a regular file inside root reached without symbolic links."""
    base = os.path.realpath(os.path.join(project_root(mixer_dir), root or "."))
    if os.path.isabs(path) or ".." in path.replace("\\", "/").split("/"):
        raise Refused(f"{path}: must be a relative path inside {root}")
    full = os.path.join(base, path)
    cur = base
    for part in path.replace("\\", "/").split("/"):
        cur = os.path.join(cur, part)
        if os.path.islink(cur):
            raise Refused(f"{path}: goes through a symbolic link")
    real = os.path.realpath(full)
    if not (real == base or real.startswith(base + os.sep)):
        raise Refused(f"{path}: resolves outside {root}")
    if not os.path.isfile(real):
        raise Refused(f"{root}/{path}: no such file")
    return real


def _lines(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read().split("\n")


def _route_literal(root, rel_root, r):
    """The route's path as the code writes it in the cited lines: the longest quoted tail of the full path (the
    router prefix is often elsewhere). Found by the 3.3 Express run: inline handlers left 36 claims location-only."""
    try:
        with open(os.path.join(root, rel_root, r["path_file"]), encoding="utf-8", errors="replace") as f:
            text = "\n".join(f.read().split("\n")[r["line"] - 1:(r.get("end_line") or r["line"])])
    except OSError:
        return None
    segs = [x for x in (r.get("path") or "").split("/") if x]
    if not segs:
        return next((q + "/" + q for q in ("'", '"', "`") if q + "/" + q in text), None)
    for k in range(len(segs)):
        tail = "/" + "/".join(segs[k:])
        for q in ("'", '"', "`"):
            if q + tail + q in text or q + tail.lstrip("/") + q in text:
                return q + (tail if q + tail + q in text else tail.lstrip("/")) + q
    return None


def check_location(mixer_dir, item):
    """(state, reason) for a source-code / documentation item: valid, stale, invalid."""
    try:
        full = _safe_file(mixer_dir, item.get("root", "."), item["path"])
    except Refused as e:
        return "invalid", str(e)
    lines = _lines(full)
    a, b = (item.get("lines") or [1, 1])[0], (item.get("lines") or [1, 1])[-1]
    if a < 1 or b < a or b > len(lines):
        return "invalid", f"lines {a}-{b} are outside the file ({len(lines)} lines)"
    lit = item.get("literal")
    if lit and not any(lit in x for x in lines[a - 1:b]):
        return "invalid", f"'{lit}' is not in lines {a}-{b}"
    sym = item.get("symbol")
    if sym:
        short = sym.split(".")[-1]
        pat = re.compile(r"(?<![\w$])" + re.escape(short) + r"(?![\w$])")
        if not any(pat.search(x) for x in lines[a - 1:b]):
            return "invalid", f"symbol '{sym}' is not in lines {a}-{b}"
    if item.get("sha256") and _sha(full) != item["sha256"]:
        return "stale", "the file changed since this evidence was captured"
    return "valid", "location holds" + (" and the symbol is in range" if sym else "") + \
        (" and the route path is in range" if lit else "")


def _verified_runs(mixer_dir):
    p = os.path.join(mixer_dir, "test-verification.json")
    if not os.path.exists(p):
        return None
    return load_json(p)


def check_execution(mixer_dir, item, tv=None):
    tv = tv if tv is not None else _verified_runs(mixer_dir)
    run_dir = os.path.join(mixer_dir, "test-runs", item.get("run_id", ""))
    if not item.get("run_id") or not os.path.isdir(run_dir):
        return "invalid", f"run {item.get('run_id')!r} is not recorded in test-runs/"
    if tv is None:
        return "stale", "no test-verification.json: the run has not been verified (run verify_tests.py)"
    if tv.get("run_id") != item["run_id"]:
        return "stale", f"run {item['run_id']} is not the verified run ({tv.get('run_id')}); re-run or refresh"
    status = (tv.get("tests") or {}).get(item.get("test"))
    if status is None:
        return "invalid", f"test {item.get('test')!r} is not in the verified run"
    if status == "passed":
        return "valid-pass", "passed in the verified run"
    if status == "failed":
        return "valid-fail", "failed in the verified run"
    return "invalid", f"test status is {status}, which proves nothing"


def check_item(mixer_dir, item, tv=None):
    k = item.get("kind")
    if k in ("source-code", "documentation"):
        if item.get("absence"):
            return _check_absence(mixer_dir, item)
        return check_location(mixer_dir, item)
    if k == "execution":
        return check_execution(mixer_dir, item, tv)
    if k == "inference":
        return ("valid", "stated reasoning") if (item.get("description") or "").strip() else ("invalid", "no reason")
    return "invalid", f"unknown evidence kind {k!r}"


def _check_absence(mixer_dir, item):
    """Code-absence evidence: a complete code_intel scan in which the route / symbol is not found."""
    p = os.path.join(project_root(mixer_dir), item.get("intel", ""))
    if not item.get("intel") or not os.path.exists(p):
        return "invalid", "the intel.json this absence was read from is missing"
    intel = load_json(p)
    if not intel.get("coverage", {}).get("complete"):
        return "invalid", "the scan was incomplete, so absence is not shown"
    q = item.get("query") or {}
    import code_intel
    want = (q.get("method"), code_intel.norm_route(q.get("path", "")))
    found = any((r["method"], r["path_normalized"]) == want or (r["method"] == "ANY" and r["path_normalized"] ==
                                                                 want[1]) for r in intel.get("routes", []))
    if found:
        return "invalid", "the route is now in the code"
    if item.get("intel_sha256") and _sha(p) != item["intel_sha256"]:
        return "stale", "the scan was re-run since capture; re-import to refresh"
    return "valid", "a complete scan found no such route"


def status_of(claim, states):
    """Derive the claim status from item states [(item, state, reason)]."""
    sup = [(i, s) for i, s, _ in states if i.get("polarity", "supports") == "supports"]
    ref = [(i, s) for i, s, _ in states if i.get("polarity") == "refutes"]
    good = lambda pairs, kinds=KINDS: [i for i, s in pairs if s in ("valid", "valid-pass") and i["kind"] in kinds]  # noqa
    valid_sup = good(sup)
    valid_ref = good(ref) + [i for i, s in sup if s == "valid-fail"]
    stale_or_gone = [i for i, s, r in states if s == "stale" or (s == "invalid" and "no such file" in r)]
    strong_sup = good(sup, ("source-code", "execution"))
    flags = []
    if valid_sup and valid_ref:
        return "CONFLICTING", flags
    if stale_or_gone and not strong_sup:
        return "OUTDATED", flags
    if valid_ref and not valid_sup:
        return "UNVERIFIED", ["refuted"]
    passing = [i for i, s in sup if s == "valid-pass"]
    code_sym = [i for i in good(sup, ("source-code",)) if (i.get("symbol") or i.get("literal")) and not i.get("absence")]
    code_any = good(sup, ("source-code",))
    if claim.get("type") in BEHAVIOURAL:
        if passing:
            return "VERIFIED", flags
        if code_any:
            return "PARTIALLY_VERIFIED", ["not executed"]
    else:
        if passing or code_sym:
            return "VERIFIED", flags
        if code_any:
            return "PARTIALLY_VERIFIED", ["location only (no symbol check)"]
    if good(sup, ("documentation",)):
        return "UNVERIFIED", ["documented only"]
    if good(sup, ("inference",)):
        return "INFERRED", flags
    return "UNVERIFIED", ["no valid evidence"]


CONFIDENCE = {"VERIFIED": "high", "PARTIALLY_VERIFIED": "medium", "INFERRED": "low", "UNVERIFIED": "low",
              "CONFLICTING": "low", "OUTDATED": "low"}


def verify(mixer_dir):
    reg = load(mixer_dir)
    tv = _verified_runs(mixer_dir)
    out = []
    for c in reg["claims"]:
        states = [(i, *check_item(mixer_dir, i, tv)) for i in c.get("evidence", [])]
        status, flags = status_of(c, states)
        kinds = {}
        for i, s, _ in states:
            kinds.setdefault(i["kind"], {"valid": 0, "other": 0})["valid" if s in ("valid", "valid-pass") else
                                                                    "other"] += 1
        out.append({"id": c["id"], "statement": c["statement"], "type": c.get("type"), "subject": c.get("subject"),
                    "status": status, "flags": flags, "confidence": CONFIDENCE[status], "evidence_kinds": kinds,
                    "items": [{"kind": i["kind"], "polarity": i.get("polarity", "supports"),
                               "where": _where(i), "state": s, "reason": r} for i, s, r in states]})
    summary = {s: sum(1 for x in out if x["status"] == s) for s in STATUSES}
    return {"tool": "evidence_registry.py", "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "summary": summary, "claims": out}


def _where(i):
    if i["kind"] in ("source-code", "documentation"):
        if i.get("absence"):
            q = i.get("query") or {}
            return f"absent from {i.get('intel')}: {q.get('method')} {q.get('path')}"
        ln = i.get("lines") or []
        return f"{i.get('root', '.')}/{i['path']}" + (f":{ln[0]}" + (f"-{ln[-1]}" if ln[-1] != ln[0] else "")
                                                       if ln else "") + (f" {i['symbol']}" if i.get("symbol") else "")
    if i["kind"] == "execution":
        return f"run {i.get('run_id')} test {i.get('test')}"
    return i.get("description", "")[:120]


# ---------------------------------------------------------------------------------------------
# adding claims
# ---------------------------------------------------------------------------------------------

def _parse_loc(spec, kind, polarity="supports"):
    # ROOT:PATH:START[-END][:SYMBOL]
    m = re.match(r"^([^:]*):([^:]+):(\d+)(?:-(\d+))?(?::(.+))?$", spec)
    if not m:
        raise Refused(f"{spec!r}: expected ROOT:PATH:START[-END][:SYMBOL]")
    root, path, a, b, sym = m.groups()
    item = {"kind": kind, "polarity": polarity, "root": root or ".", "path": path,
            "lines": [int(a), int(b or a)]}
    if sym:
        item["symbol"] = sym
    return item


def capture(mixer_dir, item, tv=None):
    """Validate an item and capture its fingerprint; raise Refused when the evidence does not exist."""
    if item.get("kind") not in KINDS:
        raise Refused(f"evidence kind must be one of {', '.join(KINDS)}")
    if item.get("polarity", "supports") not in ("supports", "refutes"):
        raise Refused("polarity must be supports or refutes")
    if item["kind"] in ("source-code", "documentation") and not item.get("absence"):
        full = _safe_file(mixer_dir, item.get("root", "."), item.get("path", ""))
        item.pop("sha256", None)
        state, why = check_location(mixer_dir, item)
        if state != "valid":
            raise Refused(f"{_where(item)}: {why}")
        item["sha256"] = _sha(full)
    elif item["kind"] == "execution":
        state, why = check_execution(mixer_dir, item, tv)
        if state == "invalid":
            raise Refused(f"{_where(item)}: {why}")
        item["result_at_capture"] = state
    elif item["kind"] == "inference" and not (item.get("description") or "").strip():
        raise Refused("an inference needs a stated reason (--infer \"...\")")
    item["captured_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return item


def add_claim(mixer_dir, claim, reg=None, save_it=True):
    reg = reg if reg is not None else load(mixer_dir)
    if claim.get("type", "other") not in CLAIM_TYPES:
        raise Refused(f"type must be one of {', '.join(CLAIM_TYPES)}")
    if not (claim.get("statement") or "").strip():
        raise Refused("a claim needs a statement")
    if not claim.get("evidence"):
        raise Refused("a claim needs at least one evidence item (an unsupported claim is not registered)")
    for k in ("status", "confidence"):
        if k in claim:
            raise Refused(f"'{k}' is computed by verify, never written")
    tv = _verified_runs(mixer_dir)
    claim["evidence"] = [capture(mixer_dir, dict(i), tv) for i in claim["evidence"]]
    ids = [int(c["id"][1:]) for c in reg["claims"] if re.match(r"^C\d+$", c.get("id", ""))]
    claim["id"] = claim.get("id") or f"C{(max(ids) + 1) if ids else 1:04d}"
    if any(c["id"] == claim["id"] for c in reg["claims"]):
        raise Refused(f"claim {claim['id']} exists")
    claim.setdefault("type", "other")
    reg["claims"].append(claim)
    if save_it:
        save(mixer_dir, reg)
    return claim


# ---------------------------------------------------------------------------------------------
# importing what earlier phases already recorded
# ---------------------------------------------------------------------------------------------

def import_all(mixer_dir):
    """Claims from source.json evidence, intel.json facts and drift, and the verified test run."""
    reg = load(mixer_dir)
    have = {(c.get("origin"), c.get("subject")) for c in reg["claims"]}
    project = load_json(os.path.join(mixer_dir, "project.json"))
    root = project_root(mixer_dir)
    added, skipped = 0, []
    tv = _verified_runs(mixer_dir)

    updated = 0
    by_key = {(c.get("origin"), c.get("subject")): c for c in reg["claims"]}

    def put(claim):
        nonlocal added, updated
        key = (claim.get("origin"), claim.get("subject"))
        if key in have:
            # a claim this command made before: bring its evidence up to how the tools derive it now (id kept);
            # claims a person added (origin "manual" or none) are never touched
            old = by_key.get(key)
            if old is None or claim.get("origin") in (None, "manual"):
                return
            new_items = []
            for i in claim["evidence"]:
                try:
                    new_items.append(capture(mixer_dir, dict(i), tv))
                except Refused:
                    return
            strip = lambda items: [{k: v for k, v in i.items() if k not in ("captured_at", "sha256")} for i in items]
            if new_items and strip(new_items) != strip(old.get("evidence", [])):
                old["evidence"] = new_items
                old["statement"] = claim.get("statement", old.get("statement"))
                updated += 1
            return
        ok_items = []
        for i in claim["evidence"]:
            try:
                ok_items.append(capture(mixer_dir, dict(i), tv))
            except Refused as e:
                skipped.append(f"{claim['subject']}: {e}")
        if not ok_items:
            return
        claim["evidence"] = ok_items
        claim["id"] = None
        try:
            add_claim(mixer_dir, {k: v for k, v in claim.items() if k != "id"}, reg, save_it=False)
            added += 1
            have.add((claim.get("origin"), claim.get("subject")))
        except Refused as e:
            skipped.append(f"{claim['subject']}: {e}")

    for s in project.get("sources", []):
        folder = os.path.join(mixer_dir, "sources", f"{s['id']}-{s.get('slug', '')}")
        sj = os.path.join(folder, "source.json")
        if os.path.exists(sj):
            data = load_json(sj)
            ev = {e["id"]: e for e in data.get("evidence", [])}
            for f in data.get("features", []):
                items = []
                for ref in f.get("evidence", []):
                    e = ev.get(ref)
                    if not e:
                        continue
                    loc = e.get("locator", "")
                    m = re.match(r"^(.*?):(\d+)(?:-(\d+))?$", loc.split("#")[0])
                    path, a, b = (m.group(1), int(m.group(2)), int(m.group(3) or m.group(2))) if m else (loc, 1, 1)
                    if loc.startswith(("http://", "https://")) or e.get("basis") == "unknown":
                        continue
                    if e.get("basis") == "inferred":
                        items.append({"kind": "inference", "description": f"{ref}: {e.get('summary', '')}"})
                    elif os.path.isfile(os.path.join(root, path)):
                        items.append({"kind": "source-code" if e.get("basis") == "observed" and not re.search(
                            r"\.(md|txt|rst|ya?ml|html)$|openapi|docs?/", path) else "documentation",
                                      "root": ".", "path": path, "lines": [a, b],
                                      "description": f"{ref}: {e.get('summary', '')}"})
                    else:
                        items.append({"kind": "documentation", "root": ".", "path": path, "lines": [a, b],
                                      "description": f"{ref}: {e.get('summary', '')}"})
                if items:
                    put({"statement": f"{s['id']} has the feature '{f['name']}'", "type": "existence",
                         "subject": f["id"], "origin": "source.json", "evidence": items})
        ij = os.path.join(folder, "intel.json")
        if os.path.exists(ij):
            intel = load_json(ij)
            rel_root = os.path.relpath(os.path.realpath(intel["root"]), os.path.realpath(root)) if os.path.isabs(intel["root"]) else intel["root"]
            intel_rel = os.path.relpath(ij, root)
            intel_sha = _sha(ij)
            for r in intel.get("routes", []):
                handler = r.get("handler") if re.match(r"^[\w.$]+$", r.get("handler") or "") else None
                literal = None if handler and r["method_extraction"] == "ast" else _route_literal(
                    root, rel_root, r)
                put({"statement": f"{s['id']} serves {r['method']} {r['path']} (auth: {r['auth']})",
                     "type": "existence", "subject": f"{s['id']}:{r['method']} {r['path']}", "origin": "intel",
                     "evidence": [{"kind": "source-code", "root": rel_root, "path": r["path_file"],
                                   "lines": [r["line"], max(r["line"], r.get("end_line") or r["line"])],
                                   **({"symbol": handler.split(".")[-1]} if handler and
                                      r["method_extraction"] == "ast" else {}),
                                   **({"literal": literal} if literal else {}),
                                   "method": f"code_intel.py ({r['method_extraction']})"}]})
            for e in intel.get("entities", []):
                if not e.get("persistent"):
                    continue
                put({"statement": f"{s['id']} stores {e.get('table') or e['name']} ({len(e['fields'])} fields)",
                     "type": "structure", "subject": f"{s['id']}:entity:{e.get('table') or e['name']}",
                     "origin": "intel", "evidence": [{"kind": "source-code", "root": rel_root, "path": e["path"],
                                                      "lines": [e["line"], max(e["line"], e.get("end_line") or 0)],
                                                      # the name in the code (class Notification), not a
                                                      # derived table name (notification) that may not be there
                                                      "symbol": e["name"],
                                                      "method": f"code_intel.py ({e['method_extraction']})"}]})
            for d in intel.get("documentation", {}).get("drift", []):
                if d["kind"] != "documented-not-implemented":
                    continue
                put({"statement": f"{s['id']} serves {d['method']} {d['path']} (as documented)", "type": "existence",
                     "subject": f"{s['id']}:doc:{d['method']} {d['path']}", "origin": "intel-drift",
                     "evidence": [{"kind": "documentation", "root": rel_root, "path": d["doc"]["path"],
                                   "lines": [max(1, d["doc"]["line"]), max(1, d["doc"]["line"])],
                                   "description": "documented endpoint"},
                                  {"kind": "source-code", "polarity": "refutes", "absence": True,
                                   "intel": intel_rel, "intel_sha256": intel_sha,
                                   "query": {"method": d["method"], "path": d["path"]},
                                   "description": "no such route in a complete code scan"}]})
    mp = os.path.join(mixer_dir, "merge-plan.json")
    if tv and os.path.exists(mp):
        for u in load_json(mp).get("unified_features", []):
            tests = [t for t in u.get("tests", []) if t in (tv.get("tests") or {})]
            if tests:
                put({"statement": f"{u['id']} '{u['name']}' works in the built app", "type": "behaviour",
                     "subject": u["id"], "origin": "test-verification",
                     "evidence": [{"kind": "execution", "run_id": tv["run_id"], "test": t} for t in tests]})
    save(mixer_dir, reg)
    if updated:
        print(f"updated {updated} claim(s) whose evidence the tools now derive differently (ids kept)")
    return added, skipped


def refresh(mixer_dir, cid):
    reg = load(mixer_dir)
    for c in reg["claims"]:
        if c["id"] == cid:
            tv = _verified_runs(mixer_dir)
            c["evidence"] = [capture(mixer_dir, dict(i), tv) for i in c["evidence"]]
            c["refreshed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            save(mixer_dir, reg)
            return c
    raise Refused(f"no claim {cid}")


def to_markdown(res):
    s = res["summary"]
    lines = ["# Evidence registry", "", " | ".join(f"{k} {v}" for k, v in s.items()), "",
             "| claim | status | type | evidence (valid / other) | statement |", "|---|---|---|---|---|"]
    for c in res["claims"]:
        ek = ", ".join(f"{k} {v['valid']}/{v['other']}" for k, v in sorted(c["evidence_kinds"].items()))
        lines.append(f"| {c['id']} | {c['status']}{' (' + ', '.join(c['flags']) + ')' if c['flags'] else ''} | "
                     f"{c['type']} | {ek} | {c['statement']} |")
    bad = [c for c in res["claims"] if c["status"] in ("CONFLICTING", "OUTDATED")]
    if bad:
        lines += ["", "## Needs attention", ""]
        for c in bad:
            lines.append(f"- **{c['id']} {c['status']}**: {c['statement']}")
            for i in c["items"]:
                lines.append(f"  - {i['kind']} ({i['polarity']}) {i['where']}: {i['state']} - {i['reason']}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description="Evidence registry.")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("--mixer", required=True)
    a.add_argument("--json")
    a.add_argument("--statement")
    a.add_argument("--type", default="other", choices=CLAIM_TYPES)
    a.add_argument("--subject", default="")
    a.add_argument("--code", action="append", default=[])
    a.add_argument("--doc", action="append", default=[])
    a.add_argument("--refutes-code", action="append", default=[])
    a.add_argument("--refutes-doc", action="append", default=[])
    a.add_argument("--exec", action="append", default=[], metavar="RUN_ID:TEST")
    a.add_argument("--infer", action="append", default=[])
    a.add_argument("--confidence", choices=("high", "medium", "low"))
    i = sub.add_parser("import")
    i.add_argument("--mixer", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--mixer", required=True)
    v.add_argument("--write", action="store_true")
    v.add_argument("--strict", action="store_true")
    v.add_argument("--json", action="store_true")
    r = sub.add_parser("refresh")
    r.add_argument("--mixer", required=True)
    r.add_argument("--id", required=True)
    r.add_argument("--confirmed", action="store_true")
    args = p.parse_args(argv)
    if not os.path.exists(os.path.join(args.mixer, "project.json")):
        print(f"error: {args.mixer}/project.json does not exist")
        return 2
    try:
        if args.cmd == "add":
            claims = load_json(args.json) if args.json else [{
                "statement": args.statement, "type": args.type, "subject": args.subject,
                "evidence": [_parse_loc(x, "source-code") for x in args.code] +
                [_parse_loc(x, "documentation") for x in args.doc] +
                [_parse_loc(x, "source-code", "refutes") for x in args.refutes_code] +
                [_parse_loc(x, "documentation", "refutes") for x in args.refutes_doc] +
                [{"kind": "execution", "run_id": x.split(":", 1)[0], "test": x.split(":", 1)[1]}
                 for x in args.exec if ":" in x] + [{"kind": "inference", "description": x} for x in args.infer]}]
            reg = load(args.mixer)
            done = [add_claim(args.mixer, c, reg, save_it=False) for c in claims]
            save(args.mixer, reg)
            print("registered " + ", ".join(c["id"] for c in done))
            return 0
        if args.cmd == "import":
            n, skipped = import_all(args.mixer)
            print(f"imported {n} claim(s)" + (f"; {len(skipped)} evidence item(s) refused" if skipped else ""))
            for s in skipped[:20]:
                print("  refused: " + s)
            return 0
        if args.cmd == "refresh":
            if not args.confirmed:
                print("refused: pass --confirmed only after re-checking that the evidence still says what the "
                      "claim says")
                return 1
            c = refresh(args.mixer, args.id)
            print(f"{c['id']} re-captured")
            return 0
        res = verify(args.mixer)
        if args.write:
            d = os.path.join(args.mixer, "evidence")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "claims-status.json"), "w", encoding="utf-8") as f:
                json.dump(res, f, indent=1)
                f.write("\n")
            with open(os.path.join(d, "claims-status.md"), "w", encoding="utf-8") as f:
                f.write(to_markdown(res))
        if args.json:
            print(json.dumps(res, indent=1))
        else:
            print(", ".join(f"{k} {v}" for k, v in res["summary"].items()))
        bad = res["summary"]["CONFLICTING"] + res["summary"]["OUTDATED"]
        return 1 if args.strict and bad else 0
    except Refused as e:
        print(f"refused: {e}")
        return 1
    except (OSError, ValueError, KeyError) as e:
        print(f"error: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())

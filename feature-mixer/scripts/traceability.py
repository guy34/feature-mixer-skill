#!/usr/bin/env python3
"""Feature-to-implementation traceability (Feature Mixer 3.0).

Usage:
    python3 traceability.py MIXER_DIR [--write] [--strict] [--json]

For every unified feature in merge-plan.json it links:

  requirement      the unified feature (name, behaviour, menu rows, acceptance criteria named by tests)
  source           where the feature lives in each source: file:line from the source reports' evidence
                   (observed code vs documentation only), plus claims in the evidence registry
  modifications    the change-plan entries (mixer/patches/*/plan.json) for this feature and their status
                   (planned, built, applied, rolled-back)
  tests            tests tagged with the feature (merge plan, integration report)
  results          each test's result in the verified run (test-verification.json), or "not verified"

and reports gaps:

  no-source-implementation   no code location in any source (and not marked as new)
  documented-only            the only source evidence is documentation (closed product or spec)
  no-change-plan             change plans exist for the build but none touches this feature
  no-test                    no test is tagged with the feature
  test-not-verified          tagged tests have no result in the verified run
  test-failed                a tagged test failed in the verified run
  ambiguous-requirement      no behaviour description, or one too short to test, and no acceptance criteria
  stale-evidence             the evidence registry has OUTDATED or CONFLICTING claims for this feature

Status per feature: verified (every tagged test passed in the verified run), failing, implemented-unverified,
planned, untraceable (no implementation path and no test).

Exit codes: 0 written, 1 with --strict when a kept feature is failing, untraceable or untested, 2 bad input.
Standard library only, Python 3.8+, no network.
"""

import argparse
import glob
import json
import os
import re
import sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from mixerlib import load_json, split_ids  # noqa: E402

DOC_PATH = re.compile(r"(?i)\.(md|txt|rst|html?)$|openapi|swagger|(^|/)docs?/|(^|/)help/|\.ya?ml$")


def _load(path, default=None):
    return load_json(path) if os.path.exists(path) else default


def build(mixer_dir):
    project = load_json(os.path.join(mixer_dir, "project.json"))
    mp = _load(os.path.join(mixer_dir, "merge-plan.json"), {}) or {}
    features = mp.get("unified_features", [])
    menu_rows = {}
    menu_path = os.path.join(mixer_dir, "feature-menu.csv")
    if os.path.exists(menu_path):
        from validate_feature_menu import load as load_menu
        menu_rows = {r["id"]: r for r in load_menu(menu_path)}
    reports = {}
    for s in project.get("sources", []):
        p = os.path.join(mixer_dir, "sources", f"{s['id']}-{s.get('slug', '')}", "source.json")
        if os.path.exists(p):
            reports[s["id"]] = load_json(p)
    by_feature = {}
    for app, rep in reports.items():
        ev = {e["id"]: e for e in rep.get("evidence", [])}
        for f in rep.get("features", []):
            locs = []
            for ref in f.get("evidence", []):
                e = ev.get(ref)
                if not e:
                    continue
                loc = e.get("locator", "")
                kind = "url" if loc.startswith(("http://", "https://")) else \
                    "documentation" if DOC_PATH.search(loc.split(":")[0]) or e.get("basis") == "documented" else \
                    "inferred" if e.get("basis") == "inferred" else "code"
                locs.append({"evidence": ref, "locator": loc, "kind": kind, "basis": e.get("basis")})
            by_feature[f["id"]] = {"app": app, "name": f.get("name"), "locations": locs}
    plans = []
    for p in sorted(glob.glob(os.path.join(mixer_dir, "patches", "*", "plan.json"))):
        try:
            plans.append(load_json(p))
        except (OSError, ValueError):
            continue
    ir = _load(os.path.join(mixer_dir, "integration-report.json"), {}) or {}
    ir_tests = ir.get("tests", []) if isinstance(ir.get("tests"), list) else []
    tv = _load(os.path.join(mixer_dir, "test-verification.json"))
    verified = (tv or {}).get("tests") or {}
    claims = _load(os.path.join(mixer_dir, "evidence", "claims-status.json"), {}) or {}
    claim_rows = claims.get("claims", [])

    out = []
    for u in features:
        menu_ids = list(u.get("menu_ids", []))
        src_ids = list(u.get("source_features", []))
        for mid in menu_ids:
            src_ids += [x for x in split_ids((menu_rows.get(mid) or {}).get("source_features")) if x not in src_ids]
        acceptance = sorted({a for t in ir_tests if set(t.get("features", [])) & set(menu_ids + [u["id"]])
                             for a in t.get("acceptance", [])})
        source = [dict(by_feature[f], feature=f) for f in src_ids if f in by_feature]
        mods = []
        for plan in plans:
            for ch in plan.get("changes", []):
                if set(ch.get("features", [])) & set([u["id"]] + menu_ids + src_ids):
                    mods.append({"patch": plan.get("id"), "path": ch.get("path"), "action": ch.get("action"),
                                 "reason": ch.get("reason"), "status": plan.get("status", "draft")})
        tests = list(u.get("tests", []))
        for t in ir_tests:
            if set(t.get("features", [])) & set(menu_ids + [u["id"]]) and t.get("name") not in tests:
                tests.append(t["name"])
        results = [{"test": t, "result": verified.get(t, "not verified")} for t in tests]
        subj = set([u["id"]] + menu_ids + src_ids)
        stale = [c["id"] for c in claim_rows if c.get("subject") in subj and c["status"] in ("OUTDATED",
                                                                                             "CONFLICTING")]
        gaps = []
        code_locs = [loc for s in source for loc in s["locations"] if loc["kind"] == "code"]
        any_locs = [loc for s in source for loc in s["locations"]]
        if not code_locs:
            if any_locs:
                gaps.append("documented-only")
            elif u.get("merge_type") != "new" and src_ids:
                gaps.append("no-source-implementation")
        if plans and not mods:
            gaps.append("no-change-plan")
        if not tests:
            gaps.append("no-test")
        elif any(r["result"] == "failed" for r in results):
            gaps.append("test-failed")
        elif any(r["result"] not in ("passed", "failed") for r in results):
            gaps.append("test-not-verified")
        behaviour = (u.get("behaviour") or "").strip()
        if len(behaviour) < 20 and not acceptance:
            gaps.append("ambiguous-requirement")
        if stale:
            gaps.append("stale-evidence")
        passed = tests and all(r["result"] == "passed" for r in results)
        if tests and any(r["result"] == "failed" for r in results):
            status = "failing"
        elif passed:
            status = "verified"
        elif any(m["status"] == "applied" for m in mods):
            status = "implemented-unverified"
        elif mods or code_locs or any_locs:
            status = "planned"
        else:
            status = "untraceable"
        out.append({"id": u["id"], "name": u.get("name"), "requirement": {"behaviour": behaviour,
                                                                          "menu_ids": menu_ids,
                                                                          "acceptance": acceptance},
                    "source": source, "modifications": mods, "tests": tests, "results": results,
                    "claims_needing_attention": stale, "gaps": gaps, "status": status})
    summary = {s: sum(1 for x in out if x["status"] == s) for s in
               ("verified", "failing", "implemented-unverified", "planned", "untraceable")}
    gap_counts = {}
    for x in out:
        for g in x["gaps"]:
            gap_counts[g] = gap_counts.get(g, 0) + 1
    return {"tool": "traceability.py", "features": out, "summary": summary, "gaps": gap_counts,
            "verified_run": (tv or {}).get("run_id")}


def to_markdown(t):
    lines = ["# Traceability", "", ", ".join(f"{k} {v}" for k, v in t["summary"].items()) +
             (f". Verified run: {t['verified_run']}." if t["verified_run"] else ". No verified test run."), "",
             "| feature | status | source (code / docs) | changes | tests passed | gaps |", "|---|---|---|---|---|---|"]
    for f in t["features"]:
        code = sum(1 for s in f["source"] for loc in s["locations"] if loc["kind"] == "code")
        docs = sum(1 for s in f["source"] for loc in s["locations"] if loc["kind"] != "code")
        passed = sum(1 for r in f["results"] if r["result"] == "passed")
        lines.append(f"| {f['id']} {f['name']} | {f['status']} | {code} / {docs} | {len(f['modifications'])} | "
                     f"{passed}/{len(f['tests'])} | {', '.join(f['gaps']) or '-'} |")
    lines += ["", "## Chains", ""]
    for f in t["features"]:
        src = "; ".join(f"{s['app']}:{s['feature']} " + ", ".join(loc["locator"] for loc in s["locations"][:3])
                        for s in f["source"]) or "none"
        mods = "; ".join(f"{m['patch']} {m['action']} {m['path']} ({m['status']})" for m in f["modifications"]) \
            or "none"
        res = "; ".join(f"{r['test'].split('.')[-1]}={r['result']}" for r in f["results"]) or "none"
        lines += [f"- **{f['id']} {f['name']}**", f"  - requirement: {f['requirement']['behaviour'] or '(none)'}"
                  + (f" [{', '.join(f['requirement']['acceptance'])}]" if f["requirement"]["acceptance"] else ""),
                  f"  - source: {src}", f"  - modifications: {mods}", f"  - tests and results: {res}"]
    return "\n".join(lines) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description="Feature-to-implementation traceability.")
    p.add_argument("mixer")
    p.add_argument("--write", action="store_true")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    if not os.path.exists(os.path.join(args.mixer, "project.json")):
        print(f"error: {args.mixer}/project.json does not exist")
        return 2
    try:
        t = build(args.mixer)
    except (OSError, ValueError, KeyError) as e:
        print(f"error: {e}")
        return 2
    if args.write:
        with open(os.path.join(args.mixer, "traceability.json"), "w", encoding="utf-8") as f:
            json.dump(t, f, indent=1)
            f.write("\n")
        with open(os.path.join(args.mixer, "traceability.md"), "w", encoding="utf-8") as f:
            f.write(to_markdown(t))
    if args.json:
        print(json.dumps(t, indent=1))
    else:
        print(", ".join(f"{k} {v}" for k, v in t["summary"].items()) + "; gaps: " +
              (", ".join(f"{k} {v}" for k, v in sorted(t["gaps"].items())) or "none"))
    bad = [f for f in t["features"] if f["status"] in ("failing", "untraceable") or "no-test" in f["gaps"]]
    return 1 if args.strict and bad else 0


if __name__ == "__main__":
    sys.exit(main())

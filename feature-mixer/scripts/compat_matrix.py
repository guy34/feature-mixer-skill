#!/usr/bin/env python3
"""Twelve-dimension compatibility matrix, integration verdict and risk score (Feature Mixer 3.0).

Usage:
    python3 compat_matrix.py --mixer mixer/ [--write] [--json] [--strict]
    python3 compat_matrix.py --intel A=a/intel.json --intel B=b/intel.json [--deps dep-graph.json]
        [--security A=a/security-audit.json ...] [--conflicts more.json] [--invariants invariants.json]
        --out matrix.json [--md matrix.md]

Inputs, all optional, each adding evidence:
  compat/compatibility-report.json   v2.2 conflicts from the source reports (check_compatibility.py);
                                     in --mixer mode it is computed when missing
  sources/<id>/intel.json            code_intel.py facts per source; compared here
  compat/dep-graph.json              dep_graph.py findings
  sources/<id>/security-audit.json   security_audit.py findings
  compat/invariants.json             hard requirements: [{"app", "key", "value", "reason"}]; also rules marked
                                     "invariant": true in a source.json
  design/architecture.json           the approved architecture style (affects strategy risk)

Dimensions: api, data_structures, database, authentication, authorization, framework, runtime,
dependency, architecture, security, performance, deployment.

Every conflict gets: what (detail), where (file:line locations when known), why it matters, severity,
possible solutions, required modifications, verification method, the ranked strategies and the safest
one (resolve_conflicts.py).

Each dimension is "conflicts", "adaptable" (only low / info, or every conflict resolved), "compatible"
(assessed with evidence, nothing found), "insufficient-evidence" (a source has no evidence for it), or
"not-applicable" (no source has anything of that kind). Nothing is called compatible because it was not
looked at.

Verdict:
  INCOMPATIBLE           an open conflict has no feasible strategy except choosing, dropping or deferring
  INSUFFICIENT_EVIDENCE  otherwise, a core dimension (api, database, authentication, framework, runtime,
                         dependency) lacks evidence for some source
  PARTIALLY_COMPATIBLE   otherwise, open conflicts of medium severity or above remain
  COMPATIBLE             every assessed dimension is compatible or adaptable

Risk score (0-100, a documented heuristic, not a probability): open conflicts (critical 20, high 8,
medium 3, low 1; capped at 60) + evidence gaps (5 per core dimension, capped at 20) + confirmed
security findings (4 each for high or critical, capped at 15) + potential ones (0.5 each, capped at 5)
+ 30 when INCOMPATIBLE; capped at 100. Bands: <15 low, <35 moderate, <60 high, else severe.

Exit codes: 0 COMPATIBLE or PARTIALLY_COMPATIBLE without blocking conflicts, 1 otherwise, 2 bad input.
Standard library only, Python 3.8+, no network.
"""

import argparse
import json
import os
import re
import sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import code_intel  # noqa: E402
import resolve_conflicts as R  # noqa: E402
from mixerlib import SEVERITIES, apply_resolutions, load_json, load_resolutions, make_conflict  # noqa: E402

TOOL_VERSION = "3.3.0"
DIMENSIONS = ("api", "data_structures", "database", "authentication", "authorization", "framework", "runtime",
              "dependency", "architecture", "security", "performance", "deployment")
CORE = ("api", "database", "authentication", "framework", "runtime", "dependency")
WEIGHT = {"critical": 20, "high": 8, "medium": 3, "low": 1, "info": 0}
SYNC_DRIVERS = {"PostgreSQL driver", "MySQL driver", "SQLite"}


def _c(kind, subject, apps, severity, detail, where=(), category=None, **extra):
    info = R.info_for({"kind": kind})
    c = make_conflict(category or info["dimension"], kind, subject, apps, severity, detail,
                      [R.STRATEGIES[s]["title"] for s in info["strategies"]], R.STRATEGIES[info["strategies"][0]][
                          "title"])
    c["where"] = list(where)
    c["source"] = "code"
    c.update(extra)
    return c


# ---------------------------------------------------------------------------------------------
# code-derived conflicts
# ---------------------------------------------------------------------------------------------

def code_conflicts(intels, cross):
    out = []
    apps = sorted(intels)
    for e in cross.get("shared_endpoints", []):
        where = [f"{x['app']}:{x['path']}:{x['line']}" for x in e["locations"]]
        out.append(_c("duplicate-endpoint", f"{e['method']} {e['path']}", e["apps"], "medium",
                      f"{e['method']} {e['path']} is implemented or documented by {', '.join(e['apps'])}" +
                      (" in different languages" if e["cross_language"] else ""), where,
                      cross_language=e["cross_language"]))
        for d in e["differences"]:
            kind = "endpoint-auth" if d.startswith("auth differs") else "contract"
            sev = "high"
            if kind == "endpoint-auth" and "in-handler-check" in d and "required" not in d:
                # one side only checks something in the handler: not shown to require a login either way
                kind, sev = "endpoint-auth-unclear", "low"
            out.append(_c(kind, f"{e['method']} {e['path']}", e["apps"], sev, f"{e['method']} {e['path']}: {d}",
                          where))
    for e in cross.get("shared_entities", []):
        where = [f"{x['app']}:{x['path']}:{x['line']}" for x in e["locations"]]
        if not e["differences"]:
            out.append(_c("duplicate-entity", e["entity"], e["apps"], "medium",
                          f"table/model '{e['entity']}' exists in {', '.join(e['apps'])}; decide whether both mean "
                          "the same thing before merging", where))
        sev = {"primary-key": "critical", "field-type": "high", "nullability": "medium", "enum": "high",
               "delete-policy": "high"}
        for d in e["differences"]:
            subj = f"{e['entity']}.{d.get('field', 'id')}" if d["kind"] != "primary-key" else e["entity"]
            out.append(_c(d["kind"], subj, e["apps"], sev.get(d["kind"], "medium"),
                          f"{e['entity']}: {d['detail']}", where))
        for app, only in sorted(e.get("fields_only_in", {}).items()):
            if len(only) >= 3 and len(e["apps"]) > 1:
                out.append(_c("possible-alias", f"{e['entity']}:{app}", e["apps"], "low",
                              f"{e['entity']} in {app} has fields the others lack: {', '.join(only[:8])}", where))
    for layer, fws in cross.get("frameworks", {}).items():
        if layer not in ("web", "orm", "frontend") or len(fws) < 2:
            continue
        users = {name: sorted({x["app"] for x in v}) for name, v in fws.items()}
        if len({a for v in users.values() for a in v}) < 2:
            continue
        where = [f"{x['app']}:{ev['path']}:{ev['line']}" for v in fws.values() for x in v for ev in x["evidence"][:1]]
        out.append(_c("framework", layer, [a for v in users.values() for a in v], "medium",
                      f"competing {layer} frameworks: " + "; ".join(f"{n} ({', '.join(a)})" for n, a in
                                                                     sorted(users.items())), where))
    langs = {a: tuple(v) for a, v in cross.get("languages", {}).items() if v}
    backend = {a: tuple(x for x in v if x not in ("javascript", "typescript") or not _frontend_only(intels[a]))
               for a, v in langs.items()}
    # languages that share a runtime count as one: TypeScript compiles to JavaScript, Kotlin and Java share the
    # JVM (found by the 3.3 Express end-to-end run: javascript vs javascript/typescript was reported as a split)
    runtime = {a: tuple(sorted({RUNTIME_FAMILY.get(x, x) for x in v})) for a, v in backend.items()}
    if len({v for v in runtime.values() if v}) > 1:
        out.append(_c("cross-language", "languages", [a for a, v in backend.items() if v], "medium",
                      "sources are written in different languages: " + "; ".join(
                          f"{a}={'/'.join(v)}" for a, v in sorted(backend.items()) if v) +
                      ". Code cannot be reused in one process across languages; rebuild or separate a service.",
                      cross_language=True))
    for d in cross.get("architecture_differences", []):
        aspect = d["aspect"]
        kind = {"handler_model": "async-model", "api_style": "api-style", "data_access": "data-access",
                "auth": "auth-mechanism", "web_frameworks": None, "orms": None}.get(aspect)
        if not kind:
            continue
        sev = "high" if kind == "auth-mechanism" else "medium" if kind in ("async-model", "api-style") else "low"
        out.append(_c(kind, aspect, sorted(d["values"]), sev,
                      f"{aspect} differs: " + "; ".join(f"{a}={v}" for a, v in sorted(d["values"].items()))))
    for e in cross.get("env_collisions", []):
        if e["name"] in ("NODE_ENV", "PYTHONPATH", "PATH", "HOME", "DEBUG"):
            continue
        out.append(_c("env-collision", e["name"], sorted({x["app"] for x in e["locations"]}), "low",
                      f"env var {e['name']} is read by several sources; check it means the same in each",
                      [f"{x['app']}:{x['path']}:{x['line']}" for x in e["locations"]]))
    for p in cross.get("port_collisions", []):
        out.append(_c("port-collision", p["port"], sorted({x["app"] for x in p["locations"]}), "medium",
                      f"port {p['port']} is used by several sources", [f"{x['app']}:{x['path']}" for x in p["locations"]]))
    for d in cross.get("duplicates", [])[:30]:
        items = d["items"]
        out.append(_c("duplicate-functionality", " / ".join(f"{i.get('app')}:{i['symbol']}" for i in items[:2]),
                      sorted({i.get("app") for i in items}), "low",
                      f"{d['kind']} (similarity {d['similarity']}) across sources",
                      [f"{i.get('app')}:{i['path']}:{i['line']}" for i in items]))
    # performance: blocking drivers inside async handlers
    for a in apps:
        fp = intels[a]["architecture"]["fingerprint"]
        drivers = {f["name"] for f in intels[a]["frameworks"] if f["layer"] == "database"}
        if fp.get("handler_model") in ("async", "mixed") and drivers & SYNC_DRIVERS and \
                not any(f["evidence"][0]["name"] in ("asyncpg", "motor") for f in intels[a]["frameworks"]
                        if f["layer"] == "database"):
            out.append(_c("blocking-io", a, [a], "medium",
                          f"{a} has async handlers and a blocking database driver ({', '.join(sorted(drivers))})"))
    orms = {a: intels[a]["architecture"]["fingerprint"].get("orms") for a in apps}
    if len({tuple(v) for v in orms.values() if v}) > 1:
        out.append(_c("connection-pools", "orm-pools", [a for a, v in orms.items() if v], "low",
                      "different ORMs keep separate connection pools: " +
                      "; ".join(f"{a}={'/'.join(v)}" for a, v in sorted(orms.items()) if v)))
    return out


def _frontend_only(intel):
    fp = intel["architecture"]["fingerprint"]
    return bool(fp.get("frontend_frameworks")) and not fp.get("web_frameworks")


def security_conflicts(audits):
    out = []
    for app, audit in sorted(audits.items()):
        for f in audit.get("findings", []):
            if f.get("classification") == "confirmed" and f.get("severity") in ("critical", "high"):
                out.append(_c("insecure-code", f"{app}:{f['rule']}:{f['path']}:{f.get('line', 0)}", [app],
                              f["severity"], f"{app}: {f.get('title') or f['rule']} ({f['path']}:{f.get('line', 0)})",
                              [f"{app}:{f['path']}:{f.get('line', 0)}"], category="security"))
    return out


def invariant_conflicts(invariants):
    out = []
    by = {}
    for inv in invariants:
        by.setdefault(inv["key"], []).append(inv)
    for key, rows in sorted(by.items()):
        vals = {json.dumps(r.get("value"), sort_keys=True) for r in rows}
        apps = sorted({r["app"] for r in rows})
        if len(vals) > 1 and len(apps) > 1:
            out.append(_c("invariant-conflict", key, apps, "critical",
                          f"hard requirement '{key}' differs: " + "; ".join(
                              f"{r['app']}={json.dumps(r.get('value'))}" + (f" ({r['reason']})" if r.get("reason")
                                                                             else "") for r in rows),
                          [r.get("where", "") for r in rows if r.get("where")], integrable=False))
    return out


# ---------------------------------------------------------------------------------------------
# evidence per dimension
# ---------------------------------------------------------------------------------------------

def evidence(apps, intels, reports, deps, audits):
    """{dimension: {app: "yes" | "no" | "n/a", ...}} with a reason per app."""
    ev = {d: {} for d in DIMENSIONS}
    for a in apps:
        it = intels.get(a)
        rep = reports.get(a) or {}
        has_code = bool(it and it["totals"]["code_files"])
        routes = bool(it and (it["routes"] or it["documentation"]["documented_routes"])) or bool(rep.get("endpoints"))
        ents = bool(it and any(e.get("persistent") for e in it["entities"])) or bool(rep.get("entities"))
        dtos = bool(it and it["entities"]) or bool(rep.get("entities"))
        uses_db = bool(it and (any(f["layer"] in ("orm", "database") for f in it["frameworks"]) or
                               "raw-sql" in it["architecture"]["fingerprint"].get("data_access", "")))
        auth = bool(it and it["auth"]["mechanisms"]) or bool(rep.get("auth"))
        route_auth = bool(it and any(r["auth"] != "none-detected" for r in it["routes"])) or \
            any(e.get("auth") for e in rep.get("endpoints", []) or [])
        fws = bool(it and it["frameworks"]) or bool((rep.get("stack") or {}))
        langs = bool(it and it["architecture"]["fingerprint"]["languages"]) or bool(rep.get("stack"))
        dep_ok = bool(deps and a in deps.get("summary", {}) and (deps["summary"][a]["direct"] or
                                                                deps["summary"][a]["lockfiles"]))
        ev["api"][a] = ("yes", "routes or API spec") if routes else ("n/a", "no HTTP surface found") if has_code \
            else ("no", "no code or API facts")
        ev["data_structures"][a] = ("yes", "models/schemas") if dtos else ("n/a", "no models found") if has_code \
            else ("no", "no code facts")
        ev["database"][a] = ("yes", "tables/models") if ents else ("no", "uses a database but no schema was "
                                                                          "extracted") if uses_db else \
            ("n/a", "no database use found") if has_code else ("no", "no code facts")
        ev["authentication"][a] = ("yes", "auth mechanism found") if auth else \
            ("no", "has routes but no auth mechanism was found") if routes else ("n/a", "no HTTP surface")
        ev["authorization"][a] = ("yes", "route-level auth facts") if route_auth or rep.get("auth") else \
            ("no", "routes without any auth facts") if routes else ("n/a", "no HTTP surface")
        ev["framework"][a] = ("yes", "frameworks found") if fws else ("no", "no framework identified")
        ev["runtime"][a] = ("yes", "languages found") if langs else ("no", "no language identified")
        ev["dependency"][a] = ("yes", "manifest or lockfile read") if dep_ok else \
            ("no", "dep_graph.py has no manifest for this source" if deps else "dep_graph.py was not run")
        ev["architecture"][a] = ("yes", "architecture fingerprint") if it else ("no", "no code facts")
        ev["security"][a] = ("yes", "security_audit.py ran") if a in audits else ("no", "security_audit.py not run")
        ev["performance"][a] = ("yes", "heuristics over code facts") if it else ("no", "no code facts")
        dep_files = it and any(it["deployment"].get(k) for k in ("dockerfiles", "compose_services", "procfile",
                                                                 "platform_files"))
        ev["deployment"][a] = ("yes", "deployment descriptors") if dep_files else ("n/a", "no deployment descriptor")
    return ev


def dimension_table(ev, conflicts):
    table = {}
    for d in DIMENSIONS:
        rows = ev[d]
        open_c = [c for c in conflicts if c["dimension"] == d and c.get("status") != "resolved"]
        resolved = [c for c in conflicts if c["dimension"] == d and c.get("status") == "resolved"]
        missing = sorted(a for a, (v, _) in rows.items() if v == "no")
        assessed = sorted(a for a, (v, _) in rows.items() if v == "yes")
        serious = [c for c in open_c if c["severity"] in ("critical", "high", "medium")]
        if serious:
            status = "conflicts"
        elif missing:
            status = "insufficient-evidence"
        elif not assessed and not open_c:
            status = "not-applicable"
        elif open_c or resolved:
            status = "adaptable"
        else:
            status = "compatible"
        table[d] = {"status": status, "open_conflicts": len(open_c), "resolved": len(resolved),
                    "by_severity": {s: sum(1 for c in open_c if c["severity"] == s) for s in SEVERITIES
                                    if any(c["severity"] == s for c in open_c)},
                    "evidence": {a: {"status": v, "basis": why} for a, (v, why) in sorted(rows.items())},
                    "missing_evidence": missing, "core": d in CORE}
    return table


def risk_score(conflicts, table, audits, verdict):
    open_c = [c for c in conflicts if c.get("status") != "resolved"]
    conf = min(60, sum(WEIGHT[c["severity"]] for c in open_c))
    gaps = min(20, 5 * sum(1 for d in CORE if table[d]["status"] == "insufficient-evidence"))
    confirmed = sum(1 for a in audits.values() for f in a.get("findings", [])
                    if f.get("classification") == "confirmed" and f.get("severity") in ("critical", "high"))
    potential = sum(1 for a in audits.values() for f in a.get("findings", []) if f.get("classification") ==
                    "potential")
    sec = min(15, 4 * confirmed) + min(5, 0.5 * potential)
    inc = 30 if verdict == "INCOMPATIBLE" else 0
    total = min(100, round(conf + gaps + sec + inc, 1))
    band = "low" if total < 15 else "moderate" if total < 35 else "high" if total < 60 else "severe"
    return {"score": total, "band": band, "components": {"open_conflicts": conf, "evidence_gaps": gaps,
                                                         "security": sec, "incompatibility": inc},
            "method": "heuristic: see compat_matrix.py docstring; not a probability"}


def _norm_subject(s):
    s = re.sub(r"\{[^}]*\}|:\w+|<[^>]+>", "{}", str(s).lower())
    return re.sub(r"s\b", "", s).strip()


AUTH_KINDS = ("session", "auth-provider", "auth-methods", "auth-mechanism")


def _covers(existing, new):
    """True when an existing (reasoning-derived) conflict already describes the code-derived one."""
    ek, nk = existing["kind"], new["kind"]
    es, ns = _norm_subject(existing["subject"]), _norm_subject(new["subject"])
    if ek == nk and es == ns:
        return True
    if nk in ("field-type", "primary-key") and ek in ("field-type", "primary-key"):
        ne, _, nf = ns.partition(".")
        ee, _, ef = es.partition(".")
        return ne == ee and (nf in ("", "id") and ef in ("", "id"))
    if nk == "enum" and "role" in ns and ek in ("roles", "role-map", "role-meaning"):
        return True
    if nk in AUTH_KINDS and ek in AUTH_KINDS:
        return True
    return False


RUNTIME_FAMILY = {"typescript": "javascript", "kotlin": "java", "scala": "java", "groovy": "java"}
INTERNAL_DEP_KINDS = {"circular-import", "circular-package", "module-coupling", "transitive-only", "unlocked", "missing-dependency",
                      "missing", "lockfile-drift"}
ENDPOINT_KINDS = {"duplicate-endpoint", "endpoint-auth", "endpoint-auth-unclear", "contract"}


def _near(locs, path, line, slack=3):
    return any(p == path and abs(int(ln) - int(line)) <= slack for p, ln in locs)


def _scope(conflicts, rebuilt, kept_locs):
    """Split off conflicts that cannot affect the merged app, with the reason (never dropped silently):
    a rebuilt source's internal dependency structure, and, when kept-feature evidence is known, endpoints of a
    rebuilt source that no kept feature cites."""
    keep, na = [], []
    rebuilt = set(rebuilt or ())
    for c in conflicts:
        kind = c["id"].split(":")[1] if c["id"].count(":") >= 2 else c.get("kind")
        apps = set(c.get("apps") or [])
        if c.get("source") == "dep_graph" and kind in INTERNAL_DEP_KINDS and apps and apps <= rebuilt:
            na.append({"id": c["id"], "severity": c["severity"], "reason": "inside a source whose kept features are "
                       "rebuilt, not reused: its own import structure does not reach the merged app"})
            continue
        if c.get("source") == "code" and kind in ENDPOINT_KINDS and kept_locs is not None and rebuilt & apps:
            in_scope = set()
            for w in c.get("where", []):
                app, _, rest = w.partition(":")
                path, _, line = rest.rpartition(":")
                if app not in rebuilt or (line.isdigit() and _near(kept_locs.get(app, []), path, line)):
                    in_scope.add(app)
            if len(in_scope) < 2:
                outside = sorted(apps - in_scope)
                na.append({"id": c["id"], "severity": c["severity"],
                           "reason": f"the endpoint in {', '.join(outside)} belongs to no kept feature (that source is "
                                     "rebuilt and no kept feature's evidence cites this route)"})
                continue
        keep.append(c)
    return keep, na


def build(apps, intels, reports=None, v22=None, deps=None, audits=None, invariants=None, resolutions=None,
          context=None, extra=None, rebuilt=()):
    reports = reports or {}
    audits = audits or {}
    conflicts = []
    seen = set()
    reasoned = []

    def add(c):
        if c["id"] in seen:
            return
        if c.get("source") == "code":
            for e in reasoned:
                if _covers(e, c):
                    e.setdefault("where", [])
                    e["where"] = sorted(set(e["where"]) | set(c.get("where", [])))
                    e.setdefault("corroborated_by_code", []).append(c["id"])
                    return
        seen.add(c["id"])
        conflicts.append(c)
        if c.get("source") == "source-reports":
            reasoned.append(c)

    for c in (v22 or {}).get("conflicts", []):
        c = dict(c)
        c.setdefault("source", "source-reports")
        add(c)
    present = [a for a in apps if a in intels]
    if len(present) >= 1:
        cross = code_intel.compare({a: intels[a] for a in present}) if len(present) > 1 else {}
        for c in code_conflicts({a: intels[a] for a in present}, cross):
            add(c)
    else:
        cross = {}
    for c in (deps or {}).get("conflicts", []):
        c = dict(c)
        c.setdefault("source", "dep_graph")
        add(c)
    for c in security_conflicts(audits):
        add(c)
    for c in invariant_conflicts(invariants or []):
        add(c)
    for c in extra or []:
        add(dict(c))
    conflicts, not_applicable = _scope(conflicts, rebuilt, (context or {}).get("kept_feature_locations"))
    apply_resolutions(conflicts, resolutions or {})
    for c in conflicts:
        o = R.options(c, context)
        c["dimension"] = o["dimension"]
        c["why"] = o["why"]
        c["required_modifications"] = o["required_modifications"]
        c["verification"] = o["verification"]
        c["integrable"] = o["integrable"]
        c["safest_option"] = o["safest"]
        c["options"] = [{"id": s["id"], "title": s["title"], "risk": s["risk"], "effort": s["effort"],
                         "reversibility": s["reversibility"], "data_loss": s["data_loss"], "feasible": s["feasible"],
                         "verify": s["verify"], "notes": s["notes"]} for s in o["strategies"]]
        c.setdefault("where", [])
    ev = evidence(apps, intels, reports, deps, audits)
    for a in rebuilt:
        for d in ("framework", "runtime", "dependency"):
            if a in ev[d]:
                ev[d][a] = ("n/a", "its features are rebuilt, not reused (menu strategies), so its stack does not "
                                   "constrain the merged app")
    table = dimension_table(ev, conflicts)
    open_c = [c for c in conflicts if c.get("status") != "resolved"]
    not_integrable = [c["id"] for c in open_c if not c["integrable"]]
    gaps = [d for d in CORE if table[d]["status"] == "insufficient-evidence"]
    if not_integrable:
        verdict = "INCOMPATIBLE"
    elif gaps:
        verdict = "INSUFFICIENT_EVIDENCE"
    elif any(c["severity"] in ("critical", "high", "medium") for c in open_c):
        verdict = "PARTIALLY_COMPATIBLE"
    else:
        verdict = "COMPATIBLE"
    order = {s: i for i, s in enumerate(SEVERITIES)}
    conflicts.sort(key=lambda c: (order[c["severity"]], c["dimension"], c["id"]))
    return {
        "tool": "compat_matrix.py", "version": TOOL_VERSION, "apps": apps, "verdict": verdict,
        "verdict_reasons": {"not_integrable": not_integrable, "core_dimensions_without_evidence": gaps,
                            "open_by_severity": {s: sum(1 for c in open_c if c["severity"] == s) for s in SEVERITIES}},
        "blocking": [c["id"] for c in open_c if c["severity"] == "critical"],
        "dimensions": table, "risk": risk_score(conflicts, table, audits, verdict), "conflicts": conflicts,
        "context": context or {}, "cross_intel": cross, "not_applicable": not_applicable,
        "limits": ["code facts for JS/TS, Go and Java are lexical; Python is parsed; see code_intel.py",
                   "a dimension marked compatible means nothing was found in the evidence listed, not that the "
                   "features were run together",
                   "performance findings are heuristics over code facts, not measurements"],
    }


# ---------------------------------------------------------------------------------------------
# workspace mode
# ---------------------------------------------------------------------------------------------

def _source_dir(mixer_dir, s):
    return os.path.join(mixer_dir, "sources", f"{s['id']}-{s.get('slug', '')}")


def _kept_locations(srcs, reports, kept_rows):
    """{app: [(path relative to the source, line)]} cited by the evidence of kept features."""
    out = {}
    for s in srcs:
        rep = reports.get(s["id"]) or {}
        ev = {e["id"]: e for e in rep.get("evidence", [])}
        feats = {f["id"]: f for f in rep.get("features", [])}
        prefix = (s.get("local_path") or "").rstrip("/") + "/"
        locs = []
        for r in kept_rows:
            for fid in (r.get("source_features") or "").split(";"):
                for eid in (feats.get(fid.strip()) or {}).get("evidence", []):
                    loc = (ev.get(eid) or {}).get("locator", "")
                    path, _, line = loc.rpartition(":")
                    if line.isdigit() and path:
                        locs.append((path[len(prefix):] if prefix != "/" and path.startswith(prefix) else path, line))
        out[s["id"]] = sorted(set(locs))
    return out


def from_mixer(mixer_dir, use_all=False):
    import check_compatibility
    project = load_json(os.path.join(mixer_dir, "project.json"))
    srcs = project.get("sources", [])
    try:
        v22 = check_compatibility.run(mixer_dir, use_all=use_all)
        apps = v22.get("apps") or [s["id"] for s in srcs]
    except (OSError, ValueError, KeyError) as e:
        v22 = {"conflicts": [], "error": str(e)}
        apps = [s["id"] for s in srcs]
    intels, reports, audits, invariants = {}, {}, {}, []
    for s in srcs:
        if s["id"] not in apps:
            continue
        d = _source_dir(mixer_dir, s)
        for name, target in (("intel.json", intels), ("source.json", reports), ("security-audit.json", audits)):
            p = os.path.join(d, name)
            if os.path.exists(p):
                target[s["id"]] = load_json(p)
        for r in (reports.get(s["id"]) or {}).get("rules", []) or []:
            if r.get("invariant"):
                invariants.append({"app": s["id"], "key": r["key"], "value": r.get("value"),
                                   "reason": r.get("reason", ""), "where": ",".join(r.get("evidence", []))})
    inv_path = os.path.join(mixer_dir, "compat", "invariants.json")
    if os.path.exists(inv_path):
        invariants += [i for i in load_json(inv_path) if i.get("app") in apps]
    dep_path = os.path.join(mixer_dir, "compat", "dep-graph.json")
    deps = load_json(dep_path) if os.path.exists(dep_path) else None
    arch_path = os.path.join(mixer_dir, "design", "architecture.json")
    ctx = {}
    if os.path.exists(arch_path):
        st = load_json(arch_path).get("style")
        ctx["architecture_style"] = st.get("selected") if isinstance(st, dict) else st
    ctx["migration_risk"] = {m["entity"].lower(): m["risk"] for m in v22.get("migrations", [])}
    res = load_resolutions(mixer_dir)
    rebuilt = []
    menu = os.path.join(mixer_dir, "feature-menu.csv")
    rights = {s["id"]: (s.get("access") or s.get("rights") or "").lower() for s in srcs}
    if os.path.exists(menu):
        from validate_feature_menu import load as load_menu
        rows = [r for r in load_menu(menu) if (r.get("pick") or "").lower() == "keep"]
        for a in apps:
            mine = [r for r in rows if (r.get("source_app") or "").strip() == a]
            reuse = [r for r in mine if (r.get("implementation_strategy") or "").lower() in ("reuse", "adapt")]
            if rights.get(a) == "closed" or (mine and not reuse) or not mine:
                rebuilt.append(a)
    else:
        rebuilt = [a for a in apps if rights.get(a) == "closed"]
    ctx["rebuilt_sources"] = rebuilt
    if os.path.exists(menu):
        ctx["kept_feature_locations"] = _kept_locations(srcs, reports, rows)
    out = build(apps, intels, reports, v22, deps, audits, invariants, res, ctx, rebuilt=rebuilt)
    out["migrations"] = v22.get("migrations", [])
    out["scope"] = v22.get("scope")
    return out


def to_markdown(m):
    lines = ["# Compatibility matrix", "", f"**Verdict: {m['verdict']}** (risk {m['risk']['score']}/100, "
             f"{m['risk']['band']}). Apps: {', '.join(m['apps'])}.", ""]
    r = m["verdict_reasons"]
    if r["not_integrable"]:
        lines.append("- Not integrable without choosing, dropping or deferring: " + ", ".join(r["not_integrable"]))
    if r["core_dimensions_without_evidence"]:
        lines.append("- Core dimensions without evidence: " + ", ".join(r["core_dimensions_without_evidence"]))
    lines += ["", "| dimension | status | open | evidence per source |", "|---|---|---|---|"]
    for d, row in m["dimensions"].items():
        ev = "; ".join(f"{a}: {v['status']} ({v['basis']})" for a, v in row["evidence"].items())
        sev = ", ".join(f"{n} {s}" for s, n in row["by_severity"].items()) or "-"
        lines.append(f"| {d}{' (core)' if row['core'] else ''} | {row['status']} | {sev} | {ev} |")
    lines += ["", "## Conflicts", ""]
    for c in m["conflicts"]:
        if c.get("status") == "resolved":
            continue
        lines += [f"### {c['id']}", "",
                  f"- **What:** {c['detail']}",
                  f"- **Where:** {', '.join(c['where'][:6]) or ', '.join(c.get('apps', [])) or 'see sources'}",
                  f"- **Why it matters:** {c['why']}",
                  f"- **Severity / dimension:** {c['severity']} / {c['dimension']}",
                  "- **Possible solutions:** " + "; ".join(o["title"] for o in c["options"]),
                  "- **Required modifications:** " + "; ".join(c["required_modifications"]),
                  f"- **Verification:** {c['verification']}",
                  f"- **Safest option:** {c['safest_option']}" + ("" if c["integrable"] else " (NOT integrable)"),
                  f"- **Status:** {c.get('status')}", ""]
    lines += ["## Risk score", "", f"{m['risk']['score']} ({m['risk']['band']}): " + ", ".join(
        f"{k} {v}" for k, v in m["risk"]["components"].items()), "", "## Limits", ""] + [f"- {x}" for x in m["limits"]]
    return "\n".join(lines) + "\n"


def _write(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def _pairs(items):
    out = {}
    for item in items:
        a, _, p = item.partition("=")
        out[a] = load_json(p)
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description="Twelve-dimension compatibility matrix.")
    p.add_argument("--mixer")
    p.add_argument("--all", action="store_true")
    p.add_argument("--intel", action="append", default=[])
    p.add_argument("--security", action="append", default=[])
    p.add_argument("--deps")
    p.add_argument("--conflicts")
    p.add_argument("--invariants")
    p.add_argument("--resolutions")
    p.add_argument("--rebuild", action="append", default=[], metavar="APP",
                   help="this source's features are rebuilt, not reused: its stack does not constrain the merge")
    p.add_argument("--out")
    p.add_argument("--md")
    p.add_argument("--write", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--strict", action="store_true", help="exit 1 also for open high conflicts")
    args = p.parse_args(argv)
    try:
        if args.mixer:
            m = from_mixer(args.mixer, args.all)
            out = args.out or (os.path.join(args.mixer, "compat", "compatibility-matrix.json") if args.write else None)
            md = args.md or (os.path.join(args.mixer, "compat", "compatibility-matrix.md") if args.write else None)
        else:
            intels = _pairs(args.intel)
            if not intels:
                print("error: give --mixer or at least one --intel APP=FILE")
                return 2
            deps = load_json(args.deps) if args.deps else None
            extra = load_json(args.conflicts) if args.conflicts else []
            inv = load_json(args.invariants) if args.invariants else []
            res = load_json(args.resolutions) if args.resolutions else {}
            apps = sorted(set(intels) | set((deps or {}).get("apps", [])))
            m = build(apps, intels, {}, None, deps, _pairs(args.security), inv, res, {}, extra, rebuilt=args.rebuild)
            out, md = args.out, args.md
    except (OSError, ValueError, KeyError) as e:
        print(f"error: {e}")
        return 2
    if out:
        _write(out, json.dumps(m, indent=1) + "\n")
    if md:
        _write(md, to_markdown(m))
    if args.json:
        print(json.dumps(m, indent=1))
    else:
        print(f"verdict {m['verdict']}, risk {m['risk']['score']} ({m['risk']['band']}); "
              + ", ".join(f"{d}={r['status']}" for d, r in m["dimensions"].items()))
    blocking = m["blocking"] + ([c["id"] for c in m["conflicts"] if c["severity"] == "high" and
                                 c.get("status") != "resolved"] if args.strict else [])
    return 1 if m["verdict"] in ("INCOMPATIBLE", "INSUFFICIENT_EVIDENCE") or blocking else 0


if __name__ == "__main__":
    sys.exit(main())

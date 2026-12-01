#!/usr/bin/env python3
"""Feature Mixer analyses (3.5): the capability work that needs no judgement, read-only on the workflow.

Usage:
    python3 analysis.py compare [--mixer mixer/] [TOPIC] [--features A-F001,B-F002] [--json] [--no-write]
    python3 analysis.py conflicts [--mixer mixer/] [--all] [--topic T] [--json]
    python3 analysis.py impact [--mixer mixer/] "<change request>" [--json]
    python3 analysis.py show <capability> [--mixer mixer/] [--topic T] [--json]
    python3 analysis.py units [--mixer mixer/] IU001,...

(`fm.py compare`, `fm.py show`, `fm.py change` and `fm.py ask --run` call these; SKILL.md uses those.)

  compare    how the sources implement one area ("authentication") or a set of features: what each has, with
             evidence, where they agree and differ, and the conflicts for that area (the recorded analysis when
             it is current, else a preview computed in memory). Writes only mixer/analysis/comparison-<topic>.*,
             with the fingerprints of the reports it read, so it shows as out of date when they change.
  conflicts  the conflicts and whether each is settled. Reads the recorded analysis; when it is out of date or
             not made yet, computes a preview from the current inputs in memory (compat_matrix.from_mixer) and
             labels it so. Never writes the recorded analysis.
  impact     what a change request ("change the database from PostgreSQL to SQLite") touches: design decisions,
             stack and configuration, data model, conflicts, units, change plans, tests, the steps that go out of
             date and the approvals needed again. Changes nothing; `fm.py change --record` records it.
  show       the recorded results of one capability with whether they are current.
  units      which plan units an implementation request covers, in build order, with unbuilt dependencies.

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

import capabilities as C  # noqa: E402
import fm  # noqa: E402
import router  # noqa: E402

LABEL = {s: C.REG[C.BY_STAGE[s]].label for s in fm.NAMES}


def plain(text):
    """Step names inside status details, in the user's words."""
    out = text or ""
    for s in sorted(fm.NAMES, key=len, reverse=True):
        out = re.sub(r"(?<![\w-])" + re.escape(s) + r"(?![\w-])", f"\"{LABEL[s]}\"", out)
    return out


def freshness(ctx, artifact):
    s = C.artifact_state(ctx, artifact)
    return {"state": s["state"], "says": {
        "current": "up to date",
        "stale": "out of date" + (f": {plain(s['detail'])}" if s["detail"] else ""),
        "failed": "failed last time" + (f": {plain(s['detail'])}" if s["detail"] else ""),
        "waiting-approval": "done, waiting for your approval",
        "in-progress": "in progress, not finished",
        "missing": "not done yet"}.get(s["state"], s["state"])}


def _load(mixer, *p):
    path = os.path.join(mixer, *p)
    try:
        return fm.load_json(path) if os.path.exists(path) else None
    except ValueError:
        return None


def _match(text, terms):
    low = (text or "").lower()
    return any(router._has(low, t) for t in terms if t)


def _flat(x):
    if isinstance(x, dict):
        return " ".join(f"{k} {_flat(v)}" for k, v in x.items())
    if isinstance(x, list):
        return " ".join(_flat(v) for v in x)
    return str(x) if x is not None else ""


def _source_dir(mixer, s):
    return os.path.join(mixer, "sources", f"{s['id']}-{s['slug']}")


# ---------------------------------------------------------------------------------------------
# scope: a topic or ids, resolved against the workspace
# ---------------------------------------------------------------------------------------------

def resolve_scope(mixer, scope):
    terms = [t for t in (scope.get("terms") or []) if t]
    feats = fm.features(mixer)
    out = {"features": [], "menu_rows": [], "unified": [], "units": [], "conflicts": [], "decisions": []}
    explicit_f = set(scope.get("features") or [])
    apps = set(scope.get("source_apps") or [])
    for fid, f in sorted(feats.items()):
        if apps and f.get("app") not in apps and fid not in explicit_f:
            continue  # "the login from App A": only A's features
        if fid in explicit_f or (terms and _match(f"{f.get('name')} {f.get('description')}", terms)) or \
                (apps and not terms and not explicit_f):
            out["features"].append(fid)
    for r in fm._menu_rows(mixer):
        refs = [x.strip() for x in (r.get("source_features") or "").split(";") if x.strip()]
        if r.get("id") in (scope.get("menu_rows") or []) or set(refs) & set(out["features"]) or \
                (terms and _match(f"{r.get('feature')} {r.get('area')} {r.get('description')}", terms)):
            out["menu_rows"].append(r.get("id"))
    mp = _load(mixer, "merge-plan.json") or {}
    for u in mp.get("unified_features", []):
        if u.get("id") in (scope.get("unified") or []) or set(u.get("source_features", [])) & set(out["features"]) or \
                set(u.get("menu_ids", [])) & set(out["menu_rows"]) or \
                (terms and _match(f"{u.get('name')} {u.get('behaviour', '')} {u.get('rationale', '')}", terms)):
            out["unified"].append(u["id"])
    plan = _load(mixer, "implementation-plan.json") or {}
    for u in plan.get("units", []):
        if u.get("id") in (scope.get("units") or []) or set(u.get("features", [])) & set(out["unified"]) or \
                (terms and _match(f"{u.get('title')} {u.get('behaviour', '')}", terms)):
            out["units"].append(u["id"])
    m = _load(mixer, "compat", "compatibility-matrix.json") or {}
    dim = scope.get("dimension")
    for c in m.get("conflicts", []):
        if c["id"] in (scope.get("conflicts") or []) or (dim and c.get("dimension") == dim) or \
                (terms and _match(f"{c['id'].replace(':', ' ')} {c.get('detail', '')}", terms)):
            out["conflicts"].append(c["id"])
    a = _load(mixer, "design", "architecture.json") or {}
    for d in a.get("decisions", []):
        if d.get("id") in (scope.get("decisions") or []) or set(d.get("conflicts", [])) & set(out["conflicts"]) or \
                (terms and _match(f"{d.get('decision')} {d.get('reason', '')}", terms)):
            out["decisions"].append(d.get("id"))
    return {k: v for k, v in out.items() if v}


def unit_selection(mixer, units):
    """The asked units plus the unbuilt units they depend on, in build order, and which are built."""
    plan = _load(mixer, "implementation-plan.json") or {}
    by_id = {u.get("id"): u for u in plan.get("units", []) if isinstance(u, dict)}
    applied = {u: bool(ps) for u, ps in fm.unit_progress(mixer)["units"].items()}
    asked = [u for u in units if u in by_id]
    unknown = [u for u in units if u not in by_id]
    order, seen = [], set()

    def visit(u, top):
        if u in seen or u not in by_id:
            return
        seen.add(u)
        for d in by_id[u].get("depends_on", []):
            if not applied.get(d):
                visit(d, False)
        if top or not applied.get(u):
            order.append(u)
    for u in asked:
        visit(u, True)
    built = []

    def deps(u, acc):
        for d in by_id.get(u, {}).get("depends_on", []):
            if d not in acc:
                acc.append(d)
                deps(d, acc)
        return acc
    for u in asked:
        built += [d for d in deps(u, []) if applied.get(d) and d not in built and d not in order]
    return {"asked": asked, "order": order, "applied": {u: applied.get(u, False) for u in order}, "unknown": unknown,
            "built_dependencies": built}


# ---------------------------------------------------------------------------------------------
# compatibility: the recorded analysis when current, else a preview in memory
# ---------------------------------------------------------------------------------------------

def _matrix(mixer, ctx):
    st, detail = ctx.stage("compatibility-analysis")
    m = _load(mixer, "compat", "compatibility-matrix.json")
    if m is not None and st in ("done", "waiting-approval", "in-progress", fm.NOT_APPLICABLE):
        return m, "recorded", ("waiting for your approval" if st == "waiting-approval" else
                               "in progress" if st == "in-progress" else "")
    ext = ctx.stage("feature-extraction")[0]
    if ext not in C.FRESH and not glob.glob(os.path.join(mixer, "sources", "*", "source.json")):
        return None, "none", "there are no source reports to analyse yet"
    why = (f"the recorded analysis is out of date ({plain(detail)})" if st == "stale" else
           "the compatibility analysis has not been recorded yet")
    try:
        import compat_matrix
        sel_done = ctx.stage("feature-selection")[0] in C.FRESH
        return compat_matrix.from_mixer(mixer, use_all=not sel_done), "preview", why
    except (OSError, ValueError, KeyError, TypeError) as e:
        return None, "none", f"a preview could not be computed: {e}"


def _conflict_row(c, resolutions):
    res = c.get("resolution") if isinstance(c.get("resolution"), dict) else resolutions.get(c["id"])
    decided = isinstance(res, dict) and bool(res.get("decision"))
    opts = [o for o in (c.get("options") or []) if isinstance(o, dict)]
    safest = next((o.get("title") for o in opts if o.get("id") == c.get("safest_option")), None)
    return {"id": c["id"], "dimension": c.get("dimension"), "severity": c.get("severity"),
            "status": c.get("status"), "settled": decided or c.get("status") == "resolved",
            "known": "confirmed (read from code)" if fm.conflict_is_confirmed(c) else "hypothetical (from reports)",
            "what": c.get("detail", ""), "why": c.get("why", ""), "where": (c.get("where") or [])[:3],
            "options": [o.get("title") for o in opts][:4], "safest": safest,
            "decision": res.get("decision") if decided else None}


def conflicts_view(mixer, which="unresolved", topic=None):
    ctx = C.Ctx(mixer)
    m, basis, note = _matrix(mixer, ctx)
    out = {"capability": "conflict-resolution", "basis": basis, "note": note, "which": which, "topic": topic,
           "conflicts": [], "counts": {}}
    if m is None:
        out["says"] = f"No conflicts to show: {note}."
        return out
    res = _load(mixer, "compat", "resolutions.json") or {}
    terms = router.topic_terms(topic) if topic else []
    dim = router.dimension_of(topic) if topic else None
    rows = [_conflict_row(c, res) for c in m.get("conflicts", [])]
    if topic:
        rows = [r for r in rows if r["dimension"] == dim or _match(f"{r['id'].replace(':', ' ')} {r['what']}", terms)]
    out["counts"] = {"total": len(rows), "unresolved": sum(1 for r in rows if not r["settled"])}
    out["conflicts"] = [r for r in rows if which == "all" or not r["settled"]]
    out["verdict"] = m.get("verdict")
    lead = {"recorded": "From the recorded compatibility analysis" + (f" ({note})" if note else ""),
            "preview": f"Recomputed now from the current reports, not recorded: {note}"}[basis]
    out["says"] = (f"{lead}. {out['counts']['unresolved']} of {out['counts']['total']} conflict(s) unresolved"
                   + (f" for {topic}" if topic else "") + f"; verdict {m.get('verdict')}.")
    return out


# ---------------------------------------------------------------------------------------------
# feature comparison
# ---------------------------------------------------------------------------------------------

FACTS = {
    "authentication": [("auth", None)],
    "authorization": [("auth", ("roles", "role_permissions", "model")), ("tenancy", None)],
    "database": [("stack", ("database",)), ("entities", "names")],
    "api": [("api", None), ("endpoints", "count")],
    "framework": [("stack", ("backend", "frontend")), ("packages", "count")],
    "runtime": [("runtimes", None), ("stack", ("backend",))],
    "deployment": [("configuration", "names"), ("stack", ("infrastructure",))],
}


def _facts(rep, dim):
    out = []
    for key, pick in FACTS.get(dim or "", []):
        v = rep.get(key)
        if not v:
            continue
        if isinstance(v, dict):
            for k, x in v.items():
                if k in ("evidence", "basis") or (pick and k not in pick) or x in (None, "", [], {}):
                    continue
                out.append({"what": f"{key} {k}".replace("_", " "), "value": _flat(x).strip(),
                            "evidence": v.get("evidence", []), "basis": v.get("basis")})
        elif isinstance(v, list):
            if pick == "count":
                out.append({"what": key, "value": f"{len(v)} listed", "evidence": [], "basis": None})
            else:
                names = [(x.get("name") or x.get("key") or x.get("id")) if isinstance(x, dict) else str(x) for x in v]
                out.append({"what": key, "value": ", ".join(n for n in names if n), "evidence": [], "basis": None})
        else:
            out.append({"what": key, "value": str(v), "evidence": [], "basis": None})
    return out


def _code_facts(intel, dim, terms):
    if not intel:
        return []
    out = []
    routes = intel.get("routes") or []
    if dim == "authentication":
        kinds = sorted({m.get("kind") for m in ((intel.get("auth") or {}).get("mechanisms") or []) if m.get("kind")})
        if kinds:
            out.append({"what": "auth mechanisms in code", "value": ", ".join(kinds)})
        if routes:
            cnt = {}
            for r in routes:
                cnt[r.get("auth", "unknown")] = cnt.get(r.get("auth", "unknown"), 0) + 1
            out.append({"what": "routes by login requirement", "value": ", ".join(f"{v} {k}" for k, v in sorted(cnt.items()))})
    if dim == "database":
        ents = [e.get("name") for e in intel.get("entities") or [] if isinstance(e, dict)]
        if ents:
            out.append({"what": "data models in code", "value": ", ".join(e for e in ents if e)})
    if dim == "api" and routes:
        out.append({"what": "routes in code", "value": str(len(routes))})
    fws = intel.get("frameworks") or {}
    names = sorted({f.get("name") for fs in (fws.values() if isinstance(fws, dict) else []) for f in
                    (fs if isinstance(fs, list) else []) if isinstance(f, dict) and f.get("name") and
                    (dim in ("framework", "runtime") or _match(f"{f.get('name')} {f.get('layer', '')}", terms) or
                     (dim == "authentication" and f.get("layer") == "auth") or
                     (dim == "database" and f.get("layer") in ("orm", "db", "database")))})
    if names:
        out.append({"what": "frameworks and libraries in code", "value": ", ".join(names)})
    return out


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "features").lower()).strip("-")[:40] or "features"


def compare(mixer, topic=None, features=None, write=True):
    ctx = C.Ctx(mixer)
    if not ctx.exists:
        raise fm.Refused("no project yet: add the sources first (reconnaissance)")
    features = list(features or [])
    terms = router.topic_terms(topic) if topic else []
    dim = router.dimension_of(topic) if topic else None
    feats = fm.features(mixer)
    sources = []
    for s in ctx.project.get("sources", []):
        d = _source_dir(mixer, s)
        rep = _load(d, "source.json") or {}
        intel = _load(d, "intel.json")
        mine = [{"id": fid, "name": f["name"], "description": f.get("description", ""), "basis": f.get("basis"),
                 "confidence": f.get("confidence"), "evidence": f.get("evidence", []), "complete": f.get("complete")}
                for fid, f in sorted(feats.items()) if f.get("app") == s["id"] and
                (fid in features or (terms and _match(f"{f['name']} {f.get('description', '')}", terms)) or
                 (not terms and not features))]
        sources.append({"app": s["id"], "name": s["name"], "access": s.get("access"), "features": mine,
                        "facts": _facts(rep, dim), "code": _code_facts(intel, dim, terms),
                        "coverage": rep.get("coverage")})
    with_any = [x for x in sources if x["features"] or x["facts"] or x["code"]]
    agree, differ = [], []
    keys = {}
    for x in sources:
        for f in x["facts"] + x["code"]:
            keys.setdefault(f["what"], {})[x["app"]] = f["value"]
    for k, vals in sorted(keys.items()):
        if len(vals) < 2:
            continue
        (agree if len(set(v.lower() for v in vals.values())) == 1 else differ).append({"what": k, "values": vals})
    only = [{"app": x["app"], "features": [f["id"] for f in x["features"]]} for x in sources
            if x["features"] and all(not y["features"] for y in sources if y is not x)]
    m, basis, note = _matrix(mixer, ctx)
    conflicts = []
    if m is not None:
        res = _load(mixer, "compat", "resolutions.json") or {}
        for c in m.get("conflicts", []):
            fs = set(c.get("features") or [])
            if (dim and c.get("dimension") == dim) or (features and fs & set(features)) or \
                    (terms and _match(f"{c['id'].replace(':', ' ')} {c.get('detail', '')}", terms)):
                conflicts.append(_conflict_row(c, res))
    stages = ["reconnaissance", "feature-extraction"] + (["compatibility-analysis"] if basis == "recorded" else [])
    ext = ctx.stage("feature-extraction")
    result = {"tool": "fm.py compare", "version": fm.TOOL_VERSION, "generated_at": fm.now(), "topic": topic,
              "dimension": dim, "features_asked": features, "terms": terms[:12],
              "validated": ext[0] in C.FRESH,
              "validation_note": "" if ext[0] in C.FRESH else
              f"the feature inventory is {ext[0]} ({plain(ext[1]) or 'not completed'}): treat this as a draft",
              "sources": sources, "agree": agree, "differ": differ, "only_in": only,
              "conflicts": {"basis": basis, "note": note, "items": conflicts},
              "inputs": C.inputs_fingerprints(ctx, stages)}
    found = sum(len(x["features"]) for x in sources)
    result["says"] = (f"{len(with_any)} of {len(sources)} source(s) have something on "
                      f"{topic or ', '.join(features) or 'their features'}: {found} matching feature(s), "
                      f"{len(differ)} difference(s), {len(agree)} point(s) in common, {len(conflicts)} conflict(s) "
                      f"({'recorded' if basis == 'recorded' else 'preview, not recorded' if basis == 'preview' else 'none available'}).")
    if not with_any:
        result["says"] = (f"Nothing in the source reports matches {topic or features}. Areas that do exist: "
                          + ", ".join(sorted({(f.get('name') or '') for f in feats.values()})[:12]) + ".")
    if write:
        os.makedirs(os.path.join(mixer, "analysis"), exist_ok=True)
        base = os.path.join(mixer, "analysis", "comparison-" + _slug(topic or "-".join(features)))
        with open(base + ".json", "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1)
            f.write("\n")
        with open(base + ".md", "w", encoding="utf-8") as f:
            f.write(comparison_markdown(result))
        result["written"] = [os.path.relpath(base + ".json", mixer).replace(os.sep, "/"),
                             os.path.relpath(base + ".md", mixer).replace(os.sep, "/")]
        fm.log(mixer, "comparison", topic=topic, features=features, file=result["written"][0])
    return result


def comparison_markdown(r):
    out = [f"# Comparison: {r['topic'] or ', '.join(r['features_asked']) or 'all features'}", "",
           f"Generated {r['generated_at']} by `fm.py compare` from the source reports. "
           + ("Built on the validated feature inventory." if r["validated"] else f"Draft: {r['validation_note']}."), ""]
    for s in r["sources"]:
        out += [f"## {s['app']} {s['name']} ({s.get('access')})", ""]
        out += [f"- {f['id']} {f['name']}: {f['description']} (evidence {', '.join(f['evidence']) or '-'}; "
                f"{f['basis']}, {f['confidence']})" for f in s["features"]] or ["- no matching feature"]
        out += [f"- {x['what']}: {x['value']}" + (f" (evidence {', '.join(x['evidence'])})" if x.get("evidence") else "")
                for x in s["facts"] + s["code"]]
        out.append("")
    out += ["## Where they differ", ""] + ([f"- {d['what']}: " + "; ".join(f"{a}: {v}" for a, v in d["values"].items())
                                          for d in r["differ"]] or ["- nothing recorded differs"])
    out += ["", "## In common", ""] + ([f"- {d['what']}: {list(d['values'].values())[0]}" for d in r["agree"]] or ["- none"])
    c = r["conflicts"]
    out += ["", f"## Conflicts ({c['basis']}{': ' + c['note'] if c['note'] else ''})", ""]
    out += [f"- {x['id']} ({x['severity']}, {x['known']}): {x['what']}" + (f" — decided: {x['decision']}" if x["decision"] else
                                                                            " — not settled") for x in c["items"]] or ["- none"]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------------------------
# change impact
# ---------------------------------------------------------------------------------------------

DB_FILES = re.compile(r"(?:^|/)(?:db|database|schema|models?|migrations?|orm|prisma|store|storage|repository)"
                      r"(?:[./_-]|$)|\.sql$", re.I)


def change_impact(mixer, text, change=None):
    ctx = C.Ctx(mixer)
    if not ctx.exists:
        raise fm.Refused("no project yet: a change can be recorded once there is one")
    ch = change or router.parse_change(text) or {"what": router.topic_of(text), "from": None, "to": None,
                                                  "dimension": router.dimension_of(router.topic_of(text) or "")}
    dim = ch.get("dimension")
    strong = []
    for t in (ch.get("from"),):
        if t:
            strong += [t.lower()] + (router.TECH.get(t, (None, []))[1])
    to_words = [ch["to"].lower()] + router.TECH.get(ch["to"], (None, []))[1] if ch.get("to") else []
    area = [w for w in (router.topic_terms(ch.get("what") or "") or []) if len(w) > 2][:12]
    if dim == "database":
        area = list(dict.fromkeys(area + ["database", "db", "storage", "sql"]))
    hits = {"decisions": [], "stack": [], "configuration": [], "entities": [], "modules": [], "conflicts": [],
            "unified": [], "units": [], "change_plans": [], "tests": [], "sources_using_old": []}
    a = _load(mixer, "design", "architecture.json") or {}
    stack = a.get("stack") or {}
    already = False
    for k, v in (stack.items() if isinstance(stack, dict) else []):
        if k == "reasons":
            continue
        txt = f"{k} {_flat(v)}"
        if (strong and _match(txt, strong)) or (dim and k.lower() == dim) or (area and _match(k, area)):
            hits["stack"].append(f"{k}: {_flat(v)}")
            if to_words and _match(_flat(v), to_words) and not (strong and _match(_flat(v), strong)):
                already = True
    for d in a.get("decisions", []):
        txt = f"{d.get('decision')} {d.get('reason', '')}"
        if (strong and _match(txt, strong)) or (area and _match(txt, area)) or (to_words and _match(txt, to_words)):
            hits["decisions"].append(f"{d.get('id')}: {d.get('decision')}")
    conf = a.get("configuration") or {}
    for k, v in (conf.items() if isinstance(conf, dict) else []):
        if (strong and _match(f"{k} {_flat(v)}", strong)) or (area and _match(f"{k.replace('_', ' ')} {_flat(v)}", area)):
            hits["configuration"].append(f"{k}: {_flat(v)}")
    if dim == "database":
        hits["entities"] = [e.get("name") for e in a.get("entities", []) if e.get("name")]
    for mod in a.get("modules", []):
        if (strong and _match(_flat(mod), strong)) or (area and _match(f"{mod.get('name')} {mod.get('responsibility', '')}", area)):
            hits["modules"].append(mod.get("name"))
    m = _load(mixer, "compat", "compatibility-matrix.json") or {}
    for c in m.get("conflicts", []):
        if (dim and c.get("dimension") == dim) or (strong and _match(c.get("detail", ""), strong)):
            hits["conflicts"].append(c["id"])
    mp = _load(mixer, "merge-plan.json") or {}
    for u in mp.get("unified_features", []):
        if strong and _match(_flat(u), strong):
            hits["unified"].append(u["id"])
    plan = _load(mixer, "implementation-plan.json") or {}
    for u in plan.get("units", []):
        files = sum(((u.get("files") or {}).get(k, []) for k in ("create", "modify", "remove")), [])
        touches = (dim == "database" and (any(DB_FILES.search(f) for f in files) or u.get("migration"))) or \
                  (strong and _match(f"{u.get('title')} {u.get('behaviour', '')} {' '.join(files)}", strong)) or \
                  bool(set(u.get("features", [])) & set(hits["unified"]))
        if touches:
            hits["units"].append(u["id"])
            hits["tests"] += u.get("tests", [])
    applied_units = fm.unit_progress(mixer)["units"]
    for u in hits["units"]:
        hits["change_plans"] += applied_units.get(u, [])
    if not plan and dim == "database":
        for pp in sorted(glob.glob(os.path.join(mixer, "patches", "*", "plan.json"))):
            cp = _load(mixer, os.path.relpath(pp, mixer)) or {}
            files = [c.get("path", "") for c in cp.get("changes", []) if isinstance(c, dict)]
            if any(DB_FILES.search(f) for f in files) or (strong and _match(_flat(cp), strong)):
                hits["change_plans"].append(cp.get("id"))
    for s in ctx.project.get("sources", []):
        rep = _load(_source_dir(mixer, s), "source.json") or {}
        if strong and _match(_flat(rep.get("stack")), strong):
            hits["sources_using_old"].append(f"{s['id']} {s['name']}")
    # which step's decision this changes
    if ch.get("from") or ch.get("to") or dim in ("database", "framework", "runtime", "authentication", "deployment"):
        target = "architecture-design"
    elif hits["conflicts"]:
        target = "compatibility-analysis"
    else:
        target = "architecture-design"
    if router.ID_PATTERNS["features"].search(text or ""):
        target = "feature-selection"
    i = fm.NAMES.index(target)
    st = ctx.stage(target)[0]
    downstream = [n for n in fm.NAMES[i + 1:] if ctx.stage(n)[0] in C.FRESH + ("waiting-approval", "stale")]
    reapprove = []
    for n in [target] + downstream:
        if fm.BY_NAME[n][2] and ctx.stage(n)[0] in C.FRESH + ("waiting-approval", "stale"):
            reapprove.append(f"your approval of \"{LABEL[n]}\"")
    if hits["units"] or hits["change_plans"]:
        reapprove.append("an apply approval for each changed change plan")
    if dim == "database" and (hits["entities"] or hits["units"] or hits["change_plans"]):
        reapprove.append("a migration approval if existing data must move")
    if ctx.stage("verification")[0] in C.FRESH + ("waiting-approval", "stale") or hits["tests"]:
        reapprove.append("a test-run approval to verify again (sandboxed)")
    nothing = already and not (strong and any(_match(x, strong) for x in hits["stack"] + hits["decisions"]))
    result = {"request": text, "change": ch, "target_step": target, "target_label": LABEL[target],
              "target_status": st, "kind": "change" if st in C.FRESH + ("waiting-approval", "stale", "in-progress",
                                                                         "failed") else "constraint",
              "already_the_case": nothing, "touches": {k: v for k, v in hits.items() if v},
              "goes_out_of_date": [LABEL[n] for n in downstream] if not nothing else [],
              "out_of_date_steps": downstream if not nothing else [],
              "approvals_again": reapprove if not nothing else [],
              "verification": (sorted(set(hits["tests"])) + ["the full test suite, recorded and verified again",
                                                             "build verification of the changed code"])
              if not nothing and downstream else []}
    if nothing:
        result["says"] = (f"The design already uses {ch.get('to')} ({'; '.join(hits['stack'])}); "
                          + (f"{', '.join(hits['sources_using_old'])} used {ch.get('from')}. " if hits["sources_using_old"] else "")
                          + "Nothing needs to change, so nothing is recorded or redone.")
    elif result["kind"] == "constraint":
        result["says"] = (f"\"{LABEL[target]}\" has not been done yet, so this is recorded as a requirement "
                          "for it; nothing else is affected.")
    else:
        t = result["touches"]
        parts = [f"{len(t[k])} {k.replace('_', ' ')}" for k in ("decisions", "stack", "configuration", "entities",
                                                               "conflicts", "units", "change_plans", "tests") if t.get(k)]
        result["says"] = (f"This changes \"{LABEL[target]}\": it touches " + (", ".join(parts) or "no recorded item")
                          + ". Once recorded, " + (", ".join(f"\"{x}\"" for x in result["goes_out_of_date"]) or "nothing else")
                          + " go out of date until redone; needed again: " + ("; ".join(reapprove) or "nothing") + ".")
    return result


# ---------------------------------------------------------------------------------------------
# show: the recorded results of a capability, with whether they are current
# ---------------------------------------------------------------------------------------------

def show(mixer, cap_id, scope=None):
    scope = scope or {}
    if cap_id not in C.REG:
        raise fm.Refused(f"unknown capability '{cap_id}'; one of: {', '.join(C.ORDER)}")
    ctx = C.Ctx(mixer)
    if not ctx.exists:
        return {"capability": cap_id, "says": "There is no project yet.", "lines": [], "freshness": {"state": "missing"}}
    cap = C.REG[cap_id]
    fresh = freshness(ctx, cap.produces[0])
    lines = []
    data = {}
    topic = scope.get("topic")
    terms = router.topic_terms(topic) if topic else []
    if cap_id == "conflict-resolution":
        v = conflicts_view(mixer, scope.get("filter", "unresolved"), topic)
        for r in v["conflicts"]:
            lines.append(f"{r['id']} — {r['severity']}, {r['known']}: {r['what']}" +
                         (f" Why it matters: {r['why']}" if r["why"] else "") +
                         (f" Safest option: {r['safest']}." if r["safest"] else "") +
                         (f" Decided: {r['decision']}." if r["decision"] else " Not settled."))
        return {"capability": cap_id, "label": cap.label, "freshness": fresh, "says": v["says"], "lines": lines, "data": v}
    if cap_id == "source-reconnaissance":
        for s in ctx.project.get("sources", []):
            d = _source_dir(mixer, s)
            scan = _load(d, "security-scan.json") or {}
            rep = _load(d, "source.json") or {}
            lines.append(f"{s['id']} {s['name']} ({s['inputs'][0]['kind']}, {s.get('access')}): coverage "
                         f"{rep.get('coverage', 'not reported')}; {len(scan.get('findings', []))} scan finding(s)")
    elif cap_id == "feature-extraction":
        feats = fm.features(mixer)
        for fid, f in sorted(feats.items()):
            if not terms or _match(f"{f['name']} {f.get('description', '')}", terms):
                lines.append(f"{fid} {f['name']} ({f.get('basis')}, {f.get('confidence')}; evidence "
                             f"{', '.join(f.get('evidence', [])) or '-'})")
    elif cap_id == "feature-classification":
        groups = {}
        for r in fm._menu_rows(mixer):
            groups.setdefault(r.get("merge_type") or "unclassified", []).append(f"{r.get('id')} {r.get('feature')}")
        for k in sorted(groups):
            lines.append(f"{k}: {'; '.join(groups[k])}")
    elif cap_id == "feature-selection":
        res = fm.evaluate_selection(mixer, ctx.project)
        feats = fm.features(mixer)
        by = {}
        for f, s in res["state"].items():
            by.setdefault(s.split(" ")[0], []).append(f"{f} {feats.get(f, {}).get('name', '')}")
        lines = [f"{k}: {', '.join(sorted(v))}" for k, v in sorted(by.items())] + [f"warning: {w}" for w in res["warnings"]]
    elif cap_id == "feature-comparison":
        for rel in C.ARTIFACTS["comparisons"].existing(mixer):
            r = _load(mixer, rel) or {}
            changed = C.inputs_changed(ctx, r.get("inputs") or {})
            lines.append(f"{rel}: {r.get('topic') or ', '.join(r.get('features_asked', []))} — "
                         + ("out of date" if changed else "current") + f"; {r.get('says', '')}")
    elif cap_id == "compatibility-analysis":
        m, basis, note = _matrix(mixer, ctx)
        if m:
            sev = {}
            for c in m.get("conflicts", []):
                sev[c.get("severity")] = sev.get(c.get("severity"), 0) + 1
            lines.append(f"verdict {m.get('verdict')}, risk {(m.get('risk') or {}).get('score')} "
                         f"({(m.get('risk') or {}).get('band')}); conflicts: "
                         + (", ".join(f"{v} {k}" for k, v in sorted(sev.items())) or "none")
                         + (" (preview, not recorded: " + note + ")" if basis == "preview" else ""))
            lines += [f"{d}: {r.get('status')}" for d, r in (m.get("dimensions") or {}).items()]
    elif cap_id == "architecture-design":
        a = _load(mixer, "design", "architecture.json") or {}
        if a:
            st = a.get("style") or {}
            lines.append(f"style: {st.get('selected') if isinstance(st, dict) else st}")
            lines += [f"stack {k}: {_flat(v)}" for k, v in (a.get("stack") or {}).items() if k != "reasons"]
            lines += [f"module {x.get('name')}: {x.get('responsibility', '')}" for x in a.get("modules", [])]
            lines += [f"{d.get('id')}: {d.get('decision')}" for d in a.get("decisions", [])]
        lines += [f"open change {c['id']}: {c['request']}" for c in fm.open_changes(ctx.project)]
    elif cap_id == "implementation-planning":
        plan = _load(mixer, "implementation-plan.json") or {}
        aid = fm.plan_approval(mixer, ctx.project) if plan else None
        lines.append("approved" if aid else "not approved" if plan else "no plan")
        lines += [f"{u['id']} {u.get('title')}: {u.get('behaviour', '')} (features {', '.join(u.get('features', []))})"
                  for u in plan.get("units", [])]
    elif cap_id == "code-implementation":
        prog = fm.unit_progress(mixer)
        lines += [f"{u}: " + (f"built ({', '.join(p)})" if p else "not built") for u, p in prog["units"].items()]
    elif cap_id == "security-analysis":
        au = _load(mixer, "build", "app-security-audit.json")
        lines.append("built app: " + (fm._severity_counts(au.get("summary")) if au else "not audited"))
        for s in ctx.project.get("sources", []):
            sa = _load(_source_dir(mixer, s), "security-audit.json")
            if sa:
                lines.append(f"source {s['id']} {s['name']}: {fm._severity_counts(sa.get('summary'))}")
    elif cap_id == "build-verification":
        tv = _load(mixer, "test-verification.json") or {}
        ir = _load(mixer, "integration-report.json") or {}
        if tv or ir:
            lines.append(f"run {tv.get('run_id', 'none')}: {'verified' if tv.get('verified') else 'NOT verified'}; "
                         f"{fm._counts(ir.get('summary'))}")
            lines += [f"{k}: {v}" for k, v in sorted((tv.get("features") or {}).items())]
    elif cap_id == "final-reporting":
        if os.path.exists(os.path.join(mixer, "final-report.md")):
            lines.append("mixer/final-report.md")
    data["files"] = C.artifact_state(ctx, cap.produces[0])["files"]
    says = f"{cap.label}: {fresh['says']}." + ("" if lines else " Nothing recorded yet.")
    return {"capability": cap_id, "label": cap.label, "freshness": fresh, "says": says, "lines": lines, "data": data}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Feature Mixer analyses (read-only on the workflow).")
    ap.add_argument("--mixer")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("compare")
    p.add_argument("topic", nargs="?")
    p.add_argument("--features", default="")
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-write", action="store_true")
    p = sub.add_parser("conflicts")
    p.add_argument("--all", action="store_true")
    p.add_argument("--topic")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("impact")
    p.add_argument("text", nargs="+")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("show")
    p.add_argument("capability")
    p.add_argument("--topic")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("units")
    p.add_argument("units")
    args = ap.parse_args(argv)
    mixer = fm.find_mixer(args.mixer, read_only=args.cmd != "compare")
    try:
        if args.cmd == "compare":
            r = compare(mixer, args.topic, [x for x in re.split(r"[\s,]+", args.features) if x], not args.no_write)
        elif args.cmd == "conflicts":
            r = conflicts_view(mixer, "all" if args.all else "unresolved", args.topic)
        elif args.cmd == "impact":
            r = change_impact(mixer, " ".join(args.text))
        elif args.cmd == "show":
            r = show(mixer, args.capability, {"topic": args.topic})
        else:
            r = unit_selection(mixer, [x for x in re.split(r"[\s,]+", args.units) if x])
            args.json = True
        print(json.dumps(r, indent=1) if getattr(args, "json", False) else r.get("says", json.dumps(r)))
    except fm.Refused as e:
        print(f"refused: {e}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

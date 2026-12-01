"""Shared writer for the e2e operator's recon reports: source.json, report.md and module summaries per source."""
import json
import os

TODAY = "2026-11-12"


def ev(sid, i, loc, summary, basis="observed"):
    return {"id": f"{sid}-E{i:02d}", "source": f"{sid}-R01", "basis": basis, "locator": loc, "summary": summary}


def feat(sid, i, name, desc, evs, behaviour, logic, data, conf="high", depends=None):
    f = {"id": f"{sid}-F{i:02d}", "name": name, "description": desc, "evidence": evs, "basis": "observed",
         "confidence": conf, "observed_behaviour": behaviour, "business_logic": logic, "data": [data]}
    if depends:
        f["depends_on"] = depends
    return f


def typed(mixer, slug, report):
    """Entity fields with types from code_intel.py for the same tables (entities listed by table name)."""
    intel = json.load(open(os.path.join(mixer, "sources", slug, "intel.json")))
    by = {}
    for e in intel["entities"]:
        by.setdefault((e.get("table") or e["name"]).lower(), e)
        by.setdefault(e["name"].lower(), e)
    for ent in report["entities"]:
        src = by[ent["name"].lower()]
        cols = {f["name"]: f for f in src["fields"]}
        ent["fields"] = [{"name": n, "type": cols[n]["type"], "nullable": bool(cols[n].get("nullable"))}
                         for n in ent["fields"]]
        pk = [f for f in src["fields"] if f.get("primary_key")]
        if len(pk) == 1:
            ent["primary_key"] = {"name": pk[0]["name"], "type": pk[0]["type"]}


def md(r, access, licence, summary, security):
    a = r["app"]
    out = [f"# {a['name']} ({a['id']}): reverse-engineering report", "",
           f"App id: {a['id']} · Access: {access} · Licence: {licence} · Code reuse: allowed",
           f"Coverage: {r['coverage']} · Size: {r['size']}", "", "## Summary", "", summary, "", "## Sources used", "",
           "| Ref | Kind | Location | Accessed | Notes |", "| --- | --- | --- | --- | --- |"]
    out += [f"| {s['ref']} | {s['kind']} | {s['location']} | {s['accessed']} | {s.get('notes', '')} |"
            for s in r["sources_used"]]
    out += ["", "## Evidence", "", "| Id | Source | Basis | Locator | What it shows |", "| --- | --- | --- | --- | --- |"]
    out += [f"| {e['id']} | {e['source']} | {e['basis']} | `{e['locator']}` | {e['summary']} |" for e in r["evidence"]]
    out += ["", "## Features", ""]
    for f in r["features"]:
        out += [f"### {f['id']} {f['name']}", "", f"- **Evidence:** {', '.join(f['evidence'])}",
                f"- **Description:** {f['description']}", f"- **Observed behaviour:** {f['observed_behaviour']}",
                f"- **Business logic:** {f['business_logic']}", f"- **Data requirements:** {f['data'][0]}",
                f"- **Dependencies:** {', '.join(f.get('depends_on', [])) or 'none'}",
                f"- **Basis / confidence:** {f['basis']} / {f['confidence']}", ""]
    out += ["## Data model", ""]
    out += [f"- `{e['name']}`: {', '.join(x['name'] + ' ' + x['type'] for x in e['fields'])} ({', '.join(e['evidence'])})"
            for e in r["entities"]] or ["- none persisted (state is in memory)"]
    out += ["", "## Security notes", "", security, "", "## Unknowns", ""] + [f"- {u}" for u in r["unknowns"]] + [""]
    return "\n".join(out)


def write_all(mixer, sources):
    """sources: [(slug, report dict, access, licence, summary, security, {module: (purpose, rows)})]"""
    for slug, rep, access, lic, summary, security, mods in sources:
        d = os.path.join(mixer, "sources", slug)
        if rep["entities"]:
            typed(mixer, slug, rep)
        with open(os.path.join(d, "source.json"), "w") as f:
            json.dump(rep, f, indent=1)
        with open(os.path.join(d, "report.md"), "w") as f:
            f.write(md(rep, access, lic, summary, security))
        sd = os.path.join(d, "summaries")
        os.makedirs(sd, exist_ok=True)
        for mod, (purpose, rows) in mods.items():
            fn = "_root" if mod == "(root)" else mod.replace("/", "__")
            lines = [f"# Module summary: {mod} ({rep['app']['id']} {rep['app']['name']})", "",
                     f"Index: `index.json` · Read on: {TODAY} · Files read: the files named below", "",
                     "## Purpose", "", purpose, "", "## Features here", "", "| Feature | Files | Notes |",
                     "| --- | --- | --- |"] + [f"| {a} | `{b}` | {c} |" for a, b, c in rows]
            with open(os.path.join(sd, fn + ".md"), "w") as f:
                f.write("\n".join(lines) + "\n")
    print("reports written")

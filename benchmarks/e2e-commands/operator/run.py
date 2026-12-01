"""The 3.3 demo run: TagNotes from Jotter (A) and Labeller (B), driven only through the /feature-mixer commands.

    python3 run.py <project folder> <step> [<step> ...]      steps: setup, the ten command names, or all

The project folder holds sources/jotter and sources/labeller. Every workflow step goes through `fm.py begin`
and `fm.py complete`; between them the operator does what the step's engine asks Claude to do (write the
source reports, the menu, the design, the plan and the code) and runs the tools the engine names. Every
command is appended to commands.md next to this script's output, with the first lines of what it printed.

Approvals are given by the operator, standing in for a user: the mechanism is tested (each action requested,
granted for its exact scope, recorded), not a real user's choices.
"""

import json
import os
import shlex
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.normpath(os.path.join(HERE, "..", "..", "..", "feature-mixer"))
S = os.path.join(SKILL, "scripts")
OPERATOR = "demo operator (stands in for the user)"
TODAY = "2026-11-14"
ROOT = None
LOG = None


def sh(*argv, ok=(0,), show=6, env=None):
    """Run one command from the project folder; log it; stop the run on an unexpected exit code."""
    argv = [str(a) for a in argv]
    shown = " ".join(shlex.quote(a) for a in argv).replace(S + "/", "$FM/").replace(sys.executable, "python3")
    shown = shown.replace(HERE + "/", "operator/").replace(ROOT + "/", "")
    r = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True, env=dict(os.environ, **(env or {})))
    out = (r.stdout + r.stderr).rstrip()
    lines = out.splitlines()
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"\n```console\n$ {shown}\n")
        for ln in lines[:show]:
            f.write(ln.replace(ROOT + "/", "").replace(S + "/", "$FM/").replace(HERE + "/", "operator/")[:180] + "\n")
        if len(lines) > show:
            f.write(f"... ({len(lines) - show} more lines)\n")
        f.write(f"[exit {r.returncode}]\n```\n")
    if r.returncode not in ok:
        raise SystemExit(f"stopped: {shown} exited {r.returncode}\n{out[-3000:]}")
    return out


def py(script, *args, **kw):
    return sh(sys.executable, os.path.join(S, script), *args, **kw)


def fm(*args, **kw):
    return py("fm.py", *args, **kw)


def note(text):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write("\n" + text.strip() + "\n")


def jdump(rel, data):
    p = os.path.join(ROOT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
        f.write("\n")


def write(rel, text):
    p = os.path.join(ROOT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text.lstrip("\n"))


def load(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return json.load(f)


def project():
    return load("mixer/project.json")


def last_approval(action):
    return [a["id"] for a in project()["approvals"] if a["action"] == action][-1]


def log_row(kind, cells):
    p = os.path.join(ROOT, "mixer", "mixer-log.md")
    with open(p, encoding="utf-8") as f:
        lines = f.read().split("\n")
    head = "## Decisions and approvals" if kind == "decision" else "## Integration log"
    i = lines.index(head) + 1
    while not lines[i].startswith("| ---"):
        i += 1
    i += 1
    while i < len(lines) and lines[i].startswith("|"):
        i += 1
    lines.insert(i, "| " + " | ".join([TODAY] + cells) + " |")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def checkpoint(phase):
    py("checkpoint.py", "mixer/", "--phase", phase, *(["--include-target"] if os.path.isdir(os.path.join(ROOT, "app"))
                                                      and phase in ("implementation", "integration") else []))


# ---------------------------------------------------------------------------------------------------------

def setup():
    note("## setup\n\nThe user asked for one notes app with labels, from their two tools. Their words: "
         "\"/feature-mixer mix jotter and labeller into one notes app with labels\".")
    fm("route", "--", "/feature-mixer mix jotter and labeller into one notes app with labels")
    fm("init", "--name", "TagNotes", "--target", "app")
    fm("source", "add", "sources/jotter", "--name", "Jotter", "--access", "own-code")
    fm("source", "add", "sources/labeller", "--name", "Labeller", "--access", "own-code")
    note("Adding the same folder again is refused:")
    fm("source", "add", "./sources/jotter/", ok=(2,))
    fm("status")


def reconnaissance():
    note("## reconnaissance")
    fm("begin", "reconnaissance")
    py("check_environment.py", "--mixer", "mixer/", "--target", "app")
    for cap in ("browser", "web_fetch", "repository_access", "external_api"):
        py("check_environment.py", "--mixer", "mixer/", "--set", f"{cap}=not-needed",
           "both sources are local folders of the user's own code")
    for sid, slug in (("A", "jotter"), ("B", "labeller")):
        d = f"mixer/sources/{sid}-{slug}"
        py("scan_source.py", f"sources/{slug}", "--out", f"{d}/security-scan.json")
        py("index_repo.py", f"sources/{slug}", "--out", f"{d}/index.json")
        py("code_intel.py", "scan", f"sources/{slug}", "--out", f"{d}/intel.json", "--md", f"{d}/intel.md", "--app", sid)
        py("security_audit.py", f"sources/{slug}", "--intel", f"{d}/intel.json", "--out", f"{d}/security-audit.json",
           "--md", f"{d}/security-audit.md", ok=(0, 1))
    py("code_intel.py", "compare", "A=mixer/sources/A-jotter/intel.json", "B=mixer/sources/B-labeller/intel.json",
       "--out", "mixer/compat/cross-intel.json", "--md", "mixer/compat/cross-intel.md")
    py("dep_graph.py", "--mixer", "mixer/", "--out", "mixer/compat/dep-graph.json", "--md", "mixer/compat/dep-graph.md",
       "--mermaid", "mixer/compat/dep-graph.mmd")
    note("Rights, read from each source's LICENSE file (MIT) and confirmed by the user as their own code:")
    fm("source", "set", "A", "--licence", "MIT", "--code-reuse", "allowed", "--slice", "notes: add, list, delete")
    fm("source", "set", "B", "--licence", "MIT", "--code-reuse", "allowed", "--slice", "labels: add, remove, find, counts")
    note("Feature ids come from the registry, never typed by hand:")
    ids = {}
    for sid, names in (("A", ["Add a note", "List notes", "Delete a note"]),
                       ("B", ["Label an item", "Remove a label", "Find items by label", "Label counts"])):
        for n in names:
            ids[n] = fm("ids", "new", sid, n).strip()
    write_source_reports(ids)
    write("mixer/mixer-log.md", MIXER_LOG)
    log_row("run", ["recon", "check_environment, scan_source, index_repo, code_intel, security_audit, compare, "
                    "dep_graph; source reports written", "A and B complete; no high findings", "CP1"])
    checkpoint("recon")
    fm("complete", "reconnaissance", show=20)


MIXER_LOG = """# Mixer log

Project: TagNotes · Mode: full · Sources: A Jotter, B Labeller

The decision history and integration log for this run. Rows are added at the end of the right table.

## Decisions and approvals

| Date | Phase | Decision | Why | Approved by |
| --- | --- | --- | --- | --- |

## Integration log

| Date | Phase / slice | What ran | Result | Checkpoint |
| --- | --- | --- | --- | --- |
"""


def ev(i, sid, loc, summary, basis="observed"):
    return {"id": f"{sid}-E{i:02d}", "source": f"{sid}-R01", "basis": basis, "locator": loc, "summary": summary}


def write_source_reports(ids):
    def feat(name, desc, evs, behaviour, logic, data, depends=()):
        f = {"id": ids[name], "name": name, "description": desc, "evidence": evs, "basis": "observed",
             "confidence": "high", "observed_behaviour": behaviour, "business_logic": logic, "data": [data]}
        if depends:
            f["depends_on"] = [ids[d] for d in depends]
        return f

    def typed(sid, slug, ents):
        intel = load(f"mixer/sources/{sid}-{slug}/intel.json")
        by = {(e.get("table") or e["name"]).lower(): e for e in intel["entities"]}
        for ent in ents:
            cols = {f["name"]: f for f in by[ent["name"]]["fields"]}
            ent["fields"] = [{"name": n, "type": cols[n]["type"], "nullable": bool(cols[n].get("nullable"))}
                             for n in ent["fields"]]
        return ents

    A = {"app": {"id": "A", "name": "Jotter"}, "coverage": "complete", "size": "S",
         "sources_used": [{"ref": "A-R01", "kind": "local-directory", "location": "sources/jotter", "accessed": TODAY,
                           "notes": "the user's own code, MIT (LICENSE)"}],
         "evidence": [
             ev(1, "A", "sources/jotter/jotter/schema.sql:1", "note table: integer id, title (required), body, created"),
             ev(2, "A", "sources/jotter/jotter/notes.py:4", "add_note: title trimmed and required, ValueError otherwise"),
             ev(3, "A", "sources/jotter/jotter/notes.py:13", "list_notes: newest first (created, then id)"),
             ev(4, "A", "sources/jotter/jotter/notes.py:17", "delete_note: KeyError when the note does not exist"),
             ev(5, "A", "sources/jotter/jotter/cli.py:7", "click CLI: add, list, delete; database from --db or JOTTER_DB"),
             ev(6, "A", "mixer/sources/A-jotter/security-audit.json", "security_audit.py: no findings")],
         "stack": {"backend": ["Python 3", "click 8", "sqlite3"], "database": ["SQLite"], "basis": "observed"},
         "architecture": {"backend": "a click command group over three functions in notes.py and a SQLite file",
                          "evidence": ["A-E05"], "basis": "observed"},
         "features": [
             feat("Add a note", "Save a note with a title and an optional body.", ["A-E01", "A-E02", "A-E05"],
                  "`jot add TITLE [--body B]` prints the new id.", "Title required after trimming.",
                  "note(title, body)"),
             feat("List notes", "Show every note, newest first.", ["A-E03", "A-E05"],
                  "`jot list` prints id, date and title per line.", "Newest first; ties by id.", "note"),
             feat("Delete a note", "Remove a note by id.", ["A-E04", "A-E05"],
                  "`jot delete ID`; an unknown id is an error.", "Missing id raises KeyError.", "note")],
         "entities": typed("A", "jotter", [{"name": "note", "fields": ["id", "title", "body", "created"],
                                            "evidence": ["A-E01"], "basis": "observed"}]),
         "auth": {"mechanism": "none: a local, single-user tool", "evidence": ["A-E05"], "basis": "observed"},
         "unknowns": [],
         "coverage_detail": {"index": "index.json", "modules_analysed": ["(root)", "jotter"], "files_read": 6,
                             "modules_skipped": []}}
    B = {"app": {"id": "B", "name": "Labeller"}, "coverage": "complete", "size": "S",
         "sources_used": [{"ref": "B-R01", "kind": "local-directory", "location": "sources/labeller",
                           "accessed": TODAY, "notes": "the user's own code, MIT (LICENSE)"}],
         "evidence": [
             ev(1, "B", "sources/labeller/labeller/schema.sql:1", "label table: (item TEXT, name TEXT) primary key, added"),
             ev(2, "B", "sources/labeller/labeller/labels.py:8", "normalise: trimmed, lower case, spaces to dashes; letters, digits, dashes, at most 30"),
             ev(3, "B", "sources/labeller/labeller/labels.py:15", "add_label: INSERT OR IGNORE, so adding twice has no effect"),
             ev(4, "B", "sources/labeller/labeller/labels.py:21", "remove_label: removing a missing label has no effect"),
             ev(5, "B", "sources/labeller/labeller/labels.py:27", "items_with: items carrying a label, sorted"),
             ev(6, "B", "sources/labeller/labeller/labels.py:31", "counts: label usage, most used first"),
             ev(7, "B", "sources/labeller/labeller/cli.py:7", "click CLI: add, rm, find, counts; database from LABELLER_DB"),
             ev(8, "B", "mixer/sources/B-labeller/security-audit.json", "security_audit.py: no findings")],
         "stack": {"backend": ["Python 3", "click 8", "sqlite3"], "database": ["SQLite"], "basis": "observed"},
         "architecture": {"backend": "a click command group over labels.py and a SQLite file",
                          "evidence": ["B-E07"], "basis": "observed"},
         "features": [
             feat("Label an item", "Put a label on any named item.", ["B-E01", "B-E02", "B-E03", "B-E07"],
                  "`label add ITEM LABEL`.", "Label normalised; adding twice has no effect.", "label(item, name)"),
             feat("Remove a label", "Take a label off an item.", ["B-E04", "B-E07"], "`label rm ITEM LABEL`.",
                  "Removing a label the item lacks has no effect.", "label", depends=["Label an item"]),
             feat("Find items by label", "List the items that carry a label.", ["B-E05", "B-E07"],
                  "`label find LABEL` prints items, sorted.", "The label is normalised before the search.", "label",
                  depends=["Label an item"]),
             feat("Label counts", "How often each label is used.", ["B-E06", "B-E07"], "`label counts`.",
                  "Most used first, ties by name.", "label", depends=["Label an item"])],
         "entities": typed("B", "labeller", [{"name": "label", "fields": ["item", "name", "added"],
                                              "evidence": ["B-E01"], "basis": "observed"}]),
         "auth": {"mechanism": "none: a local, single-user tool", "evidence": ["B-E07"], "basis": "observed"},
         "unknowns": ["Items are free text: nothing checks that an item exists anywhere"],
         "coverage_detail": {"index": "index.json", "modules_analysed": ["(root)", "labeller"], "files_read": 6,
                             "modules_skipped": []}}
    for r, slug, summary in ((A, "A-jotter", "Jotter keeps short notes in a SQLite file through a small click CLI."),
                             (B, "B-labeller", "Labeller puts normalised labels on any named item and finds items "
                                               "by label, through a small click CLI.")):
        jdump(f"mixer/sources/{slug}/source.json", r)
        a = r["app"]
        out = [f"# {a['name']} ({a['id']}): reverse-engineering report", "",
               f"App id: {a['id']} · Access: own-code · Licence: MIT · Code reuse: allowed",
               f"Coverage: {r['coverage']} · Size: {r['size']}", "", "## Summary", "", summary, "", "## Sources used", "",
               "| Ref | Kind | Location | Accessed | Notes |", "| --- | --- | --- | --- | --- |"]
        out += [f"| {s['ref']} | {s['kind']} | {s['location']} | {s['accessed']} | {s['notes']} |" for s in r["sources_used"]]
        out += ["", "## Evidence", "", "| Id | Source | Basis | Locator | What it shows |", "| --- | --- | --- | --- | --- |"]
        out += [f"| {e['id']} | {e['source']} | {e['basis']} | `{e['locator']}` | {e['summary']} |" for e in r["evidence"]]
        out += ["", "## Features", ""]
        for f in r["features"]:
            out += [f"### {f['id']} {f['name']}", "", f"- **Evidence:** {', '.join(f['evidence'])}",
                    f"- **Description:** {f['description']}", f"- **Observed behaviour:** {f['observed_behaviour']}",
                    f"- **Business logic:** {f['business_logic']}", f"- **Data requirements:** {f['data']}",
                    f"- **Dependencies:** {', '.join(f.get('depends_on', [])) or 'none'}",
                    f"- **Basis / confidence:** {f['basis']} / {f['confidence']}", ""]
        out += ["## Data model", ""] + [f"- `{e['name']}`: " + ", ".join(f"{x['name']} {x['type']}" for x in e["fields"])
                                        + f" ({', '.join(e['evidence'])})" for e in r["entities"]]
        out += ["", "## Unknowns", ""] + ([f"- {u}" for u in r["unknowns"]] or ["- none"]) + [""]
        write(f"mixer/sources/{slug}/report.md", "\n".join(out))
    summaries = {
        "A-jotter": {"(root)": ("pyproject.toml (click >= 8.1, MIT), README and LICENSE.", [("(stack only)", "pyproject.toml", "")]),
                     "jotter": ("The package: schema.sql and db.py (SQLite file, schema applied on connect), notes.py "
                                "(add, list, delete) and cli.py (click group).",
                                [(f"{ids['Add a note']} Add a note", "jotter/notes.py", "A-E02"),
                                 (f"{ids['List notes']} List notes", "jotter/notes.py", "A-E03"),
                                 (f"{ids['Delete a note']} Delete a note", "jotter/notes.py", "A-E04"),
                                 ("data model", "jotter/schema.sql", "A-E01")])},
        "B-labeller": {"(root)": ("pyproject.toml (click >= 8.1, MIT), README and LICENSE.", [("(stack only)", "pyproject.toml", "")]),
                       "labeller": ("The package: schema.sql and store.py (SQLite file), labels.py (normalise, add, "
                                    "remove, find, counts) and cli.py (click group).",
                                    [(f"{ids['Label an item']} Label an item", "labeller/labels.py", "B-E02, B-E03"),
                                     (f"{ids['Remove a label']} Remove a label", "labeller/labels.py", "B-E04"),
                                     (f"{ids['Find items by label']} Find items by label", "labeller/labels.py", "B-E05"),
                                     (f"{ids['Label counts']} Label counts", "labeller/labels.py", "B-E06")])}}
    for slug, mods in summaries.items():
        for mod, (purpose, rows) in mods.items():
            fn = "_root" if mod == "(root)" else mod.replace("/", "__")
            lines = [f"# Module summary: {mod} ({slug})", "", f"Index: `index.json` · Read on: {TODAY}", "",
                     "## Purpose", "", purpose, "", "## Features here", "", "| Feature | Files | Notes |",
                     "| --- | --- | --- |"] + [f"| {a} | `{b}` | {c} |" for a, b, c in rows]
            write(f"mixer/sources/{slug}/summaries/{fn}.md", "\n".join(lines) + "\n")


MENU_HEADER = ["id", "feature", "area", "source_app", "priority", "complexity", "depends_on", "conflicts_with", "pick",
               "notes", "merge_group", "merge_type", "evidence_refs", "compatibility", "implementation_strategy",
               "confidence", "integration_notes", "description", "source_features"]


def ids_by_name():
    reg = load("mixer/feature-ids.json")
    return {e["name"]: fid for a in reg["apps"].values() for fid, e in a["features"].items()}


def feature_extraction():
    note("## feature-extraction")
    fm("begin", "feature-extraction")
    i = ids_by_name()
    rows = [
        ("M01", "Add a note", "notes", "A", "must", "S", "", "A-E01;A-E02", "compatible", "adapt", "", "Title required, body optional", "Add a note"),
        ("M02", "List notes", "notes", "A", "must", "S", "M01", "A-E03", "compatible", "adapt", "", "Newest first", "List notes"),
        ("M03", "Delete a note", "notes", "A", "should", "S", "M01", "A-E04", "compatible", "adapt",
         "Deleting a note must also remove its labels (B has no notes)", "By id; unknown id is an error", "Delete a note"),
        ("M04", "Label a note", "labels", "B", "must", "S", "M01", "B-E01;B-E02;B-E03", "adaptable", "rebuild",
         "B labels free-text items; here the item is a note id", "Normalised labels, added once", "Label an item"),
        ("M05", "Remove a label", "labels", "B", "should", "S", "M04", "B-E04", "adaptable", "rebuild", "",
         "Removing a missing label has no effect", "Remove a label"),
        ("M06", "Find notes by label", "labels", "B", "must", "S", "M04;M02", "B-E05", "adaptable", "rebuild",
         "Returns notes, newest first, instead of item names", "Notes carrying a label", "Find items by label"),
        ("M07", "Label counts", "labels", "B", "could", "S", "M04", "B-E06", "adaptable", "rebuild", "",
         "Most used labels first", "Label counts")]
    out = [",".join(MENU_HEADER)]
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(MENU_HEADER)
    for (mid, name, area, app, prio, cx, dep, evs, compat, strat, notes_, desc, src) in rows:
        w.writerow([mid, name, area, app, prio, cx, dep, "", "", "", "", "unique", evs, compat, strat, "high", notes_,
                    desc, i[src]])
    del out
    write("mixer/feature-menu.csv", buf.getvalue())
    py("validate_feature_menu.py", "mixer/feature-menu.csv", ok=(0, 1))
    fm("ids", "sync")
    fm("ids", "list", show=10)
    log_row("run", ["extraction", "feature-menu.csv, validate_feature_menu, ids sync", "7 features (A 3, B 4)", ""])
    checkpoint("extraction")
    fm("complete", "feature-extraction", show=4)


def feature_selection():
    note("## feature-selection\n\nThe user's choice, in their words: \"keep all the notes features, labels and "
         "finding by label; removing labels only if labelling is in; counts can wait\". It goes in as rules:")
    fm("begin", "feature-selection")
    i = ids_by_name()
    fm("select", "--include", ",".join(i[n] for n in ("Add a note", "List notes", "Delete a note", "Label an item",
                                                       "Find items by label")),
       "--defer", i["Label counts"], "--if", f"{i['Remove a label']}:{i['Label an item']}",
       "--note", "the user's first choice", show=12)
    note("Asked first to keep finding by label without labelling, the tool warns instead of adding it:")
    fm("select", "--exclude", i["Label an item"], "--note", "what-if, undone next", show=12)
    fm("select", "--include", i["Label an item"], "--note", "back to the user's choice", show=12)
    py("validate_feature_menu.py", "mixer/feature-menu.csv", "--show", "--format", "md", show=14)
    menu = {r["id"]: r for r in __import__("csv").DictReader(open(os.path.join(ROOT, "mixer/feature-menu.csv")))}
    jdump("mixer/merge-plan.json", {"unified_features": [
        {"id": "U01", "name": "Notes", "menu_ids": ["M01", "M02", "M03"],
         "source_features": [menu[m]["source_features"] for m in ("M01", "M02", "M03")],
         "evidence": ["A-E01", "A-E02", "A-E03", "A-E04"], "merge_type": "complementary",
         "rationale": "Jotter's three note functions, adapted as they are; only A has notes.",
         "behaviour": "Add a note with a required title and an optional body; list notes newest first; delete a note "
                      "by id (an unknown id is an error), which also removes its labels.",
         "depends_on": [], "compatibility": "compatible", "validation": "untested"},
        {"id": "U02", "name": "Labels on notes", "menu_ids": ["M04", "M05", "M06"],
         "source_features": [menu[m]["source_features"] for m in ("M04", "M05", "M06")],
         "evidence": ["B-E01", "B-E02", "B-E03", "B-E04", "B-E05"], "merge_type": "complementary",
         "rationale": "Labeller's rules (normalised, added once, removing a missing label is harmless), rebuilt on note "
                      "ids instead of free-text items (D01).",
         "behaviour": "Label a note (normalised: lower case, dashes, at most 30 characters; adding twice has no effect); "
                      "remove a label; find the notes carrying a label, newest first. Labelling a missing note is an error.",
         "depends_on": ["U01"], "compatibility": "adaptable", "validation": "untested"}]})
    py("validate_artifacts.py", "mixer/", ok=(0, 1))
    note("The user approved the picks and the merge plan:")
    py("approvals.py", "approve-phase", "--mixer", "mixer/", "--phase", "selection", "--granted-by", OPERATOR,
       "--user-confirmed")
    log_row("decision", ["selection", "keep M01-M06 (M05 only if M04), defer M07; merge plan U01-U02",
                         "the user's choice; counts can wait", OPERATOR])
    checkpoint("selection")
    fm("complete", "feature-selection", show=4)


MANUAL_CONFLICT = {
    "kind": "workflow", "category": "database", "subject": "label-item", "apps": ["A", "B"], "severity": "high",
    "detail": "B labels free-text items that nothing checks; A deletes notes by id. Merged as they are, labels would "
              "point at notes that no longer exist, and a typo would label a note that does not exist",
    "solutions": ["Labels reference note ids with a foreign key, ON DELETE CASCADE",
                  "Keep free-text items and clean up labels on delete in code"],
    "recommended": "Labels reference note ids with a foreign key, ON DELETE CASCADE"}
ENV_CONFLICT = "deployment:env-collision:XDG_DATA_HOME"
LABEL_CONFLICT = "database:workflow:label-item"


def compatibility_analysis():
    note("## compatibility-analysis")
    fm("begin", "compatibility-analysis")
    i = ids_by_name()
    jdump("mixer/compat/aliases.json", {"entities": {}, "fields": {}})
    jdump("mixer/compat/manual-conflicts.json", [dict(MANUAL_CONFLICT, features=[i["Delete a note"], i["Label an item"]])])
    py("check_compatibility.py", "mixer/", "--write", ok=(0, 1))
    py("compat_matrix.py", "--mixer", "mixer/", "--write", ok=(0, 1))
    py("resolve_conflicts.py", "mixer/", "--write")
    note("Shown to the user: one conflict read from the code (confirmed), one from reasoning about the reports "
         "(hypothetical). Their decisions:")
    jdump("mixer/compat/resolutions.json", {
        LABEL_CONFLICT: {"decision": "Labels reference note ids (label.note_id -> note.id, ON DELETE CASCADE); "
                                     "labelling a missing note is an error (D01)",
                         "approved": True, "by": OPERATOR, "date": TODAY},
        ENV_CONFLICT: {"decision": "Same meaning in both (the XDG base directory); one file, tagnotes.db, in "
                                   "XDG_DATA_HOME, overridable with TAGNOTES_DB (D02)",
                       "approved": True, "by": OPERATOR, "date": TODAY}})
    py("compat_matrix.py", "--mixer", "mixer/", "--write")
    py("approvals.py", "approve-phase", "--mixer", "mixer/", "--phase", "compatibility", "--granted-by", OPERATOR,
       "--user-confirmed")
    log_row("decision", ["compatibility", f"{LABEL_CONFLICT}: foreign key with cascade (D01); {ENV_CONFLICT}: one "
                         "database file (D02)", "COMPATIBLE after the decisions", OPERATOR])
    checkpoint("compatibility")
    fm("complete", "compatibility-analysis", show=4)


ARCHITECTURE = {
    "style": {"selected": "modular-monolith", "drivers": ["one user", "one local database file", "a command line"],
              "alternatives": [{"style": "microservices", "fit": "poor", "reason": "a local single-user tool"},
                               {"style": "service-oriented", "fit": "poor", "reason": "nothing to deploy separately"}],
              "reason": "Both sources are one package each with a CLI over SQLite; the merged app keeps that shape."},
    "stack": {"backend": "Python 3.8+, standard library only", "database": "SQLite (sqlite3)",
              "reasons": {"backend": "both sources are Python; their only dependency, click, is not needed (D03)",
                          "database": "both sources use sqlite3; one file now (D02)"}},
    "modules": [
        {"name": "db", "responsibility": "the database file, schema, foreign keys", "features": [], "depends_on": []},
        {"name": "notes", "responsibility": "add, list, delete notes", "features": ["M01", "M02", "M03"],
         "depends_on": ["db"], "owns_entities": ["note"]},
        {"name": "labels", "responsibility": "label, unlabel, find by label", "features": ["M04", "M05", "M06"],
         "depends_on": ["db", "notes"], "owns_entities": ["label"]},
        {"name": "cli", "responsibility": "the tagnotes command", "features": [], "depends_on": ["notes", "labels"]}],
    "entities": [
        {"name": "note", "merged_from": ["A:note"], "primary_key": "id integer",
         "fields": [{"name": "id", "type": "integer", "from": ["A:note.id"]},
                    {"name": "title", "type": "text", "from": ["A:note.title"]},
                    {"name": "body", "type": "text", "from": ["A:note.body"]},
                    {"name": "created", "type": "timestamp", "from": ["A:note.created"]}]},
        {"name": "label", "merged_from": ["B:label"], "primary_key": "(note_id, name)",
         "fields": [{"name": "note_id", "type": "integer", "from": ["B:label.item"],
                     "references": "note.id on delete cascade"},
                    {"name": "name", "type": "text", "from": ["B:label.name"]},
                    {"name": "added", "type": "timestamp", "from": ["B:label.added"]}],
         "notes": "B's free-text item becomes a note id (D01)"}],
    "auth": {"method": "none: a local single-user tool, as both sources", "session": "none", "roles": ["owner"]},
    "api": [],
    "navigation": [],
    "configuration": {"TAGNOTES_DB": "optional database file", "XDG_DATA_HOME": "base folder when TAGNOTES_DB is unset (D02)"},
    "slices": [{"id": "V1", "name": "notes and labels", "features": ["M01", "M02", "M03", "M04", "M05", "M06"],
                "status": "pending"}],
    "decisions": [
        {"id": "D01", "decision": "Labels reference note ids with a foreign key, ON DELETE CASCADE",
         "conflicts": [LABEL_CONFLICT], "reason": "no label can point at a missing note, and deleting a note removes "
                                                  "its labels"},
        {"id": "D02", "decision": "One database file: TAGNOTES_DB, else XDG_DATA_HOME/tagnotes.db",
         "conflicts": [ENV_CONFLICT], "reason": "both sources read XDG_DATA_HOME with the same meaning"},
        {"id": "D03", "decision": "argparse instead of click; no third-party dependency",
         "not_from_a_conflict": "the user asked for a tool with nothing to install",
         "reason": "two small commands groups merge into one parser; click adds nothing the app needs"}]}

PRD = """# TagNotes: product requirements

## Problem
Notes live in Jotter and labels in Labeller; labelling a note means typing its id into another tool, and nothing
stops a label from pointing at a note that was deleted.

## Users
The user, on their own machine, from the command line.

## Core loop
Add a note (optionally with labels), list notes or the notes with a label, label and unlabel, delete.

## Features
- U01 Notes (M01 add, M02 list newest first, M03 delete) from A
- U02 Labels on notes (M04 label, M05 remove a label, M06 find notes by label) from B, rebuilt on note ids
- Deferred: M07 label counts

## User journeys
1. `tagnotes add "Buy milk" --label errands`, then `tagnotes list --label errands` shows it.
2. `tagnotes delete <id>`: the note and its labels are gone.

## Acceptance criteria
- An empty title is refused; labels are normalised; adding a label twice keeps one.
- Labelling a missing note fails with a message and exit code 1.
- Deleting a note leaves no label behind.

## Out of scope
Label counts (deferred), sync, several users, a web interface.
"""

ARCH_MD = """# TagNotes: architecture

## Stack
Python 3.8+, standard library only (argparse, sqlite3). Decisions D01-D03 in `architecture.json`.

## Modules
db (file, schema, foreign keys) <- notes (U01) <- labels (U02) <- cli.

## Data model
`note(id, title, body, created)` from A. `label(note_id -> note.id ON DELETE CASCADE, name, added)`, primary key
(note_id, name), from B with the item made a note id (D01).

## Authentication and authorization
None: a local single-user tool, as both sources.

## API
No HTTP API. The command line: `add`, `list [--label]`, `delete`, `label`, `unlabel`.

## Navigation
Not applicable (command line).

## Design system
Not applicable (command line).

## Configuration
`--db`, else `TAGNOTES_DB`, else `$XDG_DATA_HOME/tagnotes.db` (D02).

## Roadmap
V1: notes and labels, in three plan units (IU001 storage and notes, IU002 labels, IU003 the command and the
journey test).
"""

MIGRATION_MD = """# TagNotes: migration plan

Nothing is imported in this run: TagNotes starts with an empty database. The schema is created on first connect.

| Migration | Entity | Step | Risk | Data that could be lost | Approval |
| --- | --- | --- | --- | --- | --- |
| new database | note, label | create the schema on an empty file | low | none (empty) | with the architecture |

An import of existing Jotter and Labeller files would need the user's approval (action `migration`) and is not
planned: Labeller's items are free text and would need matching to note ids first.
"""


def architecture_design():
    note("## architecture-design")
    fm("begin", "architecture-design")
    jdump("mixer/design/architecture.json", ARCHITECTURE)
    write("mixer/design/prd.md", PRD)
    write("mixer/design/architecture.md", ARCH_MD)
    write("mixer/design/migration-plan.md", MIGRATION_MD)
    py("validate_artifacts.py", "mixer/")
    note("With the design written, the compatibility check sees the migration it implies (B's text item becomes an "
         "integer note id, which would lose B's existing labels if they were imported) and asks for the user's yes:")
    py("check_compatibility.py", "mixer/", "--write", ok=(0, 1), show=8)
    res = load("mixer/compat/resolutions.json")
    res["migration:label"] = {"decision": "plan approved: nothing is imported (TagNotes starts with an empty "
                                          "database), so no label data is lost; Labeller's own file stays as it is. "
                                          "Running any import later needs its own migration approval",
                              "approved": True, "by": OPERATOR, "date": TODAY}
    jdump("mixer/compat/resolutions.json", res)
    py("check_compatibility.py", "mixer/", "--write", show=4)
    py("compat_matrix.py", "--mixer", "mixer/", "--write", show=2)
    note("The decision file changed, so the compatibility approval no longer matches it:")
    fm("status", show=7)
    py("approvals.py", "approve-phase", "--mixer", "mixer/", "--phase", "compatibility", "--granted-by", OPERATOR,
       "--user-confirmed")
    log_row("decision", ["compatibility", "migration:label plan approved (nothing imported)", "found once the design "
                         "existed; compatibility approved again", OPERATOR])
    py("approvals.py", "approve-phase", "--mixer", "mixer/", "--phase", "architecture", "--granted-by", OPERATOR,
       "--user-confirmed")
    log_row("decision", ["architecture", "modular monolith, standard library only; D01-D03", "both sources are small "
                         "CLI packages over SQLite", OPERATOR])
    checkpoint("architecture")
    fm("complete", "architecture-design", show=4)


PLAN = {
    "format": 1, "target": "app",
    "based_on": {"architecture": "design/architecture.json", "merge_plan": "merge-plan.json",
                 "decisions": ["D01", "D02", "D03"]},
    "notes": "Three units in order. Nothing is imported or deployed. Only the standard library is used.",
    "units": [
        {"id": "IU001", "title": "Storage and notes", "features": ["U01"], "slice": "V1", "depends_on": [],
         "files": {"create": ["tagnotes/__init__.py", "tagnotes/db.py", "tagnotes/schema.sql", "tagnotes/notes.py",
                              "tests/__init__.py", "tests/test_notes.py", "pyproject.toml", "README.md",
                              ".env.example"], "modify": [], "remove": []},
         "behaviour": "Add a note (title required), list notes newest first, delete a note by id (unknown id is an "
                      "error); the database file follows TAGNOTES_DB, else XDG_DATA_HOME (D02)",
         "tests": ["tests.test_notes.NotesTest"], "source_reuse": ["A:jotter/notes.py", "A:jotter/schema.sql"],
         "approvals": ["apply-patch", "run-tests"], "status": "planned"},
        {"id": "IU002", "title": "Labels on notes", "features": ["U02"], "slice": "V1", "depends_on": ["IU001"],
         "files": {"create": ["tagnotes/labels.py", "tests/test_labels.py"], "modify": ["tagnotes/schema.sql"],
                   "remove": []},
         "behaviour": "Label a note (normalised, added once; a missing note is an error), remove a label, find notes "
                      "by label newest first; deleting a note removes its labels (D01)",
         "tests": ["tests.test_labels.LabelsTest"],
         "approvals": ["apply-patch", "run-tests"], "status": "planned"},
        {"id": "IU003", "title": "The tagnotes command and the journey test", "features": ["U01", "U02"],
         "slice": "V1", "depends_on": ["IU001", "IU002"],
         "files": {"create": ["tagnotes/cli.py", "tagnotes/__main__.py", "tests/test_journey.py"],
                   "modify": ["README.md"], "remove": []},
         "behaviour": "tagnotes add/list/delete/label/unlabel on a real database file; errors give exit code 1 and "
                      "a message (D03: argparse, no click)",
         "tests": ["tests.test_journey.JourneyTest"], "approvals": ["apply-patch", "run-tests"], "status": "planned"}]}


def implementation_plan():
    note("## implementation-plan")
    fm("begin", "implementation-plan")
    note("Starting from the template, the plan still has its placeholders and is refused:")
    shutil.copy(os.path.join(SKILL, "templates", "implementation-plan.json"), os.path.join(ROOT, "mixer", "implementation-plan.json"))
    fm("complete", "implementation-plan", ok=(1,), show=4)
    jdump("mixer/implementation-plan.json", PLAN)
    note("Filled in, it is valid but waits for the user:")
    fm("complete", "implementation-plan", ok=(1,), show=4)
    fm("report", "implementation-plan")
    note("Shown `mixer/implementation-plan.md`, the user said yes:")
    py("approvals.py", "approve-plan", "--mixer", "mixer/", "--granted-by", OPERATOR, "--user-confirmed")
    log_row("decision", ["implementation-plan", "IU001-IU003 approved", "every unified feature in a unit; no data "
                         "migration (the database starts empty)", OPERATOR])
    fm("complete", "implementation-plan", show=4)


DRAFT = os.path.join(HERE, "draft")
REASONS = {
    "tagnotes/__init__.py": "package and version", "tagnotes/db.py": "one database file, foreign keys on (D02)",
    "tagnotes/schema.sql": "note table (A); label table with the foreign key (D01)",
    "tagnotes/notes.py": "add, list, delete, adapted from Jotter's notes.py",
    "tagnotes/labels.py": "labels on note ids, rebuilt from Labeller's labels.py (D01)",
    "tagnotes/cli.py": "the tagnotes command, argparse (D03)", "tagnotes/__main__.py": "python -m tagnotes",
    "tests/__init__.py": "test package", "pyproject.toml": "package metadata, no dependencies (D03)",
    "README.md": "how to run it and where the data lives", ".env.example": "the optional settings (D02)"}
FEATURES = {"IU001": "U01", "IU002": "U02", "IU003": "U01,U02"}


def apply_unit(pid, unit, title):
    py("patches.py", "new", "--mixer", "mixer/", "--target", "app", "--id", pid, "--title", title, "--unit", unit)
    base = os.path.join(DRAFT, unit)
    for dirpath, _, files in sorted(os.walk(base)):
        for name in sorted(files):
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, base).replace(os.sep, "/")
            why = REASONS.get(rel) or ("behaviour tests" if rel.startswith("tests/") else "unit file")
            py("patches.py", "stage", "--mixer", "mixer/", "--id", pid, "--path", rel, "--from", full,
               "--reason", why, "--features", FEATURES[unit], "--risk", "new file" if unit == "IU001" else "changes the unit's files", show=1)
    py("patches.py", "build", "--mixer", "mixer/", "--id", pid, show=2)
    py("patches.py", "validate", "--mixer", "mixer/", "--id", pid, show=3)
    scope = py("patches.py", "scope", "--mixer", "mixer/", "--id", pid, show=8)
    cmd = scope.split("--command-json '")[1].split("'")[0]
    py("approvals.py", "grant", "--mixer", "mixer/", "--action", "apply-patch", "--cwd", "app", "--command-json", cmd,
       "--granted-by", OPERATOR, "--user-confirmed", "--uses", "1", show=2)
    py("patches.py", "apply", "--mixer", "mixer/", "--id", pid, "--approval", last_approval("apply-patch"), show=3)


def run_tests():
    py("approvals.py", "request", "--mixer", "mixer/", "--action", "run-tests", "--cwd", "app", "--unittest", "tests",
       show=8)
    py("approvals.py", "grant", "--mixer", "mixer/", "--action", "run-tests", "--cwd", "app", "--unittest", "tests",
       "--granted-by", OPERATOR, "--user-confirmed", "--uses", "1", show=2)
    py("run_tests.py", "--mixer", "mixer/", "--cwd", "app", "--unittest", "tests", "--approval",
       last_approval("run-tests"), show=8)
    py("verify_tests.py", "mixer/", show=6)


def implementation():
    note("## implementation")
    fm("begin", "implementation")
    os.makedirs(os.path.join(ROOT, "app"), exist_ok=True)
    note("The tests that will prove each unified feature are listed in the merge plan first (the implementation "
         "engine's order; listing them does not change the approved selection):")
    mp = load("mixer/merge-plan.json")
    tests = {"U01": ["tests.test_notes.NotesTest.test_add_needs_a_title", "tests.test_notes.NotesTest.test_list_is_newest_first",
                     "tests.test_notes.NotesTest.test_delete", "tests.test_notes.NotesTest.test_default_path_follows_the_environment"],
             "U02": ["tests.test_labels.LabelsTest.test_labels_are_normalised_and_added_once",
                     "tests.test_labels.LabelsTest.test_labelling_a_missing_note_is_an_error",
                     "tests.test_labels.LabelsTest.test_remove_is_harmless_when_missing",
                     "tests.test_labels.LabelsTest.test_find_notes_by_label_newest_first",
                     "tests.test_labels.LabelsTest.test_deleting_a_note_removes_its_labels"]}
    for u in mp["unified_features"]:
        u["tests"] = tests[u["id"]] + ["tests.test_journey.JourneyTest.test_add_label_find_unlabel_delete"]
    jdump("mixer/merge-plan.json", mp)
    fm("status", show=4)
    note("A patch outside the plan is refused before anything is written:")
    py("patches.py", "new", "--mixer", "mixer/", "--target", "app", "--id", "P00", "--title", "no unit", ok=(1,))
    py("patches.py", "new", "--mixer", "mixer/", "--target", "app", "--id", "P00", "--title", "unknown unit",
       "--unit", "IU009", ok=(1,))
    apply_unit("P01", "IU001", "IU001 storage and notes (adapted from Jotter)")
    note("A file that IU002 does not list is refused at validation:")
    py("patches.py", "new", "--mixer", "mixer/", "--target", "app", "--id", "P90", "--title",
       "label counts slipped into IU002", "--unit", "IU002")
    py("patches.py", "stage", "--mixer", "mixer/", "--id", "P90", "--path", "tagnotes/counts.py", "--from",
       os.path.join(DRAFT, "IU002", "tagnotes", "labels.py"), "--reason", "not in the plan", "--features", "U02",
       "--risk", "none", show=2)
    py("patches.py", "build", "--mixer", "mixer/", "--id", "P90", show=2)
    py("patches.py", "validate", "--mixer", "mixer/", "--id", "P90", ok=(1,), show=4)
    shutil.rmtree(os.path.join(ROOT, "mixer", "patches", "P90"))
    note("(P90 was never approved or applied; its folder was discarded, and its created and built events stay in "
         "patches/history.jsonl.)")
    apply_unit("P02", "IU002", "IU002 labels on notes (rebuilt from Labeller)")
    apply_unit("P03", "IU003", "IU003 the tagnotes command and the journey test")
    run_tests()
    arch = load("mixer/design/architecture.json")
    arch["slices"][0]["status"] = "done"
    jdump("mixer/design/architecture.json", arch)
    plan = load("mixer/implementation-plan.json")
    for u, p in zip(plan["units"], ("P01", "P02", "P03")):
        u.update(status="done", patches=[p])
    jdump("mixer/implementation-plan.json", plan)
    plan_out = py("verify_build.py", "--mixer", "mixer/", "--cwd", "app/", "--plan", show=12)
    cmd = plan_out.split("--command-json '")[1].split("'")[0]
    py("approvals.py", "grant", "--mixer", "mixer/", "--action", "run-checks", "--cwd", "app", "--command-json", cmd,
       "--granted-by", OPERATOR, "--user-confirmed", "--uses", "1", show=2)
    py("verify_build.py", "--mixer", "mixer/", "--cwd", "app/", "--approval", last_approval("run-checks"), "--write",
       show=14)
    log_row("run", ["implementation", "P01-P03 (one per unit, each approved); run_tests (unittest); verify_tests; "
                    "verify_build (in-process checks)", "see verification", "CP6"])
    checkpoint("implementation")
    fm("complete", "implementation", show=6)


def security_audit():
    note("## security-audit")
    fm("begin", "security-audit")
    py("code_intel.py", "scan", "app", "--out", "mixer/build/app-intel.json", "--md", "mixer/build/app-intel.md",
       "--app", "T", show=2)
    py("security_audit.py", "app", "--intel", "mixer/build/app-intel.json", "--out", "mixer/build/app-security-audit.json",
       "--md", "mixer/build/app-security-audit.md", show=3)
    fm("complete", "security-audit", show=4)


def verification():
    note("## verification")
    fm("begin", "verification")
    py("evidence_registry.py", "import", "--mixer", "mixer/", show=4)
    py("evidence_registry.py", "verify", "--mixer", "mixer/", "--write", show=6)
    py("traceability.py", "mixer/", "--write", show=8)
    note("The verified run proves both unified features; their validation field (a progress field) follows it:")
    tv = load("mixer/test-verification.json")
    mp = load("mixer/merge-plan.json")
    for u in mp["unified_features"]:
        if all(tv["features"].get(m) == "verified" for m in u["menu_ids"]):
            u["validation"] = "verified"
    jdump("mixer/merge-plan.json", mp)
    log_row("run", ["verification", "evidence_registry import and verify; traceability", "6 of 6 kept rows verified; "
                    "U01 and U02 verified", "CP7"])
    checkpoint("integration")
    fm("complete", "verification", show=6)


def final_report():
    note("## final-report")
    fm("begin", "final-report")
    fm("complete", "final-report", show=14)
    py("validate_project.py", "mixer/", show=6)
    fm("route", "--", "/feature-mixer")
    fm("status", show=14)


STEPS = ["setup", "reconnaissance", "feature-extraction", "feature-selection", "compatibility-analysis",
         "architecture-design", "implementation-plan", "implementation", "security-audit", "verification",
         "final-report"]


def main():
    global ROOT, LOG
    ROOT = os.path.abspath(sys.argv[1])
    LOG = os.path.join(ROOT, "commands.md")
    steps = sys.argv[2:]
    if steps == ["all"]:
        steps = STEPS
    if "setup" in steps:
        for p in ("mixer", "app", "commands.md"):
            full = os.path.join(ROOT, p)
            if os.path.isdir(full):
                shutil.rmtree(full)
            elif os.path.exists(full):
                os.remove(full)
        with open(LOG, "w", encoding="utf-8") as f:
            f.write("# TagNotes: the commands of the 3.3 demo run\n\nWritten by `operator/run.py`. `$FM` is "
                    "`feature-mixer/scripts`. Each block is one command and the first lines it printed.\n")
    for step in steps:
        globals()[step.replace("-", "_")]()


if __name__ == "__main__":
    main()

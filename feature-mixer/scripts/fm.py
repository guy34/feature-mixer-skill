#!/usr/bin/env python3
"""Feature Mixer commands: one shared workflow core behind `/feature-mixer <command>` (3.3).

Usage:
    python3 fm.py route -- <text the user typed after /feature-mixer>
    python3 fm.py status    [--mixer mixer/] [--json]
    python3 fm.py begin     <command> [--redo]
    python3 fm.py complete  <command>
    python3 fm.py fail      <command> --reason TEXT
    python3 fm.py report    <command>|all
    python3 fm.py init      [--name "Product"] [--mode full|plan] [--selection manual|auto-pick] [--target app]
    python3 fm.py source add <github-url | website-url | folder | document> [--name N] [--access A]
    python3 fm.py source set <APP_ID> [--licence L] [--code-reuse allowed|not-allowed|unknown] [--slice TEXT]
    python3 fm.py source list
    python3 fm.py source fetch <APP_ID> [--approval ID]
    python3 fm.py ids new <APP_ID> "<feature name>" | ids list | ids sync
    python3 fm.py select [--include IDS] [--exclude IDS] [--defer IDS] [--if "X:Y"] [--note TEXT]
    python3 fm.py plan-fingerprint
    python3 fm.py migrate

3.5, conversation and capabilities (--mixer is optional: see find_mixer):
    python3 fm.py ask [--json] [--run] [--previous TEXT]... [--presented STEP] -- <anything the user says>
    python3 fm.py show <capability | conflicts | features | ...> [--all] [--topic T] [--json]
    python3 fm.py compare [TOPIC] [--features A-F001,B-F002] [--no-write] [--json]
    python3 fm.py change "<request>" [--record] [--json] | change --list | change --cancel CH01
    python3 fm.py resume [--json]
    python3 fm.py capability list | show <id> | plan <id> [--mode run|show] [--units IU001,..] [--redo]
                             | begin <id> [--units ..] [--redo] | complete <id> [--units ..] | doc [--write FILE] | graph

The commands, in order (each needs the ones before it):

    reconnaissance  feature-extraction  feature-selection  compatibility-analysis  architecture-design
    implementation-plan  implementation  security-audit  verification  final-report        (and: status)

What this script does, and what it leaves to the existing scripts:
  - begin checks prerequisites. A missing, failed, stale or unapproved earlier step stops it with the reason and
    the command to run next. A step that is already done is not redone without --redo.
  - complete runs the step's checks (validate_project.py for the seven original phases, its own checks for
    implementation-plan, security-audit and final-report), records what the step's inputs were, writes the
    step's report (mixer/<name>.md; the previous version is kept in mixer/history/) and logs the event in
    mixer/fm-log.jsonl. A failed check marks the step failed with the reason; fix it and run complete again.
  - status marks a finished step stale when an earlier step's outputs changed after it finished: its results
    are kept, never silently replaced, and the command to re-run is shown.
  - Feature ids are A-F001 style, assigned by `ids new` from mixer/feature-ids.json, and never reused: a
    removed feature's id is retired and the next id keeps counting up.
  - select records include / exclude / defer / conditional rules with every revision, writes the menu picks
    following them, and warns about dependencies that are excluded or not selected. It never adds a feature.
  - The implementation plan is approved through the approvals ledger (action approve-plan, bound to the
    plan's fingerprint); patches.py refuses changes outside an approved plan unit.

Standard library only, Python 3.8+. The only network use is `source fetch`, a git clone that needs a recorded
approval (action network) for that exact command.
"""

import argparse
import csv
import glob
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import approvals  # noqa: E402
from mixerlib import load_json, load_schema, schema_errors  # noqa: E402

TOOL_VERSION = "3.7.2"
FORMAT = 6

# command, phase in project.json (None: kept in project["stages"]), approval, report file, engine section
STAGES = [
    ("reconnaissance", "recon", None, "reconnaissance.md", "engines/reconnaissance.md"),
    ("feature-extraction", "extraction", None, "feature-inventory.md", "engines/feature-intelligence.md"),
    ("feature-selection", "selection", "phase", "selected-features.md", "engines/feature-intelligence.md (Phase 3: selection)"),
    ("compatibility-analysis", "compatibility", "phase", "compatibility-report.md", "engines/compatibility-analysis.md"),
    ("architecture-design", "architecture", "phase", "architecture.md", "engines/architecture-design.md"),
    ("implementation-plan", None, "plan", "implementation-plan.md", "engines/implementation.md (section 1b)"),
    ("implementation", "implementation", None, "implementation-log.md", "engines/implementation.md"),
    ("security-audit", None, None, "security-report.md", "engines/security.md (section 8, the built app)"),
    ("verification", "integration", None, "verification-report.md", "engines/validation.md"),
    ("final-report", None, None, "final-report.md", "engines/validation.md (Final report)"),
]
NAMES = [s[0] for s in STAGES]
BY_NAME = {s[0]: s for s in STAGES}
ALIASES = {"recon": "reconnaissance", "reconnaissance": "reconnaissance", "reverse-engineer": "reconnaissance",
           "extract": "feature-extraction", "extraction": "feature-extraction", "features": "feature-extraction",
           "feature-extraction": "feature-extraction", "inventory": "feature-extraction",
           "select": "feature-selection", "selection": "feature-selection", "pick": "feature-selection",
           "feature-selection": "feature-selection", "compat": "compatibility-analysis",
           "compatibility": "compatibility-analysis", "compatibility-analysis": "compatibility-analysis",
           "conflicts": "compatibility-analysis", "architecture": "architecture-design", "arch": "architecture-design",
           "design": "architecture-design", "architecture-design": "architecture-design",
           "plan": "implementation-plan", "implementation-plan": "implementation-plan",
           "implement": "implementation", "implementation": "implementation", "build": "implementation",
           "security": "security-audit", "audit": "security-audit", "security-audit": "security-audit",
           "verify": "verification", "verification": "verification", "test": "verification",
           "report": "final-report", "final-report": "final-report", "status": "status", "help": "help"}
REPORT_OF = {s[0]: s[3] for s in STAGES}


class Refused(Exception):
    pass


def _shown(path, start=None):
    """path relative to start (default: here) for messages; absolute when Windows has them on different drives."""
    try:
        return os.path.relpath(path, start or os.curdir)
    except ValueError:
        return os.path.abspath(path)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else json.dumps(data, sort_keys=True).encode()).hexdigest()


def _file_sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


# ---------------------------------------------------------------------------------------------
# project state
# ---------------------------------------------------------------------------------------------

def project_path(mixer):
    return os.path.join(mixer, "project.json")


def load_project(mixer):
    p = project_path(mixer)
    if not os.path.exists(p):
        raise Refused(f"no project at {p}: start with `/feature-mixer reconnaissance <url or folder>`, which creates it")
    return load_json(p)


def save_project(mixer, project):
    tmp = project_path(mixer) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(project, f, indent=1)
        f.write("\n")
    os.replace(tmp, project_path(mixer))


def log(mixer, event, **kw):
    with open(os.path.join(mixer, "fm-log.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(at=now(), event=event, **kw), sort_keys=True) + "\n")


def new_project(mixer, name=None):
    os.makedirs(mixer, exist_ok=True)
    project = {"name": name or "Unnamed project", "format": FORMAT, "mode": "full", "selection": "manual",
               "project_id": "FM-" + _sha(os.path.abspath(mixer) + now())[:10], "target": {"path": "app"},
               "sources": [], "phases": {}, "stages": {}, "checkpoints": [], "approvals": []}
    save_project(mixer, project)
    log(mixer, "project-created", project_id=project["project_id"])
    return project


NOT_APPLICABLE = "not-applicable"
SATISFIED = ("done", NOT_APPLICABLE)
BUILT_BEFORE_33 = "not applicable (built before 3.3): the implementation had started before the plan step existed"


def migrate(mixer):
    """Format 5 -> 6: adds project_id, stages and the feature id registry (existing ids are kept as they are).

    A project whose implementation had already started has no plan to approve: its implementation-plan step
    is recorded as not applicable (built before 3.3), and its patches keep working without a plan unit. A
    project that had not reached implementation goes through the plan step like a new one. Every step that
    was done gets a stage record with the current fingerprints, so a later change makes the steps after it
    stale."""
    project = load_project(mixer)
    old = project.get("format", 5)
    if old >= FORMAT:
        return False
    project["format"] = FORMAT
    project["migrated_from"] = old
    project.setdefault("project_id", "FM-" + _sha(os.path.abspath(mixer))[:10])
    stages = project.setdefault("stages", {})
    impl = _phase(project, "implementation").get("status", "pending")
    if impl in ("done", "in-progress", "failed", "rolled-back") and "implementation-plan" not in stages \
            and not os.path.exists(os.path.join(mixer, "implementation-plan.json")):
        stages["implementation-plan"] = {"status": NOT_APPLICABLE, "reason": BUILT_BEFORE_33, "since": now()}
    save_project(mixer, project)
    ids_sync(mixer, adopt_any=True)
    project = load_project(mixer)
    for i, name in enumerate(NAMES):
        phase = BY_NAME[name][1]
        if phase and _phase(project, phase).get("status") == "done" and name not in project["stages"]:
            project["stages"][name] = {"status": "done", "migrated": True,
                                       "completed_at": _phase(project, phase).get("date", ""),
                                       "inputs": {p: outputs_fingerprint(mixer, project, p) for p in NAMES[:i]},
                                       "outputs": outputs_fingerprint(mixer, project, name)}
    save_project(mixer, project)
    log(mixer, "migrated", to=FORMAT, implementation_plan=stages.get("implementation-plan", {}).get("status", "pending"))
    return True


# ---------------------------------------------------------------------------------------------
# what each step produces (for staleness), and its status
# ---------------------------------------------------------------------------------------------

def _menu_hash(mixer, columns_out=("pick", "notes")):
    p = os.path.join(mixer, "feature-menu.csv")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8", newline="") as f:
        rows = [{k: v for k, v in r.items() if k not in columns_out} for r in csv.DictReader(f)]
    return _sha(rows)


def _json_hash(path, drop=()):
    if not os.path.exists(path):
        return None
    try:
        data = load_json(path)
    except ValueError:
        return _file_sha(path)

    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items() if k not in drop}
        if isinstance(x, list):
            return [strip(v) for v in x]
        return x
    return _sha(strip(data))


def outputs_fingerprint(mixer, project, name):
    """What the step decided or produced, without progress fields written by later steps."""
    j = lambda *p: os.path.join(mixer, *p)  # noqa: E731
    parts = {}
    if name == "reconnaissance":
        parts["sources"] = [{k: s.get(k) for k in ("id", "name", "inputs", "local_path", "commit")}
                            for s in project.get("sources", [])]
        for p in sorted(glob.glob(j("sources", "*", "intel.json")) + glob.glob(j("sources", "*", "security-audit.json"))):
            parts[os.path.relpath(p, mixer).replace(os.sep, "/")] = _json_hash(p, drop=("scanned_at", "generated_at", "cache"))
    elif name == "feature-extraction":
        for p in sorted(glob.glob(j("sources", "*", "source.json"))):
            parts[os.path.relpath(p, mixer).replace(os.sep, "/")] = _json_hash(p)
        parts["menu"] = _menu_hash(mixer)
        parts["ids"] = _json_hash(j("feature-ids.json"))
    elif name == "feature-selection":
        sel = dict(project.get("feature_selection") or {})
        sel.pop("revisions", None)
        parts["rules"] = sel
        # what the user decided: each row's pick (as approvals.phase_fingerprint counts it), not its notes
        parts["picks"] = [((r.get("id") or "").strip(), (r.get("pick") or "").strip().lower()) for r in _menu_rows(mixer)]
        parts["merge-plan"] = _json_hash(j("merge-plan.json"), drop=("tests", "validation", "compatibility"))
    elif name == "compatibility-analysis":
        parts["resolutions"] = _json_hash(j("compat", "resolutions.json"))
        m = j("compat", "compatibility-matrix.json")
        if os.path.exists(m):
            mx = load_json(m)
            parts["conflicts"] = sorted((c["id"], c.get("severity"), c.get("status")) for c in mx.get("conflicts", []))
            parts["verdict"] = mx.get("verdict")
    elif name == "architecture-design":
        parts["architecture"] = _json_hash(j("design", "architecture.json"), drop=("status",))
        for p in sorted(glob.glob(j("design", "*.md")) + glob.glob(j("design", "migrations", "*.json"))):
            parts[os.path.relpath(p, mixer).replace(os.sep, "/")] = _file_sha(p)
    elif name == "implementation-plan":
        parts["plan"] = _json_hash(j("implementation-plan.json"))
    elif name == "implementation":
        h = j("patches", "history.jsonl")
        parts["history"] = _file_sha(h) if os.path.exists(h) else None
    elif name == "security-audit":
        parts["audit"] = _json_hash(j("build", "app-security-audit.json"), drop=("scanned_at", "generated_at"))
        parts["decisions"] = _json_hash(j("security-decisions.json"))
    elif name == "verification":
        parts["tests"] = _json_hash(j("test-verification.json"), drop=("checked_at",))
        parts["trace"] = _json_hash(j("traceability.json"), drop=("generated_at",))
    return _sha(parts)


def _phase(project, phase):
    return (project.get("phases") or {}).get(phase) or {}


def stage_record(project, name):
    return (project.get("stages") or {}).get(name) or {}


def raw_status(project, name):
    phase = BY_NAME[name][1]
    if phase:
        st = _phase(project, phase).get("status", "pending")
        if st == "in-progress" and stage_record(project, name).get("status") == "failed":
            return "failed"
        return {"rolled-back": "failed"}.get(st, st)
    return stage_record(project, name).get("status", "pending")


def plan_fingerprint(mixer):
    return approvals.plan_fingerprint(mixer)


def plan_approval(mixer, project=None):
    """The approval id that covers the current plan, or None."""
    project = project or load_project(mixer)
    a = approvals.current_plan_approval(project, plan_fingerprint(mixer), mixer)
    return a.get("id") if a else None


def approved(mixer, project, name):
    kind = BY_NAME[name][2]
    if kind == "phase":
        entry = _phase(project, BY_NAME[name][1])
        if entry.get("approved") is not True:
            return False
        want = entry.get("approved_fingerprint")
        return not want or approvals.phase_fingerprint(mixer, BY_NAME[name][1],
                                                       entry.get("approved_fingerprint_method", 1)) == want
    if kind == "plan":
        return plan_approval(mixer, project) is not None
    return True


def statuses(mixer, project):
    """[(command, status, detail)] with status one of done, pending, in-progress, failed, blocked, stale,
    waiting-approval."""
    out, current = [], {}
    changes_at, earlier = {}, None
    for c in open_changes(project):
        changes_at.setdefault(c["stage"], c)
    for i, name in enumerate(NAMES):
        st = raw_status(project, name)
        detail = stage_record(project, name).get("reason", "") if st == "failed" else ""
        current[name] = outputs_fingerprint(mixer, project, name)
        if st == NOT_APPLICABLE:
            detail = stage_record(project, name).get("reason", "")
        elif st == "done":
            rec = stage_record(project, name).get("inputs") or {}
            changed = [p for p in NAMES[:i] if p in rec and rec[p] != current[p]]
            if changed:
                st, detail = "stale", f"{', '.join(changed)} changed after this finished"
            elif not approved(mixer, project, name):
                st, detail = "waiting-approval", "done but not approved, or changed since the approval"
        elif st == "pending":
            got = dict((n, s) for n, s, _ in out)
            missing = [p for p in required_before(name) if got.get(p) not in SATISFIED]
            if missing:
                st, detail = "blocked", f"needs {missing[0]}"
        # 3.5: an open change request puts its step, and every finished step after it, out of date at once
        if st in ("done", "waiting-approval"):
            if name in changes_at:
                ch = changes_at[name]
                st, detail = "stale", f"change {ch['id']} requested: {ch['request']}"
            elif earlier:
                st, detail = "stale", f"waits for change {earlier['id']} to {earlier['stage']}"
        if earlier is None and name in changes_at:
            earlier = changes_at[name]
        out.append((name, st, detail))
    return out


def next_command(sts):
    for name, st, _ in sts:
        if st not in SATISFIED:
            return name
    return None


# ---------------------------------------------------------------------------------------------
# begin / complete / fail
# ---------------------------------------------------------------------------------------------

# Steps that may run without an earlier one: verification before the audit of the built app, and the final
# report without either (it says what is missing instead of refusing).
OPTIONAL_BEFORE = {"verification": ("security-audit",), "final-report": ("security-audit", "verification")}


def required_before(name):
    return [p for p in NAMES[:NAMES.index(name)] if p not in OPTIONAL_BEFORE.get(name, ())]


def check_prereqs(mixer, project, name):
    sts = dict((n, (s, d)) for n, s, d in statuses(mixer, project))
    for prior in required_before(name):
        s, d = sts[prior]
        if s in SATISFIED:
            continue
        how = {"waiting-approval": f"{prior} is waiting for the user's approval",
               "stale": f"{prior} is stale ({d}): re-run `/feature-mixer {prior}`",
               "failed": f"{prior} failed ({d}): fix it and run `/feature-mixer {prior}` again"}.get(
            s, f"{prior} has not been done")
        raise Refused(f"{name} needs {prior} first: {how}. Next: /feature-mixer {prior}")


def begin(mixer, name, redo=False):
    project = load_project(mixer)
    check_prereqs(mixer, project, name)
    st = raw_status(project, name)
    if st == "done" and not redo:
        raise Refused(f"{name} is already done. Its report is mixer/{REPORT_OF[name]}. To do it again run "
                      f"`fm.py begin {name} --redo`: the old report is kept in mixer/history/ and every later "
                      "step becomes stale")
    phase = BY_NAME[name][1]
    prior = json.loads(json.dumps(stage_record(project, name)))
    prior_phase = json.loads(json.dumps(_phase(project, phase))) if phase else None
    if phase:
        project.setdefault("phases", {}).setdefault(phase, {})["status"] = "in-progress"
        if redo:
            project["phases"][phase].pop("date", None)
    project.setdefault("stages", {})[name] = dict(stage_record(project, name), status="in-progress", started_at=now(),
                                                   **({"redo": True} if redo else {}))
    project["stages"][name].pop("reason", None)
    # 3.7: what the step was before this run (for cancel), and the files of every other step (a run never silently
    # overwrites another step's results). A run that is begun again after an interruption keeps its first baseline.
    if not (st in ("in-progress", "failed") and "guard" in prior):
        import capabilities
        project["stages"][name]["guard"] = capabilities.guard_snapshot(mixer, name)
        project["stages"][name]["before"] = {"status": st, "phase": prior_phase,
                                             "own_files": capabilities.own_snapshot(mixer, name),
                                             "record": {k: v for k, v in prior.items() if k not in ("guard", "before")}}
    save_project(mixer, project)
    log(mixer, "begin", stage=name, redo=redo)
    return BY_NAME[name][4]


def _validate_phase(mixer, phase):
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "validate_project.py"), mixer, "--phase", phase],
                       capture_output=True, text=True)
    errs, section = [], None
    for ln in r.stdout.splitlines():
        head = re.match(r"^\s*\d+ (problem|warning)\(s\):\s*$", ln)
        if head:
            section = head.group(1)
        elif ln.startswith("  - ") and section == "problem":
            errs.append(ln[4:].strip())
        elif ln.startswith("error:"):
            errs.append(ln[6:].strip())
    return r.returncode == 0, r.stdout, errs


def stage_checks(mixer, project, name):
    """Problems that keep this step from being done (in addition to validate_project for mapped phases)."""
    problems = []
    if name == "feature-extraction":
        problems += ids_sync(mixer)["errors"]
    elif name == "feature-selection":
        sel = evaluate_selection(mixer, project)
        problems += sel["errors"]
    elif name == "architecture-design":
        problems += adr_problems(mixer)
    elif name == "implementation-plan":
        problems += plan_problems(mixer)
        if not problems and not plan_approval(mixer, project):
            fp = plan_fingerprint(mixer)
            problems.append(f"the plan (fingerprint {fp[:12]}) is waiting for the user's approval. Show them "
                            f"mixer/implementation-plan.md; after their yes: python3 scripts/approvals.py "
                            f"approve-plan --mixer {mixer} --granted-by \"<name>\" --user-confirmed")
    elif name == "implementation":
        problems += unit_progress(mixer)["errors"]
    elif name == "security-audit":
        problems += security_problems(mixer, project)
    return problems


def complete(mixer, name):
    project = load_project(mixer)
    import capabilities
    # 3.7.1: first, whether this run changed what another step's artifact holds (it is the cause, when it did)
    guarded = capabilities.guard_problems(mixer, name, stage_record(project, name).get("guard"))
    if guarded:
        rec = dict(stage_record(project, name), status="failed", reason=guarded[0], failed_at=now())
        project.setdefault("stages", {})[name] = rec
        save_project(mixer, project)
        log(mixer, "failed", stage=name, problems=guarded[:20])
        return False, guarded
    check_prereqs(mixer, project, name)
    phase = BY_NAME[name][1]
    problems = []
    if phase:
        ok, out, errs = _validate_phase(mixer, phase)
        if not ok:
            problems += errs or [out.strip()]
    problems += stage_checks(mixer, project, name)
    project = load_project(mixer)  # validate_project and the checks may not change it, but re-read anyway
    rec = dict(stage_record(project, name))
    if problems:
        rec.update(status="failed", reason=problems[0], failed_at=now())
        project.setdefault("stages", {})[name] = rec
        save_project(mixer, project)
        log(mixer, "failed", stage=name, problems=problems[:20])
        return False, problems
    if phase and BY_NAME[name][2] == "phase" and _phase(project, phase).get("approved") is not True:
        rec.update(status="failed", reason="waiting for the user's approval")
        project.setdefault("stages", {})[name] = rec
        save_project(mixer, project)
        return False, [f"{name}: show the user the decisions, then after their yes: python3 approvals.py "
                       f"approve-phase --mixer {mixer} --phase {phase} --granted-by \"<name>\" --user-confirmed"]
    i = NAMES.index(name)
    import capabilities
    capabilities.normalize_record(rec, name)  # 3.7.1 entries keep the time of the completion that recorded them
    rec.update(status="done", completed_at=now(),
               inputs={p: outputs_fingerprint(mixer, project, p) for p in NAMES[:i]},
               outputs=outputs_fingerprint(mixer, project, name))
    # 3.7.1.1: provenance is recorded per artifact after the step's report is written (below); `seq` orders
    # completions and writes
    import capabilities
    guard = rec.get("guard")
    rec["seq"] = capabilities.next_seq(project)
    for k in ("reason", "guard", "before", "cancelled_at"):
        rec.pop(k, None)
    project.setdefault("stages", {})[name] = rec
    if phase:
        project.setdefault("phases", {}).setdefault(phase, {}).update(status="done", date=now()[:10])
    closed = close_changes(project, name)
    save_project(mixer, project)
    if closed:
        log(mixer, "change-applied", stage=name, changes=closed)
    path = write_report(mixer, name)
    # what this run wrote, artifact by artifact (after the report: final-report.md is an artifact). An artifact it
    # did not change keeps the time, writer and number of its last recorded write
    project = load_project(mixer)
    r = project["stages"][name]
    own, mods = capabilities.provenance_records(mixer, name, guard, project, r["seq"], r["completed_at"])
    r["artifacts"] = own
    mods = dict(r.get("modified") or {}, **mods)  # its earlier writes of other artifacts stay on record
    if mods:
        r["modified"] = mods
    else:
        r.pop("modified", None)
    save_project(mixer, project)
    log(mixer, "complete", stage=name, report=os.path.relpath(path, mixer))
    return True, [path]


def fail(mixer, name, reason):
    project = load_project(mixer)
    project.setdefault("stages", {})[name] = dict(stage_record(project, name), status="failed", reason=reason,
                                                   failed_at=now())
    phase = BY_NAME[name][1]
    if phase and _phase(project, phase).get("status") == "done":
        pass  # a recorded failure of a re-run never undoes the earlier, approved result
    save_project(mixer, project)
    log(mixer, "failed", stage=name, problems=[reason])


# ---------------------------------------------------------------------------------------------
# change requests (3.5): a decision the user changes is recorded before anything is edited
# ---------------------------------------------------------------------------------------------

def open_changes(project):
    return [c for c in (project.get("changes") or []) if c.get("status") == "open" and c.get("stage") in BY_NAME]


def record_change(mixer, request, stage, impact=None):
    """Record a change the user asked for ("use SQLite instead of PostgreSQL") against the step whose decision
    it changes. While it is open that step, if done, and every finished step after it are stale, so nothing
    downstream runs on the old decision; completing the step again closes it. On a step that has not run yet it
    is a constraint for when it does. Recording only ever makes the gates stricter."""
    if stage not in BY_NAME:
        raise Refused(f"unknown step '{stage}'; one of: {', '.join(NAMES)}")
    if not (request or "").strip():
        raise Refused("say what should change")
    project = load_project(mixer)
    changes = project.setdefault("changes", [])
    cid = f"CH{len(changes) + 1:02d}"
    st = raw_status(project, stage)
    rec = {"id": cid, "request": request.strip(), "stage": stage, "status": "open", "recorded_at": now(),
           "kind": "change" if st in ("done", "in-progress", "failed") else "constraint"}
    if impact:
        rec["impact"] = impact
    changes.append(rec)
    save_project(mixer, project)
    log(mixer, "change-recorded", id=cid, stage=stage, request=rec["request"])
    return rec


def close_changes(project, stage):
    closed = []
    for c in project.get("changes") or []:
        if c.get("status") == "open" and c.get("stage") == stage:
            c.update(status="applied", closed_at=now())
            closed.append(c["id"])
    return closed


def cancel_change(mixer, cid):
    project = load_project(mixer)
    for c in project.get("changes") or []:
        if c.get("id") == cid:
            if c.get("status") != "open":
                raise Refused(f"{cid} is {c.get('status')}, not open")
            c.update(status="cancelled", closed_at=now())
            save_project(mixer, project)
            log(mixer, "change-cancelled", id=cid)
            return c
    raise Refused(f"no change {cid}")


# ---------------------------------------------------------------------------------------------
# finding the workspace (3.5): `--mixer` is optional
# ---------------------------------------------------------------------------------------------

def find_mixer(explicit=None, read_only=False, cwd=None):
    """--mixer if given; else $FEATURE_MIXER_WORKSPACE; else ./mixer; else the current folder when it is a
    workspace; else the nearest mixer/ in a parent folder (as git finds .git); and, for commands that only
    read, the one */mixer/ in a sub-folder when there is exactly one. Otherwise ./mixer, as in 3.4."""
    if explicit:
        return explicit
    env = os.environ.get("FEATURE_MIXER_WORKSPACE")
    if env:
        return env
    cwd = os.path.abspath(cwd or os.getcwd())
    if os.path.exists(os.path.join(cwd, "mixer")):
        return "mixer"
    if os.path.exists(os.path.join(cwd, "project.json")) and os.path.exists(os.path.join(cwd, "fm-log.jsonl")):
        return "."
    d = cwd
    while True:
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
        if os.path.exists(os.path.join(d, "mixer", "project.json")):
            return os.path.join(d, "mixer")
    if read_only:
        found = glob.glob(os.path.join(cwd, "*", "mixer", "project.json"))
        if len(found) == 1:
            return _shown(os.path.dirname(found[0]), cwd)
    return "mixer"


# ---------------------------------------------------------------------------------------------
# sources
# ---------------------------------------------------------------------------------------------

GITHUB = re.compile(r"^(?:https?://)?(?:www\.)?github\.com[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?/?(?:[#?].*)?$")
GITHUB_SSH = re.compile(r"^git@github\.com:([\w.-]+)/([\w.-]+?)(?:\.git)?$")
DOC_EXT = (".md", ".txt", ".pdf", ".docx", ".html", ".htm", ".json", ".yaml", ".yml", ".rst")


def _path_key(real, root):
    """A folder or file inside the project is keyed by its path from the project folder, so the key still
    matches after the project is moved or cloned elsewhere; anything outside keeps its absolute path."""
    if root:
        root = os.path.realpath(root)
        if real == root or real.startswith(root + os.sep):
            return os.path.relpath(real, root).replace(os.sep, "/")
    return real


def classify_input(text, root=None):
    """(kind, key, display, slug) for a GitHub URL, website URL, folder or document."""
    t = text.strip()
    m = GITHUB.match(t) or GITHUB_SSH.match(t)
    if m:
        owner, repo = m.group(1), m.group(2)
        return "github", f"github:{owner.lower()}/{repo.lower()}", f"https://github.com/{owner}/{repo}", repo.lower()
    if re.match(r"^https?://", t, re.I):
        host = re.sub(r"^https?://", "", t, flags=re.I).split("/")[0].lower()
        path = "/" + "/".join(re.sub(r"^https?://", "", t, flags=re.I).split("/")[1:]).split("?")[0].split("#")[0]
        key = "web:" + host + path.rstrip("/")
        return "website", key, t, re.sub(r"[^a-z0-9]+", "-", host.replace("www.", "").split(".")[0]) or "site"
    if os.path.isdir(t):
        real = os.path.realpath(t)
        return ("local-directory", "dir:" + _path_key(real, root), t,
                re.sub(r"[^a-z0-9]+", "-", os.path.basename(real).lower()) or "app")
    if os.path.isfile(t):
        real = os.path.realpath(t)
        kind = "document" if t.lower().endswith(DOC_EXT) else "file"
        return (kind, "file:" + _path_key(real, root), t,
                re.sub(r"[^a-z0-9]+", "-", os.path.splitext(os.path.basename(real))[0].lower()))
    raise Refused(f"'{t}' is not a GitHub URL, a website URL, an existing folder or an existing file")


def _source_key(s, root=None):
    if s.get("input_key"):
        return s["input_key"]
    for i in s.get("inputs", []):
        loc = i.get("location", "")
        try:
            if root and not re.match(r"^(https?://|git@|github\.com)", loc) and not os.path.isabs(loc):
                loc = os.path.join(root, loc)
            return classify_input(loc, root)[1]
        except Refused:
            continue
    return None


def _next_app_id(project):
    used = {s["id"] for s in project.get("sources", [])}
    for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        if c not in used:
            return c
    for a in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        for b in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            if a + b not in used:
                return a + b
    raise Refused("too many sources")


def source_add(mixer, text, name=None, access=None):
    if not os.path.exists(project_path(mixer)):
        new_project(mixer)
    project = load_project(mixer)
    root = os.path.dirname(os.path.abspath(mixer))
    kind, key, display, slug = classify_input(text, root)
    for s in project.get("sources", []):
        if _source_key(s, root) == key:
            raise Refused(f"already added as {s['id']} ({s['name']}): {display}. Nothing changed; "
                          f"`fm.py source list` shows every source")
    sid = _next_app_id(project)
    slugs = {s["slug"] for s in project.get("sources", [])}
    base, n = slug, 2
    while slug in slugs:
        slug, n = f"{base}-{n}", n + 1
    src = {"id": sid, "name": name or display.rstrip("/").split("/")[-1] or slug, "slug": slug,
           "access": access or {"github": "open-source", "website": "closed", "document": "closed"}.get(kind, "own-code"),
           "code_reuse": "unknown", "input_key": key,
           "inputs": [{"kind": {"document": "documentation", "file": "source-code"}.get(kind, kind), "location": display}],
           "added_at": now()}
    if kind == "local-directory":
        src["local_path"] = os.path.relpath(os.path.realpath(text), os.path.dirname(os.path.abspath(mixer)))
    elif kind == "github":
        src["local_path"] = f"sources/{slug}"
        src["fetch"] = "not fetched: run `fm.py source fetch " + sid + "` after the user approves the clone"
    elif kind == "website":
        src["inspectable"] = "live behaviour only: the backend code is not accessible from a public website"
    elif kind in ("document", "file"):
        src["inspectable"] = "documentation only: claims from it are 'documented', never 'observed'"
    project.setdefault("sources", []).append(src)
    save_project(mixer, project)
    os.makedirs(os.path.join(mixer, "sources", f"{sid}-{slug}"), exist_ok=True)
    log(mixer, "source-added", id=sid, kind=kind, key=key)
    return src


def init_project(mixer, name=None, mode=None, selection=None, target=None, brief=None, audience=None):
    """Create mixer/project.json (format 6), or update the run settings of an existing one. `brief` keeps the
    user's own description of the job (3.5), so a later conversation can continue without repeating it."""
    if not os.path.exists(project_path(mixer)):
        new_project(mixer, name)
    project = load_project(mixer)
    changed = {}
    for key, value in (("name", name), ("mode", mode), ("selection", selection), ("brief", brief),
                       ("audience", audience)):
        if value and project.get(key) != value:
            project[key] = changed[key] = value
    if target and (project.get("target") or {}).get("path") != target:
        project["target"] = dict(project.get("target") or {}, path=target)
        changed["target"] = target
    if changed:
        save_project(mixer, project)
        log(mixer, "settings", **changed)
    return project


def source_set(mixer, sid, licence=None, code_reuse=None, slice_=None, access=None):
    """Record what was learned about a source's rights and scope (licence read from its LICENSE file, whether
    its code may be reused, the slice the user cares about)."""
    project = load_project(mixer)
    src = next((s for s in project.get("sources", []) if s["id"] == sid), None)
    if src is None:
        raise Refused(f"no source {sid}")
    if code_reuse == "allowed" and (access or src.get("access")) == "closed":
        raise Refused(f"{sid} is closed: its code is never reused, only rebuilt")
    for key, value in (("licence", licence), ("code_reuse", code_reuse), ("slice", slice_), ("access", access)):
        if value:
            src[key] = value
    save_project(mixer, project)
    log(mixer, "source-updated", id=sid, licence=licence, code_reuse=code_reuse, slice=slice_, access=access)
    return src


def clone_command(src):
    url = src["inputs"][0]["location"]
    return ["git", "-c", "core.hooksPath=/dev/null", "-c", "protocol.file.allow=never", "clone", "--depth", "1",
            "--no-recurse-submodules", "--", url + ".git" if not url.endswith(".git") else url, src["local_path"]]


def source_fetch(mixer, sid, approval=None):
    project = load_project(mixer)
    src = next((s for s in project["sources"] if s["id"] == sid), None)
    if src is None:
        raise Refused(f"no source {sid}")
    if not src.get("input_key", "").startswith("github:"):
        raise Refused(f"{sid} is not a GitHub repository; nothing to fetch")
    root = os.path.dirname(os.path.abspath(mixer))
    cmd = clone_command(src)
    if os.path.exists(os.path.join(root, src["local_path"])):
        raise Refused(f"{src['local_path']} already exists; remove it first if it should be fetched again")
    try:
        approvals.authorise(mixer, approval, "network", approvals.make_scope(mixer, root, argv=cmd), cwd=root,
                            by="fm.py source fetch")
    except approvals.Refused as e:
        raise Refused(f"{e}. Cloning uses the network and needs the user's yes to this exact command; after it: "
                      f"python3 scripts/approvals.py grant --mixer {mixer} --action network --cwd {root} --uses 1 "
                      f"--granted-by \"<name>\" --user-confirmed -- {' '.join(cmd)}; then fm.py source fetch "
                      f"{sid} --approval <id>") from None
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    r = subprocess.run(cmd, cwd=root, capture_output=True, text=True, env=env, timeout=600)
    if r.returncode != 0:
        raise Refused(f"git clone failed ({r.returncode}): {r.stderr.strip()[-400:]} (private or missing "
                      "repositories need repository access; nothing was recorded as inspected)")
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=os.path.join(root, src["local_path"]),
                            capture_output=True, text=True).stdout.strip()
    project = load_project(mixer)
    for s in project["sources"]:
        if s["id"] == sid:
            s["commit"] = commit
            s["fetch"] = f"cloned {now()} at {commit[:12]} (approval {approval})"
    save_project(mixer, project)
    log(mixer, "source-fetched", id=sid, commit=commit, approval=approval)
    return commit


# ---------------------------------------------------------------------------------------------
# feature ids
# ---------------------------------------------------------------------------------------------

FID = re.compile(r"^([A-Z]{1,2})-F(\d{2,})$")


def _ids_path(mixer):
    return os.path.join(mixer, "feature-ids.json")


def _load_ids(mixer):
    p = _ids_path(mixer)
    return load_json(p) if os.path.exists(p) else {"apps": {}}


def _save_ids(mixer, reg):
    with open(_ids_path(mixer), "w", encoding="utf-8") as f:
        json.dump(reg, f, indent=1, sort_keys=True)
        f.write("\n")


def ids_new(mixer, app, name):
    project = load_project(mixer)
    if app not in {s["id"] for s in project.get("sources", [])}:
        raise Refused(f"no source {app}")
    reg = _load_ids(mixer)
    a = reg["apps"].setdefault(app, {"next": 1, "features": {}})
    fid = f"{app}-F{a['next']:03d}"
    a["features"][fid] = {"name": name, "status": "active", "assigned_at": now()}
    a["next"] += 1
    _save_ids(mixer, reg)
    log(mixer, "id-assigned", id=fid, name=name)
    return fid


def ids_sync(mixer, adopt_any=False):
    """Compare the registry with the features in sources/*/source.json. Ids never come back for another
    feature: one missing from the reports is retired, and a number at or below the counter that the registry
    did not assign is refused."""
    reg = _load_ids(mixer)
    errors, warnings, retired, adopted = [], [], [], []
    seen = {}
    for p in sorted(glob.glob(os.path.join(mixer, "sources", "*", "source.json"))):
        try:
            rep = load_json(p)
        except ValueError:
            continue
        for f in rep.get("features", []):
            fid = f.get("id", "")
            m = FID.match(fid)
            if not m:
                errors.append(f"{os.path.relpath(p, mixer)}: feature id '{fid}' is not APP-F### (use fm.py ids new)")
                continue
            if fid in seen:
                errors.append(f"{fid} is used twice ({seen[fid]} and {f.get('name')})")
            seen[fid] = f.get("name")
            app, num = m.group(1), int(m.group(2))
            a = reg["apps"].setdefault(app, {"next": 1, "features": {}})
            entry = a["features"].get(fid)
            if entry is None:
                if adopt_any or num >= a["next"]:
                    a["features"][fid] = {"name": f.get("name"), "status": "active", "assigned_at": now(),
                                          "adopted": True}
                    a["next"] = max(a["next"], num + 1)
                    adopted.append(fid)
                else:
                    errors.append(f"{fid} was never assigned by the registry and its number is below the next "
                                  f"free one ({app}-F{a['next']:03d}): ids are never reused; use fm.py ids new")
                continue
            if entry["status"] == "retired":
                if entry.get("name") != f.get("name"):
                    errors.append(f"{fid} was retired as '{entry.get('name')}' and cannot be reused for "
                                  f"'{f.get('name')}'; use fm.py ids new {app}")
                else:
                    entry["status"] = "active"
                    entry.setdefault("history", []).append(f"restored {now()}")
            elif entry.get("name") != f.get("name"):
                warnings.append(f"{fid} renamed: '{entry.get('name')}' -> '{f.get('name')}'")
                entry.setdefault("history", []).append(f"renamed from '{entry.get('name')}' {now()}")
                entry["name"] = f.get("name")
            if not adopt_any and len(m.group(2)) < 3:
                warnings.append(f"{fid}: new runs use three digits (A-F001); kept as it is")
    for a in reg["apps"].values():
        for fid, entry in a["features"].items():
            if fid not in seen and entry["status"] == "active":
                entry["status"] = "retired"
                entry.setdefault("history", []).append(f"retired {now()}")
                retired.append(fid)
    _save_ids(mixer, reg)
    return {"errors": errors, "warnings": warnings, "retired": retired, "adopted": adopted}


def features(mixer):
    """{fid: {"name", "app", "depends_on", "evidence", "confidence", "complete"}} from the source reports."""
    out = {}
    for p in sorted(glob.glob(os.path.join(mixer, "sources", "*", "source.json"))):
        try:
            rep = load_json(p)
        except ValueError:
            continue
        app = (rep.get("app") or {}).get("id")
        for f in rep.get("features", []):
            out[f.get("id")] = {"name": f.get("name"), "app": app, "depends_on": f.get("depends_on", []),
                                "evidence": f.get("evidence", []), "confidence": f.get("confidence"),
                                "basis": f.get("basis"), "complete": f.get("completeness", "complete"),
                                "description": f.get("description", "")}
    return out


# ---------------------------------------------------------------------------------------------
# selection
# ---------------------------------------------------------------------------------------------

def _ids_arg(text):
    return [x for x in re.split(r"[\s,;]+", text or "") if x]


def select(mixer, include=(), exclude=(), defer=(), conditional=(), note=None, clear=()):
    project = load_project(mixer)
    feats = features(mixer)
    sel = project.setdefault("feature_selection", {"include": [], "exclude": [], "defer": [], "conditional": [],
                                                   "revisions": []})
    unknown = [x for x in list(include) + list(exclude) + list(defer) + [c.split(":")[0] for c in conditional] +
               [c.split(":")[-1] for c in conditional] + list(clear) if x not in feats]
    if unknown:
        raise Refused(f"unknown feature id(s): {', '.join(sorted(set(unknown)))} (see mixer/feature-inventory.md)")
    both = set(include) & set(exclude)
    if both:
        raise Refused(f"both included and excluded: {', '.join(sorted(both))}")
    for x in list(include) + list(exclude) + list(defer) + list(clear):
        for k in ("include", "exclude", "defer"):
            if x in sel[k]:
                sel[k].remove(x)
        sel["conditional"] = [c for c in sel["conditional"] if c["feature"] != x]
    sel["include"] += list(include)
    sel["exclude"] += list(exclude)
    sel["defer"] += list(defer)
    for c in conditional:
        x, y = c.split(":")
        sel["conditional"] = [k for k in sel["conditional"] if k["feature"] != x] + [{"feature": x, "if": y}]
    sel["revisions"].append({"at": now(), "include": list(include), "exclude": list(exclude), "defer": list(defer),
                             "conditional": list(conditional), "clear": list(clear), "note": note or ""})
    save_project(mixer, project)
    res = evaluate_selection(mixer, project)
    if not res["errors"]:
        write_picks(mixer, res["state"])
    log(mixer, "selection", include=list(include), exclude=list(exclude), defer=list(defer),
        conditional=list(conditional), clear=list(clear))
    return res


def evaluate_selection(mixer, project):
    feats = features(mixer)
    sel = project.get("feature_selection") or {}
    state = {f: "undecided" for f in feats}
    basis = "rules"
    if not any(sel.get(k) for k in ("include", "exclude", "defer", "conditional")):
        # No `select` rules (a 3.2 workspace, or picks made in feature-menu.csv): read the menu picks.
        basis = "menu picks"
        rank = {"excluded": 1, "deferred": 2, "included": 3}
        for row in _menu_rows(mixer):
            got = {"keep": "included", "drop": "excluded", "later": "deferred"}.get((row.get("pick") or "").strip())
            if not got:
                continue
            for x in (row.get("source_features") or "").split(";"):
                x = x.strip()
                if x in state and rank.get(got, 0) > rank.get(state[x], 0):
                    state[x] = got
    for f in sel.get("include", []):
        state[f] = "included"
    for f in sel.get("exclude", []):
        state[f] = "excluded"
    for f in sel.get("defer", []):
        state[f] = "deferred"
    conds = {c["feature"]: c["if"] for c in sel.get("conditional", [])}
    for _ in range(len(conds) + 1):  # conditions on conditions settle within len(conds) passes
        for f, y in conds.items():
            state[f] = "included (condition met)" if state.get(y, "").startswith("included") else "excluded (condition not met)"
    errors, warnings = [], []
    for f, d in feats.items():
        if not state[f].startswith("included"):
            continue
        for dep in d.get("depends_on", []):
            ds = state.get(dep, "unknown")
            if ds.startswith("excluded"):
                warnings.append(f"{f} ({d['name']}) needs {dep} ({feats.get(dep, {}).get('name', '?')}), which is "
                                f"{ds}: it is not added; include it, drop {f}, or record how {f} works without it")
            elif ds in ("undecided", "deferred"):
                warnings.append(f"{f} ({d['name']}) needs {dep}, which is {ds}")
    for row in _menu_rows(mixer):
        refs = [x.strip() for x in (row.get("source_features") or "").split(";") if x.strip()]
        inc = [x for x in refs if state.get(x, "").startswith("included")]
        exc = [x for x in refs if state.get(x, "").startswith("excluded")]
        if inc and exc:
            errors.append(f"menu row {row['id']} combines {', '.join(inc)} (included) and {', '.join(exc)} "
                          "(excluded): change the selection, or split the row")
    return {"state": state, "errors": errors, "warnings": warnings, "basis": basis,
            "undecided": [f for f, s in state.items() if s == "undecided"]}


def _menu_rows(mixer):
    p = os.path.join(mixer, "feature-menu.csv")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_picks(mixer, state):
    p = os.path.join(mixer, "feature-menu.csv")
    if not os.path.exists(p):
        return
    with open(p, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        header, rows = reader.fieldnames, list(reader)
    for r in rows:
        refs = [x.strip() for x in (r.get("source_features") or "").split(";") if x.strip()]
        st = [state.get(x, "undecided") for x in refs]
        if any(s.startswith("included") for s in st):
            r["pick"] = "keep"
        elif st and all(s.startswith("excluded") for s in st):
            r["pick"] = "drop"
        elif any(s == "deferred" for s in st):
            r["pick"] = "later"
        else:
            r["pick"] = ""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=header, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(buf.getvalue())


# ---------------------------------------------------------------------------------------------
# architecture decisions, the implementation plan, progress, security
# ---------------------------------------------------------------------------------------------

def adr_problems(mixer):
    """Every decision cites the compatibility findings it settles; no two decisions settle one conflict in
    different ways."""
    p = os.path.join(mixer, "design", "architecture.json")
    if not os.path.exists(p):
        return []
    arch = load_json(p)
    res_p = os.path.join(mixer, "compat", "resolutions.json")
    resolutions = load_json(res_p) if os.path.exists(res_p) else {}
    known = set(resolutions)
    m = os.path.join(mixer, "compat", "compatibility-matrix.json")
    if os.path.exists(m):
        known |= {c["id"] for c in load_json(m).get("conflicts", [])}
    problems, owner = [], {}
    for d in arch.get("decisions", []):
        refs = d.get("conflicts")
        if refs is None:
            refs = re.findall(r"\b[a-z_]+:[a-z-]+:[^\s,;)]+", d.get("reason", "") + " " + d.get("decision", ""))
        if not refs and not d.get("not_from_a_conflict"):
            problems.append(f"decision {d.get('id')}: cite the compatibility findings it settles (\"conflicts\": "
                            "[ids]) or mark it \"not_from_a_conflict\": \"<why>\"")
        for r in refs:
            if r not in known:
                problems.append(f"decision {d.get('id')}: {r} is not a conflict in the compatibility analysis")
            if r in owner and owner[r][1] != d.get("decision"):
                problems.append(f"decisions {owner[r][0]} and {d.get('id')} settle {r} differently: keep one")
            owner.setdefault(r, (d.get("id"), d.get("decision")))
    return problems


UNIT = re.compile(r"^IU\d{3}$")


def plan_problems(mixer):
    p = os.path.join(mixer, "implementation-plan.json")
    if not os.path.exists(p):
        return ["no mixer/implementation-plan.json: start from templates/implementation-plan.json"]
    try:
        plan = load_json(p)
    except ValueError as e:
        return [f"mixer/implementation-plan.json is not valid JSON: {e}"]
    if not isinstance(plan, dict):
        return ["mixer/implementation-plan.json must be an object with \"units\""]
    problems = [f"implementation-plan.json {e}" for e in
                schema_errors(plan, load_schema("implementation-plan.schema.json"))]
    placeholders = sorted({m for m in re.findall(r"<[^<>\n]{2,80}>", json.dumps(plan))})
    if placeholders:
        problems.append("the plan still has template placeholders: " + ", ".join(placeholders[:5]))
    mp = os.path.join(mixer, "merge-plan.json")
    unified = {u["id"] for u in load_json(mp).get("unified_features", [])} if os.path.exists(mp) else set()
    ids = set()
    units = [u for u in plan.get("units", []) if isinstance(u, dict)]
    if not units:
        problems.append("the plan has no units")
    for u in units:
        uid = u.get("id", "?")
        if not UNIT.match(uid):
            problems.append(f"unit '{uid}': ids look like IU001")
        if uid in ids:
            problems.append(f"unit {uid} appears twice")
        ids.add(uid)
        for k in ("title", "behaviour"):
            if not u.get(k):
                problems.append(f"unit {uid}: '{k}' is empty")
        files = u.get("files") or {}
        if not any(files.get(k) for k in ("create", "modify", "remove")):
            problems.append(f"unit {uid}: list the files to create, modify or remove")
        if not u.get("tests"):
            problems.append(f"unit {uid}: list the tests that show it works")
        bad = [f for f in u.get("features", []) if unified and f not in unified]
        if bad:
            problems.append(f"unit {uid}: {', '.join(bad)} not in merge-plan.json")
        if files.get("remove") and "destructive" not in (u.get("approvals") or []):
            problems.append(f"unit {uid} removes files: add \"destructive\" to its approvals")
        mig = u.get("migration")
        if mig and not (mig.get("risk") and mig.get("rollback")):
            problems.append(f"unit {uid}: a migration needs its risk and its rollback")
        if mig and "migration" not in (u.get("approvals") or []):
            problems.append(f"unit {uid} migrates data: add \"migration\" to its approvals")
    for u in units:
        for dep in u.get("depends_on", []):
            if dep not in ids:
                problems.append(f"unit {u.get('id')}: depends on unknown unit {dep}")
    seen, order = set(), {u.get("id"): u.get("depends_on", []) for u in units}

    def cyc(n, stack):
        if n in stack:
            return True
        if n in seen:
            return False
        seen.add(n)
        return any(cyc(d, stack | {n}) for d in order.get(n, []))
    if any(cyc(u.get("id"), set()) for u in units):
        problems.append("unit dependencies form a cycle")
    covered = {f for u in units for f in u.get("features", [])}
    missing = sorted(unified - covered)
    if missing:
        problems.append(f"no unit implements {', '.join(missing)}")
    return problems


def plan_unit(mixer, unit_id):
    p = os.path.join(mixer, "implementation-plan.json")
    if not os.path.exists(p):
        return None
    return next((u for u in load_json(p).get("units", []) if u.get("id") == unit_id), None)


def unit_progress(mixer):
    """Which units have an applied change plan; errors for units without one."""
    p = os.path.join(mixer, "implementation-plan.json")
    if not os.path.exists(p):
        return {"units": {}, "errors": []}
    plan = load_json(p)
    applied = {}
    for pp in glob.glob(os.path.join(mixer, "patches", "*", "plan.json")):
        cp = load_json(pp)
        if cp.get("status") == "applied" and cp.get("unit"):
            applied.setdefault(cp["unit"], []).append(cp["id"])
    units = {u["id"]: sorted(applied.get(u["id"], [])) for u in plan.get("units", [])}
    errors = [f"unit {u} has no applied change plan (patches.py new --unit {u})" for u, ps in units.items() if not ps]
    return {"units": units, "errors": errors}


def _app_folder(mixer, project, audit=None):
    root = (audit or {}).get("root")
    if root and os.path.isdir(root):
        return root
    return os.path.join(os.path.dirname(os.path.abspath(mixer)), (project.get("target") or {}).get("path", "app"))


def audit_is_stale(mixer, project, path, audit):
    """Why the audit no longer describes the app, or None. 3.3 audits carry the app's tree fingerprint; older
    ones are compared with the time of the last applied or rolled-back change plan."""
    folder = _app_folder(mixer, project, audit)
    if audit.get("tree_sha256"):
        if os.path.isdir(folder) and approvals.tree_sha256(folder)[0] != audit["tree_sha256"]:
            return (f"the app in {_shown(folder)} changed after the audit: run security_audit.py on it again")
        return None
    last = None
    h = os.path.join(mixer, "patches", "history.jsonl")
    if os.path.exists(h):
        with open(h, encoding="utf-8") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("event") in ("applied", "rolled-back") and e.get("at"):
                    last = max(last or "", e["at"])
    made = datetime.fromtimestamp(os.path.getmtime(path), timezone.utc).isoformat(timespec="seconds")
    if last and last > made:
        return "a change plan was applied after the audit: run security_audit.py on the app again"
    return None


def security_problems(mixer, project):
    p = os.path.join(mixer, "build", "app-security-audit.json")
    if not os.path.exists(p):
        return ["no audit of the built app: python3 scripts/security_audit.py <app> --intel <app intel.json> "
                "--out mixer/build/app-security-audit.json --md mixer/build/app-security-audit.md"]
    problems = []
    audit = load_json(p)
    stale = audit_is_stale(mixer, project, p, audit)
    if stale:
        problems.append(stale)
    dp = os.path.join(mixer, "security-decisions.json")
    decisions = load_json(dp) if os.path.exists(dp) else {}
    for f in audit.get("findings", []):
        key = f"{f.get('rule')}:{f.get('path')}:{f.get('line')}"
        if f.get("classification") == "confirmed" and f.get("severity") in ("critical", "high") \
                and not f.get("in_test_code") and key not in decisions:
            problems.append(f"confirmed {f.get('severity')} finding {key}: fix it (and audit again), or record the "
                            "user's decision in mixer/security-decisions.json")
    return problems


# ---------------------------------------------------------------------------------------------
# reports
# ---------------------------------------------------------------------------------------------

def _archive(mixer, path, new_text):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            old = f.read()
        if old != new_text:
            hd = os.path.join(mixer, "history")
            os.makedirs(hd, exist_ok=True)
            stamp = now().replace(":", "").replace("-", "")
            shutil.copy2(path, os.path.join(hd, f"{os.path.basename(path)[:-3]}.{stamp}.md"))


def _md_table(header, rows):
    out = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    for r in rows:
        out.append("| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in r) + " |")
    return out


def _load(mixer, *p):
    path = os.path.join(mixer, *p)
    try:
        return load_json(path) if os.path.exists(path) else None
    except ValueError:
        return None


def render(mixer, name):
    project = load_project(mixer)
    head = [f"# {project.get('name', 'Project')}: {name.replace('-', ' ')}", "",
            f"Project {project.get('project_id', '?')} · generated {now()} by `fm.py report {name}` from the "
            "workspace files named below. Edit those files, not this one.", ""]
    body = globals()["_r_" + name.replace("-", "_")](mixer, project)
    return "\n".join(head + body) + "\n"


def write_report(mixer, name):
    path = os.path.join(mixer, REPORT_OF[name])
    text = render(mixer, name)
    _archive(mixer, path, text)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def _languages(langs):
    if isinstance(langs, dict):
        return ", ".join(f"{k} ({(v or {}).get('files', '?')} files)" if isinstance(v, dict) else str(k)
                         for k, v in sorted(langs.items()) if k != "other") or "none recognised"
    if isinstance(langs, list):
        return ", ".join(str(x) for x in langs) or "none recognised"
    return str(langs or "not recorded")


def _counts(d):
    """{"passed": 3, "failed": 0} -> "3 passed, 0 failed"; anything else as text."""
    if isinstance(d, dict):
        return ", ".join(f"{k} {v}" if isinstance(v, str) else f"{v} {k.replace('_', ' ')}"
                         for k, v in d.items() if not isinstance(v, (dict, list))) or "none"
    return str(d) if d else "none"


def _severity_counts(summary):
    if not isinstance(summary, dict):
        return "not recorded"
    parts = []
    for cls in ("confirmed", "potential"):
        sev = summary.get(cls) or {}
        n = sum(v for v in sev.values() if isinstance(v, int)) if isinstance(sev, dict) else 0
        detail = ", ".join(f"{v} {k}" for k, v in sev.items() if v) if isinstance(sev, dict) else ""
        parts.append(f"{n} {cls}" + (f" ({detail})" if detail else ""))
    return "; ".join(parts)


def _r_reconnaissance(mixer, project):
    out = []
    for s in project.get("sources", []):
        d = os.path.join("sources", f"{s['id']}-{s['slug']}")
        intel, rep, audit = _load(mixer, d, "intel.json"), _load(mixer, d, "source.json"), _load(mixer, d, "security-audit.json")
        out += [f"## {s['id']} {s['name']}", "",
                f"- Input: {', '.join(i.get('location', '') for i in s.get('inputs', []))}"
                + (f" at `{s['commit'][:12]}`" if s.get("commit") else ""),
                f"- Access: {s.get('access')} · licence: {s.get('licence', 'not recorded')} · code reuse: {s.get('code_reuse')}",
                f"- What could be inspected: {s.get('inspectable') or ('the code in ' + s['local_path'] if s.get('local_path') else 'not recorded')}"]
        if intel:
            t = intel.get("totals", {})
            cov = intel.get("coverage", {})
            fws = sorted({f.get("name") for fs in (intel.get("frameworks") or {}).values() for f in
                          (fs if isinstance(fs, list) else [])} - {None}) if isinstance(intel.get("frameworks"), dict) else []
            out += [f"- Code read by code_intel.py: {t.get('files')} files, {t.get('routes')} routes, {t.get('entities')} "
                    f"data models; coverage {'complete' if cov.get('complete') else 'partial'}"
                    + (f"; parse failures: {len(cov.get('parse_failures', []))}" if cov.get("parse_failures") else ""),
                    f"- Languages: {_languages(intel.get('languages'))}"
                    + (f" · frameworks: {', '.join(fws)}" if fws else "")]
        if rep:
            st = rep.get("stack") or {}
            out += [f"- Stack (report): {', '.join(sum((v for k, v in st.items() if isinstance(v, list)), []))}",
                    f"- Architecture: {(rep.get('architecture') or {}).get('backend', '')}",
                    f"- Auth: {(rep.get('auth') or {}).get('mechanism', '')}",
                    f"- Report coverage: {rep.get('coverage')}; unknowns: {'; '.join(rep.get('unknowns', [])) or 'none'}"]
            basis = {}
            for e in rep.get("evidence", []):
                basis[e.get("basis")] = basis.get(e.get("basis"), 0) + 1
            out.append(f"- Evidence: {len(rep.get('evidence', []))} items ({', '.join(f'{v} {k}' for k, v in sorted(basis.items()))}); "
                       f"full list in `{d}/report.md`")
        if audit:
            sm = audit.get("summary", {})
            out.append(f"- Security (security_audit.py): confirmed {sum((sm.get('confirmed') or {}).values())}, "
                       f"potential {sum((sm.get('potential') or {}).values())}; `{d}/security-audit.md`")
        if not (intel or rep):
            out.append("- Not analysed yet")
        out.append("")
    out += ["Confirmed findings are those read from code (basis observed); documented and inferred items are labelled so "
            "in each source report. A website gives live behaviour only, never its backend code."]
    return out


def _r_feature_extraction(mixer, project):
    feats = features(mixer)
    reg = _load_ids(mixer)
    out = []
    by_app = {}
    for fid, f in feats.items():
        by_app.setdefault(f["app"], []).append((fid, f))
    for app in sorted(by_app):
        out += [f"## {app}", ""]
        out += _md_table(["Id", "Feature", "Complete", "Depends on", "Evidence", "Basis / confidence"],
                         [(fid, f["name"], f["complete"], ", ".join(f["depends_on"]) or "-", ", ".join(f["evidence"]),
                           f"{f['basis']} / {f['confidence']}") for fid, f in sorted(by_app[app])])
        out.append("")
    retired = [(fid, e["name"]) for a in reg.get("apps", {}).values() for fid, e in a["features"].items()
               if e["status"] == "retired"]
    if retired:
        out += ["## Retired ids (never reused)", ""] + [f"- {fid}: {n}" for fid, n in sorted(retired)] + [""]
    out.append("Source file references: the evidence ids resolve in each source's `report.md` (Evidence table).")
    return out


def _r_feature_selection(mixer, project):
    res = evaluate_selection(mixer, project)
    feats = features(mixer)
    sel = project.get("feature_selection") or {}
    out = [f"Decided by: {'the recorded include / exclude / defer / conditional rules (fm.py select)' if res['basis'] == 'rules' else 'the picks in feature-menu.csv (no fm.py select rules recorded)'}.", "",
           "## Decisions", ""]
    out += _md_table(["Id", "Feature", "Decision"], [(f, feats[f]["name"], s) for f, s in sorted(res["state"].items())])
    out += ["", "## Conditional rules", ""] + ([f"- {c['feature']} only if {c['if']}" for c in sel.get("conditional", [])] or ["- none"])
    out += ["", "## Missing dependency warnings", ""] + ([f"- {w}" for w in res["warnings"]] or ["- none"])
    if res["errors"]:
        out += ["", "## Problems", ""] + [f"- {e}" for e in res["errors"]]
    out += ["", "## Revisions", ""] + [f"- {r['at']}: include {', '.join(r['include']) or '-'}; exclude "
                                     f"{', '.join(r['exclude']) or '-'}; defer {', '.join(r['defer']) or '-'}; if "
                                     f"{', '.join(r['conditional']) or '-'}" + (f" ({r['note']})" if r.get('note') else "")
                                     for r in sel.get("revisions", [])]
    out += ["", "Features are never added to the selection by the tools; the menu picks in `feature-menu.csv` and the "
            "unified features in `merge-plan.json` follow these decisions."]
    return out


def conflict_is_confirmed(c):
    """Confirmed: read from code (code_intel, dep_graph, security_audit) or corroborated by a code location.
    Hypothetical: only from source reports, invariants, or reasoning, with no code location."""
    return bool(c.get("where")) or bool(c.get("corroborated_by_code")) or c.get("source") in ("code", "dep_graph")


def conflict_options(c, R=None):
    """{"why", "safest", "strategies": [dict]} for one conflict. compat_matrix.py stores the ranked options on
    the conflict ("options", "safest_option"); older matrices do not, so resolve_conflicts.options() fills in.
    (3.3.0-wip read the return value of options() as a list and crashed.)"""
    stored = c.get("options")
    if isinstance(stored, list) and stored:
        return {"why": c.get("why"), "safest": c.get("safest_option"), "strategies": stored}
    if R is None:
        return {"why": None, "safest": None, "strategies": []}
    res = R.options(c)
    return {"why": res.get("why"), "safest": res.get("safest"), "strategies": res.get("strategies", [])}


def _r_compatibility_analysis(mixer, project):
    m = _load(mixer, "compat", "compatibility-matrix.json") or {}
    resolutions = _load(mixer, "compat", "resolutions.json") or {}
    try:
        import resolve_conflicts as R
    except ImportError:  # pragma: no cover
        R = None
    out = [f"Verdict: **{m.get('verdict', 'not computed')}**, risk {(m.get('risk') or {}).get('score', '?')} "
           f"({(m.get('risk') or {}).get('level') or (m.get('risk') or {}).get('band', '?')}). Source: `compat/compatibility-matrix.json`.", ""]
    for c in m.get("conflicts", []):
        confirmed = conflict_is_confirmed(c)
        ranked = conflict_options(c, R)
        why = c.get("why") or ranked.get("why") or c.get("detail", "")
        opts = ranked.get("strategies", [])
        out += [f"## {c['id']}", "",
                f"- {'Confirmed (read from code)' if confirmed else 'Hypothetical (from reports or reasoning)'} · "
                f"severity {c.get('severity')} · status {c.get('status')}",
                f"- Affected: apps {', '.join(c.get('apps', []))}" + (f"; features {', '.join(c['features'])}" if c.get("features") else ""),
                (f"- Evidence: {'; '.join(str(w) for w in (c.get('where') or [])[:6])} ({c.get('detail', '')})"
                 if c.get("where") else f"- Evidence: no code location; reasoning: {c.get('detail', '')}"),
                f"- Expected failure: {why}",
                "- Strategies:"]
        for o in opts[:4]:
            if not isinstance(o, dict):
                out.append(f"  - {o}")
                continue
            out.append(f"  - {o.get('title', o.get('id'))}: risk {o.get('risk')}, data loss {o.get('data_loss')}, "
                       f"reversibility {o.get('reversibility')}" + ("" if o.get("feasible", True) else " (not feasible)"))
        if not opts:
            out += [f"  - {s}" for s in c.get("solutions", [])[:4]] or ["  - none recorded"]
        safest = next((o.get("title", o.get("id")) for o in opts if isinstance(o, dict)
                       and o.get("id") == (c.get("safest_option") or ranked.get("safest"))), None)
        out.append(f"- Recommended: {c.get('recommended') or safest or '-'}")
        res = c.get("resolution") or resolutions.get(c["id"])
        if isinstance(res, dict) and res.get("decision"):
            out.append(f"- Decided: {res.get('decision')} (by {res.get('by', '?')}"
                       + (f", {res['date']}" if res.get("date") else "") + ")")
        out.append("")
    if m.get("not_applicable"):
        out += ["## Not applicable to this merge", ""] + [f"- {x['id']}: {x['reason']}" for x in m["not_applicable"]] + [""]
    return out


def _r_architecture_design(mixer, project):
    a = _load(mixer, "design", "architecture.json") or {}
    out = [f"Style: {(a.get('style') or {}).get('selected')}; full design in `design/architecture.md`, "
           "`design/architecture.json`, `design/migration-plan.md`.", "", "## Modules", ""]
    out += [f"- {m['name']}: {m.get('responsibility', '')} (features {', '.join(m.get('features', []))}; depends on "
            f"{', '.join(m.get('depends_on', [])) or 'nothing'})" for m in a.get("modules", [])]
    out += ["", "## Data model", ""] + [f"- {e['name']} from {', '.join(e.get('merged_from', []))}: "
                                        f"{', '.join(f['name'] for f in e.get('fields', []))}" for e in a.get("entities", [])]
    out += ["", "## API", ""] + [f"- {x['method']} {x['path']} ({x.get('module')})" for x in a.get("api", [])]
    out += ["", "## Architecture decision records", ""]
    out += _md_table(["Id", "Decision", "Settles", "Why"],
                     [(d.get("id"), d.get("decision"), ", ".join(d.get("conflicts", [])) or d.get("not_from_a_conflict", "-"),
                       d.get("reason", "")) for d in a.get("decisions", [])])
    return out


def _r_implementation_plan(mixer, project):
    plan = _load(mixer, "implementation-plan.json") or {}
    if raw_status(project, "implementation-plan") == NOT_APPLICABLE and not plan:
        return [stage_record(project, "implementation-plan").get("reason", BUILT_BEFORE_33) + ".", "",
                "Its change plans are listed in `implementation-log.md`; they were approved one by one through "
                "`patches.py` (apply-patch) and are not tied to plan units."]
    aid = plan_approval(mixer, project)
    out = [f"Approval: {'approved (' + aid + ')' if aid else 'waiting for the user'} · fingerprint "
           f"`{(plan_fingerprint(mixer) or '')[:16]}`. Not executed by this step.", ""]
    for u in plan.get("units", []):
        f = u.get("files", {})
        out += [f"## {u['id']} {u.get('title', '')}", "", f"- Features: {', '.join(u.get('features', []))}",
                f"- Depends on: {', '.join(u.get('depends_on', [])) or 'nothing'}",
                f"- Files: create {', '.join(f.get('create', [])) or '-'}; modify {', '.join(f.get('modify', [])) or '-'}; "
                f"remove {', '.join(f.get('remove', [])) or '-'}",
                f"- Expected behaviour: {u.get('behaviour', '')}",
                f"- Tests: {'; '.join(u.get('tests', []))}",
                f"- Migration: {(u.get('migration') or {}).get('risk', 'none')}"
                + (f"; rollback: {u['migration']['rollback']}" if u.get("migration") else ""),
                f"- Needs approval for: {', '.join(u.get('approvals', [])) or 'apply-patch only'}", ""]
    return out


def _r_implementation(mixer, project):
    prog = unit_progress(mixer)
    out = ["## Units", ""] + _md_table(["Unit", "Change plans applied"], [(u, ", ".join(p) or "none") for u, p in prog["units"].items()])
    out += ["", "## Change history (patches/history.jsonl)", ""]
    h = os.path.join(mixer, "patches", "history.jsonl")
    if os.path.exists(h):
        with open(h, encoding="utf-8") as f:
            for line in f:
                e = json.loads(line)
                out.append(f"- {e.get('at')}: {e.get('patch')} {e.get('event')}" + (f" ({e.get('title')})" if e.get("title") else ""))
    out += ["", "## Test runs", ""]
    for d in sorted(glob.glob(os.path.join(mixer, "test-runs", "*", "run.json"))):
        r = load_json(d)
        out.append(f"- {r.get('run_id')}: {r.get('verdict')} (approval {r.get('approval')})")
    mig = sorted(glob.glob(os.path.join(mixer, "design", "migrations", "*.json")))
    out += ["", "## Migration records", ""] + [f"- {os.path.basename(p)}: verified {(_load(mixer, os.path.relpath(p, mixer)) or {}).get('verification', {}).get('passed')}"
                                               for p in mig if not os.path.basename(p).endswith("-map.json")] or ["- none"]
    return out


def _r_security_audit(mixer, project):
    a = _load(mixer, "build", "app-security-audit.json") or {}
    dec = _load(mixer, "security-decisions.json") or {}
    out = ["Findings from `security_audit.py` on the built app (`build/app-security-audit.json`), confirmed vs potential.", ""]
    rows = [(f.get("severity"), f.get("classification"), f.get("rule"), f"{f.get('path')}:{f.get('line')}",
             (dec.get(f"{f.get('rule')}:{f.get('path')}:{f.get('line')}") or {}).get("decision", ""))
            for f in sorted(a.get("findings", []), key=lambda x: ["critical", "high", "medium", "low", "info"].index(
                x.get("severity", "info")) if x.get("severity") in ("critical", "high", "medium", "low", "info") else 9)]
    out += _md_table(["Severity", "Class", "Rule", "Where", "Decision"], rows) if rows else ["No findings."]
    intel = None
    for p in (os.path.join(mixer, "build", "app-intel.json"),):
        intel = _load(mixer, os.path.relpath(p, mixer)) if os.path.exists(p) else None
    if intel:
        own = [r for r in intel.get("routes", []) if r.get("auth") == "required" and "{}" in r.get("path_normalized", "")
               and r.get("method") in ("PUT", "PATCH", "DELETE", "POST")]
        out += ["", "## Cross-user access to check", "",
                "Member-only routes that change a record named in the URL: each needs a test that another member is refused."]
        out += [f"- {r['method']} {r['path_normalized']} ({r.get('path_file')}:{r.get('line')})" for r in own] or ["- none"]
    out += ["", "## Not checked here", "", "- Dependency vulnerabilities: only when a dependency audit ran under approval "
            "(`build/dependency-audit.json`)" + (": present" if os.path.exists(os.path.join(mixer, "build", "dependency-audit.json")) else ": not run")]
    return out


def _r_verification(mixer, project):
    tv = _load(mixer, "test-verification.json") or {}
    ir = _load(mixer, "integration-report.json") or {}
    tr = _load(mixer, "traceability.json") or {}
    builds = sorted(glob.glob(os.path.join(mixer, "verification", "*", "build-report.json")))
    b = load_json(builds[-1]) if builds else {}
    s = ir.get("summary", {})
    out = [f"Verified run: {tv.get('run_id', 'none')} ({'verified' if tv.get('verified') else 'not verified'}); "
           f"tests {s.get('passed', 0)} passed, {s.get('failed', 0)} failed, {s.get('skipped', 0)} skipped, "
           f"{s.get('not_executed', 0)} not executed. Only runs recorded by run_tests.py and confirmed by verify_tests.py count.", ""]
    failed = [t for t in ir.get("tests", []) if t.get("status") != "passed"]
    out += ["## Failed, skipped or not executed", ""] + ([f"- {t['name']}: {t['status']}" for t in failed] or ["- none"])
    out += ["", "## Features", ""] + _md_table(["Menu row", "Status"], sorted((tv.get("features") or {}).items()))
    out += ["", "## Traceability", "", f"- {_counts(tr.get('summary')) if tr else 'traceability.py not run'}; gaps: "
            f"{_counts(tr.get('gaps')) if tr.get('gaps') else 'none'}"]
    out += ["", "## Build verification", "", f"- {b.get('overall', 'not run')} ({os.path.relpath(builds[-1], mixer) if builds else '-'})"]
    for k, v in sorted((b.get("checks") or {}).items()):
        out.append(f"  - {k}: {v.get('status')}")
    untested = [k for k, v in (tv.get("features") or {}).items() if v != "verified"]
    out += ["", "## Untested or unverified", ""] + ([f"- {k}" for k in untested] or ["- none of the kept menu rows"])
    out += ["", "Repository inspection (what the code says) is reported in reconnaissance; this report is runtime results only."]
    return out


def _r_final_report(mixer, project):
    sts = statuses(mixer, project)
    res = evaluate_selection(mixer, project)
    feats = features(mixer)
    out = ["## Workflow", ""] + _md_table(["Step", "Status", "Detail"], sts)
    out += ["", "## Sources", ""] + [f"- {s['id']} {s['name']}: {', '.join(i.get('location', '') for i in s.get('inputs', []))}"
                                     + (f" at {s['commit'][:12]}" if s.get("commit") else "") for s in project.get("sources", [])]
    inc = [f for f, s in res["state"].items() if s.startswith("included")]
    exc = [f for f, s in res["state"].items() if not s.startswith("included")]
    selected = ", ".join("%s %s" % (f, feats[f]["name"]) for f in sorted(inc)) or "none"
    not_selected = ", ".join("%s (%s)" % (f, res["state"][f]) for f in sorted(exc)) or "none"
    out += ["", "## Features", "", "- Selected: " + selected, "- Not selected: " + not_selected]
    mp = _load(mixer, "merge-plan.json") or {}
    tv = _load(mixer, "test-verification.json") or {}
    prog = unit_progress(mixer)["units"]
    plan = _load(mixer, "implementation-plan.json") or {}
    implemented = {f for u in plan.get("units", []) if prog.get(u["id"]) for f in u.get("features", [])}
    plan_na = raw_status(project, "implementation-plan") == NOT_APPLICABLE
    rows = []
    for u in mp.get("unified_features", []):
        menu = u.get("menu_ids", [])
        states = [(tv.get("features") or {}).get(m) for m in menu]
        if not plan and not plan_na:
            label = "unverified (no implementation plan)"
        elif plan and u["id"] not in implemented:
            label = "not implemented"
        elif states and all(s == "verified" for s in states):
            label = "verified"
        elif any(s == "verified" for s in states):
            label = "partially verified"
        elif any(states):
            label = "tested, not verified"
        else:
            label = "implemented, untested"
        rows.append((u["id"], u.get("name"), ", ".join(menu), label))
    out += ["", "## Implemented functionality", ""] + (_md_table(["Unified", "Feature", "Menu rows", "Status"], rows) if rows else ["- none"])
    m = _load(mixer, "compat", "compatibility-matrix.json") or {}
    out += ["", "## Compatibility conflicts", "", f"- {len(m.get('conflicts', []))} conflict(s), verdict {m.get('verdict')}; "
            f"{len(m.get('not_applicable', []))} not applicable; details in `compatibility-report.md`"]
    a = _load(mixer, "design", "architecture.json") or {}
    out += ["", "## Architectural decisions", ""] + [f"- {d.get('id')}: {d.get('decision')}" for d in a.get("decisions", [])]
    au = _load(mixer, "build", "app-security-audit.json")
    out += ["", "## Security", "", f"- {'audit of the built app: ' + _severity_counts(au.get('summary')) if au else 'the built app was not audited'}"]
    ir = _load(mixer, "integration-report.json") or {}
    out += ["", "## Tests", "", f"- {_counts(ir.get('summary')) if ir.get('summary') else 'no recorded run'}"
            + (f" (run {tv.get('run_id')}, {'verified' if tv.get('verified') else 'NOT verified'} by verify_tests.py)" if tv else "")]
    claims = _load(mixer, "evidence", "claims-status.json") or {}
    cnt = {}
    if claims:
        for c in claims.get("claims", []):
            cnt[c["status"]] = cnt.get(c["status"], 0) + 1
        out += ["", "## Evidence", "", f"- Claims: {', '.join(f'{v} {k}' for k, v in sorted(cnt.items()))} (`evidence/claims-status.md`)"]
    lim = [f"{n}: {d}" if s == NOT_APPLICABLE else f"{n}: {s}" + (f" ({d})" if d else "") for n, s, d in sts if s != "done"]
    out += ["", "## Remaining limitations", ""] + ([f"- {x}" for x in lim] or ["- every workflow step is done"])
    out += [f"- {f} {feats[f]['name']}: {res['state'][f]}, not built" for f in sorted(exc)
            if res["state"][f] in ("deferred", "undecided")]
    if claims:
        weak = sorted(k for k in cnt if k != "VERIFIED")
        if weak:
            out.append("- Evidence claims not fully verified: " + ", ".join(f"{cnt[k]} {k}" for k in weak)
                       + " (see `evidence/claims-status.md` for why)")
    for s in project.get("sources", []):
        rep_ = _load(mixer, "sources", f"{s['id']}-{s['slug']}", "source.json") or {}
        if rep_.get("coverage") == "partial":
            out.append(f"- {s['id']} {s['name']} was read only in part (coverage partial)")
        out += [f"- Unknown in {s['id']} {s['name']}: {u}" for u in rep_.get("unknowns", [])]
    nt = _load(mixer, "not-testable.json") or []
    out += [f"- Not testable here: {x[0] if isinstance(x, list) else x.get('what')}" for x in nt]
    caps = (_load(mixer, "capabilities.json") or {}).get("capabilities", {})
    out += [f"- Capability {k.replace('_', ' ')}: {v.get('status')}" + (f" ({v.get('detail')})" if v.get("detail") else "")
            for k, v in sorted(caps.items()) if isinstance(v, dict) and v.get("status") in ("unavailable", "partial")]
    out += ["", "Labels: verified = a recorded, confirmed test run proves it; partially verified = some of its rows; "
            "tested, not verified = tests exist but the run is not confirmed; implemented, untested = code without a test."]
    return out


# ---------------------------------------------------------------------------------------------
# routing what the user typed
# ---------------------------------------------------------------------------------------------

def route(text):
    """`/feature-mixer feature-extraction`, `/feature-mixer+feature-extraction`, `feature-mixer: status`, or a task
    in plain words -> {"command": ..., "args": ...} (command "task" for plain words)."""
    t = (text or "").strip()
    t = re.sub(r"^/?feature-mixer\s*[+:]?\s*", "", t, flags=re.I)
    if not t:
        return {"command": "status", "args": ""}
    m = re.match(r"^([A-Za-z][\w-]*)\s*[:,]?\s*(.*)$", t, re.S)
    if m and m.group(1).lower() in ALIASES:
        word, args = m.group(1).lower(), m.group(2).strip()
        command = ALIASES[word]
        # A full command name is always the command. A short name that is also an everyday word ("build",
        # "plan", "test", "design" ...) starts a sentence as often as a command: "/feature-mixer build me one
        # app from these two" is a task. It is the command when nothing follows, or when what follows looks
        # like arguments (links, paths, feature ids, flags) or is at most two words.
        if word == command or word in ("recon", "compat", "arch") or _looks_like_arguments(args):
            return {"command": command, "args": args}
    return {"command": "task", "args": t}


ARG_TOKEN = re.compile(r"(https?://|git@|www\.|^[./~]|[\\/]|\b[A-Z]{1,2}-F\d{2,}\b|\bIU\d{3}\b|\bU\d{2,}\b|^--?\w)")


def _looks_like_arguments(args):
    if not args:
        return True
    words = args.split()
    return len(words) <= 2 or any(ARG_TOKEN.search(w) for w in words)


# ---------------------------------------------------------------------------------------------
# command line
# ---------------------------------------------------------------------------------------------

def print_status(mixer, as_json=False):
    project = load_project(mixer)
    sts = statuses(mixer, project)
    nxt = next_command(sts)
    if as_json:
        print(json.dumps({"project": project.get("name"), "project_id": project.get("project_id"),
                          "stages": [{"command": n, "status": s, "detail": d} for n, s, d in sts], "next": nxt}, indent=1))
        return
    print(f"{project.get('name')} ({project.get('project_id', 'format ' + str(project.get('format')))}), "
          f"{len(project.get('sources', []))} source(s)")
    mark = {"done": "done", "pending": "pending", "in-progress": "in progress", "failed": "FAILED", "blocked": "blocked",
            "stale": "STALE", "waiting-approval": "waiting for approval", NOT_APPLICABLE: "not applicable"}
    for n, s, d in sts:
        print(f"  {n:24} {mark.get(s, s):22} {d}")
    print(f"next: /feature-mixer {nxt}" if nxt else "every step is done")


READ_ONLY_COMMANDS = ("route", "status", "ask", "show", "resume", "plan-fingerprint")
SHOW_ALIASES = {"conflicts": "conflict-resolution", "conflict": "conflict-resolution", "features": "feature-extraction",
                "inventory": "feature-extraction", "sources": "source-reconnaissance", "groups": "feature-classification",
                "classification": "feature-classification", "menu": "feature-classification",
                "selection": "feature-selection", "choices": "feature-selection", "comparisons": "feature-comparison",
                "compatibility": "compatibility-analysis", "architecture": "architecture-design",
                "design": "architecture-design", "plan": "implementation-planning", "units": "code-implementation",
                "build": "code-implementation", "security": "security-analysis", "tests": "build-verification",
                "verification": "build-verification", "report": "final-reporting"}


def _ids(text):
    return [x for x in re.split(r"[\s,;]+", text or "") if x]


def conversation_command(mixer, args):
    """3.5: ask, show, compare, change, resume, capability."""
    import analysis
    import capabilities as C
    import router
    if args.cmd == "ask":
        prev = args.previous or []
        context = {k: v for k, v in (("previous", prev if len(prev) > 1 else (prev[0] if prev else None)),
                                     ("presented", args.presented)) if v}
        r = router.respond(mixer, " ".join(t for t in args.text if t != "--"), run=args.run, context=context)
        print(json.dumps(r, indent=1) if args.json else r["say"])
        return 0
    if args.cmd == "resume":
        r = router.resume(mixer)
        print(json.dumps(r, indent=1) if args.json else "\n".join(r["lines"]))
        return 0
    if args.cmd == "show":
        cap = SHOW_ALIASES.get(args.what) or C.BY_STAGE.get(ALIASES.get(args.what, args.what)) or args.what
        r = analysis.show(mixer, cap, {"topic": args.topic, "filter": "all" if args.all else "unresolved"})
        print(json.dumps(r, indent=1) if args.json else "\n".join([r["says"]] + ["  " + x for x in r["lines"]]))
        return 0
    if args.cmd == "compare":
        r = analysis.compare(mixer, args.topic, _ids(args.features), write=not args.no_write)
        print(json.dumps(r, indent=1) if args.json else r["says"] + "\n" +
              (f"written: {', '.join(r.get('written', []))}" if r.get("written") else "nothing written"))
        return 0
    if args.cmd == "change":
        if args.list:
            for c in load_project(mixer).get("changes") or []:
                print(f"{c['id']} {c['status']:9} {c['stage']:22} {c['request']}")
            return 0
        if args.cancel:
            c = cancel_change(mixer, args.cancel)
            print(f"{c['id']} cancelled")
            return 0
        text = " ".join(args.text)
        imp = analysis.change_impact(mixer, text)
        if args.record:
            if imp["already_the_case"] and not args.step:
                print("not recorded: " + imp["says"])
                return 1
            rec = record_change(mixer, text, args.step or imp["target_step"],
                                {k: imp[k] for k in ("touches", "out_of_date_steps", "approvals_again")})
            imp["recorded"] = rec
        if args.json:
            print(json.dumps(imp, indent=1))
        else:
            print(imp["says"])
            if imp.get("recorded"):
                rec = imp["recorded"]
                print(f"recorded {rec['id']} against {rec['stage']} ({rec['kind']}). Next: "
                      + (f"fm.py begin {rec['stage']} --redo" if rec["kind"] == "change" else f"run {rec['stage']}"))
        return 0
    # capability
    a, name = args.action, args.name
    units = _ids(args.units)
    if a == "list":
        for c in C.CAPS:
            print(f"{c.id:24} {c.kind:8} {c.label}")
    elif a == "show":
        if name not in C.REG:
            raise Refused(f"unknown capability '{name}'; one of: {', '.join(C.ORDER)}")
        print(json.dumps(C.REG[name].as_dict(), indent=1))
    elif a == "plan":
        print(json.dumps(C.plan(mixer, name, args.mode, {"units": units}, args.redo), indent=1))
    elif a == "begin":
        r = C.begin(mixer, name, units, args.redo)
        print(f"{name}: started (step {r['step']}" + (f", units {', '.join(units)}" if units else "")
              + f"). Follow {r['engine']}; then run `fm.py capability complete {name}`"
              + (f" --units {','.join(units)}" if units else ""))
    elif a == "complete":
        state, info = C.complete(mixer, name, units)
        if state == "done":
            print(f"{name}: done; report {_shown(info[0])}")
        else:
            print(f"{name}: {'partly done' if state == 'partial' else 'not done'}")
            for x in info[:30]:
                print("  - " + x)
            return 0 if state == "partial" else 1
    elif a == "cancel":
        if not name:
            raise Refused("name the capability to cancel (fm.py capability status shows what is running)")
        r = C.cancel(mixer, name, args.reason)
        print(json.dumps(r, indent=1) if args.json else r["says"])
        return 0 if r["cancelled"] else 1
    elif a == "status":
        r = C.status(mixer, name)
        if args.json:
            print(json.dumps(r, indent=1))
        else:
            cx = r["context"]
            if cx.get("project"):
                print(f"{cx['project']} ({cx['project_id']}): sources {', '.join(cx['sources']) or 'none'}; "
                      f"{cx.get('selected_features', 0)} feature(s) kept; approvals {cx['approvals']}; "
                      f"pending requests {', '.join(cx['pending_requests']) or 'none'}; open changes "
                      f"{', '.join(cx['open_changes']) or 'none'}")
            for c in r["capabilities"]:
                print(f"{c['id']:24} {c['state']:15} {c['detail']}")
    elif a == "history":
        if not name:
            raise Refused("name the capability (fm.py capability list)")
        r = C.history(mixer, name)
        print(json.dumps(r, indent=1) if args.json else "\n".join([r["says"]] + ["  " + x for x in r["lines"]]))
    elif a == "doc":
        if args.write:
            print(("updated " if C.write_doc(args.write) else "unchanged ") + args.write)
        else:
            sys.stdout.write(C.contracts_markdown())
    elif a == "graph":
        sys.stdout.write(C.graph_mermaid())
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Feature Mixer commands.")
    ap.add_argument("--mixer", default=None, help="the workspace (default: found as find_mixer says, else ./mixer)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("route")
    p.add_argument("text", nargs=argparse.REMAINDER)
    p = sub.add_parser("status")
    p.add_argument("--json", action="store_true")
    for c in ("begin", "complete", "fail", "report"):
        p = sub.add_parser(c)
        p.add_argument("command")
        if c == "begin":
            p.add_argument("--redo", action="store_true")
        if c == "fail":
            p.add_argument("--reason", required=True)
    p = sub.add_parser("init")
    p.add_argument("--name")
    p.add_argument("--mode", choices=("full", "plan"))
    p.add_argument("--selection", choices=("manual", "auto-pick"))
    p.add_argument("--target")
    p.add_argument("--brief", help="the user's own description of the job (3.5)")
    p.add_argument("--audience")
    p = sub.add_parser("source")
    p.add_argument("action", choices=("add", "set", "list", "fetch"))
    p.add_argument("value", nargs="?")
    p.add_argument("--name")
    p.add_argument("--access", choices=("own-code", "open-source", "closed"))
    p.add_argument("--approval")
    p.add_argument("--licence")
    p.add_argument("--code-reuse", choices=("allowed", "not-allowed", "unknown"))
    p.add_argument("--slice")
    p = sub.add_parser("ids")
    p.add_argument("action", choices=("new", "list", "sync"))
    p.add_argument("app", nargs="?")
    p.add_argument("name", nargs="?")
    p = sub.add_parser("select")
    for k in ("include", "exclude", "defer", "clear"):
        p.add_argument("--" + k, default="")
    p.add_argument("--if", dest="cond", action="append", default=[], metavar="X:Y")
    p.add_argument("--note")
    sub.add_parser("plan-fingerprint")
    sub.add_parser("migrate")
    p = sub.add_parser("ask")
    p.add_argument("--json", action="store_true")
    p.add_argument("--run", action="store_true", help="also do the first steps that need no judgement or approval")
    p.add_argument("--previous", action="append", help="an earlier user message (for follow-ups and corrections); "
                   "repeat it for several, oldest first")
    p.add_argument("--presented", help="the step (or exact action) the previous reply asked the user to approve")
    p.add_argument("text", nargs=argparse.REMAINDER)
    p = sub.add_parser("show")
    p.add_argument("what")
    p.add_argument("--all", action="store_true")
    p.add_argument("--unresolved", action="store_true")
    p.add_argument("--topic")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("compare")
    p.add_argument("topic", nargs="?")
    p.add_argument("--features", default="")
    p.add_argument("--no-write", action="store_true", help="compare without writing the comparison report")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("change")
    p.add_argument("text", nargs="*")
    p.add_argument("--record", action="store_true", help="record it (only after the user's yes)")
    p.add_argument("--step", help="the step whose decision changes (default: from the impact analysis)")
    p.add_argument("--list", action="store_true")
    p.add_argument("--cancel", metavar="CH01")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("resume")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("capability")
    p.add_argument("action", choices=("list", "show", "plan", "begin", "complete", "cancel", "status", "history",
                                      "doc", "graph"))
    p.add_argument("name", nargs="?")
    p.add_argument("--reason", default="")
    p.add_argument("--json", action="store_true")
    p.add_argument("--mode", choices=("run", "show"), default="run")
    p.add_argument("--units", default="")
    p.add_argument("--redo", action="store_true")
    p.add_argument("--write", metavar="FILE", help="doc: replace the generated contracts in FILE")
    args = ap.parse_args(argv)
    mixer = find_mixer(args.mixer, read_only=args.cmd in READ_ONLY_COMMANDS or
                       (args.cmd == "capability" and args.action in ("list", "show", "plan", "doc", "graph", "status",
                                                                      "history")))
    try:
        if args.cmd == "route":
            print(json.dumps(route(" ".join(t for t in args.text if t != "--"))))
            return 0
        if args.cmd in ("begin", "complete", "fail", "report") and args.command not in NAMES and args.command != "all":
            alias = ALIASES.get(args.command)
            if alias in NAMES:
                args.command = alias
            else:
                raise Refused(f"unknown command '{args.command}'; one of: {', '.join(NAMES)}")
        if args.cmd == "status":
            print_status(mixer, args.json)
        elif args.cmd == "begin":
            engine = begin(mixer, args.command, args.redo)
            print(f"{args.command}: started. Follow {engine}; then run `fm.py complete {args.command}`")
        elif args.cmd == "complete":
            ok, info = complete(mixer, args.command)
            if ok:
                print(f"{args.command}: done; report {_shown(info[0])}")
                print_status(mixer)
            else:
                print(f"{args.command}: not done")
                for x in info[:30]:
                    print("  - " + x)
                return 1
        elif args.cmd == "fail":
            fail(mixer, args.command, args.reason)
            print(f"{args.command}: recorded as failed")
        elif args.cmd == "report":
            for n in (NAMES if args.command == "all" else [args.command]):
                print(write_report(mixer, n))
        elif args.cmd == "init":
            p = init_project(mixer, args.name, args.mode, args.selection, args.target, args.brief, args.audience)
            print(f"{p['name']} ({p['project_id']}): mode {p.get('mode')}, selection {p.get('selection')}, "
                  f"target {(p.get('target') or {}).get('path')}")
        elif args.cmd == "source":
            if args.action == "set":
                s = source_set(mixer, args.value, args.licence, args.code_reuse, args.slice, args.access)
                print(f"{s['id']} {s['name']}: access {s.get('access')}, licence {s.get('licence', 'not recorded')}, "
                      f"code reuse {s.get('code_reuse')}" + (f", slice: {s['slice']}" if s.get("slice") else ""))
            elif args.action == "add":
                if not args.value:
                    raise Refused("give a GitHub URL, a website URL, a folder or a document")
                s = source_add(mixer, args.value, args.name, args.access)
                print(f"added {s['id']} {s['name']} ({s['inputs'][0]['kind']})" +
                      (f"; {s['fetch']}" if s.get("fetch") else "") + (f"; {s['inspectable']}" if s.get("inspectable") else ""))
            elif args.action == "list":
                for s in load_project(mixer).get("sources", []):
                    print(f"{s['id']} {s['name']}: {s['inputs'][0]['location']} ({s.get('fetch') or s.get('local_path') or s.get('inspectable', '')})")
            else:
                print("fetched at " + source_fetch(mixer, args.value, args.approval))
        elif args.cmd == "ids":
            if args.action == "new":
                print(ids_new(mixer, args.app, args.name))
            elif args.action == "sync":
                r = ids_sync(mixer)
                for k in ("errors", "warnings", "retired", "adopted"):
                    for x in r[k]:
                        print(f"{k[:-1]}: {x}")
                return 1 if r["errors"] else 0
            else:
                for _app, a in sorted(_load_ids(mixer)["apps"].items()):
                    for fid, e in sorted(a["features"].items()):
                        print(f"{fid} {e['status']:8} {e['name']}")
        elif args.cmd == "select":
            r = select(mixer, _ids_arg(args.include), _ids_arg(args.exclude), _ids_arg(args.defer), args.cond,
                       args.note, _ids_arg(args.clear))
            for f, s in sorted(r["state"].items()):
                print(f"  {f}: {s}")
            for w in r["warnings"]:
                print("warning: " + w)
            for e in r["errors"]:
                print("problem: " + e)
            write_report(mixer, "feature-selection")
            return 1 if r["errors"] else 0
        elif args.cmd == "plan-fingerprint":
            print(plan_fingerprint(mixer) or "no plan")
        elif args.cmd == "migrate":
            print("migrated to format 6" if migrate(mixer) else "already format 6")
        else:
            return conversation_command(mixer, args)
    except Refused as e:
        print(f"refused: {e}")
        return 2
    return 0


if __name__ == "__main__":
    # 3.7: run as a script, this module is "__main__"; the modules that import fm (capabilities, analysis, router)
    # must get this same module, or their refusals (fm.Refused) are another class and escape as a traceback
    sys.modules.setdefault("fm", sys.modules[__name__])
    sys.exit(main())

#!/usr/bin/env python3
"""Scoped approvals for running code, and the check that enforces them.

Usage:
    python3 approvals.py request --mixer mixer/ --action run-tests --cwd app/ --unittest tests [--top .]
    python3 approvals.py request --mixer mixer/ --action run-tests --cwd app/ --junit reports/junit.xml \
        -- pytest --junitxml=reports/junit.xml
    python3 approvals.py grant   ... same scope ... --granted-by "<user's name>" --user-confirmed \
        [--expires-in 8h] [--uses 1] [--bind-code] [--note "..."]
    python3 approvals.py grant   ... same scope ... --granted-by "<user's name>" --confirm-on-terminal
    python3 approvals.py check   --mixer mixer/ --approval A04 ... same scope ...
    python3 approvals.py list    --mixer mixer/
    python3 approvals.py revoke  --mixer mixer/ --approval A04 --reason "..."
    python3 approvals.py approve-phase --mixer mixer/ --phase selection --granted-by "<name>" --user-confirmed
    python3 approvals.py request-plan  --mixer mixer/            (3.5.2: record what is shown; prints R0n)
    python3 approvals.py request-phase --mixer mixer/ --phase architecture
    python3 approvals.py grant --mixer mixer/ --request R03 --granted-by "<name>" --user-confirmed
    python3 approvals.py approve-plan --mixer mixer/ --request R04 --granted-by "<name>" --user-confirmed
    python3 approvals.py reject   --mixer mixer/ --request R03 [--reason "..."]
    python3 approvals.py requests --mixer mixer/ [--json]

`approve-phase` records a phase approval (selection, compatibility, architecture,
deployment) with a fingerprint of what the user approved: the menu's picks and
the merge plan, the compatibility decisions, or the design. validate_project.py
reports any later change to those files as a change after approval, which must
be shown to the user and approved again (a changed requirement mid-build).

`request` prints exactly what would be approved, for Claude to show the user.
`grant` records it in project.json -> approvals, only with --user-confirmed,
which Claude passes only after the user has said yes to that exact scope, or
with --confirm-on-terminal, which asks on the controlling terminal and records
it only if someone types "yes" there. The record says which:
consent "agent-recorded" (the agent relayed a yes given in chat) or
"terminal-confirmed".

An approval for running code is bound to:
  action       run-tests (another action never authorises test execution)
  cwd          the folder the command runs in (relative to the folder holding mixer/)
  runner       the built-in unittest harness (start and top folders), or an
               exact argument list and the JUnit file it writes
  expires_at   when it stops working (default: 8 hours after it was granted)
  max_uses     how many runs it covers (default: unlimited until it expires;
               --uses 1 makes it single-use)
  code_sha256  optional (--bind-code): a fingerprint of the folder's files,
               so the approval stops working once the code changes
  isolation    (run-tests, run-checks; 3.4.0) "sandbox" (the default: sandbox.py's
               filesystem, network and environment isolation; nothing runs when it
               cannot be set up) or "none" (--isolation none: the command runs with
               the user's full access, recorded in run.json)
  network      (run-tests, run-checks; 3.4.0) "off" (the default: a network namespace
               with loopback only) or "on" (--network on: the host network); always
               "on" with isolation none, which cannot turn the network off
  Records from 3.3.1 without isolation and network are read as sandbox and off,
  the strictest values.

Signed approvals (3.3.1): every record approvals.py writes (grant and
approve-plan) is signed with HMAC-SHA256 under a key kept in the keystore
(keystore.py: $FEATURE_MIXER_KEYSTORE or ~/.config/feature-mixer/, private to
the user, never inside the project folder). The signature covers every field
of the record except the signature itself and the revoked_at / revoked_reason
annotations: action, scope (folder, runner, command hash, code fingerprint,
results file), plan fingerprint, expiry, max uses, who and when, the consent
mode, a random nonce, the project id and the SHA-256 of the project folder's
path. Use counts and revocations are kept in the keystore, per nonce, not in
the workspace.

run_tests.py, verify_tests.py --rerun (run-tests), verify_build.py
(run-checks), patches.py (apply-patch) and fm.py source fetch (network) call
authorise() before doing anything; the plan checks in fm.py, patches.py and
validate_project.py (approve-plan) call current_plan_approval(). A missing,
unknown, unsigned, edited, re-keyed, copied (other folder or project),
revoked, unapproved, unscoped, mismatched, expired or used-up approval is
refused and nothing runs. If the keystore is missing, unsafe or unreadable,
everything that needs it is refused (fail closed). Every decision, accepted or
refused, is appended to mixer/approval-log.jsonl with secrets in the command
redacted; that log is an audit trail only, and deleting it changes nothing.

What this is not: proof that a human agreed. A valid signature shows that the
record was written by approvals.py with access to your keystore and has not
been changed since; it does not show who was at the keyboard. Any program
running as your OS user (the agent included) can run approvals.py or read the
key. "terminal-confirmed" means someone typed yes at the terminal prompt,
which an agent driving a terminal could also do; "agent-recorded" rests
entirely on Claude following the rule to grant only after a clear yes.

Exit codes: 0 ok / authorised, 1 refused, 2 bad input. Standard library only.
"""

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import keystore
from mixerlib import APPROVAL_ACTIONS, SECRET_PATTERNS, WEAK_SECRET_PATTERN, load_json, project_root, redact

LOG_NAME = "approval-log.jsonl"
DEFAULT_EXPIRY = timedelta(hours=8)
CODE_ACTIONS = ("run-tests",)  # actions that execute code through these scripts
ISOLATED_ACTIONS = ("run-tests", "run-checks")  # actions whose scope carries isolation and network (3.4.0)
ISOLATION_MODES = ("sandbox", "none")
NETWORK_MODES = ("off", "on")
TREE_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".tox", ".venv", "venv",
                  "coverage", ".coverage", "htmlcov", ".next", "dist", "build", "target", ".ruff_cache"}
TREE_SKIP_SUFFIXES = (".pyc", ".pyo")


def now_utc():
    return datetime.now(timezone.utc)


def iso(t):
    return t.isoformat(timespec="seconds")


def parse_time(value):
    try:
        t = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def parse_duration(text):
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([smhd]?)\s*", str(text))
    if not m:
        raise ValueError(f"cannot read duration '{text}' (use 30m, 8h, 2d)")
    n, unit = float(m.group(1)), m.group(2) or "h"
    return timedelta(seconds=n * {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit])


# --- secrets in commands ------------------------------------------------------

_ARG_SECRET = re.compile(r"(?i)^(--?(?:password|passwd|pass|secret|token|api[-_]?key|access[-_]?key|auth)"
                         r"[-_a-z]*[=:])(.+)$")
_URL_CRED = re.compile(r"(\b[a-z][a-z0-9+.-]*://[^:/\s@]+:)([^@\s]+)(@)", re.I)


def redact_arg(arg):
    s = str(arg)
    m = _ARG_SECRET.match(s)
    if m:
        return m.group(1) + redact(m.group(2))
    s = _URL_CRED.sub(lambda m: m.group(1) + "(redacted)" + m.group(3), s)
    for _, pattern in SECRET_PATTERNS:
        s = re.sub(pattern, lambda m: redact(m.group(0)), s)
    s = re.sub(WEAK_SECRET_PATTERN[1], lambda m: m.group(0).replace(m.group(1), redact(m.group(1))), s)
    return s


def redact_argv(argv):
    out, hide_next = [], False
    for a in argv or []:
        if hide_next:
            out.append(redact(a))
            hide_next = False
            continue
        if re.fullmatch(r"(?i)--?(?:password|passwd|secret|token|api[-_]?key|access[-_]?key)", str(a)):
            hide_next = True
        out.append(redact_arg(a))
    return out


def argv_sha256(argv):
    return hashlib.sha256(json.dumps(list(argv or []), separators=(",", ":")).encode("utf-8")).hexdigest()


# --- code fingerprint -------------------------------------------------------------

def tree_sha256(folder, exclude=()):
    """Fingerprint of every file under folder (names and contents), skipping caches and dependencies.
    Symbolic links are fingerprinted by their target text, never followed."""
    folder = os.path.abspath(folder)
    excluded = {os.path.normcase(os.path.abspath(os.path.join(folder, e))) for e in exclude if e}
    h = hashlib.sha256()
    count = 0
    for base, dirs, files in os.walk(folder, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in TREE_SKIP_DIRS and not d.endswith(".egg-info")
                         and os.path.normcase(os.path.join(base, d)) not in excluded)
        for name in sorted(files):
            full = os.path.join(base, name)
            if name.endswith(TREE_SKIP_SUFFIXES) or os.path.normcase(full) in excluded:
                continue
            rel = os.path.relpath(full, folder).replace("\\", "/")
            h.update(rel.encode("utf-8", "surrogateescape") + b"\0")
            if os.path.islink(full):
                h.update(b"link:" + os.readlink(full).encode("utf-8", "surrogateescape"))
            else:
                try:
                    with open(full, "rb") as f:
                        for chunk in iter(lambda: f.read(1 << 16), b""):
                            h.update(chunk)
                except OSError as e:
                    h.update(f"unreadable:{e.errno}".encode())
            h.update(b"\0")
            count += 1
    return h.hexdigest(), count


def code_fingerprint(mixer_dir, cwd, junit=None):
    """tree_sha256 of the tested folder, leaving out mixer/ (when it is inside) and the results file."""
    exclude = [junit] if junit else []
    mixer_real, cwd_real = os.path.realpath(mixer_dir), os.path.realpath(cwd)
    if mixer_real == cwd_real or mixer_real.startswith(cwd_real + os.sep):
        exclude.append(os.path.relpath(mixer_real, cwd_real))
    return tree_sha256(cwd, exclude=exclude)


# --- scope ------------------------------------------------------------------------

def rel_cwd(mixer_dir, cwd):
    return os.path.relpath(os.path.realpath(cwd), os.path.realpath(project_root(mixer_dir))).replace("\\", "/")


def isolation_of(scope):
    """(isolation, network) a scope covers. A scope without them (3.3.1) means the strictest: sandbox, off."""
    iso = (scope or {}).get("isolation") or "sandbox"
    net = (scope or {}).get("network") or ("on" if iso == "none" else "off")
    return iso, net


def check_isolation(isolation, network):
    """Normalise and check an isolation request; returns (isolation, network). Raises ValueError."""
    isolation = isolation or "sandbox"
    if isolation not in ISOLATION_MODES:
        raise ValueError(f"isolation must be one of {', '.join(ISOLATION_MODES)}, not {isolation!r}")
    if isolation == "none":
        if network == "off":
            raise ValueError("without the sandbox (isolation none) the network cannot be turned off; leave out "
                             "--network or use --network on")
        return "none", "on"
    network = network or "off"
    if network not in NETWORK_MODES:
        raise ValueError(f"network must be one of {', '.join(NETWORK_MODES)}, not {network!r}")
    return isolation, network


def make_scope(mixer_dir, cwd, unittest_start=None, top=".", argv=None, junit=None, bind_code=False,
               isolation=None, network=None):
    """The scope of a run. isolation and network are given for actions that run code in the sandbox
    (run-tests, run-checks) and are then always recorded, so they are signed with the approval."""
    scope = {"cwd": rel_cwd(mixer_dir, cwd)}
    if unittest_start:
        scope["runner"] = "unittest"
        scope["unittest"] = {"start": unittest_start, "top": top or "."}
    else:
        if not argv:
            raise ValueError("a command scope needs the exact command (after --)")
        scope["runner"] = "command"
        scope["argv"] = redact_argv(argv)          # for people to read; secrets never stored
        scope["argv_sha256"] = argv_sha256(argv)   # what is matched
        scope["junit"] = junit
    if bind_code:
        scope["code_sha256"] = code_fingerprint(mixer_dir, cwd, junit)[0]
    if isolation is not None or network is not None:
        scope["isolation"], scope["network"] = check_isolation(isolation, network)
    return scope


def describe_scope(scope):
    where = scope.get("cwd")
    if scope.get("runner") == "unittest":
        u = scope["unittest"]
        what = f"the Python unittest suite in {where}/{u['start']} (top folder {u['top']})"
    else:
        what = "the command " + " ".join(scope.get("argv") or []) + f" in {where}" + \
               (f", writing {scope['junit']}" if scope.get("junit") else "")
    if scope.get("code_sha256"):
        what += f"; only while the code is unchanged (fingerprint {scope['code_sha256'][:12]}...)"
    if "isolation" in scope or "network" in scope:
        iso, net = isolation_of(scope)
        what += ("; WITHOUT isolation: the command gets your full access to files (mixer/ and the approval keystore "
                 "included), the network and your environment" if iso == "none" else
                 f"; in the sandbox (writes only in {where} and a private temporary folder, no access to mixer/ or "
                 f"the keystore, network {'ON (host network)' if net == 'on' else 'off'})")
    return what


def _scope_mismatch(approved, requested):
    """Why the requested scope is not the approved one, or None."""
    if not approved:
        return ("the approval has no scope (an older, unscoped record), so it cannot show that it covers this command; "
                "ask the user again and grant it again with approvals.py grant")
    if approved.get("cwd") != requested.get("cwd"):
        return f"it covers the folder '{approved.get('cwd')}', not '{requested.get('cwd')}'"
    if approved.get("runner") != requested.get("runner"):
        return f"it covers a {approved.get('runner')} run, not a {requested.get('runner')} run"
    if requested.get("runner") == "unittest":
        a, r = approved.get("unittest") or {}, requested.get("unittest") or {}
        if (a.get("start"), a.get("top", ".")) != (r.get("start"), r.get("top", ".")):
            return f"it covers unittest discovery in '{a.get('start')}', not '{r.get('start')}'"
    else:
        if approved.get("argv_sha256"):
            if approved["argv_sha256"] != requested.get("argv_sha256"):
                return "it covers a different command"
        elif list(approved.get("argv") or []) != list(requested.get("argv") or []):
            return "it covers a different command"
        if approved.get("junit") != requested.get("junit"):
            return f"it covers results written to '{approved.get('junit')}', not '{requested.get('junit')}'"
    if "isolation" in requested or "network" in requested:
        (a_iso, a_net), (r_iso, r_net) = isolation_of(approved), isolation_of(requested)
        if a_iso != r_iso:
            return (f"it covers isolation '{a_iso}', not '{r_iso}'" + (
                "; running without the sandbox needs an approval that says isolation none" if r_iso == "none" else ""))
        if a_net != r_net:
            return f"it covers network '{a_net}', not '{r_net}'"
    return None


# --- ledger and log ---------------------------------------------------------------

def _project(mixer_dir):
    path = os.path.join(mixer_dir, "project.json")
    if not os.path.exists(path):
        raise ValueError(f"{path} does not exist")
    return path, load_json(path)


def _write_project(path, project):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(project, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def log_path(mixer_dir):
    return os.path.join(mixer_dir, LOG_NAME)


def read_log(mixer_dir):
    path = log_path(mixer_dir)
    rows = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        rows.append({"decision": "unreadable"})
    return rows


def uses_of(mixer_dir, approval_id):
    """How many times the approval was used, from the keystore (the workspace log does not count). None when the
    record is not in project.json or the keystore cannot tell (unsigned record, no keystore)."""
    try:
        _, project = _project(mixer_dir)
    except ValueError:
        return None
    hit = [a for a in project.get("approvals", []) if a.get("id") == approval_id]
    if len(hit) != 1 or not keystore.NONCE.match(str(hit[0].get("nonce") or "")):
        return None
    try:
        store = keystore.open_keystore(project_root(mixer_dir))
        return store.uses(hit[0].get("project_id"), hit[0]["nonce"])
    except keystore.KeystoreError:
        return None


def append_log(mixer_dir, entry):
    entry = dict(entry, at=iso(now_utc()))
    with open(log_path(mixer_dir), "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")


# --- signatures (3.3.1) ------------------------------------------------------------

SIGNATURE_ALG = "HMAC-SHA256"
SIGNATURE_VERSION = 1
# Annotations added after the grant, which do not change what the approval allows (revocation only ever narrows
# it, and the keystore, not these fields, is what decides). Everything else in a record is signed.
UNSIGNED_FIELDS = ("signature", "revoked_at", "revoked_reason")
CONSENT_MODES = ("terminal-confirmed", "agent-recorded")


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def signed_bytes(record):
    """The bytes the signature covers: the record without UNSIGNED_FIELDS, canonical JSON."""
    return _canonical({"feature-mixer-approval": SIGNATURE_VERSION,
                       "record": {k: v for k, v in record.items() if k not in UNSIGNED_FIELDS}})


def sign_record(mixer_dir, project, record, store=None):
    """Bind the record to this project and sign it. Sets project['project_id'] when the project needs one (the
    caller writes project.json). Raises keystore.KeystoreError when the keystore cannot be set up safely."""
    root = project_root(mixer_dir)
    store = store or keystore.open_keystore(root, create=True)
    pid = store.ensure_project(project.get("project_id"), root)
    project["project_id"] = pid
    record.update(nonce=keystore.new_nonce(), project_id=pid, project_path_sha256=keystore.path_sha256(root))
    record.pop("signature", None)
    record["signature"] = {"alg": SIGNATURE_ALG, "version": SIGNATURE_VERSION, "key_id": store.key_id,
                           "mac": store.mac(signed_bytes(record))}
    return record


def _regrant(record):
    if record.get("action") == "approve-plan":
        return "show the plan to the user again and, after their yes, run approvals.py approve-plan"
    return "ask the user again and, after their yes, grant it again with approvals.py grant"


def record_problem(mixer_dir, project, record, store=None):
    """Why this record cannot be trusted as written by approvals.py for this project, or None. Checks the
    signature, the key, the binding to the project id and folder, and revocation in the keystore."""
    aid = record.get("id")
    sig = record.get("signature")
    if not isinstance(sig, dict) or not sig.get("mac"):
        return (f"approval {aid} is not signed: it was recorded before approvals were signed (Feature Mixer 3.3.0 "
                f"or earlier) or written by hand, so nothing shows approvals.py granted it; {_regrant(record)}")
    if sig.get("alg") != SIGNATURE_ALG or sig.get("version") != SIGNATURE_VERSION:
        return f"approval {aid} has a signature this version cannot check ({sig.get('alg')} v{sig.get('version')}); " \
               + _regrant(record)
    root = project_root(mixer_dir)
    try:
        store = store or keystore.open_keystore(root)
    except keystore.KeystoreError as e:
        return f"approval {aid} cannot be checked: {e}; {_regrant(record)}"
    if sig.get("key_id") != store.key_id:
        return (f"approval {aid} was signed with a different key (key {str(sig.get('key_id'))[:16]}, this keystore "
                f"has {store.key_id}): it comes from another machine or keystore, or the keystore was reset; "
                + _regrant(record))
    if not store.mac_ok(signed_bytes(record), sig.get("mac")):
        return (f"approval {aid} was changed after it was granted: its signature does not match its contents, so "
                f"nothing in it can be trusted; {_regrant(record)}")
    # from here on the record's fields are what approvals.py wrote
    if record.get("project_path_sha256") != keystore.path_sha256(root):
        return (f"approval {aid} was granted for a project in another folder (it was copied here, or the project "
                f"moved); {_regrant(record)}")
    if record.get("project_id") != project.get("project_id"):
        return (f"approval {aid} was granted for project {record.get('project_id')}, but this is project "
                f"{project.get('project_id')}; {_regrant(record)}")
    try:
        reg = store.project(record.get("project_id"))
    except keystore.KeystoreError as e:
        return f"approval {aid} cannot be checked: {e}"
    if not reg or reg.get("path_sha256") != keystore.path_sha256(root):
        return (f"approval {aid}: project {record.get('project_id')} is not registered for this folder in the "
                f"keystore; {_regrant(record)}")
    if not keystore.NONCE.match(str(record.get("nonce") or "")):
        return f"approval {aid} has no valid nonce; {_regrant(record)}"
    try:
        rev = store.revocation(record["project_id"], record["nonce"])
    except keystore.KeystoreError as e:
        return f"approval {aid} cannot be checked: {e}"
    if rev:
        return f"approval {aid} was revoked at {rev.get('at')} (recorded in the keystore)"
    return None


# --- the check --------------------------------------------------------------------

class Refused(Exception):
    pass


def authorise(mixer_dir, approval_id, action, scope, cwd=None, by="run_tests.py", record=True,
              counts_as_use=True):
    """Return the approval record if approval_id authorises `action` on exactly `scope`; raise Refused otherwise.
    Every decision is logged (unless record=False, used by `approvals.py check`)."""
    entry = {"by": by, "approval": approval_id, "action": action, "cwd": scope.get("cwd"),
             "runner": scope.get("runner"),
             "command": scope.get("argv"),
             "command_sha256": scope.get("argv_sha256"),
             "unittest": scope.get("unittest"), "counts_as_use": counts_as_use}

    def refuse(reason):
        if record:
            append_log(mixer_dir, dict(entry, decision="refused", reason=reason))
        raise Refused(reason)

    try:
        _, project = _project(mixer_dir)
    except ValueError as e:
        refuse(str(e))
    if not approval_id:
        refuse("no approval given: running code needs an approval id (--approval) for exactly this command")
    ledger = [a for a in project.get("approvals", []) if a.get("id") == approval_id]
    if not ledger:
        refuse(f"approval {approval_id} is not in project.json")
    if len(ledger) > 1:
        refuse(f"approval {approval_id} is listed more than once in project.json")
    a = ledger[0]
    if a.get("action") != action:
        refuse(f"approval {approval_id} is for '{a.get('action')}', not '{action}'")
    if a.get("approved") is not True:
        refuse(f"approval {approval_id} is not approved (approved: {a.get('approved')!r})")
    if a.get("revoked_at"):
        refuse(f"approval {approval_id} was revoked at {a['revoked_at']}")
    why = _scope_mismatch(a.get("scope"), scope)
    if why:
        refuse(f"approval {approval_id} does not cover this run: {why}")
    t = now_utc()
    granted = parse_time(a.get("granted_at"))
    if granted is None:
        refuse(f"approval {approval_id} has no readable granted_at time")
    if granted > t + timedelta(minutes=5):
        refuse(f"approval {approval_id} claims to be granted in the future ({a.get('granted_at')})")
    expires = parse_time(a.get("expires_at"))
    if a.get("expires_at") and expires is None:
        refuse(f"approval {approval_id} has an unreadable expires_at")
    if expires is not None and t >= expires:
        refuse(f"approval {approval_id} expired at {a['expires_at']}")
    # The checks above read fields nobody has vouched for yet; they can only refuse. Nothing is accepted until
    # the signature, the binding and the keystore say the record is what approvals.py granted for this project.
    if not isinstance(a.get("signature"), dict):
        refuse(record_problem(mixer_dir, project, a))  # unsigned: known without opening the keystore
    root = project_root(mixer_dir)
    try:
        store = keystore.open_keystore(root)
    except keystore.KeystoreError as e:
        refuse(f"approval {approval_id} cannot be checked: {e}; {_regrant(a)}")
    why = record_problem(mixer_dir, project, a, store)
    if why:
        refuse(why)
    limit = a.get("max_uses")
    if limit is not None and not (isinstance(limit, int) and limit >= 1):
        refuse(f"approval {approval_id} has an unreadable max_uses ({limit!r})")
    pid, nonce = a["project_id"], a["nonce"]
    try:
        used = store.uses(pid, nonce)
    except (keystore.KeystoreError, OSError) as e:
        refuse(f"approval {approval_id} cannot be checked: {e}")
    if limit is not None and used >= limit:
        refuse(f"approval {approval_id} allowed {limit} run(s) and has been used {used} time(s)")
    want = (a.get("scope") or {}).get("code_sha256")
    if want:
        have = code_fingerprint(mixer_dir, cwd, scope.get("junit"))[0] if cwd else None
        if have != want:
            refuse(f"approval {approval_id} covers the code as it was when approved; the files in "
                   f"{scope.get('cwd')} have changed since (fingerprint {str(have)[:12]}... vs {want[:12]}...)")
    if record and counts_as_use:
        try:
            ok, used = store.consume(pid, nonce, approval_id, limit)  # atomic: two runs cannot share one use
        except (keystore.KeystoreError, OSError) as e:
            refuse(f"approval {approval_id}: the use could not be recorded in the keystore ({e})")
        if not ok:
            refuse(f"approval {approval_id} allowed {limit} run(s) and has been used {used} time(s)")
    if record:
        append_log(mixer_dir, dict(entry, decision="accepted", consent=a.get("consent"), key_id=store.key_id,
                                   reason="signature, binding, scope, action, time and uses match"))
    return a


# --- phase approvals ------------------------------------------------------------------

PHASE_FILES = {
    "selection": ("feature-menu.csv", "merge-plan.json"),
    "compatibility": ("compat/resolutions.json", "compat/aliases.json", "compat/manual-conflicts.json"),
    "architecture": ("design/architecture.json", "design/prd.md", "design/migration-plan.md"),
    "deployment": (),
}


# Fields later phases fill in to record progress, not what the user decided. Excluded from fingerprint
# method 2, so marking a slice done or a feature verified does not look like a change to an approved decision.
PROGRESS_FIELDS = {
    "merge-plan.json": ("unified_features", ("compatibility", "validation")),
    "design/architecture.json": ("slices", ("status",)),
}
# Method 3 (3.2) also leaves out the tests listed per unified feature: implementation fills them in
# (engines/implementation.md), so with method 2 listing a feature's tests looked like a change to the selection.
PROGRESS_FIELDS_V3 = {
    "merge-plan.json": ("unified_features", ("compatibility", "validation", "tests")),
    "design/architecture.json": ("slices", ("status",)),
}
FINGERPRINT_METHOD = 3


def _decision_bytes(rel, raw, method):
    if method < 2 or rel not in PROGRESS_FIELDS:
        return raw
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        return raw
    listing, fields = (PROGRESS_FIELDS_V3 if method >= 3 else PROGRESS_FIELDS)[rel]
    if isinstance(data, dict) and isinstance(data.get(listing), list):
        data[listing] = [{k: v for k, v in item.items() if k not in fields} if isinstance(item, dict) else item
                         for item in data[listing]]
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def phase_fingerprint(mixer_dir, phase, method=FINGERPRINT_METHOD):
    """SHA-256 over what the user approved at a phase: for selection only each row's id and pick, plus the
    merge plan; for the other phases the decision files themselves. Method 2 (2.2.1) leaves out progress
    fields (PROGRESS_FIELDS) and canonicalises JSON; method 3 (3.2) also leaves out each feature's tests;
    methods 1 and 2 are kept so approvals recorded with them still check."""
    h = hashlib.sha256()
    for rel in PHASE_FILES[phase]:
        path = os.path.join(mixer_dir, rel)
        h.update(rel.encode() + b"\0")
        if not os.path.exists(path):
            h.update(b"(absent)")
            continue
        if rel == "feature-menu.csv":
            import csv
            with open(path, newline="", encoding="utf-8-sig") as f:
                for row in csv.DictReader(f):
                    h.update(f"{(row.get('id') or '').strip()}={(row.get('pick') or '').strip().lower()}\n".encode())
        else:
            with open(path, "rb") as f:
                h.update(_decision_bytes(rel, f.read(), method))
    return h.hexdigest()


def approve_phase(mixer_dir, phase, granted_by, note="", request=None):
    """Record the user's yes to a phase. With `request` (3.5.2) only while that request is pending, for this phase,
    and the phase's files are still what it showed."""
    if request:
        require_pending(mixer_dir, request, "phase", phase=phase)
        _claim(mixer_dir, request, f"phase:{phase}")
    path, project = _project(mixer_dir)
    entry = project.setdefault("phases", {}).setdefault(phase, {"status": "in-progress"})
    t = now_utc()
    entry.update(approved=True, date=t.date().isoformat(), approved_at=iso(t), approved_by=granted_by,
                 approved_fingerprint=phase_fingerprint(mixer_dir, phase),
                 approved_fingerprint_method=FINGERPRINT_METHOD)
    if request:
        entry["request"] = request
    else:
        entry.pop("request", None)
    if note:
        entry["note"] = f"{entry['note']} | {note}" if entry.get("note") and note not in entry["note"] else note
    _write_project(path, project)
    append_log(mixer_dir, {"by": "approvals.py", "decision": "phase-approved", "phase": phase,
                           "granted_by": granted_by, "fingerprint": entry["approved_fingerprint"], "request": request})
    return entry


# --- the implementation plan (3.3) ---------------------------------------------------

PLAN_FILE = "implementation-plan.json"
PLAN_PROGRESS_FIELDS = ("status", "done", "patches")


def plan_fingerprint(mixer_dir):
    """SHA-256 of mixer/implementation-plan.json as the user approved it: canonical JSON without the progress
    fields implementation fills in (status, done, patches). None when there is no plan."""
    path = os.path.join(mixer_dir, PLAN_FILE)
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        raw = f.read()
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        return hashlib.sha256(raw).hexdigest()

    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items() if k not in PLAN_PROGRESS_FIELDS}
        if isinstance(x, list):
            return [strip(v) for v in x]
        return x
    canon = json.dumps(strip(data), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return hashlib.sha256(canon).hexdigest()


def plan_required(project):
    """True when changes to the app must go through an approved implementation plan (3.3): every format 6
    workspace, except one migrated from 3.2 after its implementation had started, whose plan step fm.py
    migrate records as not applicable."""
    if project.get("format", 2) < 6:
        return False
    stage = ((project.get("stages") or {}).get("implementation-plan") or {}).get("status")
    return stage != "not-applicable"


def plan_approval_status(project, fingerprint, mixer_dir):
    """(record, None) for the signed, unrevoked approve-plan record of this project that covers this plan
    fingerprint; otherwise (None, why the best candidate was not trusted, or None when there is no candidate)."""
    if not fingerprint:
        return None, None
    ids = [a.get("id") for a in project.get("approvals", [])]
    why, store = None, None
    for a in reversed(project.get("approvals", [])):
        if a.get("action") == "approve-plan" and a.get("approved") is True and not a.get("revoked_at") \
                and a.get("plan_fingerprint") == fingerprint:
            if ids.count(a.get("id")) > 1:
                why = why or f"approval {a.get('id')} is listed more than once in project.json"
                continue
            if store is None and isinstance(a.get("signature"), dict):
                try:
                    store = keystore.open_keystore(project_root(mixer_dir))
                except keystore.KeystoreError as e:
                    why = why or f"approval {a.get('id')} cannot be checked: {e}; {_regrant(a)}"
                    continue
            problem = record_problem(mixer_dir, project, a, store)  # unsigned: reported without the keystore
            if problem is None:
                return a, None
            why = why or problem
    return None, why


def current_plan_approval(project, fingerprint, mixer_dir):
    """The approve-plan record that covers this plan fingerprint and whose signature and binding check, or None
    (revoked, unsigned, edited or copied ones never count)."""
    return plan_approval_status(project, fingerprint, mixer_dir)[0]


def approve_plan(mixer_dir, granted_by, note="", consent="agent-recorded", request=None):
    """Record the user's yes to the implementation plan as it is now. A later change to the plan needs a new yes.
    With `request` (3.5.2) only while that request is pending and the plan is still the one it showed."""
    if consent not in CONSENT_MODES:
        raise ValueError(f"consent must be one of {', '.join(CONSENT_MODES)}")
    if request:
        require_pending(mixer_dir, request, "plan")
    fp = plan_fingerprint(mixer_dir)
    if fp is None:
        raise ValueError(f"no {PLAN_FILE} in {mixer_dir}")
    import fm  # the plan checks live with the commands
    problems = fm.plan_problems(mixer_dir)
    if problems:
        raise ValueError("the plan has problems; fix them before asking for approval: " + "; ".join(problems[:5]))
    path, project = _project(mixer_dir)
    existing = current_plan_approval(project, fp, mixer_dir)
    if existing:
        raise ValueError(f"this plan is already approved ({existing['id']})")
    ids = [a.get("id", "") for a in project.get("approvals", [])]
    numbers = [int(i[1:]) for i in ids if re.fullmatch(r"A\d+", i)]
    aid = "A%02d" % (max(numbers + [0]) + 1)
    t = now_utc()
    flag = "--confirm-on-terminal" if consent == "terminal-confirmed" else "--user-confirmed"
    record = {"id": aid, "action": "approve-plan", "target": f"implementation plan {fp[:12]}", "approved": True,
              "by": granted_by, "date": t.date().isoformat(), "granted_at": iso(t), "plan_fingerprint": fp,
              "granted_via": f"approvals.py approve-plan {flag}", "consent": consent}
    if note:
        record["note"] = note
    if request:
        req = require_pending(mixer_dir, request, "plan")
        _claim(mixer_dir, request, aid)
        record.update(request=request, request_nonce=req["nonce"], request_fingerprint=req["fingerprint"])
    sign_record(mixer_dir, project, record)
    project.setdefault("approvals", []).append(record)
    _write_project(path, project)
    append_log(mixer_dir, {"by": "approvals.py", "approval": aid, "action": "approve-plan", "decision": "granted",
                           "granted_by": granted_by, "fingerprint": fp, "consent": consent,
                           "key_id": record["signature"]["key_id"], "request": request})
    return record


# --- approval requests (3.5.2) --------------------------------------------------------
#
# A request is the record of what was shown to the user for approval: the exact operation (a phase, the plan, or an
# action with its exact scope, expiry and use limit), a fingerprint of it as shown, and when the request stops being
# answerable. `request`, `request-plan` and `request-phase` write it (signed, like approvals, but in a separate
# signature domain, so a request can never pass as an approval). `grant`, `approve-plan` and `approve-phase` with
# --request grant exactly that request, and only while it is pending: not answered, not rejected or superseded, not
# expired, and still describing the operation as it is now (the plan, the phase's files, the patch or the code have
# not changed since). The approval they record names the request (signed). Without --request they work as before.
#
# What a request is not: consent. It shows what was presented, not that anyone said yes.
#
# Lifecycle (3.5.3): whether a request is pending, recorded, rejected or superseded is decided only by its lifecycle
# record in the keystore (keystore.open_request / close_request), never by anything in project.json. The record is
# created when the request is, keyed by the request's signed nonce, bound to a hash of its signed bytes, and closed
# at most once. A request with no lifecycle record (deleted, or written before 3.5.3) is refused: it cannot be shown
# to be pending, so a new request is needed.

REQUEST_DOMAIN = "feature-mixer-approval-request"
# Not signed, and since 3.5.3 not read either: 3.5.2 wrote lifecycle notes here (excluded from its signatures, so
# they stay excluded to verify those records). Nothing decides from them.
REQUEST_MUTABLE = ("signature", "status", "closed_at", "closed_reason")
DEFAULT_REQUEST_VALIDITY = timedelta(hours=24)
REQUEST_ID = re.compile(r"^R\d{2,}$")
PHASE_STAGE = {"selection": "feature-selection", "compatibility": "compatibility-analysis",
               "architecture": "architecture-design", "deployment": None}


def request_signed_bytes(req):
    return _canonical({REQUEST_DOMAIN: SIGNATURE_VERSION,
                       "record": {k: v for k, v in req.items() if k not in REQUEST_MUTABLE}})


def _sign_request(mixer_dir, project, req, store=None):
    root = project_root(mixer_dir)
    store = store or keystore.open_keystore(root, create=True)
    pid = store.ensure_project(project.get("project_id"), root)
    project["project_id"] = pid
    req.update(nonce=keystore.new_nonce(), project_id=pid, project_path_sha256=keystore.path_sha256(root))
    req.pop("signature", None)
    req["signature"] = {"alg": SIGNATURE_ALG, "version": SIGNATURE_VERSION, "key_id": store.key_id,
                        "mac": store.mac(request_signed_bytes(req))}
    return req


def request_problem(mixer_dir, project, req, store=None):
    """Why this request cannot be trusted as written by approvals.py for this project, or None."""
    rid = req.get("id")
    sig = req.get("signature")
    if not isinstance(sig, dict) or not sig.get("mac"):
        return f"request {rid} is not signed, so nothing shows approvals.py recorded it"
    if sig.get("alg") != SIGNATURE_ALG or sig.get("version") != SIGNATURE_VERSION:
        return f"request {rid} has a signature this version cannot check"
    root = project_root(mixer_dir)
    try:
        store = store or keystore.open_keystore(root)
    except keystore.KeystoreError as e:
        return f"request {rid} cannot be checked: {e}"
    if sig.get("key_id") != store.key_id:
        return f"request {rid} was signed with a different key"
    if not store.mac_ok(request_signed_bytes(req), sig.get("mac")):
        return f"request {rid} was changed after it was recorded (its signature does not match)"
    if req.get("project_path_sha256") != keystore.path_sha256(root) or req.get("project_id") != project.get("project_id"):
        return f"request {rid} was recorded for another project or folder"
    return None


def _fp(obj):
    return hashlib.sha256(_canonical(obj)).hexdigest()


def action_fingerprint(action, scope):
    return _fp({"action": action, "scope": scope})


def current_operation(mixer_dir, req):
    """(fingerprint of the requested operation as it is now, why it cannot be computed or None)."""
    kind = req.get("kind")
    if kind == "phase":
        return phase_fingerprint(mixer_dir, req.get("phase")), None
    if kind == "plan":
        fp = plan_fingerprint(mixer_dir)
        return fp, (None if fp else f"there is no {PLAN_FILE} any more")
    scope = dict(req.get("scope") or {})
    action = req.get("action")
    argv = scope.get("argv") or []
    if action == "apply-patch" and len(argv) >= 3 and argv[0] == "patches.py":
        try:
            import patches
            plan = patches.load_plan(mixer_dir, argv[2])
            now_scope = patches._scope(mixer_dir, plan, argv[1])
        except Exception as e:  # noqa: BLE001  (any failure means it cannot be shown to be the same patch)
            return None, f"the change plan {argv[2]} cannot be read ({e})"
        for k in ("cwd", "argv", "argv_sha256"):
            scope[k] = now_scope.get(k)
    if scope.get("code_sha256"):
        cwd = os.path.join(project_root(mixer_dir), scope.get("cwd") or ".")
        scope["code_sha256"] = code_fingerprint(mixer_dir, cwd, scope.get("junit"))[0] if os.path.isdir(cwd) else None
    return action_fingerprint(action, scope), None


def _approval_status(mixer_dir, project, a, store):
    """active | revoked | expired | used-up | invalid, for a recorded approval."""
    why = record_problem(mixer_dir, project, a, store)
    if why:
        return ("revoked" if "revoked" in why else "invalid"), why
    exp = parse_time(a.get("expires_at"))
    if exp is not None and now_utc() >= exp:
        return "expired", f"approval {a.get('id')} expired at {a.get('expires_at')}"
    if a.get("max_uses") is not None:
        try:
            used = store.uses(a["project_id"], a["nonce"])
        except (keystore.KeystoreError, OSError) as e:
            return "invalid", str(e)
        if used >= a["max_uses"]:
            return "used-up", f"approval {a.get('id')} allowed {a['max_uses']} use(s) and has been used {used} time(s)"
    return "active", None


def _request_digest(req):
    return hashlib.sha256(request_signed_bytes(req)).hexdigest()


def _slot(req):
    return f"{req.get('kind')}:{req.get('phase') or ''}" if req.get("kind") in ("plan", "phase") else None


def request_state(mixer_dir, rid, project=None):
    """The state of request `rid`, from its signature and its lifecycle record in the keystore:
       unknown       no such request
       invalid       unsigned, edited, copied, listed twice, or in conflict with its lifecycle record
       unverifiable  no lifecycle record in the keystore (removed, or recorded before 3.5.3): refused
       recorded      the keystore says it was granted (approval, approval_state: active | revoked | expired |
                     used-up | changed | missing)
       rejected      the keystore says the user said no
       superseded    the keystore says a newer request for the same plan or phase replaced it
       expired       still pending, but past the validity it was recorded with
       changed       still pending, but the operation is no longer what it showed
       pending       it can be answered now
    Nothing in project.json besides the signed request decides any of this."""
    if project is None:
        _, project = _project(mixer_dir)
    reqs = project.get("approval_requests", [])
    hits = [r for r in reqs if r.get("id") == rid]
    out = {"id": rid, "state": "unknown", "why": f"there is no approval request {rid}", "request": None}
    if not hits:
        return out
    req = hits[0]
    out["request"] = req
    if len(hits) > 1:
        return dict(out, state="invalid", why=f"request {rid} is listed more than once")
    if sum(1 for r in reqs if r.get("nonce") and r.get("nonce") == req.get("nonce")) > 1:
        return dict(out, state="invalid", why=f"request {rid} shares its nonce with another record (a copy)")
    try:
        store = keystore.open_keystore(project_root(mixer_dir))
    except keystore.KeystoreError as e:
        return dict(out, state="invalid", why=f"request {rid} cannot be checked: {e}")
    why = request_problem(mixer_dir, project, req, store)
    if why:
        return dict(out, state="invalid", why=why)
    try:
        lc, latest = store.request_lifecycle(project.get("project_id"), req.get("nonce"))
    except keystore.KeystoreError as e:
        return dict(out, state="invalid", why=f"the lifecycle of request {rid} cannot be read: {e}")
    if lc is None:
        return dict(out, state="unverifiable", why=f"request {rid} has no lifecycle record in the keystore (it was "
                                                   "removed, or recorded before 3.5.3), so it cannot be shown to be "
                                                   "pending; present the operation again as a new request")
    if lc.get("id") != rid or lc.get("sha256") != _request_digest(req) or lc.get("slot") != _slot(req):
        return dict(out, state="invalid", why=f"request {rid} does not match its lifecycle record in the keystore")
    out["lifecycle"] = lc.get("events", [])
    state = lc.get("state")
    if state == "recorded":
        aid = lc.get("approval")
        if req.get("kind") == "phase":
            entry = (project.get("phases") or {}).get(req.get("phase")) or {}
            if entry.get("approved") is not True or entry.get("request") != rid:
                ap = "missing"
            else:
                ap = "active" if phase_fingerprint(mixer_dir, req["phase"]) == entry.get("approved_fingerprint") else "changed"
            return dict(out, state="recorded", why=f"recorded as the {req.get('phase')} approval", approval=aid,
                        approval_state=ap)
        rec = [a for a in project.get("approvals", []) if a.get("id") == aid and a.get("request") == rid]
        if len(rec) != 1:
            return dict(out, state="recorded", why=f"recorded as approval {aid}, which is no longer in project.json",
                        approval=aid, approval_state="missing")
        ap, why2 = _approval_status(mixer_dir, project, rec[0], store)
        return dict(out, state="recorded", why=f"recorded as approval {aid}" + (f"; {why2}" if why2 else ""),
                    approval=aid, approval_state=ap)
    if state in ("rejected", "superseded"):
        last = (lc.get("events") or [{}])[-1]
        detail = last.get("reason") or (f"replaced by {last['by']}" if last.get("by") else "")
        return dict(out, state=state, why=f"request {rid} was {state}" + (f": {detail}" if detail else ""))
    if state != "pending":
        return dict(out, state="invalid", why=f"request {rid} has an unknown lifecycle state '{state}'")
    if _slot(req) and latest != req.get("nonce"):
        return dict(out, state="superseded", why=f"request {rid} is not the newest request for its {req.get('kind')}")
    until = [t for t in (parse_time(req.get("valid_until")), parse_time(lc.get("valid_until"))) if t is not None]
    if len(until) < 2 or now_utc() >= min(until):
        return dict(out, state="expired", why=f"request {rid} was not answered before {req.get('valid_until')}")
    fp, why = current_operation(mixer_dir, req)
    if why or fp != req.get("fingerprint"):
        return dict(out, state="changed", why=why or f"what request {rid} showed has changed since (fingerprint "
                                                      f"{str(fp)[:12]}... now, {str(req.get('fingerprint'))[:12]}... shown)")
    return dict(out, state="pending", why=None)


def pending_requests(mixer_dir, project=None):
    if project is None:
        _, project = _project(mixer_dir)
    return [s for s in (request_state(mixer_dir, r.get("id"), project) for r in project.get("approval_requests", []))
            if s["state"] == "pending"]


def describe_request(req):
    if req.get("kind") == "phase":
        return f"approve the {req.get('phase')} decisions as they are now (fingerprint {str(req.get('fingerprint'))[:12]}...)"
    if req.get("kind") == "plan":
        return f"approve the implementation plan as it is now (fingerprint {str(req.get('fingerprint'))[:12]}...)"
    limits = f"; expires {req.get('expires_in') or '8h'} after the yes" + (
        f", {req['max_uses']} use(s)" if req.get("max_uses") else "")
    return f"allow '{req.get('action')}': {describe_scope(req.get('scope') or {})}{limits}"


def record_request(mixer_dir, kind, action=None, scope=None, phase=None, expires_in=None, max_uses=None,
                   valid_for=None):
    """Record what is about to be shown to the user for approval; returns the signed request."""
    if kind not in ("phase", "plan", "action"):
        raise ValueError("kind must be phase, plan or action")
    path, project = _project(mixer_dir)
    if kind == "phase":
        if phase not in PHASE_FILES:
            raise ValueError(f"unknown phase {phase!r}")
        fp, action = phase_fingerprint(mixer_dir, phase), "approve-phase"
    elif kind == "plan":
        fp, action = plan_fingerprint(mixer_dir), "approve-plan"
        if fp is None:
            raise ValueError(f"no {PLAN_FILE} in {mixer_dir}")
        import fm
        problems = fm.plan_problems(mixer_dir)
        if problems:
            raise ValueError("the plan has problems; fix them before asking for approval: " + "; ".join(problems[:5]))
    else:
        if action not in APPROVAL_ACTIONS or action == "approve-plan":
            raise ValueError(f"unknown action {action!r}")
        if not scope:
            raise ValueError("an action request needs its exact scope")
        if expires_in:
            parse_duration(expires_in)
        if max_uses is not None and max_uses < 1:
            raise ValueError("max_uses must be 1 or more")
        fp = action_fingerprint(action, scope)
    t = now_utc()
    root = project_root(mixer_dir)
    store = keystore.open_keystore(root, create=True)
    project["project_id"] = store.ensure_project(project.get("project_id"), root)
    numbers = [int(r["id"][1:]) for r in project.get("approval_requests", []) if REQUEST_ID.match(str(r.get("id")))]
    rid = "R%02d" % store.next_request_number(project["project_id"], max(numbers + [0]))  # never reused
    req = {"id": rid, "kind": kind, "action": action, "fingerprint": fp, "requested_at": iso(t),
           "valid_until": iso(t + (parse_duration(valid_for) if valid_for else DEFAULT_REQUEST_VALIDITY))}
    if kind == "phase":
        req.update(phase=phase, stage=PHASE_STAGE.get(phase))
    elif kind == "plan":
        req["stage"] = "implementation-plan"
    else:
        req.update(scope=scope, expires_in=expires_in or "8h")
        if max_uses is not None:
            req["max_uses"] = max_uses
    req["operation"] = describe_request(req)
    _sign_request(mixer_dir, project, req, store)
    # the keystore opens it, and supersedes every pending request for the same plan or phase, in one step
    superseded = store.open_request(project["project_id"], req["nonce"], rid, _request_digest(req), _slot(req),
                                    req["valid_until"])
    project.setdefault("approval_requests", []).append(req)
    _write_project(path, project)
    append_log(mixer_dir, {"by": "approvals.py", "request": rid, "decision": "requested", "kind": kind,
                           "action": action, "fingerprint": fp, "superseded": superseded})
    return req


def require_pending(mixer_dir, rid, kind, action=None, phase=None):
    """The request, when it can be granted now as `kind` (and `action` / `phase`); raises ValueError otherwise."""
    st = request_state(mixer_dir, rid)
    if st["state"] != "pending":
        raise ValueError(f"request {rid} cannot be granted: it is {st['state']} ({st['why']})")
    req = st["request"]
    if req.get("kind") != kind:
        raise ValueError(f"request {rid} is a {req.get('kind')} request, not a {kind} request")
    if action and req.get("action") != action:
        raise ValueError(f"request {rid} is for '{req.get('action')}', not '{action}'")
    if phase and req.get("phase") != phase:
        raise ValueError(f"request {rid} is for the {req.get('phase')} phase, not {phase}")
    return req


def _close(mixer_dir, rid, state, reason="", approval=None):
    """Close a pending request in the keystore (pending -> recorded | rejected), atomically. Raises ValueError when
    it is not pending there (already closed, superseded, no lifecycle record)."""
    _, project = _project(mixer_dir)
    hits = [r for r in project.get("approval_requests", []) if r.get("id") == rid]
    if len(hits) != 1:
        raise ValueError(f"there is no single approval request {rid}")
    req = hits[0]
    store = keystore.open_keystore(project_root(mixer_dir))
    why = request_problem(mixer_dir, project, req, store)
    if why:
        raise ValueError(why)
    try:
        ok, had = store.close_request(project.get("project_id"), req.get("nonce"), state, reason, approval)
    except keystore.KeystoreError as e:
        raise ValueError(f"request {rid} cannot be closed: {e}") from None
    if not ok:
        raise ValueError(f"request {rid} is already {had}; a closed request never changes")
    append_log(mixer_dir, {"by": "approvals.py", "request": rid, "decision": state, "reason": reason,
                           "approval": approval})
    return req


def close_request(mixer_dir, rid, status, reason=""):
    """The user's no to a request (status "rejected"). Only a pending request can be rejected."""
    if status != "rejected":
        raise ValueError("only a rejection is recorded this way")
    st = request_state(mixer_dir, rid)
    if st["state"] not in ("pending", "changed", "expired"):
        raise ValueError(f"request {rid} cannot be rejected: it is {st['state']} ({st['why']})")
    return _close(mixer_dir, rid, "rejected", reason)


def _claim(mixer_dir, rid, approval_id):
    """Mark the request recorded in the keystore before the approval is written: two grants of one request cannot
    both succeed, and a request rejected in the meantime is refused. If writing the approval then fails, the request
    stays closed and a new one is needed (fail closed)."""
    _close(mixer_dir, rid, "recorded", approval=approval_id)


# --- consent on the terminal (3.3.1) ---------------------------------------------------

def confirm_on_terminal(summary):
    """Show `summary` on the controlling terminal and read the answer from it. True only when someone types
    'yes' there; False for any other answer; None when this process has no terminal (then nothing is granted).
    This shows that someone at that terminal typed yes, not that it was a person."""
    try:
        if sys.platform == "win32":
            tin, tout = open("CONIN$", "r", encoding="utf-8"), open("CONOUT$", "w", encoding="utf-8")
        else:
            tin, tout = open("/dev/tty", "r", encoding="utf-8"), open("/dev/tty", "w", encoding="utf-8")
    except OSError:
        return None
    try:
        tout.write(f"\nFeature Mixer approval request\n  {summary}\nType yes to approve, anything else to refuse: ")
        tout.flush()
        answer = tin.readline()
    except OSError:
        return None
    finally:
        tin.close()
        tout.close()
    return answer.strip().lower() == "yes"


def _consent_from(args, summary):
    """('terminal-confirmed' | 'agent-recorded', None) or (None, why nothing may be granted)."""
    if getattr(args, "confirm_on_terminal", False):
        answer = confirm_on_terminal(summary)
        if answer is None:
            return None, ("refused: --confirm-on-terminal needs an interactive terminal and this process has none; "
                          "nothing was granted. Run the command yourself in a terminal, or let Claude record your "
                          "yes with --user-confirmed")
        if not answer:
            return None, "refused: the answer on the terminal was not 'yes'; nothing was granted"
        return "terminal-confirmed", None
    if not args.user_confirmed:
        return None, None
    return "agent-recorded", None


# --- CLI ----------------------------------------------------------------------------

def _scope_args(p):
    p.add_argument("--mixer", required=True)
    p.add_argument("--action", default="run-tests", choices=APPROVAL_ACTIONS)
    p.add_argument("--cwd", help="folder the command runs in (grant --request: taken from the request)")
    p.add_argument("--unittest", metavar="START_DIR")
    p.add_argument("--top", default=".")
    p.add_argument("--junit", help="JUnit XML file the command writes (relative to --cwd)")
    p.add_argument("--command-json", help="the exact command as a JSON list (alternative to -- CMD...)")
    p.add_argument("--isolation", choices=ISOLATION_MODES,
                   help="run-tests and run-checks: sandbox (default) or none (full access; only if the user agreed "
                        "to run without isolation)")
    p.add_argument("--network", choices=NETWORK_MODES,
                   help="run-tests and run-checks: off (default in the sandbox) or on")


def _scope_from(args, command):
    if not args.cwd:
        raise ValueError("give --cwd (the folder the command runs in)")
    if args.command_json:
        command = json.loads(args.command_json)
        if not isinstance(command, list) or not all(isinstance(x, str) for x in command):
            raise ValueError("--command-json must be a JSON list of strings")
    if not os.path.isdir(args.cwd):
        raise ValueError(f"--cwd is not a folder: {args.cwd}")
    if not args.unittest and not command:
        raise ValueError("give --unittest START_DIR, or the exact command after --")
    iso = {}
    if args.action in ISOLATED_ACTIONS:
        iso = {"isolation": args.isolation or "sandbox", "network": args.network}
    elif args.isolation or args.network:
        raise ValueError(f"--isolation and --network apply to {' and '.join(ISOLATED_ACTIONS)}, not {args.action}")
    return make_scope(args.mixer, args.cwd, args.unittest, args.top, command, args.junit,
                      getattr(args, "bind_code", False), **iso)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    command = []
    if "--" in argv:
        i = argv.index("--")
        argv, command = argv[:i], argv[i + 1:]
    parser = argparse.ArgumentParser(description="Request, grant, check, list and revoke scoped approvals.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("request", "grant", "check"):
        p = sub.add_parser(name)
        _scope_args(p)
        if name == "grant":
            p.add_argument("--granted-by", required=True, help="who said yes (the user's name)")
            p.add_argument("--user-confirmed", action="store_true",
                           help="pass only after the user has said yes to this exact scope (consent: agent-recorded)")
            p.add_argument("--confirm-on-terminal", action="store_true",
                           help="ask on the controlling terminal; grant only if 'yes' is typed there "
                                "(consent: terminal-confirmed)")
            p.add_argument("--expires-in", default="8h", help="30m, 8h, 2d (default 8h)")
            p.add_argument("--uses", type=int, help="number of runs it covers (default: unlimited until expiry)")
            p.add_argument("--bind-code", action="store_true", help="stop working once the code changes")
            p.add_argument("--note", default="")
            p.add_argument("--id", help="approval id to use (default: the next A0n)")
        if name == "check":
            p.add_argument("--approval", required=True)
        if name == "request":
            p.add_argument("--expires-in", help="the expiry the approval will have after the yes (shown; default 8h)")
            p.add_argument("--uses", type=int, help="the number of runs it will cover (shown)")
            p.add_argument("--valid-for", default="24h", help="how long the request can be answered (default 24h)")
            p.add_argument("--no-record", action="store_true", help="only print it; record no request")
        if name == "grant":
            p.add_argument("--request", help="grant exactly this recorded request (3.5.2): its scope, expiry and uses")
    p = sub.add_parser("approve-phase", help="record the user's yes to a phase, with a fingerprint of what they saw")
    p.add_argument("--mixer", required=True)
    p.add_argument("--phase", required=True, choices=sorted(PHASE_FILES))
    p.add_argument("--granted-by", required=True)
    p.add_argument("--user-confirmed", action="store_true")
    p.add_argument("--note", default="")
    p.add_argument("--request", help="only while this recorded request is pending (3.5.2)")
    p = sub.add_parser("approve-plan", help="record the user's yes to mixer/implementation-plan.json as it is now")
    p.add_argument("--mixer", required=True)
    p.add_argument("--granted-by", required=True)
    p.add_argument("--user-confirmed", action="store_true")
    p.add_argument("--confirm-on-terminal", action="store_true")
    p.add_argument("--note", default="")
    p.add_argument("--request", help="only while this recorded request is pending (3.5.2)")
    p = sub.add_parser("request-plan", help="record that the plan, as it is now, is being shown for approval")
    p.add_argument("--mixer", required=True)
    p.add_argument("--valid-for", default="24h")
    p = sub.add_parser("request-phase", help="record that a phase's decisions are being shown for approval")
    p.add_argument("--mixer", required=True)
    p.add_argument("--phase", required=True, choices=sorted(PHASE_FILES))
    p.add_argument("--valid-for", default="24h")
    p = sub.add_parser("reject", help="record the user's no to a request")
    p.add_argument("--mixer", required=True)
    p.add_argument("--request", required=True)
    p.add_argument("--reason", default="")
    p = sub.add_parser("requests", help="every approval request and its state")
    p.add_argument("--mixer", required=True)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("list")
    p.add_argument("--mixer", required=True)
    p = sub.add_parser("revoke")
    p.add_argument("--mixer", required=True)
    p.add_argument("--approval", required=True)
    p.add_argument("--reason", default="")
    args = parser.parse_args(argv)

    try:
        req = None
        if args.cmd == "grant" and args.request:
            req = require_pending(args.mixer, args.request, "action", action=args.action if "--action" in argv else None)
            if args.cwd or command or args.unittest or args.command_json:  # the same scope given again must match
                given = _scope_from(argparse.Namespace(**dict(vars(args), action=req["action"])), command)
                if action_fingerprint(req["action"], given) != req["fingerprint"]:
                    raise ValueError(f"the scope given differs from what request {args.request} showed; grant the "
                                     f"request as shown (--request {args.request} without a scope) or request again")
            args.action, scope = req["action"], dict(req["scope"])
            for opt, val, want in (("--expires-in", args.expires_in, req.get("expires_in") or "8h"),
                                   ("--uses", args.uses, req.get("max_uses"))):
                if opt in argv and val != want:
                    raise ValueError(f"{opt} {val} differs from what request {args.request} showed ({want})")
            args.expires_in, args.uses = req.get("expires_in") or "8h", req.get("max_uses")
        elif args.cmd in ("request", "grant", "check"):
            scope = _scope_from(args, command)
        if args.cmd == "request":
            print(f"Approval needed for action '{args.action}': {describe_scope(scope)}.")
            if args.no_record:
                print("Ask the user for a clear yes to exactly this, then run the same command with 'grant'.")
            else:
                req = record_request(args.mixer, "action", args.action, scope, expires_in=args.expires_in,
                                     max_uses=args.uses, valid_for=args.valid_for)
                print(f"recorded request {req['id']} (answerable until {req['valid_until']}): {req['operation']}.")
                print(f"Ask the user for a clear yes to exactly this. After it: python3 approvals.py grant --mixer "
                      f"{args.mixer} --request {req['id']} --granted-by \"<the user's name>\" --user-confirmed")
            print(json.dumps({"action": args.action, "scope": scope, "request": req["id"] if req else None}, indent=2))
            return 0
        if args.cmd in ("request-plan", "request-phase"):
            req = record_request(args.mixer, "plan" if args.cmd == "request-plan" else "phase",
                                 phase=getattr(args, "phase", None), valid_for=args.valid_for)
            how = (f"approve-plan --mixer {args.mixer}" if req["kind"] == "plan" else
                   f"approve-phase --mixer {args.mixer} --phase {req['phase']}")
            print(f"recorded request {req['id']} (answerable until {req['valid_until']}): {req['operation']}.")
            print(f"Show it to the user. After a clear yes: python3 approvals.py {how} --request {req['id']} "
                  f"--granted-by \"<the user's name>\" --user-confirmed")
            return 0
        if args.cmd == "reject":
            close_request(args.mixer, args.request, "rejected", args.reason)
            print(f"request {args.request} rejected; nothing was approved")
            return 0
        if args.cmd == "requests":
            _, project = _project(args.mixer)
            rows = [request_state(args.mixer, r.get("id"), project) for r in project.get("approval_requests", [])]
            if args.json:
                print(json.dumps([{k: v for k, v in x.items() if k != "request"} for x in rows], indent=1))
            for x in ([] if args.json else rows):
                r = x["request"] or {}
                print(f"{x['id']} {x['state']:10} {r.get('operation', '')}" + (f" [{x['why']}]" if x.get("why") else "")
                      + (f" [approval {x.get('approval')}: {x.get('approval_state')}]" if x.get("approval") else ""))
            return 0
        if args.cmd == "grant":
            if not args.user_confirmed and not args.confirm_on_terminal:
                print("refused: pass --user-confirmed only after the user has said yes to this exact scope "
                      "(or --confirm-on-terminal to ask on the terminal)")
                return 1
            if args.uses is not None and args.uses < 1:
                raise ValueError("--uses must be 1 or more")
            duration = parse_duration(args.expires_in)
            path, project = _project(args.mixer)
            ids = [a.get("id", "") for a in project.get("approvals", [])]
            numbers = [int(i[1:]) for i in ids if re.fullmatch(r"A\d+", i)]
            aid = args.id or "A%02d" % (max(numbers + [0]) + 1)
            if aid in ids:
                raise ValueError(f"approval {aid} already exists")
            # set the keystore up before asking, so a yes is never asked for something that cannot be recorded
            store = keystore.open_keystore(project_root(args.mixer), create=True)
            consent, why = _consent_from(args, f"Allow '{args.action}': {describe_scope(scope)}; expires in "
                                               f"{args.expires_in}" + (f", {args.uses} use(s)" if args.uses else ""))
            if consent is None:
                print(why)
                return 1
            t = now_utc()
            flag = "--confirm-on-terminal" if consent == "terminal-confirmed" else "--user-confirmed"
            record = {"id": aid, "action": args.action, "target": describe_scope(scope), "approved": True,
                      "by": args.granted_by, "date": t.date().isoformat(), "granted_at": iso(t),
                      "expires_at": iso(t + duration), "scope": scope,
                      "granted_via": f"approvals.py grant {flag}", "consent": consent}
            if req:
                record.update(request=req["id"], request_nonce=req["nonce"], request_fingerprint=req["fingerprint"])
                require_pending(args.mixer, req["id"], "action")  # again: the terminal prompt may have waited
                _claim(args.mixer, req["id"], aid)
            if args.uses is not None:
                record["max_uses"] = args.uses
            if args.note:
                record["note"] = args.note
            path, project = _project(args.mixer)  # read again: the terminal prompt may have waited a while
            if aid in [a.get("id", "") for a in project.get("approvals", [])]:
                raise ValueError(f"approval {aid} already exists")
            sign_record(args.mixer, project, record, store)
            project.setdefault("approvals", []).append(record)
            _write_project(path, project)
            append_log(args.mixer, {"by": "approvals.py", "approval": aid, "action": args.action,
                                    "decision": "granted", "granted_by": args.granted_by, "consent": consent,
                                    "key_id": store.key_id, "scope": scope, "expires_at": record["expires_at"],
                                    "max_uses": args.uses})
            print(f"granted {aid}: {record['target']} (expires {record['expires_at']}"
                  + (f", {args.uses} use(s)" if args.uses else "") + f"; consent {consent}, signed"
                  + (f"; request {req['id']}" if req else "") + ")")
            return 0
        if args.cmd == "check":
            try:
                authorise(args.mixer, args.approval, args.action, scope, cwd=args.cwd, record=False)
            except Refused as e:
                print(f"refused: {e}")
                return 1
            print(f"{args.approval} authorises this run")
            return 0
        if args.cmd == "approve-phase":
            if not args.user_confirmed:
                print("refused: pass --user-confirmed only after the user has approved this phase")
                return 1
            rec = approve_phase(args.mixer, args.phase, args.granted_by, args.note, request=args.request)
            print(f"phase {args.phase} approved by {args.granted_by} (fingerprint {rec['approved_fingerprint'][:12]}..."
                  + (f"; request {args.request}" if args.request else "") + ")")
            return 0
        if args.cmd == "approve-plan":
            if not args.user_confirmed and not args.confirm_on_terminal:
                print("refused: pass --user-confirmed only after the user has approved this plan "
                      "(or --confirm-on-terminal to ask on the terminal)")
                return 1
            keystore.open_keystore(project_root(args.mixer), create=True)
            fp = plan_fingerprint(args.mixer)
            consent, why = _consent_from(args, f"Approve the implementation plan {args.mixer}/{PLAN_FILE} "
                                               f"(fingerprint {str(fp)[:12]}...)")
            if consent is None:
                print(why)
                return 1
            rec = approve_plan(args.mixer, args.granted_by, args.note, consent=consent, request=args.request)
            print(f"implementation plan approved by {args.granted_by}: {rec['id']} (fingerprint "
                  f"{rec['plan_fingerprint'][:12]}...; consent {consent}, signed"
                  + (f"; request {args.request}" if args.request else "") + ")")
            return 0
        path, project = _project(args.mixer)
        if args.cmd == "list":
            try:
                store = keystore.open_keystore(project_root(args.mixer))
                store_error = None
            except keystore.KeystoreError as e:
                store, store_error = None, str(e)
            for a in project.get("approvals", []):
                state = "revoked" if a.get("revoked_at") else "approved" if a.get("approved") else "not approved"
                extra = ""
                if a.get("scope") is None and a.get("action") in CODE_ACTIONS:
                    extra = " [unscoped: refused by run_tests.py]"
                if not isinstance(a.get("signature"), dict):
                    extra += " [unsigned: refused; grant it again]"
                elif store is None:
                    extra += f" [cannot check: {store_error}]"
                else:
                    problem = record_problem(args.mixer, project, a, store)
                    extra += f" [signed, {a.get('consent')}]" if problem is None else f" [refused: {problem}]"
                if a.get("max_uses") is not None:
                    used = uses_of(args.mixer, a["id"])
                    extra += f" [{'?' if used is None else used} of {a['max_uses']} use(s)]"
                print(f"{a.get('id')} {a.get('action')} {state} until {a.get('expires_at', 'no expiry')}: "
                      f"{a.get('target')}{extra}")
            return 0
        if args.cmd == "revoke":
            hit = [a for a in project.get("approvals", []) if a.get("id") == args.approval]
            if not hit:
                raise ValueError(f"approval {args.approval} is not in project.json")
            note = ""
            for rec in hit:
                if keystore.NONCE.match(str(rec.get("nonce") or "")) and \
                        keystore.PROJECT_ID.match(str(rec.get("project_id") or "")):
                    try:  # the keystore copy is what authorise() reads; the workspace field is for people
                        keystore.open_keystore(project_root(args.mixer)).revoke(
                            rec["project_id"], rec["nonce"], args.approval, args.reason)
                    except keystore.KeystoreError as e:
                        note = (f" (not recorded in the keystore: {e}; the approval cannot be used while the keystore "
                                "is in that state either)")
                else:
                    note = " (an unsigned record: it was already refused)"
                rec["revoked_at"] = iso(now_utc())
                if args.reason:
                    rec["revoked_reason"] = args.reason
            _write_project(path, project)
            append_log(args.mixer, {"by": "approvals.py", "approval": args.approval, "decision": "revoked",
                                    "reason": args.reason})
            print(f"revoked {args.approval}{note}")
            return 0
    except (ValueError, OSError) as e:
        print(f"error: {e}")
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())

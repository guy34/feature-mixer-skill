"""The approval keystore: the key that signs approvals, and their use counts and revocations.

Where it lives:
    $FEATURE_MIXER_KEYSTORE, or ~/.config/feature-mixer/ when that is not set.
    It must be outside the project folder (and must not contain it); anything else is refused.

What is in it:
    approval-signing.key   32 random bytes (hex), the HMAC-SHA256 key approvals.py signs with
    projects.json          project id -> the project folder it was registered for (path and SHA-256)
    state/<project id>.json  per approval nonce: how many times it was used, and whether it was revoked
    .lock                  taken while use counts or revocations change, so two runs cannot both use
                           a single-use approval

How it is protected (the OS-level boundary):
    POSIX (Linux, macOS): the folder is created 0700 and every file 0600, owned by the current user.
    Every open checks that again and refuses (fails closed) when the folder or key is a symbolic
    link, owned by another user, readable or writable by group or others, hard-linked, or has the
    wrong length. Nothing is loosened or "repaired" silently: a keystore that is not private is not
    trusted, because the key may already have been read.
    Windows: the folder's ACL is replaced with one entry for the current user (icacls, inheritance
    removed); files inherit it. If that cannot be done the keystore is refused. Windows ACLs are not
    re-read on each open.

What it does not do:
    It does not keep out programs running as the same OS user. Such a program (including the agent,
    and any test code an approval lets run) can read the key and forge a valid approval. The keystore
    makes approvals tamper-evident to anything that can only write the workspace: a collaborator's
    commit, a synced or copied folder, a source repository, a sandboxed agent or tool that can reach
    the project folder but not your home folder.

Standard library only.
"""

import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone

KEYSTORE_ENV = "FEATURE_MIXER_KEYSTORE"
KEY_FILE = "approval-signing.key"
REGISTRY_FILE = "projects.json"
STATE_DIR = "state"
LOCK_FILE = ".lock"
WINDOWS_MARKER = ".acl-restricted"
LOCK_TIMEOUT = 30.0
KEY_BYTES = 32
PROJECT_ID = re.compile(r"^FM-[0-9a-f]{6,64}$")
NONCE = re.compile(r"^[0-9a-f]{32}$")
POSIX = os.name == "posix"


class KeystoreError(ValueError):
    """The keystore is missing, unsafe or unreadable. Callers refuse whatever needed it."""


def keystore_path():
    env = os.environ.get(KEYSTORE_ENV)
    if env:
        return os.path.abspath(os.path.expanduser(env))
    return os.path.join(os.path.expanduser("~"), ".config", "feature-mixer")


def _norm(path):
    return os.path.normcase(os.path.realpath(path))


def _inside(child, parent):
    child, parent = _norm(child), _norm(parent)
    try:
        return os.path.commonpath([child, parent]) == parent
    except ValueError:  # different drives (Windows)
        return False


def path_sha256(folder):
    """SHA-256 of a folder's resolved path: what an approval is bound to."""
    return hashlib.sha256(_norm(folder).encode("utf-8", "surrogateescape")).hexdigest()


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_project_id():
    return "FM-" + secrets.token_hex(5)


def new_nonce():
    return secrets.token_hex(16)


# --- OS-level protection -----------------------------------------------------------

def _check_private(path, kind, st):
    """POSIX: refuse anything another user could read or change."""
    if not POSIX:
        return
    if st.st_uid != os.geteuid():
        raise KeystoreError(f"the keystore {kind} {path} is owned by another user (uid {st.st_uid}); it cannot be "
                            "trusted")
    if st.st_mode & 0o077:
        mode = oct(stat.S_IMODE(st.st_mode))
        fix = "chmod 700" if kind == "folder" else "chmod 600"
        raise KeystoreError(f"the keystore {kind} {path} can be read or written by other users (mode {mode}); it "
                            f"must be private to you. If nobody else could have read it, run '{fix} {path}'; "
                            "otherwise delete the keystore and grant your approvals again")


def _windows_sid():
    r = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, timeout=60)
    m = re.search(r"S-1-[0-9]+(?:-[0-9]+)+", r.stdout or "")
    if r.returncode != 0 or not m:
        raise KeystoreError("could not read the current user's SID (whoami /user), so the keystore cannot be made "
                            "private")
    return m.group(0)


def _restrict_windows(path, is_dir):
    """Windows: replace the ACL with full control for the current user only."""
    sid = _windows_sid()
    grant = f"*{sid}:(OI)(CI)F" if is_dir else f"*{sid}:F"
    steps = (["icacls", path, "/inheritance:r", "/grant:r", grant],
             # well-known groups that may hold explicit entries on a folder that already existed
             ["icacls", path, "/remove:g", "*S-1-1-0", "*S-1-5-11", "*S-1-5-32-545"])
    for cmd in steps:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as e:
            raise KeystoreError(f"could not restrict {path} to the current user ({e})") from None
        if r.returncode != 0:
            raise KeystoreError(f"could not restrict {path} to the current user: {' '.join(cmd[:2])} failed "
                                f"({(r.stdout + r.stderr).strip()[-200:]})")


def _make_folder(path):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    try:
        os.mkdir(path, 0o700)
    except FileExistsError:
        return
    if POSIX:
        os.chmod(path, 0o700)
    else:
        _restrict_windows(path, True)
        _touch_private(os.path.join(path, WINDOWS_MARKER), b"")


def _check_folder(path):
    try:
        st = os.lstat(path)
    except OSError as e:
        raise KeystoreError(f"cannot read the keystore folder {path} ({e})") from None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise KeystoreError(f"the keystore {path} is not a plain folder")
    _check_private(path, "folder", st)
    if not POSIX and not os.path.exists(os.path.join(path, WINDOWS_MARKER)):
        _restrict_windows(path, True)  # a folder that already existed: restrict it before first use
        _touch_private(os.path.join(path, WINDOWS_MARKER), b"")


def _touch_private(path, data):
    """Write a file only the user can read, atomically (temporary file, then rename)."""
    tmp = f"{path}.{os.getpid()}.{secrets.token_hex(4)}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(tmp, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if POSIX:
            os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _read_private(path, kind):
    """Read a keystore file, refusing links and anything not private. None when it does not exist."""
    if os.path.islink(path):
        raise KeystoreError(f"the keystore {kind} {path} is a symbolic link; it cannot be trusted")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        return None
    except OSError as e:
        raise KeystoreError(f"cannot open the keystore {kind} {path} ({e})") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise KeystoreError(f"the keystore {kind} {path} is not a regular file")
        _check_private(path, kind, st)
        if POSIX and st.st_nlink != 1:
            raise KeystoreError(f"the keystore {kind} {path} has {st.st_nlink} hard links; another name for it "
                                "may be readable elsewhere, so it cannot be trusted")
        chunks = []
        while True:
            b = os.read(fd, 1 << 16)
            if not b:
                break
            chunks.append(b)
        return b"".join(chunks)
    finally:
        os.close(fd)


@contextlib.contextmanager
def _locked(folder):
    path = os.path.join(folder, LOCK_FILE)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    deadline = time.monotonic() + LOCK_TIMEOUT
    try:
        if sys.platform == "win32":
            import msvcrt
            while True:
                try:
                    os.lseek(fd, 0, 0)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise KeystoreError(f"the keystore {folder} stayed locked for {LOCK_TIMEOUT:.0f}s") from None
                    time.sleep(0.05)
            try:
                yield
            finally:
                os.lseek(fd, 0, 0)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() > deadline:
                        raise KeystoreError(f"the keystore {folder} stayed locked for {LOCK_TIMEOUT:.0f}s") from None
                    time.sleep(0.05)
            try:
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


# --- the keystore --------------------------------------------------------------------

class Keystore:
    def __init__(self, folder, key):
        self.folder = folder
        self._key = key
        self.key_id = hashlib.sha256(key).hexdigest()[:16]

    # signing
    def mac(self, data):
        return hmac.new(self._key, data, hashlib.sha256).hexdigest()

    def mac_ok(self, data, mac):
        return hmac.compare_digest(self.mac(data), str(mac or ""))

    # JSON files inside the keystore
    def _json(self, rel, default):
        raw = _read_private(os.path.join(self.folder, rel), "file")
        if raw is None:
            return default
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise KeystoreError(f"the keystore file {os.path.join(self.folder, rel)} is not valid JSON; use counts "
                                "and revocations cannot be known, so approvals are refused") from None
        if not isinstance(data, dict):
            raise KeystoreError(f"the keystore file {os.path.join(self.folder, rel)} is not a JSON object")
        return data

    def _write_json(self, rel, data):
        path = os.path.join(self.folder, rel)
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        if POSIX:
            os.chmod(os.path.dirname(path), 0o700)
        _touch_private(path, (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"))

    @staticmethod
    def _state_rel(project_id):
        if not PROJECT_ID.match(str(project_id or "")):
            raise KeystoreError(f"'{project_id}' is not a project id")
        return os.path.join(STATE_DIR, f"{project_id}.json")

    # projects (reads take the lock too: on Windows a file another process has open cannot be replaced)
    def project(self, project_id):
        if not PROJECT_ID.match(str(project_id or "")):
            return None
        with _locked(self.folder):
            return self._json(REGISTRY_FILE, {}).get(project_id)

    def ensure_project(self, project_id, root):
        """The project id to sign with for the project folder `root`: the one project.json names when the
        keystore has it registered for this folder (or for a folder that no longer exists, i.e. the project
        moved), or that it does not know yet; otherwise (a copy of another registered project) a new one."""
        here = path_sha256(root)
        with _locked(self.folder):
            reg = self._json(REGISTRY_FILE, {})
            known = reg.get(project_id) if PROJECT_ID.match(str(project_id or "")) else None
            if known and known.get("path_sha256") == here:
                return project_id
            if not PROJECT_ID.match(str(project_id or "")) or (known and os.path.exists(known.get("path", ""))):
                project_id = new_project_id()
                while project_id in reg:
                    project_id = new_project_id()
            reg[project_id] = {"path": _norm(root), "path_sha256": here, "registered_at": now_iso()}
            self._write_json(REGISTRY_FILE, reg)
            return project_id

    # uses and revocations
    def _state(self, project_id):
        st = self._json(self._state_rel(project_id), {})
        st.setdefault("uses", {})
        st.setdefault("revoked", {})
        st.setdefault("requests", {})
        st.setdefault("request_latest", {})
        if not isinstance(st["requests"], dict) or not isinstance(st["request_latest"], dict):
            raise KeystoreError("the keystore's approval-request records are damaged; requests are refused")
        return st

    def uses(self, project_id, nonce):
        with _locked(self.folder):
            row = self._state(project_id)["uses"].get(nonce)
        return int(row.get("count", 0)) if isinstance(row, dict) else 0

    def consume(self, project_id, nonce, approval_id, limit):
        """Count one use, atomically. Returns (True, uses before) or (False, uses so far) when used up."""
        with _locked(self.folder):
            st = self._state(project_id)
            row = st["uses"].get(nonce)
            row = row if isinstance(row, dict) else {"approval": approval_id, "count": 0}
            used = int(row.get("count", 0))
            if limit is not None and used >= int(limit):
                return False, used
            row.update(count=used + 1, last_used_at=now_iso())
            st["uses"][nonce] = row
            self._write_json(self._state_rel(project_id), st)
            return True, used

    def revoke(self, project_id, nonce, approval_id, reason=""):
        with _locked(self.folder):
            st = self._state(project_id)
            st["revoked"][nonce] = {"approval": approval_id, "at": now_iso(), "reason": reason}
            self._write_json(self._state_rel(project_id), st)
            return st["revoked"][nonce]

    def revocation(self, project_id, nonce):
        with _locked(self.folder):
            return self._state(project_id)["revoked"].get(nonce)

    # approval-request lifecycle (3.5.3): the authority on whether a request can still be answered. Like use counts
    # and revocations it lives here, outside the workspace, so editing or deleting anything in project.json cannot
    # change it. A request is opened once (pending) and closed once (recorded, rejected or superseded); a closed
    # request never changes again, and each change is appended to its event list.
    TERMINAL = ("recorded", "rejected", "superseded")

    def next_request_number(self, project_id, at_least=0):
        """The next request number for the project, never reused (even when project.json is edited)."""
        with _locked(self.folder):
            st = self._state(project_id)
            n = max(int(st.get("request_seq") or 0), int(at_least or 0)) + 1
            st["request_seq"] = n
            self._write_json(self._state_rel(project_id), st)
            return n

    def open_request(self, project_id, nonce, request_id, sha256, slot, valid_until):
        """Register a new request as pending. With a slot (one plan, one phase), every pending request in the same
        slot is superseded at the same moment, and the slot remembers its newest request. Returns the ids
        superseded."""
        with _locked(self.folder):
            st = self._state(project_id)
            reqs = st["requests"]
            if nonce in reqs:
                raise KeystoreError(f"request {request_id} is already registered")
            at = now_iso()
            superseded = []
            if slot:
                for row in reqs.values():
                    if isinstance(row, dict) and row.get("slot") == slot and row.get("state") == "pending":
                        row["state"] = "superseded"
                        row.setdefault("events", []).append({"state": "superseded", "at": at, "by": request_id})
                        superseded.append(row.get("id"))
                st["request_latest"][slot] = nonce
            reqs[nonce] = {"id": request_id, "sha256": sha256, "slot": slot, "valid_until": valid_until,
                           "state": "pending", "opened_at": at, "events": [{"state": "pending", "at": at}]}
            self._write_json(self._state_rel(project_id), st)
            return superseded

    def close_request(self, project_id, nonce, state, reason="", approval=None):
        """pending -> recorded | rejected | superseded, atomically. Returns (True, state) or (False, the state it
        already had). A request without a lifecycle record cannot be closed (KeystoreError)."""
        if state not in self.TERMINAL:
            raise KeystoreError(f"'{state}' is not a final request state")
        with _locked(self.folder):
            st = self._state(project_id)
            row = st["requests"].get(nonce)
            if not isinstance(row, dict):
                raise KeystoreError("the request has no lifecycle record in the keystore")
            if row.get("state") != "pending":
                return False, row.get("state")
            row["state"] = state
            event = {"state": state, "at": now_iso()}
            if reason:
                event["reason"] = reason
            if approval:
                row["approval"] = approval
                event["approval"] = approval
            row.setdefault("events", []).append(event)
            self._write_json(self._state_rel(project_id), st)
            return True, state

    def request_lifecycle(self, project_id, nonce):
        """(the request's lifecycle record or None, the newest request nonce of its slot or None)."""
        with _locked(self.folder):
            st = self._state(project_id)
            row = st["requests"].get(nonce)
            if not isinstance(row, dict):
                return None, None
            return json.loads(json.dumps(row)), st["request_latest"].get(row.get("slot")) if row.get("slot") else None


def open_keystore(project_root, create=False):
    """Open the keystore for a project folder. create=True makes the folder and key when missing (only
    approvals.py does that, when it signs). Raises KeystoreError when it is missing or unsafe."""
    folder = keystore_path()
    for check in (folder, os.path.realpath(folder)):
        if _inside(check, project_root) or _inside(project_root, check):
            raise KeystoreError(f"the approval keystore {folder} is inside the project folder (or holds it), where "
                                f"anything that can write the workspace could change it; set {KEYSTORE_ENV} to a "
                                "folder outside the project")
    if not os.path.lexists(folder):
        if not create:
            raise KeystoreError(f"there is no approval keystore at {folder}, so no approval was signed for this "
                                f"project on this machine (or {KEYSTORE_ENV} points elsewhere now)")
        _make_folder(folder)
    real = os.path.realpath(folder)
    if _inside(real, project_root) or _inside(project_root, real):
        raise KeystoreError(f"the approval keystore {folder} resolves to {real}, inside the project folder")
    _check_folder(real)
    key_path = os.path.join(real, KEY_FILE)
    raw = _read_private(key_path, "key")
    if raw is None:
        if not create:
            raise KeystoreError(f"the approval keystore {real} has no signing key, so no approval was signed with it")
        with _locked(real):
            raw = _read_private(key_path, "key")
            if raw is None:
                _touch_private(key_path, (secrets.token_bytes(KEY_BYTES).hex() + "\n").encode("ascii"))
                raw = _read_private(key_path, "key")
    try:
        text = raw.decode("ascii").strip() if raw is not None else ""
        key = bytes.fromhex(text)
    except (UnicodeDecodeError, ValueError):
        key = b""
    if len(key) != KEY_BYTES:
        raise KeystoreError(f"the signing key {key_path} is not {KEY_BYTES} bytes of hex; it was changed or damaged")
    return Keystore(real, key)


def main(argv=None):
    """Show where the keystore is and whether it is safe to use. Read-only: never creates or repairs anything."""
    import argparse
    p = argparse.ArgumentParser(description="Show the approval keystore's location and check that it is private. "
                                            "Exit 0 when usable, 1 when missing or unsafe.")
    p.add_argument("--project", default=".", help="the project folder (holding mixer/) it will be used with")
    args = p.parse_args(argv)
    print(f"keystore: {keystore_path()} ({'from ' + KEYSTORE_ENV if os.environ.get(KEYSTORE_ENV) else 'default'})")
    try:
        store = open_keystore(os.path.abspath(args.project))
    except KeystoreError as e:
        print(f"not usable: {e}")
        return 1
    print(f"usable: key {store.key_id}, private to this user, outside {os.path.abspath(args.project)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

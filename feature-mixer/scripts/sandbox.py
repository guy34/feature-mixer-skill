#!/usr/bin/env python3
"""Process containment and mandatory isolation for the commands Feature Mixer runs (3.4.0).

Usage:
    python3 sandbox.py --check [--mixer mixer/ --cwd app/] [--network off|on] [--json]
        report whether the sandbox can be set up here (and, with --mixer and --cwd, for this project)

run_tests.py, verify_tests.py --rerun and verify_build.py run every command through spawn() below. With an
approval whose scope says `isolation: sandbox` (the default) the command runs in the sandbox; if the sandbox
cannot be set up, nothing runs. Only an approval that says `isolation: none` runs a command without it, and
run.json records that.

Process containment (all platforms): the command is the leader of its own process group (Windows: process
group); on timeout or interruption the group gets SIGTERM, then SIGKILL after a grace period (Windows:
taskkill /T /F); processes left in the group after a normal exit are terminated; output is captured and
capped.

The sandbox (Linux only; kernel with Landlock ABI 3 or later, and user namespaces):
  namespaces     a new user namespace (the user's own uid and gid, mapped to themselves; no capabilities
                 outside it), mount namespace, IPC namespace and, unless the approval says network: on, a
                 network namespace with only the loopback interface up
  private root   a new, empty root filesystem (tmpfs) that holds only: read-only binds of the system folders
                 (/usr, /bin, /sbin, /lib*), the interpreter's folders, the command's own install folder,
                 a short list of /etc files, /proc and a few /dev nodes; read-write binds of the app folder
                 and a private temporary folder; a private /dev/shm. Everything else (mixer/, the keystore,
                 the home folder, /tmp, /run and its sockets) does not exist inside. pivot_root, then the old
                 root is detached.
  mixer/         when it is inside a bound folder (the app folder is the project folder), an empty
                 read-only tmpfs is mounted over it
  Landlock       the same allow-list again, enforced by the kernel on every open: read and execute under the
                 read-only folders, read and write only under the app folder, the private folder and
                 /dev/shm, nothing else; on ABI 6 and later also no signals to and no abstract-socket
                 connections with processes outside the sandbox
  privileges     no_new_privs, capability bounding set and ambient set cleared, all capabilities dropped;
                 the command is killed if the runner dies (PR_SET_PDEATHSIG)
  environment    only an allow-list of variables (PATH, locale, TZ, ...) is passed; HOME and TMPDIR (TMP,
                 TEMP) point at the private folder
  probes         before the command starts, the launcher checks from inside that the keystore, mixer/ and
                 any evidence key or evidence copy cannot be read or written; if one can, nothing runs
Before anything is authorised, the runner refuses when the keystore (or an evidence key or copy, or this
skill's scripts) would be reachable from inside, and runs the launcher once in self-test mode, so a sandbox
that cannot be set up refuses the run without using up the approval.

Not covered (see SECURITY.md): no PID namespace (other processes' /proc entries that are world-readable can
be read; a process that leaves the group survives the run, still sandboxed); on Landlock ABI below 6, signals
to the user's other processes are not blocked; resource limits other than time and output; macOS and Windows
have no sandbox (approvals must say isolation: none there).

Standard library only (ctypes).
"""

import argparse
import errno
import json
import os
import platform
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time

SANDBOX_PY = os.path.abspath(__file__)
SCRIPTS_DIR = os.path.dirname(SANDBOX_PY)
ISOLATION_MODES = ("sandbox", "none")
NETWORK_MODES = ("off", "on")
SIMULATE_ENV = "FEATURE_MIXER_SANDBOX_SIMULATE"  # "unavailable": behave as if there were no sandbox (tests)
MIN_LANDLOCK_ABI = 3  # ABI 1 and 2 do not control truncate(2), which can destroy a file outside the sandbox
READY_TIMEOUT = 60

# Environment passed into the sandbox (everything else is dropped; HOME, TMPDIR, TMP and TEMP are set).
ENV_ALLOW = ("PATH", "LANG", "LANGUAGE", "LC_ALL", "LC_CTYPE", "LC_MESSAGES", "LC_COLLATE", "LC_NUMERIC",
             "LC_TIME", "LC_MONETARY", "TZ", "TERM", "NO_COLOR", "CI", "SOURCE_DATE_EPOCH", "USER", "LOGNAME",
             "PYTHONHASHSEED", "PYTHONDONTWRITEBYTECODE", "PYTHONUTF8", "PYTHONIOENCODING", "PYTHONUNBUFFERED",
             "PYTHONWARNINGS")
SYSTEM_DIRS = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32")
ETC_ALLOW = ("/etc/passwd", "/etc/group", "/etc/nsswitch.conf", "/etc/hosts", "/etc/host.conf", "/etc/localtime",
             "/etc/timezone", "/etc/ld.so.cache", "/etc/ld.so.conf", "/etc/ld.so.conf.d", "/etc/alternatives",
             "/etc/mime.types", "/etc/protocols", "/etc/services", "/etc/os-release")
ETC_ALLOW_NETWORK = ("/etc/resolv.conf", "/etc/gai.conf", "/etc/ssl/certs", "/etc/ssl/openssl.cnf",
                     "/etc/ca-certificates", "/etc/pki/tls/certs", "/etc/pki/ca-trust/extracted")
DEV_READ = ("/dev/zero", "/dev/full", "/dev/random", "/dev/urandom")
DEV_RW = ("/dev/null",)
OPTIONAL_READ = ("/proc", "/sys/devices/system/cpu")


class Unavailable(Exception):
    """No sandbox can be set up here: nothing may run unless the approval says isolation: none."""


class Unsafe(Exception):
    """The sandbox could be set up, but something that must stay out of reach would be reachable inside."""


class SandboxFailed(Exception):
    """The launcher could not set the sandbox up for this run; the command was not started."""


class RunInterrupted(Exception):
    pass


# --- process containment (all platforms; moved here from run_tests.py in 3.4.0, unchanged) ---------------------

class LogSink:
    """Write output to a file, keeping the first and last halves when it is too long."""

    def __init__(self, path, max_bytes):
        self.f = open(path, "wb")
        self.head_limit = max_bytes // 2
        self.tail_limit = max_bytes - self.head_limit
        self.tail = bytearray()
        self.total = 0
        self.head = 0
        self.lock = threading.Lock()
        self.closed = False

    def write(self, chunk):
        with self.lock:
            if self.closed:
                return
            self.total += len(chunk)
            if self.head < self.head_limit:
                take = min(len(chunk), self.head_limit - self.head)
                self.f.write(chunk[:take])
                self.f.flush()
                self.head += take
                chunk = chunk[take:]
            if chunk:
                self.tail += chunk
                if len(self.tail) > self.tail_limit:
                    del self.tail[:len(self.tail) - self.tail_limit]

    def close(self):
        with self.lock:
            if self.closed:
                return
            omitted = self.total - self.head - len(self.tail)
            if omitted > 0:
                self.f.write(f"\n[... {omitted} bytes of output omitted by run_tests.py ...]\n".encode())
            self.f.write(bytes(self.tail))
            self.f.close()
            self.closed = True
            self.omitted = max(omitted, 0)


def _reader(fd, sink):
    while True:
        try:
            chunk = os.read(fd, 65536)
        except OSError:
            break
        if not chunk:
            break
        sink.write(chunk)


def _group_alive(pgid):
    try:
        os.killpg(pgid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def _terminate(proc, grace):
    """Terminate the command and everything it started. Returns a description of what was done."""
    info = {"signals": []}
    if os.name == "nt":
        info["method"] = "taskkill /T /F"
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        info["signals"].append("taskkill")
        try:
            proc.wait(grace)
        except subprocess.TimeoutExpired:
            proc.kill()
            info["signals"].append("kill")
        return info
    info["method"] = "process group"
    pgid = proc.pid  # start_new_session made the command the leader of its own group
    try:
        os.killpg(pgid, signal.SIGTERM)
        info["signals"].append("SIGTERM")
    except ProcessLookupError:
        return info
    deadline = time.time() + grace
    while time.time() < deadline:
        proc.poll()
        if proc.returncode is not None and not _group_alive(pgid):
            break
        time.sleep(0.05)
    if proc.poll() is None or _group_alive(pgid):
        try:
            os.killpg(pgid, signal.SIGKILL)
            info["signals"].append("SIGKILL")
        except ProcessLookupError:
            pass
    proc.wait()
    return info


def _wait_ready(proc, status_r, grace):
    """Read the launcher's status pipe until it closes (the command was exec'd, or the launcher exited).
    Returns the launcher's report. Raises SandboxFailed (nothing ran) or OSError (the command could not be
    started, like a missing program)."""
    import select
    buf, deadline = b"", time.time() + READY_TIMEOUT
    try:
        while True:
            left = deadline - time.time()
            if left <= 0:
                _terminate(proc, grace)
                raise SandboxFailed(f"the sandbox launcher did not finish its set-up within {READY_TIMEOUT} s")
            ready, _, _ = select.select([status_r], [], [], min(left, 1.0))
            if not ready:
                continue
            chunk = os.read(status_r, 65536)
            if not chunk:
                break
            buf += chunk
    finally:
        os.close(status_r)
    lines = [x for x in buf.decode("utf-8", "replace").splitlines() if x.strip()]
    report = None
    for line in lines:
        word, _, rest = line.partition(" ")
        try:
            data = json.loads(rest) if rest else {}
        except ValueError:
            data = {"reason": rest}
        if word == "fail":
            proc.wait()
            raise SandboxFailed(data.get("reason") or "the sandbox could not be set up")
        if word == "exec-failed":
            proc.wait()
            raise OSError(data.get("errno") or errno.ENOENT, data.get("reason") or "could not start the command")
        if word == "ready":
            report = data
    if report is None:
        proc.wait()
        raise SandboxFailed("the sandbox launcher stopped before the command started "
                            f"(exit code {proc.returncode})")
    return report


def spawn(argv, cwd, log_path, timeout, grace, max_log_bytes, sandbox=None, extra_env=None):
    """Run argv with a timeout and output capture. Returns a dict describing what happened.
    With sandbox (a prepared Sandbox), the command runs inside it; SandboxFailed means it did not start."""
    kwargs = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else \
        {"start_new_session": True}
    launch, status_r = None, None
    if sandbox is not None:
        launch = sandbox.launch_spec(argv, extra_env)
        status_r, status_w = os.pipe()
        launch["policy"]["status_fd"] = status_w
        kwargs.update(env=launch["env"], pass_fds=(status_w,))
        argv = [sys.executable, "-I", "-S", SANDBOX_PY, "--launch", json.dumps(launch["policy"])]
    elif extra_env:
        kwargs["env"] = dict(os.environ, **extra_env)
    sink = LogSink(log_path, max_log_bytes)
    try:
        proc = subprocess.Popen(argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, **kwargs)
    except OSError:
        sink.close()
        if launch is not None:
            os.close(status_r)
            os.close(launch["policy"]["status_fd"])
        raise
    reader = threading.Thread(target=_reader, args=(proc.stdout.fileno(), sink), daemon=True)
    reader.start()
    report = None
    if launch is not None:
        os.close(launch["policy"]["status_fd"])
        try:
            report = _wait_ready(proc, status_r, grace)
        except (SandboxFailed, OSError):
            reader.join(timeout=5)
            sink.close()
            proc.stdout.close()
            raise
    result = {"outcome": "exited", "timeout_seconds": timeout, "termination": None}
    if report is not None:
        result["sandbox"] = report
    started = time.time()
    previous = None
    if os.name != "nt" and threading.current_thread() is threading.main_thread():
        def _on_term(signum, frame):
            raise RunInterrupted()
        previous = signal.signal(signal.SIGTERM, _on_term)
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        result["outcome"] = "timed_out"
        result["termination"] = dict(_terminate(proc, grace), reason=f"timeout after {timeout} s")
    except (KeyboardInterrupt, RunInterrupted):
        result["outcome"] = "interrupted"
        result["termination"] = dict(_terminate(proc, grace), reason="run_tests.py was interrupted")
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)
    if result["outcome"] == "exited" and os.name != "nt" and _group_alive(proc.pid):
        result["termination"] = dict(_terminate(proc, grace),
                                     reason="processes the tests started were still running after they finished")
    result["duration_seconds"] = round(time.time() - started, 3)
    reader.join(timeout=5)
    if reader.is_alive():
        result["output_still_open"] = ("a process outside the command's process group kept the output open; "
                                       "it may still be running")
    try:
        proc.stdout.close()
    except OSError:
        pass
    sink.close()
    result["exit_code"] = proc.returncode
    result["log_bytes_total"] = sink.total
    result["log_bytes_omitted"] = getattr(sink, "omitted", 0)
    return result


# --- copying results out -----------------------------------------------------------------------------------

def read_regular_file(base, rel, max_bytes=None):
    """Read rel (relative to base, or absolute) without following symbolic links in any part of the path below
    base, and only if it is a regular file with no other hard links. Returns (bytes, None) or (None, why)."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0)
    dflags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    if os.path.isabs(rel):
        base, rel = os.path.dirname(rel), os.path.basename(rel)
    parts = [p for p in rel.replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        return None, f"{rel} is not a plain path below the folder"
    fds = []
    try:
        if os.open in getattr(os, "supports_dir_fd", set()):
            fds.append(os.open(base, dflags))
            for p in parts[:-1]:
                fds.append(os.open(p, dflags, dir_fd=fds[-1]))
            fd = os.open(parts[-1], flags, dir_fd=fds[-1])
        else:
            path = os.path.join(base, *parts)
            if os.path.islink(path):
                return None, f"{rel} is a symbolic link"
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    except FileNotFoundError:
        return None, "missing"
    except OSError as e:
        if e.errno in (errno.ELOOP, errno.ENOTDIR, getattr(errno, "EMLINK", -1)):
            return None, f"{rel} (or a folder on its path) is a symbolic link, which is never followed"
        return None, f"{rel} cannot be opened ({e.strerror})"
    finally:
        for d in fds:
            os.close(d)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return None, f"{rel} is not a regular file"
        if os.name != "nt" and st.st_nlink > 1:
            return None, f"{rel} has {st.st_nlink} hard links; a results file must have one"
        if max_bytes is not None and st.st_size > max_bytes:
            return None, f"too-large:{st.st_size}"
        chunks, total = [], 0
        while True:
            chunk = os.read(fd, 1 << 16)
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if max_bytes is not None and total > max_bytes:
                return None, f"too-large:{total}"
        return b"".join(chunks), None
    finally:
        os.close(fd)


# --- availability ------------------------------------------------------------------------------------------

_DETECTED = {}  # type: dict


def landlock_abi():
    """The kernel's Landlock ABI version, or 0 (not Linux, not built in, or disabled)."""
    if not sys.platform.startswith("linux"):
        return 0
    try:
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        libc.syscall.restype = ctypes.c_long
        v = libc.syscall(ctypes.c_long(444), None, ctypes.c_size_t(0), ctypes.c_uint32(1))
        return int(v) if v > 0 else 0
    except (OSError, AttributeError):
        return 0


def detect(refresh=False):
    """{'available': bool, 'reason': str, 'landlock_abi': int, 'platform': str}. Runs the launcher once in
    self-test mode on a throw-away folder (cached for the process)."""
    if _DETECTED and not refresh:
        return dict(_DETECTED)
    info = {"available": False, "landlock_abi": 0, "platform": sys.platform}
    if os.environ.get(SIMULATE_ENV) == "unavailable":
        info["reason"] = f"simulated: {SIMULATE_ENV}=unavailable"
    elif not sys.platform.startswith("linux"):
        info["reason"] = (f"no sandbox on {platform.system() or sys.platform}: Feature Mixer's sandbox needs Linux "
                          "(Landlock and user namespaces)")
    else:
        abi = landlock_abi()
        info["landlock_abi"] = abi
        if abi < MIN_LANDLOCK_ABI:
            info["reason"] = (f"Landlock ABI {abi} (needs {MIN_LANDLOCK_ABI} or later: Linux 6.2+, Landlock enabled "
                              "in the 'lsm=' list)" if abi else "Landlock is not available in this kernel "
                                                                "(needs Linux 6.2+ with Landlock enabled)")
        else:
            tmp = tempfile.mkdtemp(prefix="fm-sandbox-check-")
            try:
                sb = Sandbox(None, tmp, network="off", protect=())
                sb.prepare()
                info.update(available=True, reason=f"Landlock ABI {abi}; user, mount, IPC and network namespaces",
                            mechanisms=sb.report.get("mechanisms", []))
            except (Unavailable, Unsafe) as e:
                info["reason"] = str(e)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    _DETECTED.clear()
    _DETECTED.update(info)
    return dict(info)


# --- the policy (built in the runner) ----------------------------------------------------------------------

def _real(path):
    return os.path.realpath(os.path.abspath(os.path.expanduser(path)))


def _inside(child, parent):
    child, parent = _real(child), _real(parent)
    return child == parent or child.startswith(parent.rstrip(os.sep) + os.sep)


def _which(name, path_env, cwd=None):
    if os.sep in name or (os.altsep and os.altsep in name):
        full = name if os.path.isabs(name) else os.path.join(cwd or os.getcwd(), name)
        return os.path.abspath(full) if os.path.exists(full) else None
    return shutil.which(name, path=path_env)


def _shebang(path):
    """The interpreter a script names on its #! line (resolved through /usr/bin/env), or None."""
    try:
        with open(path, "rb") as f:
            head = f.read(256)
    except OSError:
        return None
    if not head.startswith(b"#!"):
        return None
    words = head[2:].split(b"\n")[0].decode("utf-8", "replace").split()
    if not words:
        return None
    if os.path.basename(words[0]) == "env":
        rest = [w for w in words[1:] if not w.startswith("-") and "=" not in w]
        return shutil.which(rest[0]) if rest else None
    return words[0]


def symlinks_on_path(path, limit=40):
    """Every symbolic link met while resolving path, as (link path, its target text), in order. The private root
    recreates them, so a program reached through a chain of links (npm's bin folders) still resolves."""
    out, todo, done = [], [p for p in os.path.abspath(path).split(os.sep) if p], os.sep
    while todo and len(out) < limit:
        part = todo.pop(0)
        if part == "..":
            done = os.path.dirname(done)
            continue
        cur = os.path.join(done, part)
        if os.path.islink(cur):
            target = os.readlink(cur)
            out.append((cur, target))
            nxt = target if os.path.isabs(target) else os.path.join(done, target)
            todo = [p for p in os.path.normpath(nxt).split(os.sep) if p] + todo
            done = os.sep
        else:
            done = cur
    return out


def install_folders(exe):
    """Folders a program needs to run: the install prefix of the file and of its resolved target (bin/..), or
    the node_modules folder that holds it."""
    out = []
    for p in (exe, _real(exe)):
        parts = p.split(os.sep)
        if "node_modules" in parts:  # a package needs its siblings (Node resolves them from node_modules)
            out.append(os.sep.join(parts[:parts.index("node_modules") + 1]))
            continue
        d = os.path.dirname(p)
        up = os.path.dirname(d)
        out.append(up if os.path.basename(d) in ("bin", "sbin") and up not in ("", os.sep) else d)
    return out


def home_display(path):
    home = os.path.expanduser("~")
    if home and home != os.sep and _inside(path, home):
        return "~" + _real(path)[len(_real(home)):]
    return path


class Sandbox:
    """The isolation for one run (or one series of runs of the same tools): built by the runner, set up for each
    command by the launcher (`sandbox.py --launch`). prepare() before authorising; launch_spec() per command;
    cleanup() afterwards."""

    def __init__(self, mixer_dir, cwd, network="off", protect=(), protect_write=(), extra_read=()):
        if network not in NETWORK_MODES:
            raise ValueError(f"network must be one of {', '.join(NETWORK_MODES)}")
        self.mixer = _real(mixer_dir) if mixer_dir else None
        self.cwd = _real(cwd)
        self.network = network
        self.protect = [(label, _real(p)) for label, p in protect if p]
        self.protect_write = [(label, _real(p)) for label, p in protect_write if p]
        self.extra_read = [_real(p) for p in extra_read if p]
        self.base = None
        self.private = None
        self.report = {}
        self.not_bound = []
        self.last_entries = None
        self.links = []

    # paths ---------------------------------------------------------------------------------------------------
    def _blocked(self, path):
        """Why a read-only folder must not be bound (it holds something protected), or None."""
        for label, p in self.protect + ([("mixer/", self.mixer)] if self.mixer else []):
            if _inside(p, path) or _inside(path, p):
                return label
        return None

    def _interpreter_folders(self):
        out = [sys.prefix, sys.exec_prefix, getattr(sys, "base_prefix", sys.prefix),
               getattr(sys, "base_exec_prefix", sys.exec_prefix)]
        out += install_folders(sys.executable)
        return out

    def _user_site(self):
        try:
            import site
            path = site.getusersitepackages()
            base = site.getuserbase()
        except (AttributeError, ImportError):
            return None, None
        return (path, base) if path and os.path.isdir(path) else (None, None)

    def _read_folders(self, argv):
        """(read-only folders, names of derived folders left out because they hold something protected)."""
        wanted = []
        for p in self._interpreter_folders() + self.extra_read:
            wanted.append(("interpreter", p))
        site_pkgs, _ = self._user_site()
        if site_pkgs:
            wanted.append(("user site-packages", site_pkgs))
        path_env = os.environ.get("PATH", os.defpath)
        exe = _which(argv[0], path_env, self.cwd) if argv else None
        interp = None
        if exe:
            for p in install_folders(exe):
                wanted.append(("command", p))
            interp = _shebang(exe)
            if interp:
                for p in install_folders(interp):
                    wanted.append(("command interpreter", p))
        self.links = []
        for prog in [p for p in (exe, interp if exe else None) if p]:
            self.links += [x for x in symlinks_on_path(prog) if x not in self.links]
        for prog in (sys.executable,):
            self.links += [x for x in symlinks_on_path(prog) if x not in self.links]
        out, skipped = [], []
        for why, p in wanted:
            p = _real(p)
            if not os.path.isdir(p) or p == os.sep:
                continue
            blocked = self._blocked(p)
            if blocked:
                skipped.append(f"{home_display(p)} ({why}; holds {blocked})")
                continue
            if p not in out:
                out.append(p)
        return out, skipped

    def binds(self, argv):
        """The private root's contents: a list of entries {kind, path, src?, target?, optional?}."""
        entries = []
        seen = set()

        def add(kind, path, **kw):
            key = (kind, path)
            if key not in seen:
                seen.add(key)
                entries.append(dict(kind=kind, path=path, **kw))

        for d in SYSTEM_DIRS:
            if os.path.islink(d):
                add("symlink", d, target=os.readlink(d))
                real = _real(d)
                if not any(_inside(real, s) for s in SYSTEM_DIRS if not os.path.islink(s)) and os.path.isdir(real):
                    add("ro", real)
            elif os.path.isdir(d):
                add("ro", d)
        reads, skipped = self._read_folders(argv)
        self.not_bound = skipped
        for p in reads:
            add("ro", p)
        for link, target in self.links:
            if not self._blocked(link):
                add("symlink", link, target=target)
        for p in ETC_ALLOW + (ETC_ALLOW_NETWORK if self.network == "on" else ()):
            if os.path.islink(p):
                add("symlink", p, target=os.readlink(p))
                real = _real(p)
                if os.path.exists(real) and not self._blocked(real):
                    add("ro-file" if os.path.isfile(real) else "ro", real, optional=True)
            elif os.path.isfile(p):
                add("ro-file", p, optional=True)
            elif os.path.isdir(p):
                add("ro", p, optional=True)
        for p in OPTIONAL_READ:
            if os.path.isdir(p):
                add("ro", p, optional=True)
        add("dev", "/dev")
        for p in DEV_READ:
            if os.path.exists(p):
                add("ro-dev", p, optional=True)
        for p in DEV_RW:
            add("rw-dev", p)
        add("shm", "/dev/shm")
        add("rw", self.cwd)
        add("rw", self.private)
        dirs = [e["path"] for e in entries if e["kind"] in ("ro", "rw")]
        entries = [e for e in entries if e["kind"] != "ro" or not any(
            d != e["path"] and _inside(e["path"], d) for d in dirs)]  # a folder inside another bound one is covered
        if self.mixer and any(_inside(self.mixer, e["path"]) for e in entries if e["kind"] in ("ro", "rw")):
            entries.append({"kind": "hide", "path": self.mixer})
        self.last_entries = entries
        return entries

    def check_reachability(self, entries):
        """Raise Unsafe when something protected would be reachable from inside."""
        bound = [(e["kind"], e["path"]) for e in entries if e["kind"] in ("ro", "rw", "ro-file")]
        hidden = [e["path"] for e in entries if e["kind"] == "hide"]
        for label, p in self.protect:
            for _kind, b in bound:
                if (_inside(p, b) and not any(_inside(p, h) for h in hidden)) or _inside(b, p):
                    raise Unsafe(f"{label} ({home_display(p)}) would be reachable inside the sandbox through "
                                 f"{home_display(b)}; nothing was run. Keep it outside the app folder and outside "
                                 "the interpreter's folders")
        for label, p in self.protect_write:
            for kind, b in bound:
                if kind == "rw" and (_inside(p, b) or _inside(b, p)):
                    raise Unsafe(f"{label} ({home_display(p)}) would be writable inside the sandbox through "
                                 f"{home_display(b)}; nothing was run")
        if self.mixer:
            for _kind, b in bound:
                if _inside(b, self.mixer):
                    raise Unsafe(f"the folder {home_display(b)} is inside mixer/; the sandbox never gives access "
                                 "to mixer/, so it cannot run there; nothing was run")

    # set-up --------------------------------------------------------------------------------------------------
    def prepare(self):
        """Create the private folder, check what would be reachable and run the launcher once in self-test
        mode. Raises Unavailable or Unsafe; nothing of the command has run either way."""
        if os.environ.get(SIMULATE_ENV) == "unavailable":
            raise Unavailable(f"no sandbox (simulated: {SIMULATE_ENV}=unavailable)")
        if not sys.platform.startswith("linux"):
            raise Unavailable(f"no sandbox on {platform.system() or sys.platform}: Feature Mixer's sandbox needs "
                              "Linux (Landlock and user namespaces)")
        abi = landlock_abi()
        if abi < MIN_LANDLOCK_ABI:
            raise Unavailable(f"Landlock ABI {abi} is not enough (needs {MIN_LANDLOCK_ABI} or later: Linux 6.2+ "
                              "with Landlock enabled)" if abi else
                              "Landlock is not available in this kernel (needs Linux 6.2+ with Landlock enabled)")
        if not os.path.isdir(self.cwd):
            raise ValueError(f"not a folder: {self.cwd}")
        if self.base is None:
            self.base = tempfile.mkdtemp(prefix="fm-sandbox-")
            self.private = os.path.join(self.base, "tmp")
            os.mkdir(self.private, 0o700)
            os.mkdir(os.path.join(self.base, "root"), 0o700)
        for label, p in self.protect + ([("mixer/", self.mixer)] if self.mixer else []):
            if _inside(self.private, p):
                self.cleanup()
                raise Unsafe(f"the temporary folder ({self.private}) is inside {label}; set TMPDIR elsewhere")
        entries = self.binds([])
        self.check_reachability(entries)
        policy = self._policy([sys.executable], entries, None)
        policy["selftest"] = True
        r, w = os.pipe()
        policy["status_fd"] = w
        try:
            proc = subprocess.Popen([sys.executable, "-I", "-S", SANDBOX_PY, "--launch", json.dumps(policy)],
                                    cwd=self.cwd, env=self.environment(None), pass_fds=(w,),
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    start_new_session=True)
        except OSError as e:
            os.close(r)
            os.close(w)
            raise Unavailable(f"the sandbox launcher could not start ({e.strerror})") from None
        os.close(w)
        try:
            self.report = _wait_ready(proc, r, 2)
        except SandboxFailed as e:
            raise Unavailable(f"the sandbox could not be set up here: {e}") from None
        finally:
            out = proc.stdout.read() if proc.stdout else b""
            if proc.stdout:
                proc.stdout.close()
            proc.wait()
        if proc.returncode != 0:
            raise Unavailable("the sandbox self-test failed (exit code %s): %s"
                              % (proc.returncode, out.decode("utf-8", "replace")[-300:]))
        return self

    def environment(self, extra_env):
        env = {k: os.environ[k] for k in ENV_ALLOW if k in os.environ}
        env.setdefault("PATH", os.defpath)
        env.update(HOME=self.private, TMPDIR=self.private, TMP=self.private, TEMP=self.private)
        site_pkgs, user_base = self._user_site()
        if site_pkgs and not self._blocked(_real(site_pkgs)):
            env["PYTHONUSERBASE"] = user_base
        for k, v in (extra_env or {}).items():
            env[str(k)] = str(v)
        return env

    def _policy(self, argv, entries, extra_env):
        probes = []
        for label, p in self.protect:
            probes.append({"label": label, "path": p, "expect": "unreachable"})
        if self.mixer:
            probes.append({"label": "mixer/", "path": self.mixer, "expect": "unreachable"})
            root = os.path.dirname(self.mixer)
            if not _inside(root, self.cwd):
                probes.append({"label": "the project folder", "path": root, "expect": "not-writable"})
        return {"argv": list(argv), "cwd": self.cwd, "network": self.network, "entries": entries,
                "root": os.path.join(self.base, "root"), "private": self.private, "probes": probes,
                "env": self.environment(extra_env), "min_abi": MIN_LANDLOCK_ABI}

    def launch_spec(self, argv, extra_env=None):
        if self.base is None:
            raise SandboxFailed("the sandbox was not prepared")
        entries = self.binds(argv)
        self.check_reachability(entries)
        policy = self._policy(argv, entries, extra_env)
        return {"policy": policy, "env": policy["env"]}

    def describe(self, report=None):
        """What run.json records about the isolation of a run."""
        report = report or self.report or {}
        entries = self.last_entries or self.binds([])
        return {
            "mode": "sandbox",
            "network": self.network,
            "mechanisms": report.get("mechanisms", []),
            "landlock_abi": report.get("landlock_abi"),
            "read_only": sorted({home_display(e["path"]) for e in entries
                                 if e["kind"] in ("ro", "ro-file", "ro-dev")}),
            "writable": [home_display(self.cwd), "<private temporary folder> (HOME, TMPDIR)", "/dev/shm (private)",
                         "/dev/null"],
            "hidden": ["mixer/ (" + ("empty read-only tmpfs" if self.mixer and any(
                e["kind"] == "hide" for e in entries) else "not in the sandbox's root") + ")"] if self.mixer else [],
            "not_bound": list(self.not_bound),
            "environment": sorted(self.environment(None)),
            "probes": report.get("probes", []),
            "skipped_optional": report.get("skipped", []),
        }

    def cleanup(self):
        if self.base and os.path.isdir(self.base):
            def _fix(func, path, exc):
                try:
                    os.chmod(os.path.dirname(path), 0o700)
                    os.chmod(path, 0o700)
                    func(path)
                except OSError:
                    pass
            shutil.rmtree(self.base, onerror=_fix)
        self.base = self.private = None


def none_record(approval_id):
    """What run.json records for a run without isolation."""
    return {"mode": "none", "network": "on",
            "warning": (f"ran WITHOUT isolation, as approval {approval_id} allows (isolation: none): the command had "
                        "the same access as the user to every file (mixer/ and the keystore included), to the "
                        "network and to the full environment")}


# --- the launcher (runs in the child; Linux only) ----------------------------------------------------------

CLONE_NEWNS, CLONE_NEWUSER, CLONE_NEWNET, CLONE_NEWIPC = 0x00020000, 0x10000000, 0x40000000, 0x08000000
MS_RDONLY, MS_NOSUID, MS_NODEV, MS_NOEXEC, MS_REMOUNT = 1, 2, 4, 8, 32
MS_NOATIME, MS_NODIRATIME, MS_BIND, MS_REC, MS_PRIVATE, MS_RELATIME = 1024, 2048, 4096, 16384, 1 << 18, 1 << 21
MNT_DETACH = 2
PR_SET_PDEATHSIG, PR_CAPBSET_DROP, PR_SET_NO_NEW_PRIVS, PR_CAP_AMBIENT = 1, 24, 38, 47
PIVOT_ROOT = {"x86_64": 155, "amd64": 155, "aarch64": 41, "arm64": 41, "riscv64": 41, "loongarch64": 41,
              "i386": 217, "i686": 217, "s390x": 217, "armv7l": 218, "armv6l": 218, "ppc64le": 203, "ppc64": 203}
LL_CREATE_RULESET, LL_ADD_RULE, LL_RESTRICT_SELF = 444, 445, 446
LL = {"execute": 1 << 0, "write_file": 1 << 1, "read_file": 1 << 2, "read_dir": 1 << 3, "remove_dir": 1 << 4,
      "remove_file": 1 << 5, "make_char": 1 << 6, "make_dir": 1 << 7, "make_reg": 1 << 8, "make_sock": 1 << 9,
      "make_fifo": 1 << 10, "make_block": 1 << 11, "make_sym": 1 << 12, "refer": 1 << 13, "truncate": 1 << 14,
      "ioctl_dev": 1 << 15}
LL_FILE_RIGHTS = LL["execute"] | LL["write_file"] | LL["read_file"] | LL["truncate"] | LL["ioctl_dev"]
SCOPE_ABSTRACT_UNIX, SCOPE_SIGNAL = 1, 2


class _Fail(Exception):
    pass


def _libc():
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long
    return ctypes, libc


def _check(ret, what):
    if ret is not None and ret < 0:
        import ctypes
        e = ctypes.get_errno()
        raise _Fail(f"{what}: {os.strerror(e)} (errno {e})")
    return ret


def _write_file(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CLOEXEC)
    try:
        os.write(fd, data.encode())
    finally:
        os.close(fd)


def _mount(libc, src, dst, fstype, flags, data=None):
    enc = lambda s: s.encode() if isinstance(s, str) else s  # noqa: E731
    _check(libc.mount(enc(src), enc(dst), enc(fstype), flags, enc(data)), f"mount {dst}")


def _mkdirs(path):
    try:
        os.makedirs(path, 0o755, exist_ok=True)
    except FileExistsError:
        pass


def _locked_flags(path):
    """Mount flags a remount inside a user namespace must keep (they are locked from the parent namespace)."""
    f = os.statvfs(path).f_flag
    out = 0
    for st_flag, ms_flag in ((2, MS_NOSUID), (4, MS_NODEV), (8, MS_NOEXEC), (1024, MS_NOATIME),
                             (2048, MS_NODIRATIME), (4096, MS_RELATIME)):
        if f & st_flag:
            out |= ms_flag
    return out


def _build_root(libc, policy, report):
    root = policy["root"]
    _mount(libc, "tmpfs", root, "tmpfs", MS_NOSUID | MS_NODEV, "mode=0755,size=8m")
    entries = sorted(policy["entries"], key=lambda e: (e["path"].count("/"), e["path"]))
    skipped, ro_failed = [], []
    for e in entries:
        kind, path = e["kind"], e["path"]
        dst = root + path
        try:
            if kind == "symlink":
                if not os.path.lexists(dst):
                    _mkdirs(os.path.dirname(dst))
                    os.symlink(e["target"], dst)
            elif kind in ("ro", "rw"):
                if not os.path.isdir(dst):
                    _mkdirs(dst)
                _mount(libc, path, dst, None, MS_BIND | MS_REC)
                if kind == "ro":
                    try:
                        _mount(libc, None, dst, None, MS_REMOUNT | MS_BIND | MS_RDONLY | _locked_flags(dst))
                    except _Fail:
                        ro_failed.append(path)  # Landlock still makes it read-only
            elif kind in ("ro-file", "ro-dev", "rw-dev"):
                if not os.path.lexists(dst):
                    _mkdirs(os.path.dirname(dst))
                    os.close(os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_CLOEXEC, 0o644))
                _mount(libc, path, dst, None, MS_BIND)
                if kind != "rw-dev":
                    try:
                        _mount(libc, None, dst, None, MS_REMOUNT | MS_BIND | MS_RDONLY | _locked_flags(dst))
                    except _Fail:
                        ro_failed.append(path)
            elif kind == "dev":
                _mkdirs(dst)
                _mount(libc, "tmpfs", dst, "tmpfs", MS_NOSUID | MS_NOEXEC, "mode=0755,size=64k")
                for name, target in (("fd", "/proc/self/fd"), ("stdin", "/proc/self/fd/0"),
                                     ("stdout", "/proc/self/fd/1"), ("stderr", "/proc/self/fd/2")):
                    os.symlink(target, os.path.join(dst, name))
            elif kind == "shm":
                _mkdirs(dst)
                _mount(libc, "tmpfs", dst, "tmpfs", MS_NOSUID | MS_NODEV, "mode=1777,size=256m")
            elif kind == "hide":
                if not os.path.isdir(dst):
                    raise _Fail(f"cannot hide {path}: it is not a folder inside the sandbox")
                _mount(libc, "tmpfs", dst, "tmpfs", MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC, "mode=0,size=4k")
        except (_Fail, OSError) as ex:
            if e.get("optional"):
                skipped.append(f"{path}: {ex}")
                continue
            raise _Fail(f"{kind} {path}: {ex}") from None
    report["skipped"] = skipped
    report["readonly_remount_failed"] = ro_failed
    old = os.path.join(root, ".oldroot")
    os.mkdir(old, 0o700)
    nr = PIVOT_ROOT.get(platform.machine().lower())
    if nr is None:
        raise _Fail(f"pivot_root: unknown system call number on {platform.machine()}")
    _check(libc.syscall(nr, root.encode(), old.encode()), "pivot_root")
    os.chdir("/")
    _check(libc.umount2(b"/.oldroot", MNT_DETACH), "detach the old root")
    os.rmdir("/.oldroot")
    _mount(libc, None, "/", None, MS_REMOUNT | MS_RDONLY | MS_NOSUID | MS_NODEV)


def _loopback_up():
    import fcntl
    import socket
    import struct
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        ifr = struct.pack("16sH14x", b"lo", 0)
        flags = struct.unpack("16sH14x", fcntl.ioctl(s.fileno(), 0x8913, ifr))[1]  # SIOCGIFFLAGS
        fcntl.ioctl(s.fileno(), 0x8914, struct.pack("16sH14x", b"lo", flags | 0x1 | 0x40))  # SIOCSIFFLAGS UP|RUNNING
    finally:
        s.close()


def _landlock(ctypes, libc, policy, report):
    import struct
    abi = int(libc.syscall(ctypes.c_long(LL_CREATE_RULESET), None, ctypes.c_size_t(0), ctypes.c_uint32(1)))
    if abi < policy.get("min_abi", MIN_LANDLOCK_ABI):
        raise _Fail(f"Landlock ABI {abi} is below {policy.get('min_abi', MIN_LANDLOCK_ABI)}")
    handled = 0
    for name, bit in LL.items():
        if name == "refer" and abi < 2 or name == "truncate" and abi < 3 or name == "ioctl_dev" and abi < 5:
            continue
        handled |= bit
    scoped = (SCOPE_ABSTRACT_UNIX | SCOPE_SIGNAL) if abi >= 6 else 0
    if abi >= 6:
        attr = struct.pack("=QQQ", handled, 0, scoped)
    elif abi >= 4:
        attr = struct.pack("=QQ", handled, 0)
    else:
        attr = struct.pack("=Q", handled)
    buf = ctypes.create_string_buffer(attr, len(attr))
    rs = _check(libc.syscall(ctypes.c_long(LL_CREATE_RULESET), buf, ctypes.c_size_t(len(attr)),
                             ctypes.c_uint32(0)), "landlock_create_ruleset")
    ro_dir = LL["execute"] | LL["read_file"] | LL["read_dir"]
    rw_dir = handled & ~(LL["make_char"] | LL["make_block"])
    rw_dev = (LL["read_file"] | LL["write_file"] | LL["truncate"]) & handled

    def rule(path, access, optional=False):
        try:
            fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        except OSError as e:
            if optional:
                return
            raise _Fail(f"landlock rule for {path}: {e.strerror}") from None
        try:
            if not stat.S_ISDIR(os.fstat(fd).st_mode):
                access &= LL_FILE_RIGHTS
            pb = ctypes.create_string_buffer(struct.pack("=Qi", access & handled, fd), 12)
            _check(libc.syscall(ctypes.c_long(LL_ADD_RULE), ctypes.c_int(rs), ctypes.c_int(1), pb,
                                ctypes.c_uint32(0)), f"landlock rule for {path}")
        finally:
            os.close(fd)

    for e in policy["entries"]:
        kind, path, opt = e["kind"], e["path"], bool(e.get("optional"))
        if kind in ("ro", "ro-file", "ro-dev"):
            rule(path, ro_dir if kind == "ro" else LL["read_file"], optional=opt or path in report["skipped_paths"])
        elif kind in ("rw", "shm"):
            rule(path, rw_dir)
        elif kind == "rw-dev":
            rule(path, rw_dev)
    _check(libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0), "no_new_privs")
    _check(libc.syscall(ctypes.c_long(LL_RESTRICT_SELF), ctypes.c_int(rs), ctypes.c_uint32(0)),
           "landlock_restrict_self")
    os.close(rs)
    report["landlock_abi"] = abi
    return abi, scoped


def _drop_capabilities(ctypes, libc):
    try:
        with open("/proc/sys/kernel/cap_last_cap") as f:
            last = int(f.read().strip())
    except (OSError, ValueError):
        last = 63
    for cap in range(last + 1):
        libc.prctl(PR_CAPBSET_DROP, cap, 0, 0, 0)  # EINVAL past the last capability: ignored
    libc.prctl(PR_CAP_AMBIENT, 4, 0, 0, 0)  # PR_CAP_AMBIENT_CLEAR_ALL

    class Header(ctypes.Structure):
        _fields_ = [("version", ctypes.c_uint32), ("pid", ctypes.c_int)]

    class Data(ctypes.Structure):
        _fields_ = [("effective", ctypes.c_uint32), ("permitted", ctypes.c_uint32),
                    ("inheritable", ctypes.c_uint32)]

    hdr, data = Header(0x20080522, 0), (Data * 2)()
    _check(libc.capset(ctypes.byref(hdr), data), "drop capabilities")


def _probe(policy):
    """From inside: nothing protected can be read, listed or written. Returns the results; raises _Fail."""
    results = []
    for p in policy["probes"]:
        path, label = p["path"], p["label"]
        if p["expect"] == "not-writable":
            name = os.path.join(path, ".fm-sandbox-probe-%d" % os.getpid())
            try:
                fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
            except OSError as e:
                results.append({"what": label, "write": "denied (%s)" % errno.errorcode.get(e.errno, e.errno)})
                continue
            os.close(fd)
            os.unlink(name)
            raise _Fail(f"probe: {label} is writable inside the sandbox")
        seen = []
        try:
            names = os.listdir(path)
            if names:
                raise _Fail(f"probe: {label} can be listed inside the sandbox")
            seen.append("list: empty")
        except OSError as e:
            seen.append("list: denied (%s)" % errno.errorcode.get(e.errno, e.errno))
        targets = [path]
        if os.path.isdir(path):
            try:
                targets += [os.path.join(path, n) for n in ("approval-signing.key", "projects.json", "state",
                                                         "project.json", "approval-log.jsonl")]
            except OSError:
                pass
        for t in targets:
            try:
                fd = os.open(t, os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK)
            except OSError as e:
                seen.append("read %s: denied (%s)" % (os.path.basename(t) or t, errno.errorcode.get(e.errno, e.errno)))
                continue
            try:
                if not stat.S_ISDIR(os.fstat(fd).st_mode):
                    raise _Fail(f"probe: {label} ({t}) can be read inside the sandbox")
            finally:
                os.close(fd)
        if os.path.isdir(path):
            name = os.path.join(path, ".fm-sandbox-probe-%d" % os.getpid())
            try:
                fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
            except OSError as e:
                seen.append("write: denied (%s)" % errno.errorcode.get(e.errno, e.errno))
            else:
                os.close(fd)
                os.unlink(name)
                raise _Fail(f"probe: {label} is writable inside the sandbox")
        results.append({"what": label, "checks": seen})
    if policy["network"] == "off":
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("192.0.2.1", 9))  # TEST-NET-1: no route exists in an empty network namespace
            raise _Fail("probe: the network is reachable inside the sandbox")
        except OSError as e:
            results.append({"what": "network", "checks": ["connect 192.0.2.1: denied (%s)"
                                                          % errno.errorcode.get(e.errno, e.errno)]})
        finally:
            s.close()
    return results


def launch(policy):
    """Set the sandbox up in this process, then exec the command (or, in self-test mode, exit 0)."""
    status = policy["status_fd"]
    report = {"mechanisms": [], "skipped_paths": []}

    def say(word, data):
        try:
            os.write(status, (word + " " + json.dumps(data) + "\n").encode())
        except OSError:
            pass

    try:
        import fcntl  # noqa: F401  everything the launcher imports is loaded before the old root goes away
        import socket  # noqa: F401
        import struct  # noqa: F401
        ctypes, libc = _libc()
        _check(libc.prctl(PR_SET_PDEATHSIG, signal.SIGKILL, 0, 0, 0), "parent-death signal")
        uid, gid = os.geteuid(), os.getegid()
        flags = CLONE_NEWUSER | CLONE_NEWNS | CLONE_NEWIPC | (CLONE_NEWNET if policy["network"] == "off" else 0)
        _check(libc.unshare(flags), "unshare (user namespaces may be disabled or restricted, e.g. by "
                                    "kernel.unprivileged_userns_clone=0 or AppArmor's "
                                    "apparmor_restrict_unprivileged_userns)")
        _write_file("/proc/self/setgroups", "deny")
        _write_file("/proc/self/gid_map", f"{gid} {gid} 1\n")
        _write_file("/proc/self/uid_map", f"{uid} {uid} 1\n")
        report["mechanisms"] += ["user namespace", "mount namespace", "IPC namespace"]
        _mount(libc, None, "/", None, MS_REC | MS_PRIVATE)
        _build_root(libc, policy, report)
        report["skipped_paths"] = [s.split(":")[0] for s in report["skipped"]]
        report["mechanisms"].append("private root (pivot_root): only allow-listed folders exist")
        if any(e["kind"] == "hide" for e in policy["entries"]):
            report["mechanisms"].append("mixer/ covered by an empty read-only tmpfs")
        if policy["network"] == "off":
            _loopback_up()
            report["mechanisms"].append("network namespace: loopback only")
        else:
            report["mechanisms"].append("network: host (approved: network on)")
        os.chdir(policy["cwd"])
        _drop_capabilities(ctypes, libc)
        report["mechanisms"].append("no capabilities, no_new_privs")
        abi, scoped = _landlock(ctypes, libc, policy, report)
        report["mechanisms"].append(f"Landlock ABI {abi}" + (": filesystem, signals and abstract sockets scoped"
                                                             if scoped else ": filesystem"))
        report["probes"] = _probe(policy)
    except _Fail as e:
        say("fail", {"reason": str(e)})
        os._exit(125)
    except Exception as e:  # anything unexpected is a failure to set up, never a reason to run anyway
        say("fail", {"reason": f"{type(e).__name__}: {e}"})
        os._exit(125)
    report.pop("skipped_paths", None)
    if policy.get("selftest"):
        say("ready", report)
        os._exit(0)
    argv, env = policy["argv"], policy["env"]
    say("ready", report)
    try:
        os.set_inheritable(status, False)
        os.execvpe(argv[0], argv, env)
    except OSError as e:
        say("exec-failed", {"errno": e.errno, "reason": e.strerror})
        os._exit(127)


# --- CLI ---------------------------------------------------------------------------------------------------

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--launch"] and len(argv) == 2:
        launch(json.loads(argv[1]))
        return 125
    parser = argparse.ArgumentParser(description="Report whether Feature Mixer's sandbox can be set up here.")
    parser.add_argument("--check", action="store_true", help="report availability (read-only)")
    parser.add_argument("--mixer", help="also check this project's mixer/ folder ...")
    parser.add_argument("--cwd", help="... and app folder (keystore reachability, mixer/ hidden)")
    parser.add_argument("--network", default="off", choices=NETWORK_MODES)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    info = detect()
    if info["available"] and args.mixer and args.cwd:
        import keystore
        sb = Sandbox(args.mixer, args.cwd, args.network, protect=[("the approval keystore", keystore.keystore_path())],
                     protect_write=[("Feature Mixer's scripts", SCRIPTS_DIR)])
        try:
            sb.prepare()
            info["project"] = sb.describe()
        except (Unavailable, Unsafe, ValueError) as e:
            info.update(available=False, reason=str(e))
        finally:
            sb.cleanup()
    if args.json:
        print(json.dumps(info, indent=2))
    else:
        print(("sandbox: available: " if info["available"] else "sandbox: NOT available: ") + info["reason"])
        if not info["available"]:
            print("Commands run only under approvals that say isolation: none (approvals.py grant --isolation none).")
    return 0 if info["available"] else 1


if __name__ == "__main__":
    sys.exit(main())

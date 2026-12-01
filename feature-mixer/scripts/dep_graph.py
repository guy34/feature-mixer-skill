#!/usr/bin/env python3
"""Dependency graph across the source apps (Feature Mixer 3.0).

Usage:
    python3 dep_graph.py --source A=path/to/app --source B=path/to/other [--intel A=intel.json ...]
        --out mixer/compat/dep-graph.json [--dot dep-graph.dot] [--mermaid dep-graph.mmd] [--md dep-graph.md]
    python3 dep_graph.py --mixer mixer/ [--out ...]   (sources with a local_path in project.json; intel.json
                                                     read from mixer/sources/<id>-<slug>/ when present)

Builds one graph with nodes for apps, packages, runtimes, external services
and internal modules, and classifies every dependency:

  direct        declared in a manifest (package.json, requirements*.txt,
                pyproject.toml, Cargo.toml, go.mod) - read by check_dependencies.py
  indirect      present only in a lockfile (package-lock.json v1-v3, yarn.lock
                v1, pnpm-lock.yaml, poetry.lock, uv.lock, Pipfile.lock,
                Cargo.lock, pip-compile "# via" comments, go.mod "// indirect"),
                with the direct dependency that brings it in where the lockfile
                records edges
  optional      optionalDependencies / extras / imports inside try/except ImportError
  shared        used by more than one app, with each app's constraint
  conflicting   shared packages whose version constraints no version satisfies
                (real range arithmetic, versions.py), and runtimes whose
                constraints do not overlap (manifests, version pins, Dockerfile
                base images)
  missing       imported by code but declared nowhere and not in any lockfile
                (it fails at import time unless the environment provides it)
  transitive-only  imported by code but available only as an indirect
                dependency (works by accident; declare it)
  unlocked      declared but absent from an existing lockfile (lockfile stale)
  circular      cycles between internal modules (index_repo.py) and between
                packages in a lockfile
  external services and runtimes, from code_intel.py and manifests

Imports come from index_repo.py (Python parsed with ast; JS/TS, Go, Rust,
Java by pattern). A package loaded by a plugin system, a config file or a
computed name is invisible to it, so "missing" is reported only for imports
that were seen, and "possibly unused" is never claimed here.

Exit codes: 0 written, 1 written with missing dependencies or conflicts,
2 bad input. Standard library only, Python 3.8+, no network.
"""

import argparse
import json
import os
import re
import sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import check_dependencies as CD  # noqa: E402
import index_repo  # noqa: E402
import versions  # noqa: E402
from mixerlib import find_cycles, load_json, make_conflict  # noqa: E402

TOOL_VERSION = "3.2.0"
MAX_LOCK_BYTES = 20 * 1024 * 1024

# import name -> distribution name, for the common cases where they differ
PY_DIST = {"yaml": "pyyaml", "jwt": "pyjwt", "bs4": "beautifulsoup4", "pil": "pillow", "sklearn": "scikit-learn",
           "dateutil": "python-dateutil", "cv2": "opencv-python", "jose": "python-jose", "dotenv": "python-dotenv",
           "multipart": "python-multipart", "git": "gitpython", "attr": "attrs", "openssl": "pyopenssl",
           "crypto": "pycryptodome", "serial": "pyserial", "zmq": "pyzmq", "slugify": "python-slugify",
           "docx": "python-docx", "pptx": "python-pptx", "fitz": "pymupdf", "magic": "python-magic",
           "pydantic_settings": "pydantic-settings", "email_validator": "email-validator", "sentry_sdk": "sentry-sdk",
           "google": "protobuf", "psycopg2": "psycopg2", "mysqldb": "mysqlclient", "telegram": "python-telegram-bot",
           "flask_sqlalchemy": "flask-sqlalchemy", "flask_login": "flask-login", "flask_cors": "flask-cors",
           "flask_jwt_extended": "flask-jwt-extended", "flask_wtf": "flask-wtf", "flask_migrate": "flask-migrate",
           "jinja2": "jinja2", "markupsafe": "markupsafe", "itsdangerous": "itsdangerous", "werkzeug": "werkzeug",
           "rest_framework": "djangorestframework", "corsheaders": "django-cors-headers", "sentry": "sentry-sdk",
           "dns": "dnspython", "socketio": "python-socketio", "engineio": "python-engineio",
           "websocket": "websocket-client", "pkg_resources": "setuptools", "setuptools": "setuptools"}
PY_ALT = {"psycopg2": ("psycopg2", "psycopg2-binary"), "jwt": ("pyjwt",), "pyjwt": ("pyjwt",),
          "crypto": ("pycryptodome", "pycryptodomex", "pycrypto"), "pil": ("pillow",),
          "opencv-python": ("opencv-python", "opencv-python-headless", "opencv-contrib-python")}


# Well-known runtime requirements of popular packages (from their published metadata). Used only when no
# lockfile is present, to say "probably arrives through X" instead of "missing"; always labelled as coming
# from this table, never from the project's own files.
KNOWN_PROVIDERS = {
    "python": {"flask": ("werkzeug", "jinja2", "itsdangerous", "click", "blinker", "markupsafe"),
               "fastapi": ("starlette", "pydantic", "typing-extensions", "annotated-types"),
               "sqlmodel": ("sqlalchemy", "pydantic"), "django": ("asgiref", "sqlparse"),
               "requests": ("urllib3", "idna", "certifi", "charset-normalizer"),
               "uvicorn": ("click", "h11"), "pydantic": ("pydantic-core", "typing-extensions", "annotated-types"),
               "httpx": ("httpcore", "anyio", "certifi", "idna", "sniffio"), "celery": ("kombu", "billiard", "vine"),
               "alembic": ("sqlalchemy", "mako"), "flask-sqlalchemy": ("sqlalchemy", "flask"),
               "pytest": ("pluggy", "iniconfig", "packaging"), "starlette": ("anyio",),
               "pydantic-settings": ("pydantic", "python-dotenv"), "jinja2": ("markupsafe",),
               "emails": ("jinja2",), "passlib": (), "pyjwt": ()},
    "npm": {"express": ("body-parser", "cookie", "debug", "send", "serve-static", "qs", "path-to-regexp"),
            "next": ("react", "react-dom"), "@nestjs/core": ("rxjs", "reflect-metadata")},
}


def pep503(name):
    return re.sub(r"[-_.]+", "-", str(name)).lower()


def py_dist_candidates(import_name):
    top = import_name.split(".")[0].lower()
    d = PY_DIST.get(top, top)
    out = {pep503(d), pep503(top)}
    for alt in PY_ALT.get(d, ()) + PY_ALT.get(top, ()):
        out.add(pep503(alt))
    return out


# ---------------------------------------------------------------------------------------------
# lockfiles
# ---------------------------------------------------------------------------------------------

def _read(path):
    try:
        if os.path.islink(path) or os.path.getsize(path) > MAX_LOCK_BYTES:
            return None
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def _req_name(req):
    """The distribution name of a PEP 508 requirement or a 'name version' pair ('blinker>=1.9.0' -> 'blinker')."""
    m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", req)
    return m.group(1) if m else ""


def _toml_packages(text):
    """[[package]] tables of poetry.lock / uv.lock / Cargo.lock -> [{name, version, dependencies: [names]}]."""
    try:
        import tomllib  # Python 3.11+  # novermin
        data = tomllib.loads(text)
        out = []
        for p in data.get("package", []) or []:
            deps = p.get("dependencies") or []
            if isinstance(deps, dict):
                names = list(deps)
            else:
                names = [d.get("name") if isinstance(d, dict) else _req_name(str(d)) for d in deps]
            if p.get("source") is None and "checksum" not in p and "Cargo" in text[:300] or \
                    (isinstance(p.get("source"), dict) and p["source"].get("virtual") is not None) or \
                    (isinstance(p.get("source"), dict) and p["source"].get("editable") is not None):
                local = True  # the project itself (Cargo workspace member, uv virtual / editable root)
            else:
                local = False
            out.append({"name": p.get("name"), "version": str(p.get("version", "")),
                        "dependencies": [n for n in names if n], "local": local,
                        "optional": bool(p.get("optional")), "category": p.get("category")})
        return out, "tomllib"
    except ImportError:
        pass
    except Exception:  # malformed lockfile
        return [], "unreadable"
    # fallback for Python < 3.11: line-based reading of [[package]] blocks
    out = []
    for block in re.split(r"(?m)^\[\[package\]\]\s*$", text)[1:]:
        head = re.split(r"(?m)^\[(?!\[)", block)[0]
        name = re.search(r'(?m)^name\s*=\s*"([^"]+)"', head)
        ver = re.search(r'(?m)^version\s*=\s*"([^"]+)"', head)
        deps = []
        arr = re.search(r"(?ms)^dependencies\s*=\s*\[(.*?)\]", head)
        if arr:
            deps = re.findall(r'"\s*([A-Za-z0-9][A-Za-z0-9_.\-]*)[^"]*"|name\s*=\s*"([^"]+)"', arr.group(1))
            deps = [a or b for a, b in deps]
        sub = re.search(r"(?ms)^\[package\.dependencies\]\s*$(.*?)(?=^\[|\Z)", block)
        if sub:
            deps += re.findall(r"(?m)^([A-Za-z0-9_.\-]+)\s*=", sub.group(1))
        if name:
            local = "Cargo" in text[:300] and not re.search(r"(?m)^source\s*=", head)
            out.append({"name": name.group(1), "version": ver.group(1) if ver else "", "dependencies": deps,
                        "local": local, "optional": bool(re.search(r"(?m)^optional\s*=\s*true", head))})
    return out, "line-reader"


def _npm_lock(text):
    data = json.loads(text)
    pkgs, edges = {}, []
    if isinstance(data.get("packages"), dict):  # lockfile v2 / v3
        for key, p in data["packages"].items():
            if not key:
                continue
            name = p.get("name") or key.split("node_modules/")[-1]
            pkgs.setdefault(name, {"version": p.get("version", ""), "dev": bool(p.get("dev")),
                                   "optional": bool(p.get("optional"))})
            for dep in list((p.get("dependencies") or {})) + list((p.get("optionalDependencies") or {})):
                edges.append((name, dep))
    else:  # v1
        def walk(deps):
            for name, p in (deps or {}).items():
                pkgs.setdefault(name, {"version": p.get("version", ""), "dev": bool(p.get("dev")),
                                       "optional": bool(p.get("optional"))})
                for dep in (p.get("requires") or {}):
                    edges.append((name, dep))
                walk(p.get("dependencies"))
        walk(data.get("dependencies"))
    return pkgs, edges


def _yarn_lock(text):
    pkgs, edges = {}, []
    cur = None
    in_deps = False
    for line in text.split("\n"):
        if not line.strip() or line.startswith("#"):
            continue
        if not line.startswith(" "):
            first = line.rstrip(":").split(",")[0].strip().strip('"')
            name = first.rsplit("@", 1)[0] if not first.startswith("@") else "@" + first[1:].rsplit("@", 1)[0]
            cur = name
            pkgs.setdefault(cur, {"version": "", "dev": False, "optional": False})
            in_deps = False
            continue
        s = line.strip()
        if s.startswith("version"):
            m = re.match(r'version:?\s+"?([^"\s]+)', s)
            if m and cur:
                pkgs[cur]["version"] = m.group(1)
        elif s in ("dependencies:", "optionalDependencies:"):
            in_deps = True
        elif in_deps and line.startswith("    ") and cur:
            dep = s.split(" ")[0].strip('"').rstrip(":")
            edges.append((cur, dep))
        elif line.startswith("  ") and not line.startswith("    "):
            in_deps = False
    return pkgs, edges


def _pnpm_lock(text):
    """pnpm-lock.yaml v6-v9: package keys at two spaces; edges from the dependencies blocks under each key
    (the 'snapshots' section in v9, 'packages' before)."""
    pkgs, edges = {}, []
    section = None
    cur = None
    in_deps = False
    key = re.compile(r"^  '?/?((?:@[^/@\s]+/)?[^@/\s:']+)[@/]([^:'(\s]+)")
    for line in text.split("\n"):
        if line and not line.startswith(" "):
            section = line.rstrip(":").strip()
            cur, in_deps = None, False
            continue
        if section not in ("packages", "snapshots"):
            continue
        m = key.match(line)
        if m:
            cur = m.group(1)
            pkgs.setdefault(cur, {"version": m.group(2), "dev": False, "optional": False})
            in_deps = False
            continue
        s = line.strip()
        if line.startswith("    ") and not line.startswith("      "):
            in_deps = s in ("dependencies:", "optionalDependencies:")
        elif in_deps and line.startswith("      ") and cur and ":" in s:
            edges.append((cur, s.split(":")[0].strip("'\"")))
    return pkgs, edges


def _bun_lock(text):
    """bun.lock (text format): JSON with trailing commas; "packages": {name: ["name@version", ...]}."""
    data = json.loads(re.sub(r",(\s*[}\]])", r"\1", text))
    pkgs, edges = {}, []
    for key, entry in (data.get("packages") or {}).items():
        if isinstance(entry, list) and entry and isinstance(entry[0], str):
            ident = entry[0]
            name, _, ver = ident.rpartition("@") if not ident.startswith("@") or ident.count("@") > 1 else \
                (ident, "", "")
            name = name or key
            pkgs.setdefault(name, {"version": ver, "dev": False, "optional": False})
            meta = entry[2] if len(entry) > 2 and isinstance(entry[2], dict) else {}
            for dep in list(meta.get("dependencies") or {}) + list(meta.get("optionalDependencies") or {}):
                edges.append((name, dep))
    return pkgs, edges


def _pipfile_lock(text):
    data = json.loads(text)
    pkgs = {}
    for sec in ("default", "develop"):
        for name, p in (data.get(sec) or {}).items():
            pkgs.setdefault(pep503(name), {"version": str(p.get("version", "")).lstrip("="), "dev": sec == "develop",
                                           "optional": False})
    return pkgs, []


def _pip_compile(text):
    """requirements.txt written by pip-compile: '# via' lines give reverse edges."""
    pkgs, edges = {}, []
    cur = None
    via_block = False
    for line in text.split("\n"):
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==([^\s;\\]+)", line)
        if m:
            cur = pep503(m.group(1))
            pkgs[cur] = {"version": m.group(2), "dev": False, "optional": False}
            via_block = False
            continue
        s = line.strip()
        if s.startswith("# via"):
            rest = s[len("# via"):].strip()
            if rest and cur and not rest.startswith("-r"):
                edges.append((pep503(rest), cur))
            via_block = not rest
        elif via_block and s.startswith("#") and cur:
            src = s.lstrip("#").strip()
            if src and not src.startswith("-r"):
                edges.append((pep503(src), cur))
    return pkgs, edges


def read_lockfiles(root, max_depth=4):
    """{ecosystem: {"files": [...], "packages": {name: {...}}, "edges": [(a, b)]}} found under root."""
    out = {}
    problems = []
    base_depth = os.path.realpath(root).rstrip(os.sep).count(os.sep)
    for here, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in index_repo.SKIP_DIRS and
                         not os.path.islink(os.path.join(here, d)))
        if os.path.realpath(here).count(os.sep) - base_depth >= max_depth:
            dirs[:] = []
        for n in sorted(names):
            full = os.path.join(here, n)
            rel = os.path.relpath(full, root).replace("\\", "/")
            parser, eco = None, None
            if n == "package-lock.json" or n == "npm-shrinkwrap.json":
                parser, eco = _npm_lock, "npm"
            elif n == "yarn.lock":
                parser, eco = _yarn_lock, "npm"
            elif n == "pnpm-lock.yaml":
                parser, eco = _pnpm_lock, "npm"
            elif n == "bun.lock":
                parser, eco = _bun_lock, "npm"
            elif n == "Pipfile.lock":
                parser, eco = _pipfile_lock, "python"
            elif n in ("poetry.lock", "uv.lock", "pdm.lock"):
                eco = "python"
            elif n == "Cargo.lock":
                eco = "cargo"
            elif re.fullmatch(r"requirements[\w.-]*\.txt", n):
                text = _read(full)
                if text and "# via" in text:
                    parser, eco = _pip_compile, "python"
                else:
                    continue
            elif n == "go.mod":
                eco = "go"
            else:
                continue
            text = _read(full)
            if text is None:
                problems.append({"file": rel, "problem": "unreadable, a link, or larger than 20 MB"})
                continue
            entry = out.setdefault(eco, {"files": [], "packages": {}, "edges": [], "readers": []})
            try:
                if eco == "go":
                    pkgs, edges = {}, []
                    for m in re.finditer(r"(?m)^\s*(?:require\s+)?([a-z0-9.\-]+\.[a-z]+/\S+)\s+(v\S+)(\s*//\s*indirect)?",
                                         text):
                        pkgs[m.group(1)] = {"version": m.group(2), "dev": False, "optional": False,
                                            "indirect": bool(m.group(3))}
                    if not any(p.get("indirect") for p in pkgs.values()):
                        if not pkgs:
                            continue
                    pkgs = {k: v for k, v in pkgs.items() if v.get("indirect")}
                    if not pkgs:
                        continue
                    reader = "go.mod // indirect"
                elif parser is None:
                    rows, reader = _toml_packages(text)
                    pkgs = {(pep503(r["name"]) if eco == "python" else r["name"]): {
                        "version": r["version"], "dev": r.get("category") == "dev", "optional": r.get("optional",
                                                                                                        False)}
                            for r in rows if not r.get("local")}
                    edges = [((pep503(r["name"]) if eco == "python" else r["name"]),
                              (pep503(d) if eco == "python" else d)) for r in rows for d in r["dependencies"]]
                else:
                    pkgs, edges = parser(text)
                    reader = n
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                problems.append({"file": rel, "problem": f"could not be read: {type(e).__name__}"})
                continue
            entry["files"].append(rel)
            entry["readers"].append(reader)
            for k, v in pkgs.items():
                entry["packages"].setdefault(k, v)
            entry["edges"] += edges
    for entry in out.values():
        entry["edges"] = sorted(set(entry["edges"]))
    return out, problems


# ---------------------------------------------------------------------------------------------
# per-app facts
# ---------------------------------------------------------------------------------------------

def _docker_runtimes(intel):
    out = {}
    for d in ((intel or {}).get("deployment") or {}).get("dockerfiles", []):
        for img in d.get("from", []):
            m = re.match(r"^(?:docker\.io/)?(?:library/)?(python|node|golang|openjdk|eclipse-temurin|ruby|php)"
                         r":(\d+(?:\.\d+)?)", img)
            if m:
                rt = {"golang": "go", "openjdk": "java", "eclipse-temurin": "java"}.get(m.group(1), m.group(1))
                out.setdefault(rt, []).append({"spec": m.group(2), "file": d["path"], "via": "Dockerfile FROM"})
    return out


def app_facts(app, path, intel=None, index=None):
    stack = CD.scan_manifests(path)
    root = os.path.realpath(path)
    for row in _pipfile(root):
        stack["constraints"].setdefault(row["name"], []).append(row)
        if "Pipfile" not in stack["files"]:
            stack["files"].append("Pipfile")
    stack["files"] = [os.path.relpath(f, root).replace("\\", "/") if os.path.isabs(f) else f for f in stack["files"]]
    for rt, rows in _docker_runtimes(intel).items():
        for r in rows:
            stack["runtime_constraints"].setdefault(rt, []).append({"spec": r["spec"], "file": r["file"]})
            stack["runtimes"].setdefault(rt, r["spec"])
    locks, lock_problems = read_lockfiles(path)
    if index is None:
        index = index_repo.build(path)
    return {"app": app, "path": root, "stack": stack, "locks": locks, "lock_problems": lock_problems,
            "index": index, "intel": intel}


def _pipfile(root):
    """[packages] and [dev-packages] of a Pipfile (check_dependencies.py does not read Pipfiles)."""
    out = []
    path = os.path.join(root, "Pipfile")
    text = _read(path) if os.path.isfile(path) else None
    if not text:
        return out
    section = None
    for line in text.split("\n"):
        s = line.split("#")[0].strip()
        m = re.match(r"^\[([^\]]+)\]$", s)
        if m:
            section = m.group(1)
            continue
        m = re.match(r'^"?([A-Za-z0-9][A-Za-z0-9._-]*)"?\s*=\s*(.+)$', s)
        if m and section in ("packages", "dev-packages"):
            spec = m.group(2).strip().strip('"')
            out.append({"name": m.group(1), "spec": "*" if spec.startswith("{") else spec,
                        "kind": "dev" if section == "dev-packages" else "dependency", "file": "Pipfile",
                        "ecosystem": "python"})
    return out


def _declared_names(stack):
    """{normalised name: [constraint rows]} for runtime (non-dev) and dev constraints."""
    out = {}
    for name, rows in stack.get("constraints", {}).items():
        eco = rows[0].get("ecosystem") if rows else "npm"
        key = pep503(name) if eco == "python" else name
        out.setdefault(key, []).extend(dict(r, name=name) for r in rows)
    return out


def _internal_python_tops(index):
    tops = set()
    for f in index.get("files", []):
        p = f["path"]
        if p.endswith(".py"):
            parts = p.split("/")
            for i in range(len(parts)):
                tops.add(parts[i].replace(".py", ""))
    return tops


def classify_app(f):
    """Direct, indirect, optional, missing, transitive-only, unlocked for one app."""
    stack, locks, index = f["stack"], f["locks"], f["index"]
    declared = _declared_names(stack)
    direct = {}
    for key, rows in sorted(declared.items()):
        kinds = sorted({r["kind"] for r in rows})
        direct[key] = {"name": rows[0]["name"], "ecosystem": rows[0].get("ecosystem"), "kinds": kinds,
                       "specs": sorted({r["spec"] for r in rows}), "files": sorted({r["file"] for r in rows})}
    locked = {}
    edges = []
    for eco, e in locks.items():
        for name, p in e["packages"].items():
            locked[name] = dict(p, ecosystem=eco)
        edges += [(a, b, eco) for a, b in e["edges"]]
    # indirect: locked, not declared; find the direct dependency that brings it in (BFS over lock edges)
    adj = {}
    for a, b, _ in edges:
        adj.setdefault(a, set()).add(b)
    via = {}
    for d in direct:
        seen = {d}
        todo = [d]
        while todo:
            x = todo.pop()
            for y in sorted(adj.get(x, ())):
                if y not in seen:
                    seen.add(y)
                    via.setdefault(y, d)
                    todo.append(y)
    indirect = {}
    for name, p in sorted(locked.items()):
        if name in direct:
            continue
        indirect[name] = {"version": p.get("version"), "ecosystem": p["ecosystem"], "via": via.get(name),
                          "dev": p.get("dev", False), "optional": p.get("optional", False)}
    optional = sorted({k for k, v in direct.items() if "optional" in v["kinds"]} |
                      {p for fl in index.get("files", []) for p in fl.get("optional_packages", [])})
    # imports seen in code
    stdlib = set(getattr(sys, "stdlib_module_names", ())) or CD.PY_STDLIB_FALLBACK
    internal_py = _internal_python_tops(index)
    langs = {fl["path"]: fl["language"] for fl in index.get("files", [])}
    opt_by_file = {fl["path"]: set(fl.get("optional_packages", [])) for fl in index.get("files", [])}
    missing, transitive_only, satisfied = [], [], 0
    for pkg, files in sorted(index.get("external_imports", {}).items()):
        if not pkg or pkg.startswith("/"):
            continue  # absolute asset paths ("/assets/logo.svg") are not packages
        lang = langs.get(files[0], "other")
        test_only = all(re.search(r"(^|/)(tests?|__tests__|spec|e2e)/|test_|_test\.|\.test\.|\.spec\.|conftest", x)
                        for x in files)
        is_optional = all(pkg in opt_by_file.get(x, ()) for x in files)
        if lang == "python":
            if pkg in stdlib or pkg in internal_py or pkg.startswith("_"):
                continue
            cands = py_dist_candidates(pkg)
            if cands & set(direct):
                satisfied += 1
                continue
            hit = cands & set(locked)
            row = {"import": pkg, "files": files[:5], "language": lang, "test_only": test_only,
                   "optional": is_optional, "candidates": sorted(cands)}
        elif lang in ("javascript", "typescript"):
            if pkg in CD.NODE_BUILTINS or pkg.startswith(("node:", "bun:", "virtual:", "~", "@/", "#")):
                continue
            if pkg in direct or pkg in (index.get("aliases", {}).get("workspace_packages") or {}):
                satisfied += 1
                continue
            if pkg.startswith("@types/"):
                continue
            hit = {pkg} & set(locked)
            row = {"import": pkg, "files": files[:5], "language": lang, "test_only": test_only,
                   "optional": is_optional}
        elif lang == "go":
            if any(pkg == d or pkg.startswith(d + "/") for d in direct):
                satisfied += 1
                continue
            hit = {d for d in locked if pkg == d or pkg.startswith(d + "/")}
            row = {"import": pkg, "files": files[:5], "language": lang, "test_only": test_only, "optional": False}
        else:
            continue  # rust / java: package-to-artifact mapping is not reliable enough to call anything missing
        if hit:
            row["provided_by"] = sorted(hit)
            row["via"] = sorted({indirect.get(h, {}).get("via") or "?" for h in hit})
            row["basis"] = "lockfile"
            transitive_only.append(row)
            continue
        eco = "python" if lang == "python" else "npm" if lang in ("javascript", "typescript") else None
        wanted = cands if lang == "python" else {pkg}
        providers = sorted(d for d in direct if set(pep503(x) if eco == "python" else x for x in
                                                    KNOWN_PROVIDERS.get(eco or "", {}).get(d, ())) & wanted)
        if providers and not locks.get(eco or ""):
            row["provided_by"] = sorted(wanted & set(pep503(x) if eco == "python" else x for d in providers
                                                     for x in KNOWN_PROVIDERS[eco][d]))
            row["via"] = providers
            row["basis"] = "built-in table of well-known package requirements (no lockfile to confirm)"
            transitive_only.append(row)
        else:
            missing.append(row)
    unlocked = []
    for eco, e in locks.items():
        if eco == "go":
            continue
        for key, d in direct.items():
            if d["ecosystem"] in ({"npm": "npm", "python": "python", "cargo": "cargo"}.get(eco),) and \
                    key not in e["packages"] and "dev" not in d["kinds"] and not d["specs"][0].startswith(
                        ("file:", "link:", "workspace:", "git", "http", "-e")):
                unlocked.append({"package": d["name"], "lockfiles": e["files"]})
    # cycles: real file-to-file import loops; module-level loops are coupling between folders
    file_graph = {fl["path"]: fl.get("imports", []) for fl in index.get("files", []) if fl.get("imports")}
    file_cycles = find_cycles(file_graph)
    pkg_cycles = find_cycles({a: sorted(b) for a, b in adj.items()})
    return {"direct": direct, "indirect": indirect, "optional": optional, "missing": missing,
            "transitive_only": transitive_only, "unlocked": unlocked, "imports_satisfied": satisfied,
            "module_cycles": index.get("module_cycles", []), "file_cycles": file_cycles[:20],
            "package_cycles": pkg_cycles[:20],
            "lockfiles": {eco: e["files"] for eco, e in locks.items()},
            "import_coverage": index.get("import_coverage", {}), "index_complete": index.get("complete", True)}


# ---------------------------------------------------------------------------------------------
# across apps
# ---------------------------------------------------------------------------------------------

def build(facts):
    """facts: {app: app_facts(...)} -> the graph report."""
    apps = sorted(facts)
    per = {a: classify_app(facts[a]) for a in apps}
    nodes, edges = {}, []

    def node(nid, kind, label, **extra):
        nodes.setdefault(nid, dict({"id": nid, "kind": kind, "label": label}, **extra))

    for a in apps:
        node(f"app:{a}", "app", a)
        c = per[a]
        for key, d in c["direct"].items():
            nid = f"pkg:{d['ecosystem']}:{key}"
            node(nid, "package", d["name"], ecosystem=d["ecosystem"])
            edges.append({"from": f"app:{a}", "to": nid, "kind": "direct", "spec": ", ".join(d["specs"]),
                          "scope": ",".join(d["kinds"])})
        for key, d in c["indirect"].items():
            nid = f"pkg:{d['ecosystem']}:{key}"
            node(nid, "package", key, ecosystem=d["ecosystem"])
            src = f"pkg:{d['ecosystem']}:{d['via']}" if d.get("via") else f"app:{a}"
            edges.append({"from": src, "to": nid, "kind": "indirect", "app": a, "version": d.get("version")})
        for row in c["missing"]:
            nid = f"missing:{a}:{row['import']}"
            node(nid, "missing", row["import"])
            edges.append({"from": f"app:{a}", "to": nid, "kind": "missing"})
        for m, deps in sorted(((facts[a]["index"].get("modules") or {}).items())):
            for d in deps.get("depends_on", []):
                edges.append({"from": f"mod:{a}:{m}", "to": f"mod:{a}:{d}", "kind": "internal"})
                node(f"mod:{a}:{m}", "module", f"{a}:{m}")
                node(f"mod:{a}:{d}", "module", f"{a}:{d}")
        for rt, rows in sorted(facts[a]["stack"].get("runtime_constraints", {}).items()):
            node(f"runtime:{rt}", "runtime", rt)
            for r in rows:
                edges.append({"from": f"app:{a}", "to": f"runtime:{rt}", "kind": "runtime", "spec": r["spec"],
                              "file": r.get("file")})
        for rt in sorted(facts[a]["stack"].get("runtimes", {})):
            if rt not in facts[a]["stack"].get("runtime_constraints", {}):
                node(f"runtime:{rt}", "runtime", rt)
                edges.append({"from": f"app:{a}", "to": f"runtime:{rt}", "kind": "runtime", "spec": "*"})
        for s in ((facts[a].get("intel") or {}).get("external_services") or []):
            node(f"service:{s['service']}", "service", s["service"])
            ev = s["evidence"][0]
            edges.append({"from": f"app:{a}", "to": f"service:{s['service']}", "kind": "external-service",
                          "evidence": f"{ev['path']}:{ev['line']} ({ev['via']})"})
    # shared packages
    users = {}
    for a in apps:
        for key, d in per[a]["direct"].items():
            users.setdefault((d["ecosystem"], key), {})[a] = {"how": "direct", "specs": d["specs"],
                                                            "kinds": d["kinds"]}
        for key, d in per[a]["indirect"].items():
            users.setdefault((d["ecosystem"], key), {}).setdefault(a, {"how": "indirect", "version": d["version"]})
    shared = []
    for (eco, key), by in sorted(users.items()):
        if len(by) > 1:
            shared.append({"package": key, "ecosystem": eco, "apps": by})
    # conflicts (reusing v2.2's range arithmetic for direct constraints and runtimes)
    stacks = {a: facts[a]["stack"] for a in apps}
    conflicts = []
    CD._version_conflicts(stacks, conflicts)
    CD._runtime_conflicts(stacks, conflicts)
    for s in shared:
        if s["ecosystem"] != "python":
            continue
        locked = {a: v.get("version") for a, v in s["apps"].items() if v["how"] == "indirect" and v.get("version")}
        if len(set(locked.values())) > 1:
            specs = [f"=={v}" for v in locked.values()]
            verdict, why, _ = versions.all_overlap(specs, "python")
            conflicts.append(make_conflict(
                "dependency", "locked-version", s["package"], list(locked), "low",
                f"{s['package']} is locked at different versions: " + ", ".join(f"{a}={v}" for a, v in
                                                                               sorted(locked.items())) +
                ". One Python environment holds one version.",
                ["Re-lock the merged project and run both apps' tests against the chosen version"],
                "Let the resolver pick one version for the merged lockfile; test both features against it"))
    for a in apps:
        for row in per[a]["missing"]:
            sev = "low" if row["optional"] or row["test_only"] else "high"
            conflicts.append(make_conflict(
                "dependency", "missing-dependency", f"{a}:{row['import']}", [a], sev,
                f"{a} imports '{row['import']}' ({', '.join(row['files'][:3])}) but no manifest declares it and no "
                "lockfile provides it" + (" (optional import)" if row["optional"] else "") +
                (" (tests only)" if row["test_only"] else ""),
                ["Declare the package (and pin it)", "Remove the import if the code is dead"],
                "Declare it in the merged manifest; an undeclared import fails at start-up"))
        for row in per[a]["transitive_only"]:
            conflicts.append(make_conflict(
                "dependency", "transitive-only", f"{a}:{row['import']}", [a], "low",
                f"{a} imports '{row['import']}' which only arrives through {', '.join(row['via'])} "
                f"(basis: {row.get('basis', 'lockfile')})",
                ["Declare it directly with the version range the code needs"],
                "Declare direct imports explicitly; a dependency's upgrade can remove it"))
        for row in per[a]["unlocked"]:
            conflicts.append(make_conflict(
                "dependency", "unlocked", f"{a}:{row['package']}", [a], "low",
                f"{a} declares {row['package']} but {', '.join(row['lockfiles'])} does not contain it (stale lock)",
                ["Regenerate the lockfile (with approval: it may need the network)"], "Re-lock before merging"))
        for cyc in per[a]["file_cycles"]:
            conflicts.append(make_conflict(
                "dependency", "circular-import", f"{a}:{'->'.join(cyc)}", [a], "medium",
                f"files of {a} import each other in a loop: " + " -> ".join(cyc) +
                " (can fail at import time, and blocks moving one file without the other)",
                ["Move the shared part into its own module", "Invert one dependency (interface / callback)",
                 "Import inside the function that needs it"],
                "Break the cycle before moving these files into the merged app"))
        for cyc in per[a]["module_cycles"]:
            conflicts.append(make_conflict(
                "dependency", "module-coupling", f"{a}:{'->'.join(cyc)}", [a], "info",
                f"folders of {a} depend on each other in both directions: " + " -> ".join(cyc) +
                " (no single file imports in a loop unless listed as circular-import)",
                ["Keep these folders together when moving features"], "Information for slicing the work"))
        for cyc in per[a]["package_cycles"][:5]:
            conflicts.append(make_conflict(
                "dependency", "circular-package", f"{a}:{'->'.join(cyc)}", [a], "info",
                f"packages in {a}'s lockfile depend on each other in a loop: " + " -> ".join(cyc),
                ["None needed unless the resolver fails; package managers handle these"], "Information only"))
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    conflicts.sort(key=lambda c: (order[c["severity"]], c["id"]))
    services = {}
    for e in edges:
        if e["kind"] == "external-service":
            services.setdefault(e["to"].split(":", 1)[1], []).append(e["from"].split(":", 1)[1])
    runtimes = {a: {rt: [r["spec"] for r in rows] for rt, rows in facts[a]["stack"].get("runtime_constraints",
                                                                                         {}).items()}
                for a in apps}
    for a in apps:
        for rt in facts[a]["stack"].get("runtimes", {}):
            runtimes[a].setdefault(rt, ["*"])
    return {
        "tool": "dep_graph.py", "version": TOOL_VERSION, "apps": apps,
        "summary": {a: {"direct": len(per[a]["direct"]), "indirect": len(per[a]["indirect"]),
                        "optional": len(per[a]["optional"]), "missing": len(per[a]["missing"]),
                        "transitive_only": len(per[a]["transitive_only"]), "unlocked": len(per[a]["unlocked"]),
                        "module_cycles": len(per[a]["module_cycles"]), "file_cycles": len(per[a]["file_cycles"]),
                        "lockfiles": per[a]["lockfiles"]}
                    for a in apps},
        "per_app": per, "shared": shared, "runtimes": runtimes, "external_services": services,
        "conflicts": conflicts,
        "graph": {"nodes": sorted(nodes.values(), key=lambda n: n["id"]),
                  "edges": sorted(edges, key=lambda e: (e["from"], e["to"], e["kind"]))},
        "limits": ["imports are static (index_repo.py): plugins, config-loaded and computed imports are not seen",
                   "Java and Rust imports are not mapped to artifacts, so nothing is called missing for them",
                   "pnpm-lock.yaml is read for names and versions only (no edges)",
                   "a lockfile records what was resolved once; it is not re-resolved here (no network)"],
    }


def to_dot(report):
    colors = {"app": "lightblue", "package": "white", "runtime": "lightyellow", "service": "lightpink",
              "missing": "red", "module": "lightgrey"}
    lines = ["digraph deps {", '  rankdir=LR; node [shape=box, style=filled, fontsize=10];']
    for n in report["graph"]["nodes"]:
        lines.append(f'  "{n["id"]}" [label="{n["label"]}", fillcolor="{colors.get(n["kind"], "white")}"];')
    style = {"indirect": "dashed", "missing": "bold", "internal": "dotted", "runtime": "solid",
             "external-service": "solid", "direct": "solid"}
    for e in report["graph"]["edges"]:
        label = e.get("spec") or e.get("version") or ""
        lines.append(f'  "{e["from"]}" -> "{e["to"]}" [style={style.get(e["kind"], "solid")}'
                     + (f', label="{label}"' if label else "") + "];")
    lines.append("}")
    return "\n".join(lines) + "\n"


def _mid(s):
    return re.sub(r"[^A-Za-z0-9_]", "_", s)


def to_mermaid(report, max_packages=60):
    """A readable view: apps, runtimes, services, shared / conflicting / missing packages only."""
    interesting = {s["package"] for s in report["shared"]}
    for c in report["conflicts"]:
        interesting.add(c["subject"].split(":")[-1])
    lines = ["graph LR"]
    for a in report["apps"]:
        lines.append(f'  app_{_mid(a)}["{a}"]')
    count = 0
    for e in report["graph"]["edges"]:
        if e["kind"] == "direct":
            name = e["to"].split(":")[-1]
            if name not in interesting or count >= max_packages:
                continue
            count += 1
            lines.append(f'  {_mid(e["from"])} -->|{e.get("spec", "")[:20] or "*"}| {_mid(e["to"])}["{name}"]')
        elif e["kind"] in ("runtime", "external-service"):
            label = e.get("spec", "") if e["kind"] == "runtime" else "uses"
            lines.append(f'  {_mid(e["from"])} -.->|{label[:20]}| {_mid(e["to"])}(["{e["to"].split(":", 1)[1]}"])')
        elif e["kind"] == "missing":
            lines.append(f'  {_mid(e["from"])} -->|missing| {_mid(e["to"])}["{e["to"].split(":")[-1]} (missing)"]')
    lines.append("  classDef missing fill:#f88")
    return "\n".join(dict.fromkeys(lines)) + "\n"


def to_markdown(report):
    lines = ["# Dependency graph", "", "| app | direct | indirect | optional | missing | transitive-only | "
             "unlocked | import cycles | lockfiles |", "|---|---|---|---|---|---|---|---|---|"]
    for a, s in report["summary"].items():
        locks = "; ".join(f for fs in s["lockfiles"].values() for f in fs) or "none"
        lines.append(f"| {a} | {s['direct']} | {s['indirect']} | {s['optional']} | {s['missing']} | "
                     f"{s['transitive_only']} | {s['unlocked']} | {s['file_cycles']} | {locks} |")
    lines += ["", "## Conflicts and findings", ""]
    for c in report["conflicts"]:
        lines.append(f"- **{c['severity']}** `{c['kind']}` {c['subject']}: {c['detail']}")
    if not report["conflicts"]:
        lines.append("- none")
    lines += ["", "## Shared packages", ""]
    for s in report["shared"][:80]:
        lines.append(f"- {s['package']} ({s['ecosystem']}): " + "; ".join(
            f"{a} {v['how']} {', '.join(v.get('specs') or [v.get('version') or ''])}" for a, v in s["apps"].items()))
    lines += ["", "## Runtimes and external services", ""]
    for a, rts in report["runtimes"].items():
        lines.append(f"- {a}: " + (", ".join(f"{rt} {'/'.join(v)}" for rt, v in rts.items()) or "none found"))
    for svc, users in sorted(report["external_services"].items()):
        lines.append(f"- service {svc}: {', '.join(sorted(set(users)))}")
    lines += ["", "## Limits", ""] + [f"- {x}" for x in report["limits"]]
    return "\n".join(lines) + "\n"


def from_mixer(mixer_dir):
    project = load_json(os.path.join(mixer_dir, "project.json"))
    root = os.path.dirname(os.path.abspath(mixer_dir.rstrip("/")))
    facts = {}
    for s in project.get("sources", []):
        loc = s.get("local_path")
        if not loc:
            continue
        path = loc if os.path.isabs(loc) else os.path.join(root, loc)
        if not os.path.isdir(path):
            continue
        folder = os.path.join(mixer_dir, "sources", f"{s['id']}-{s.get('slug', '')}")
        intel = load_json(os.path.join(folder, "intel.json")) if os.path.exists(os.path.join(folder, "intel.json")) \
            else None
        idx = load_json(os.path.join(folder, "index.json")) if os.path.exists(os.path.join(folder, "index.json")) \
            else None
        facts[s["id"]] = app_facts(s["id"], path, intel, idx)
    return facts


def _write(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def main(argv=None):
    p = argparse.ArgumentParser(description="Dependency graph across source apps.")
    p.add_argument("--source", action="append", default=[], metavar="APP=PATH")
    p.add_argument("--intel", action="append", default=[], metavar="APP=INTEL_JSON")
    p.add_argument("--mixer")
    p.add_argument("--out", required=True)
    p.add_argument("--dot")
    p.add_argument("--mermaid")
    p.add_argument("--md")
    args = p.parse_args(argv)
    intels = {}
    for item in args.intel:
        a, _, path = item.partition("=")
        try:
            intels[a] = load_json(path)
        except (OSError, ValueError) as e:
            print(f"error: cannot read {path}: {e}")
            return 2
    if args.mixer:
        facts = from_mixer(args.mixer)
    else:
        facts = {}
        for item in args.source:
            a, _, path = item.partition("=")
            if not a or not os.path.isdir(path):
                print(f"error: expected APP=FOLDER, got {item!r}")
                return 2
            facts[a] = app_facts(a, path, intels.get(a))
    if not facts:
        print("error: no source folders to analyse")
        return 2
    report = build(facts)
    _write(args.out, json.dumps(report, indent=1) + "\n")
    if args.dot:
        _write(args.dot, to_dot(report))
    if args.mermaid:
        _write(args.mermaid, to_mermaid(report))
    if args.md:
        _write(args.md, to_markdown(report))
    bad = [c for c in report["conflicts"] if c["severity"] in ("critical", "high")]
    print(f"{len(report['graph']['nodes'])} nodes, {len(report['graph']['edges'])} edges, "
          f"{len(report['shared'])} shared package(s), {len(report['conflicts'])} finding(s) "
          f"({len(bad)} high or critical) -> {args.out}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

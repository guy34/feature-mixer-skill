#!/usr/bin/env python3
"""Code-level security audit of a source or of the built app (Feature Mixer 3.0).

Usage:
    python3 security_audit.py FOLDER --out security-audit.json [--md security-audit.md] [--intel intel.json]
        [--tool-json bandit=bandit.json] [--tool-json semgrep=semgrep.json] [--tool-json npm-audit=audit.json]
        [--tool-json pip-audit=audit.json] [--fail-on high]

Complements scan_source.py (which looks for secrets and AI-directed text before anything is read).
This reads the code for weaknesses:

  injection        SQL built from strings passed to execute()/query(); shell commands built from
                   strings; eval / exec / new Function on computed input; template rendering of
                   request input; path traversal and open redirects from request input
  credentials      hard-coded secrets and keys (SECRET_KEY = "...", session secrets), connection strings
                   with passwords
  deserialization  pickle / marshal / yaml.load without a safe loader on computed input
  tls              certificate verification turned off
  authentication   JWTs decoded without verification, weak password hashing (md5 / sha1),
                   predictable tokens from random / Math.random
  authorization    state-changing routes with no auth marker (needs --intel; potential only)
  configuration    debug mode on, CORS open to any origin with credentials, ALLOWED_HOSTS = ['*'],
                   insecure cookies
  permissions      world-writable modes (0o777 / chmod 777), containers running as root,
                   CI workflows with write-all permissions, privileged containers
  data exposure    passwords or tokens written to logs; .env files with values committed
  dependency       vulnerabilities from audit tools you ran (--tool-json), unpinned dependencies

Each finding is "confirmed" or "potential":
  confirmed  the weak construct is definitely in the code (for example yaml.load(x) with no safe loader,
             verify=False, a literal secret assigned to SECRET_KEY, a shell command built from a request
             value in the same function). Exploitability is NOT shown by execution.
  potential  the construct needs context to judge (a computed value that may or may not be user input, a
             route whose auth may be applied elsewhere).

Python is parsed with ast and taint is followed within one function (request.* / input() / sys.argv
assigned to local names). JavaScript / TypeScript are read by tokens (lexical). Other languages: secrets
and configuration only. A clean report is not proof of safety.

Exit codes: 0 no confirmed finding at or above --fail-on (default high), 1 otherwise, 2 bad input.
Standard library only, Python 3.8+, no network; external tools are only read from JSON you provide.
"""

import argparse
import ast
import json
import os
import re
import sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import intel_lang as L  # noqa: E402
from intel_common import parse_python  # noqa: E402
from index_repo import LANG, Walker  # noqa: E402
from mixerlib import CONNECTION_STRING, PLACEHOLDER, find_secrets, load_json, redact_text  # noqa: E402

TOOL_VERSION = "3.3.0"
SEV = ("critical", "high", "medium", "low", "info")
# Remote input (a request from anyone) makes an injection finding "confirmed"; local input (the person running a
# command: argv, input(), environment variables) only "potential", because that person can run code anyway.
TAINT_SOURCES = re.compile(r"^(request\.(args|form|values|json|get_json|cookies|headers|data|files|GET|POST|body|"
                           r"query_params|path_params|query|params)|flask\.request)")
LOCAL_SOURCES = re.compile(r"^(input|sys\.argv|os\.environ|os\.getenv)")
SQL_SINKS = {"execute", "executemany", "executescript", "raw", "text", "query", "mogrify"}
SHELL_SINKS = {"system", "popen", "call", "run", "Popen", "check_output", "check_call", "getoutput",
               "getstatusoutput"}
SECRET_NAMES = re.compile(r"(?i)^(secret(_key)?|.*_secret|.*api_?key|.*_token|password|passwd|jwt_secret|"
                          r"signing_key|private_key|session_secret|cookie_secret)$")
DEV_VALUES = re.compile(r"(?i)^(dev|development|test|testing|secret|changeme|change-me|changethis|change_this|insecure|"
                        r"your[-_].*|xxx+|default)$")
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec|fixtures?|examples?|docs?)/|test_[^/]*$|_test\.|\.test\.|"
                       r"\.spec\.|conftest\.py$|\.dist-info/|\.(md|rst|txt)$")
GENERATED_JS = re.compile(r"\.min\.js$|[.-]bundle\.js$|-[A-Za-z0-9_-]{8}\.js$|(^|/)(dist|build|vendor)/")
SETTINGS_FILE = re.compile(r"(^|/)(settings|config|conf|production|prod|base|local)(_\w+)?\.py$|(^|/)settings/")


class Findings:
    def __init__(self):
        self.items = []

    def add(self, rule, category, severity, classification, path, line, title, why, fix, snippet=""):
        self.items.append({"rule": rule, "category": category, "severity": severity,
                           "classification": classification, "path": path, "line": line, "title": title,
                           "why": why, "fix": fix, "snippet": redact_text(snippet.strip())[:160],
                           "in_test_code": bool(TEST_PATH.search(path))})


def _dotted(n):
    return L._dotted(n)


HTTP_CALLS = {"get", "post", "put", "patch", "delete", "head", "options", "request", "stream", "send", "urlopen",
              "Client", "AsyncClient", "Session", "ClientSession", "fetch"}


def _http_call(fn):
    """verify=False matters only on HTTP client calls (requests, httpx, aiohttp, a session or client object)."""
    parts = fn.split(".")
    if parts[-1] not in HTTP_CALLS:
        return False
    return len(parts) == 1 or bool(re.search(r"(?i)^(requests|httpx|aiohttp|urllib3|session|client|http|s|sess)$|"
                                             r"session|client|http", ".".join(parts[:-1])))


STRONG_SECRET_NAME = re.compile(r"(?i)secret|passw|api_?key|signing_?key|private_?key")


def _secret_like(name, value):
    """A literal that plausibly is a credential (not a tokenizer marker, a placeholder or a regex). Phrases count
    for names that say secret / password / key (session secrets are often phrases), not for *_token names."""
    if DEV_VALUES.match(value):
        return True
    strong = bool(STRONG_SECRET_NAME.search(name))
    if PLACEHOLDER.search(value) or (re.search(r"\s", value) and not strong) or \
            re.match(r"^[\[<{(].*[\]>})]$", value) or \
            re.search(r"\\[wdsWDSbB]|[\[\](){}|^$*+?]", value):  # regular expressions and templates
        return False
    if re.search(r"(?i)(pad|eos|bos|unk|cls|sep|mask|start|end|csrf)_?token$", name):
        return False
    return len(value) >= (6 if strong else 8)


def _is_const_str(n):
    return isinstance(n, ast.Constant) and isinstance(n.value, str)


def _formatted(n):
    """True when a string is built at run time (f-string, %, +, .format)."""
    if isinstance(n, ast.JoinedStr):
        return any(isinstance(v, ast.FormattedValue) for v in n.values)
    if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Mod, ast.Add)):
        return True
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "format":
        return True
    return False


def _names_in(n):
    return {x.id for x in ast.walk(n) if isinstance(x, ast.Name)} | {_dotted(x) for x in ast.walk(n)
                                                                      if isinstance(x, ast.Attribute)}


class _PyAudit(ast.NodeVisitor):
    def __init__(self, path, text, out):
        self.path, self.out = path, out
        self.lines = text.split("\n")
        self.tainted_stack = [set()]
        self.func_stack = []

    def _src(self, node):
        ln = getattr(node, "lineno", 0)
        return self.lines[ln - 1] if 0 < ln <= len(self.lines) else ""

    def _tainted(self, node):
        names = _names_in(node)
        if any(TAINT_SOURCES.match(n) for n in names):
            return True
        return bool(names & self.tainted_stack[-1])

    def _local(self, node):
        return any(LOCAL_SOURCES.match(n) for n in _names_in(node))

    def _enter(self, node):
        params = set()
        is_handler = any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in
                         L.HTTP_METHODS + ("route", "api_route") for d in node.decorator_list)
        if is_handler:  # FastAPI-style handler parameters come from the request
            params = {a.arg for a in node.args.args + node.args.kwonlyargs}
        self.tainted_stack.append(set(params))
        self.func_stack.append(node)
        self.generic_visit(node)
        self.func_stack.pop()
        self.tainted_stack.pop()

    def visit_FunctionDef(self, node):
        self._enter(node)

    def visit_AsyncFunctionDef(self, node):
        self._enter(node)

    def visit_Assign(self, node):
        if self._tainted(node.value):
            for t in node.targets:
                for n in ast.walk(t):
                    if isinstance(n, ast.Name):
                        self.tainted_stack[-1].add(n.id)
        if isinstance(node.value, ast.BoolOp) and isinstance(node.value.op, ast.Or) and \
                _is_const_str(node.value.values[-1]):
            tname = next((t.id if isinstance(t, ast.Name) else t.attr for t in node.targets
                          if isinstance(t, (ast.Name, ast.Attribute))), "")
            lit = node.value.values[-1].value
            if SECRET_NAMES.match(tname or "") and STRONG_SECRET_NAME.search(tname) and _secret_like(tname, lit):
                self.out.add("fallback-secret", "credentials", "medium", "confirmed", self.path, node.lineno,
                             f"{tname} falls back to a literal when the environment does not set it",
                             "A deployment that forgets the variable silently runs with a secret everyone can read",
                             "Fail at start-up when the variable is missing instead of using a default", self._src(node))
        for t in node.targets:
            name = t.id if isinstance(t, ast.Name) else t.attr if isinstance(t, ast.Attribute) else \
                (L.subscript_key(t).value if isinstance(t, ast.Subscript) and
                 isinstance(L.subscript_key(t), ast.Constant) else None)
            if isinstance(name, str) and SECRET_NAMES.match(name) and _is_const_str(node.value) and \
                    len(node.value.value) >= 3:
                v = node.value.value
                if not _secret_like(name, v):
                    continue
                weak = bool(DEV_VALUES.match(v))
                self.out.add("hardcoded-secret", "credentials", "medium" if weak else "high", "confirmed",
                             self.path, node.lineno, f"literal value assigned to {name}",
                             "A secret in the code is shared with everyone who can read it and cannot be rotated "
                             "without a release" + ("; this one is a well-known development value" if weak else ""),
                             f"Read {name} from the environment or a secret store; fail at start-up if it is missing",
                             self._src(node))
            if name in ("DEBUG",) and isinstance(node.value, ast.Constant) and node.value.value is True and \
                    SETTINGS_FILE.search(self.path):
                self.out.add("debug-enabled", "configuration", "medium", "confirmed", self.path, node.lineno,
                             "DEBUG = True", "Debug mode exposes stack traces, settings and sometimes a console",
                             "Read DEBUG from the environment and default to False", self._src(node))
            if name == "ALLOWED_HOSTS" and isinstance(node.value, (ast.List, ast.Tuple)) and any(
                    _is_const_str(e) and e.value == "*" for e in node.value.elts):
                self.out.add("allowed-hosts-any", "configuration", "medium", "potential", self.path, node.lineno,
                             "ALLOWED_HOSTS includes '*'", "Any Host header is accepted (host header attacks)",
                             "List the real host names", self._src(node))
            if name in ("SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE", "SESSION_COOKIE_HTTPONLY") and \
                    isinstance(node.value, ast.Constant) and node.value.value is False:
                self.out.add("insecure-cookie", "configuration", "medium", "confirmed", self.path, node.lineno,
                             f"{name} = False", "Cookies can be sent over plain HTTP or read by scripts",
                             f"Set {name} = True in production", self._src(node))
        self.generic_visit(node)

    def visit_Call(self, node):
        fn = _dotted(node.func)
        short = fn.split(".")[-1]
        args = list(node.args) + [k.value for k in node.keywords]
        src = self._src(node)
        first = node.args[0] if node.args else None
        if short in SQL_SINKS and first is not None and (_formatted(first) or (
                isinstance(first, ast.Name) and first.id in self.tainted_stack[-1])):
            tainted = self._tainted(first)
            self.out.add("sql-injection", "injection", "high" if tainted else "medium",
                         "confirmed" if tainted else "potential", self.path, node.lineno,
                         "SQL built from a string at run time" + (" with request input" if tainted else ""),
                         "Values formatted into SQL can change the query (SQL injection)",
                         "Use parameters: execute(\"... WHERE id = ?\", (value,))", src)
        if (fn.startswith(("os.", "subprocess.", "commands.")) and short in SHELL_SINKS) or fn in ("os.system",):
            shell = any(k.arg == "shell" and isinstance(k.value, ast.Constant) and k.value.value is True
                        for k in node.keywords)
            built = first is not None and not _is_const_str(first) and not isinstance(first, (ast.List, ast.Tuple))
            if fn in ("os.system", "os.popen") or shell:
                if built:
                    tainted = self._tainted(first)  # remote input only; local input stays potential
                    self.out.add("command-injection", "injection", "critical" if tainted else "high",
                                 "confirmed" if tainted else "potential", self.path, node.lineno,
                                 "shell command built at run time" + (" from request input" if tainted else ""),
                                 "A shell runs whatever the string says; computed input can add commands",
                                 "Pass an argument list without shell=True; never build shell strings from input",
                                 src)
        if fn in ("os.environ.get", "os.getenv", "environ.get", "getenv") and len(node.args) > 1 and \
                _is_const_str(node.args[0]) and _is_const_str(node.args[1]) and \
                STRONG_SECRET_NAME.search(node.args[0].value) and _secret_like(node.args[0].value, node.args[1].value):
            self.out.add("fallback-secret", "credentials", "medium", "confirmed", self.path, node.lineno,
                         f"{node.args[0].value} defaults to a literal", "A missing variable silently uses a known secret",
                         "Fail at start-up when the variable is missing", src)
        if fn in ("eval", "exec", "builtins.eval", "builtins.exec") and first is not None and not _is_const_str(first):
            tainted = self._tainted(first)
            self.out.add("code-injection", "injection", "critical" if tainted else "high",
                         "confirmed" if tainted else "potential", self.path, node.lineno,
                         f"{fn}() on computed input" + (" from local input (argv / environment)" if not tainted and
                                                         self._local(first) else ""),
                         "eval / exec run arbitrary code", "Parse the data instead (json, ast.literal_eval)", src)
        if fn in ("pickle.loads", "pickle.load", "marshal.loads", "cPickle.loads", "dill.loads") and first is not None:
            tainted = self._tainted(first)
            self.out.add("insecure-deserialization", "deserialization", "high", "confirmed" if tainted else "potential",
                         self.path, node.lineno, f"{fn}() on data",
                         "Unpickling attacker-controlled bytes runs code", "Use JSON for data from outside", src)
        if fn in ("yaml.load", "yaml.load_all") and first is not None:
            loader = next((k.value for k in node.keywords if k.arg == "Loader"), None)
            if loader is None and len(node.args) > 1:
                loader = node.args[1]  # yaml.load(f, SafeLoader)
            ln = _dotted(loader) if loader is not None else ""
            if loader is None or ln.split(".")[-1] in ("Loader", "UnsafeLoader", "FullLoader"):
                self.out.add("unsafe-yaml", "deserialization", "high", "confirmed", self.path, node.lineno,
                             "yaml.load without a safe loader", "The default / full loaders can build arbitrary "
                             "Python objects", "Use yaml.safe_load", src)
        for k in node.keywords:
            if k.arg and SECRET_NAMES.match(k.arg) and _is_const_str(k.value) and len(k.value.value) >= 3 and \
                    _secret_like(k.arg, k.value.value):
                weak = bool(DEV_VALUES.match(k.value.value))
                self.out.add("hardcoded-secret", "credentials", "medium" if weak else "high", "confirmed", self.path,
                             getattr(k.value, "lineno", node.lineno), f"literal value passed as {k.arg}",
                             "A secret in the code is shared with everyone who can read it" +
                             ("; this one is a well-known development value" if weak else ""),
                             f"Read {k.arg} from the environment; fail at start-up if it is missing", src)
            if k.arg == "verify" and isinstance(k.value, ast.Constant) and k.value.value is False and \
                    _http_call(fn):
                self.out.add("tls-verify-off", "tls", "high", "confirmed", self.path, node.lineno,
                             "certificate verification disabled (verify=False)",
                             "Anyone on the network path can impersonate the server",
                             "Remove verify=False; pin a CA bundle if needed", src)
            if k.arg == "debug" and isinstance(k.value, ast.Constant) and k.value.value is True and short == "run":
                self.out.add("debug-enabled", "configuration", "high", "confirmed", self.path, node.lineno,
                             "app.run(debug=True)", "The debugger allows code execution from the browser",
                             "Never enable debug outside local development; read it from the environment", src)
        if short == "decode" and fn.startswith(("jwt.", "jose.jwt.")):
            opts = next((k.value for k in node.keywords if k.arg == "options"), None)
            if opts is not None and "verify_signature" in ast.dump(opts) and "False" in ast.dump(opts) or any(
                    k.arg == "verify" and isinstance(k.value, ast.Constant) and k.value.value is False
                    for k in node.keywords):
                self.out.add("jwt-no-verify", "authentication", "critical", "confirmed", self.path, node.lineno,
                             "JWT decoded without verifying the signature", "Anyone can forge a token",
                             "Verify the signature with a fixed algorithm list", src)
            elif not any(k.arg == "algorithms" for k in node.keywords):
                self.out.add("jwt-no-algorithms", "authentication", "medium", "potential", self.path, node.lineno,
                             "jwt.decode without an explicit algorithms list",
                             "Older libraries accept the algorithm named in the token (alg confusion)",
                             "Pass algorithms=[\"HS256\"] (or the one you use)", src)
        if fn in ("hashlib.md5", "hashlib.sha1", "md5", "sha1"):
            ctx = " ".join(_names_in(self.func_stack[-1])) if self.func_stack else ""
            if re.search(r"(?i)passw|pwd", ctx + " " + src):
                fname = self.func_stack[-1].name if self.func_stack else ""
                storing = bool(re.search(r"(?i)(set|hash|make|create|store|save|register|encrypt)_?.*passw|"
                                         r"passw.*_?(hash|digest)", fname))
                self.out.add("weak-password-hash", "authentication", "high" if storing else "medium",
                             "confirmed" if storing else "potential", self.path, node.lineno,
                             f"{fn} used " + ("to hash passwords for storage" if storing else "near password handling "
                                                                                              "(protocols such as HTTP "
                                                                                              "digest auth require it)"),
                             "Fast hashes are brute-forced in seconds",
                             "Use bcrypt, scrypt, argon2 or PBKDF2 with a high work factor", src)
        if fn.startswith("random.") and short in ("random", "randint", "choice", "choices", "getrandbits",
                                                  "randrange"):
            ctx = (" ".join(_names_in(self.func_stack[-1])) if self.func_stack else "") + " " + src
            if re.search(r"(?i)token|secret|password|otp|nonce|salt|session|reset", ctx):
                self.out.add("predictable-token", "authentication", "high", "potential", self.path, node.lineno,
                             "random module used near a secret or token", "random is predictable",
                             "Use the secrets module", src)
        if short == "render_template_string" and first is not None and self._tainted(first):
            self.out.add("template-injection", "injection", "critical", "confirmed", self.path, node.lineno,
                         "request input rendered as a template", "Server-side template injection runs code",
                         "Render a fixed template and pass input as variables", src)
        internal = isinstance(first, ast.Call) and L._dotted(first.func).split(".")[-1] in (
            "url_for", "reverse", "reverse_lazy", "url_path_for")  # builds a URL on this site
        guarded = bool(self.func_stack) and bool(re.search(
            r"netloc|url_has_allowed_host_and_scheme|is_safe_url|is_safe_redirect", ast.dump(self.func_stack[-1])))
        if short in ("redirect",) and first is not None and self._tainted(first) and not internal and not guarded:
            self.out.add("open-redirect", "injection", "medium", "potential", self.path, node.lineno,
                         "redirect target taken from the request", "Phishing through a trusted domain",
                         "Allow only relative paths or a list of known hosts", src)
        if fn in ("open", "send_file", "send_from_directory", "io.open") and first is not None and \
                self._tainted(first):
            self.out.add("path-traversal", "injection", "high", "potential", self.path, node.lineno,
                         "file path taken from the request", "'../' in the input can read other files",
                         "Resolve the path and check it stays inside an allowed folder", src)
        if fn in ("os.chmod",) and len(node.args) > 1 and isinstance(node.args[1], ast.Constant) and \
                isinstance(node.args[1].value, int) and node.args[1].value & 0o002:
            self.out.add("world-writable", "permissions", "medium", "confirmed", self.path, node.lineno,
                         f"os.chmod(..., {oct(node.args[1].value)})", "Any local user can change the file",
                         "Use the narrowest mode needed (0o600 / 0o644)", src)
        if short in ("CORS",) and any(k.arg == "supports_credentials" and isinstance(k.value, ast.Constant) and
                                      k.value.value is True for k in node.keywords):
            origins = next((k.value for k in node.keywords if k.arg in ("origins", "resources")), None)
            if origins is None or "'*'" in ast.dump(origins) or "value='*'" in ast.dump(origins):
                self.out.add("cors-any-with-credentials", "configuration", "high", "confirmed", self.path,
                             node.lineno, "CORS allows any origin with credentials",
                             "Any site can make authenticated requests as the user", "List allowed origins", src)
        if fn.startswith(("logging.", "logger.", "log.", "print")) and any(
                isinstance(a, (ast.Name, ast.Attribute, ast.JoinedStr)) and
                re.search(r"(?i)password|passwd|secret|token|api_?key", ast.dump(a)) for a in args):
            self.out.add("secret-in-log", "data-exposure", "medium", "potential", self.path, node.lineno,
                         "a password, secret or token may be written to output",
                         "Logs are kept, shipped and read widely", "Log an id or a redacted form instead", src)
        self.generic_visit(node)


def audit_python(path, text, out):
    try:
        tree, _ = parse_python(text, path)
    except (SyntaxError, ValueError, RecursionError):
        return False
    _PyAudit(path, text, out).visit(tree)
    return True


JS_RULES = [
    # (rule, category, severity_if_request, severity_otherwise, regex over a line, title, why, fix)
    ("code-injection", "injection", "critical", "high", re.compile(r"\beval\s*\((?!\s*['\"`][^'\"`]*['\"`]\s*\))"),
     "eval() on computed input", "eval runs arbitrary code", "Parse data with JSON.parse"),
    ("code-injection", "injection", "critical", "high", re.compile(r"\bnew\s+Function\s*\("),
     "new Function() builds code at run time", "Runs arbitrary code", "Avoid building code from strings"),
    ("command-injection", "injection", "critical", "high",
     re.compile(r"\b(exec|execSync|spawn)\s*\(\s*(`[^`]*\$\{|[^'\"`)][^)]*\+)"),
     "shell command built from strings", "A shell runs whatever the string says",
     "Use execFile / spawn with an argument array"),
    ("sql-injection", "injection", "high", "medium",
     re.compile(r"\.(query|execute|raw|run|all|get)\s*\(\s*(`[^`]*\$\{|['\"][^'\"]*\b(SELECT|INSERT|UPDATE|DELETE)\b"
                r"[^'\"]*['\"]\s*\+)", re.I),
     "SQL built from a template or concatenation", "Values formatted into SQL can change the query",
     "Use placeholders ($1, ?) and pass values separately"),
    ("xss", "injection", "high", "medium", re.compile(r"\.innerHTML\s*=(?!\s*['\"`][^'\"`$]*['\"`]\s*;?\s*$)"),
     "innerHTML assigned a computed value", "HTML from input runs scripts (XSS)", "Use textContent or sanitise"),
    ("xss", "injection", "medium", "low", re.compile(r"dangerouslySetInnerHTML"),
     "dangerouslySetInnerHTML", "Raw HTML is rendered as is", "Sanitise (DOMPurify) or render text"),
    ("tls-verify-off", "tls", "high", "high", re.compile(r"rejectUnauthorized\s*:\s*false|NODE_TLS_REJECT_UNAUTHORIZED"
                                                         r"\s*=\s*['\"]?0"),
     "TLS certificate verification disabled", "Anyone on the path can impersonate the server",
     "Remove it; trust a specific CA if needed"),
    ("jwt-no-verify", "authentication", "high", "medium", re.compile(r"\bjwt\.decode\s*\("),
     "jwt.decode used (it does not verify the signature)", "A decoded but unverified token can be forged",
     "Use jwt.verify with an algorithms list"),
    ("predictable-token", "authentication", "high", "medium",
     re.compile(r"Math\.random\s*\(\).*(token|secret|password|otp|nonce|salt|session)|"
                r"(token|secret|password|otp|nonce|salt|session).*Math\.random\s*\(\)", re.I),
     "Math.random used for a token or secret", "Math.random is predictable", "Use crypto.randomBytes / randomUUID"),
    ("open-redirect", "injection", "medium", "low", re.compile(r"\.redirect\s*\(\s*req\.(query|body|params)"),
     "redirect target taken from the request", "Phishing through a trusted domain", "Allow relative paths only"),
    ("path-traversal", "injection", "high", "medium",
     re.compile(r"(readFile|readFileSync|createReadStream|sendFile)\s*\([^)]*req\.(query|body|params)"),
     "file path taken from the request", "'../' can read other files", "Resolve and check the path"),
    ("insecure-cookie", "configuration", "medium", "medium", re.compile(r"(secure|httpOnly)\s*:\s*false"),
     "cookie flag disabled", "Cookies sent over HTTP or readable by scripts", "Set secure and httpOnly"),
]
JS_SECRET = re.compile(r"""\b(secret|jwtSecret|sessionSecret|apiKey|api_key|password)\s*:\s*['"]([^'"]{3,})['"]""")
JS_FALLBACK = re.compile(r"""process\.env\.(\w*(?:SECRET|KEY|PASSWORD|TOKEN)\w*)\s*(?:\|\||\?\?)\s*['"]([^'"]{3,})['"]""",
                         re.I)


def audit_js(path, text, out):
    if GENERATED_JS.search(path):
        return False  # minified, bundled or vendored output: not the project's source
    toks = L.tokenize(text, regex_literals=True)
    lines = text.split("\n")
    for i, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith(("//", "*", "/*")) or len(line) > 400:
            continue  # comments, and minified lines nobody wrote by hand
        for rule, cat, sev_req, sev, rx, title, why, fix in JS_RULES:
            if rx.search(line):
                req = bool(re.search(r"\breq\.(query|body|params|headers|cookies)|\brequest\.|ctx\.(query|request)",
                                     line))
                near = " ".join(lines[max(0, i - 4):i])
                confirmed = req or rule == "tls-verify-off" or (
                    rule == "insecure-cookie" and re.search(r"session\(|cookieSession\(|res\.cookie\(|cookie\s*:", near))
                out.add(rule, cat, sev_req if req else sev, "confirmed" if confirmed else "potential", path, i,
                        title, why, fix, line)
        fb = JS_FALLBACK.search(line)
        if fb and _secret_like(fb.group(1), fb.group(2)):
            out.add("fallback-secret", "credentials", "medium", "confirmed", path, i,
                    f"{fb.group(1)} falls back to a literal", "A missing variable silently uses a known secret",
                    "Fail at start-up when the variable is missing", line)
            continue
        m = JS_SECRET.search(line)
        if m and _secret_like(m.group(1), m.group(2)):
            weak = bool(DEV_VALUES.match(m.group(2)))
            out.add("hardcoded-secret", "credentials", "medium" if weak else "high", "confirmed", path, i,
                    f"literal {m.group(1)} in code", "Shared with everyone who can read the code",
                    "Read it from the environment", line)
    # CORS: origin '*' together with credentials
    for i, t in enumerate(toks):
        if t.value == "cors" and i + 2 < len(toks) and toks[i + 1].value == "(":
            close = L.match_brace(toks, i + 1)
            inner = " ".join(x.value for x in toks[i + 2:close])
            if not inner.strip():
                out.add("cors-open", "configuration", "low", "potential", path, t.line, "cors() with defaults "
                        "(any origin)", "Any site can call the API from a browser (without credentials)",
                        "Pass an explicit origin list", "cors()")
            elif re.search(r"origin\s*:\s*['\"]\*['\"]|origin\s*:\s*true", inner) and \
                    re.search(r"credentials\s*:\s*true", inner):
                out.add("cors-any-with-credentials", "configuration", "high", "confirmed", path, t.line,
                        "CORS allows any origin with credentials", "Any site can make authenticated requests",
                        "List allowed origins", inner)
    return True


def audit_config(rel, text, out):
    low = os.path.basename(rel).lower()
    if low == "dockerfile" or low.startswith("dockerfile.") or low.endswith(".dockerfile"):
        if not re.search(r"(?im)^\s*USER\s+(?!root\b)\S+", text):
            out.add("container-root", "permissions", "medium", "potential", rel, 1, "container runs as root "
                    "(no USER instruction)", "A compromise of the app is a compromise of the container's root",
                    "Add a non-root USER", "")
        for i, line in enumerate(text.split("\n"), 1):
            if re.search(r"chmod\s+(-R\s+)?777", line):
                out.add("world-writable", "permissions", "medium", "confirmed", rel, i, "chmod 777",
                        "Anyone can modify these files", "Use the narrowest mode", line)
    if rel.startswith(".github/workflows/"):
        for i, line in enumerate(text.split("\n"), 1):
            if re.search(r"^\s*permissions\s*:\s*write-all", line):
                out.add("ci-write-all", "permissions", "medium", "confirmed", rel, i, "workflow permissions: "
                        "write-all", "A compromised step can push code or releases", "Grant per-job least "
                        "privilege", line)
            if re.search(r"pull_request_target", line):
                out.add("ci-pr-target", "permissions", "high", "potential", rel, i, "pull_request_target trigger",
                        "Runs untrusted PR code with repository secrets if it checks out the PR head",
                        "Do not check out PR code in pull_request_target jobs", line)
    if low.endswith((".yml", ".yaml")):
        for i, line in enumerate(text.split("\n"), 1):
            if re.search(r"^\s*privileged\s*:\s*true", line):
                out.add("privileged-container", "permissions", "high", "confirmed", rel, i, "privileged: true",
                        "The container can control the host", "Remove privileged; add only needed capabilities",
                        line)
    if low in (".env", ".env.local", ".env.production", ".env.development"):
        rows = [ln.split("=", 1) for ln in text.split("\n") if re.match(r"^\s*[A-Z][A-Z0-9_]*\s*=\s*\S", ln)]
        secret = [(k.strip(), v.strip().strip("'\"")) for k, v in rows
                  if re.search(r"(?i)key|secret|token|passw|pwd|credential|private", k)]
        real = [k for k, v in secret if not PLACEHOLDER.search(v) and not DEV_VALUES.match(v)]
        if real:
            out.add("env-file-committed", "data-exposure", "high", "confirmed", rel, 1,
                    f".env file with real-looking secret value(s) for {', '.join(real[:5])}",
                    "Secrets in version control leak with every clone",
                    "Remove it from the repository, rotate the values, add it to .gitignore", "")
        elif rows:
            out.add("env-file-committed", "data-exposure", "low", "potential", rel, 1,
                    f".env file committed ({len(rows)} setting(s); secret-named ones hold placeholders)",
                    "Fine as a development default, but real values must never be committed here",
                    "Keep real values out of the repository; prefer .env.example", "")
    if low in ("settings.py", "config.py", "application.properties", "application.yml"):
        for i, line in enumerate(text.split("\n"), 1):
            if CONNECTION_STRING.search(line) and not PLACEHOLDER.search(CONNECTION_STRING.search(line).group(1)):
                out.add("hardcoded-secret", "credentials", "high", "confirmed", rel, i,
                        "connection string with a password", "The database password is in the code",
                        "Read the URL from the environment", line)


def audit_routes(intel, out):
    """State-changing routes without any auth marker (potential: auth may be applied elsewhere)."""
    for r in (intel or {}).get("routes", []):
        if r["method"] in ("POST", "PUT", "PATCH", "DELETE") and r["auth"] == "none-detected" and \
                not re.search(r"(?i)login|signin|sign-in|signup|sign-up|register|token|password|reset|recover|"
                              r"webhook|health|logout", r["path"]):
            out.add("unauthenticated-state-change", "authorization", "medium", "potential", r["path_file"],
                    r["line"], f"{r['method']} {r['path']} has no auth marker",
                    "A state-changing endpoint without authentication can be called by anyone",
                    "Protect it, or record why it is public", f"{r['method']} {r['path']}")


def read_tool_json(kind, path, out):
    data = load_json(path)
    n = 0
    if kind == "bandit":
        for r in data.get("results", []):
            sev = {"HIGH": "high", "MEDIUM": "medium", "LOW": "low"}.get(r.get("issue_severity"), "medium")
            conf = r.get("issue_confidence") == "HIGH"
            out.add(f"bandit:{r.get('test_id')}", "tool", sev, "confirmed" if conf else "potential",
                    r.get("filename", ""), r.get("line_number", 0), r.get("issue_text", ""), "reported by bandit",
                    r.get("more_info", ""), r.get("code", "")[:120])
            n += 1
    elif kind == "semgrep":
        for r in data.get("results", []):
            ex = r.get("extra", {})
            sev = {"ERROR": "high", "WARNING": "medium", "INFO": "low"}.get(ex.get("severity"), "medium")
            out.add(f"semgrep:{r.get('check_id')}", "tool", sev, "potential", r.get("path", ""),
                    r.get("start", {}).get("line", 0), ex.get("message", "")[:200], "reported by semgrep", "", "")
            n += 1
    elif kind in ("npm-audit", "pip-audit", "osv"):
        import check_dependencies as CD
        for v in CD.parse_audit(path, "app"):
            sev = CD.VULN_SEVERITY.get(str(v["severity"]).lower(), "medium")
            out.add("vulnerable-dependency", "dependency", sev, "confirmed", f"(package) {v['package']}", 0,
                    f"{v['package']} has known vulnerabilities ({', '.join(map(str, v['ids'][:3]))})",
                    f"reported by {v['tool']}", "Upgrade to a fixed version or replace the package", "")
            n += 1
    return n


def audit(root, intel=None, tool_json=(), max_files=200000):
    out = Findings()
    w = Walker(root, 5 * 1048576, 2 * 1048576, max_files, 64)
    stats = {"files": 0, "python_parsed": 0, "python_unparsed": [], "javascript": 0, "config": 0}
    for rel, read in w.walk():
        info = read()
        if info is None or b"\x00" in info["head"][:8192]:
            continue
        stats["files"] += 1
        text = info["head"].decode("utf-8", errors="replace")  # novermin (bytes.decode)
        lang = LANG.get(os.path.splitext(rel.lower())[1], "other")
        if lang == "python":
            if audit_python(rel, text, out):
                stats["python_parsed"] += 1
            else:
                stats["python_unparsed"].append(rel)
        elif lang in ("javascript", "typescript"):
            if audit_js(rel, text, out):
                stats["javascript"] += 1
            else:
                stats.setdefault("generated_js_skipped", 0)
                stats["generated_js_skipped"] += 1
        audit_config(rel, text, out)
        if lang not in ("python", "javascript", "typescript"):
            for kind, value, placeholder in find_secrets(text)[:3]:
                if placeholder or PLACEHOLDER.search(value):
                    continue
                line = text[:text.find(value)].count("\n") + 1 if value in text else 0
                out.add("hardcoded-secret", "credentials", "high", "confirmed", rel, line, f"{kind} in a file",
                        "A real-looking credential is stored in the repository", "Remove and rotate it", "")
    if intel:
        audit_routes(intel, out)
    tools = {}
    for kind, path in tool_json:
        tools[kind] = read_tool_json(kind, path, out)
    seen = set()
    findings = []
    for f in out.items:
        key = (f["rule"], f["path"], f["line"])
        if key in seen:
            continue
        seen.add(key)
        findings.append(f)
    order = {s: i for i, s in enumerate(SEV)}
    findings.sort(key=lambda f: (f["classification"] != "confirmed", order[f["severity"]], f["path"], f["line"]))
    summary = {"confirmed": {s: 0 for s in SEV}, "potential": {s: 0 for s in SEV}}
    for f in findings:
        if not f["in_test_code"]:
            summary[f["classification"]][f["severity"]] += 1
    import approvals  # the same tree fingerprint the approvals use; fm.py compares it to see if the app changed
    return {"tool": "security_audit.py", "version": TOOL_VERSION, "root": os.path.realpath(root),
            "tree_sha256": approvals.tree_sha256(root)[0], "summary": summary,
            "findings": findings, "stats": stats, "external_tools": tools or "none provided",
            "coverage": {"complete": not (w.errors or w.limits_hit), "errors": w.errors, "limits_hit": w.limits_hit},
            "limits": ["confirmed means the weak construct is in the code; exploitability is not shown by running it",
                       "Python taint is followed inside one function only",
                       "JavaScript / TypeScript are read line by line and by tokens, not parsed",
                       "known vulnerabilities in dependencies come only from audit tools you ran (--tool-json)",
                       "findings in test, fixture, example and docs folders are listed but not counted"]}


def to_markdown(rep):
    s = rep["summary"]
    lines = ["# Security audit", "",
             "Confirmed (not counting test/example code): " + ", ".join(f"{k} {v}" for k, v in s["confirmed"].items()
                                                                         if v) or "none",
             "", "Potential: " + (", ".join(f"{k} {v}" for k, v in s["potential"].items() if v) or "none"), "",
             "| class | severity | rule | where | title |", "|---|---|---|---|---|"]
    for f in rep["findings"][:300]:
        lines.append(f"| {f['classification']}{' (test code)' if f['in_test_code'] else ''} | {f['severity']} | "
                     f"{f['rule']} | {f['path']}:{f['line']} | {f['title']} |")
    lines += ["", "## Limits", ""] + [f"- {x}" for x in rep["limits"]]
    return "\n".join(lines) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description="Code-level security audit.")
    p.add_argument("folder")
    p.add_argument("--out")
    p.add_argument("--md")
    p.add_argument("--intel")
    p.add_argument("--tool-json", action="append", default=[], metavar="KIND=FILE")
    p.add_argument("--fail-on", default="high", choices=SEV)
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    if not os.path.isdir(args.folder):
        print(f"error: not a folder: {args.folder!r}")
        return 2
    tools = []
    for item in args.tool_json:
        kind, _, path = item.partition("=")
        if kind not in ("bandit", "semgrep", "npm-audit", "pip-audit", "osv") or not os.path.exists(path):
            print(f"error: --tool-json expects bandit|semgrep|npm-audit|pip-audit|osv=FILE, got {item!r}")
            return 2
        tools.append((kind, path))
    rep = audit(args.folder, load_json(args.intel) if args.intel else None, tools)
    for target in (args.out, args.md):  # found by the 3.3 Express run: a new folder made the audit fail
        if target:
            os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(rep, f, indent=1)
            f.write("\n")
    if args.md:
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(to_markdown(rep))
    if args.json:
        print(json.dumps(rep, indent=1))
    c, pz = rep["summary"]["confirmed"], rep["summary"]["potential"]
    print(f"confirmed: {sum(c.values())} ({', '.join(f'{k} {v}' for k, v in c.items() if v) or 'none'}); "
          f"potential: {sum(pz.values())}")
    limit = SEV.index(args.fail_on)
    return 1 if any(c[s] for s in SEV[:limit + 1]) else 0


if __name__ == "__main__":
    sys.exit(main())

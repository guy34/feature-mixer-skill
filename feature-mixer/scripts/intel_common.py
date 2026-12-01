"""Shared constants and clone fingerprints for the code_intel extractors.

Part of code_intel.py (Feature Mixer 3.0); intel_lang.py re-exports every name.
Nothing here imports or executes the code it reads. Standard library only, Python 3.8+.
"""

import hashlib
import re

EXTRACTOR_VERSION = "3.3.0"

HTTP_METHODS = ("get", "post", "put", "patch", "delete", "head", "options")
AUTH_NAME = re.compile(r"(?i)(login_required|auth|jwt|token_required|permission|roles?_required|requires?_|"
                       r"requir(?:e|es)_?(?:session|login|user|role|admin|signin|signed)|superuser|get_current|"
                       r"protect|ensure_?logged|is_?authenticated|guard|admin_required|current_user|"
                       r"verify_?(token|user|session)|session_required|passport|security)")
PY_REQUEST_SOURCES = ("request.args", "request.form", "request.values", "request.json", "request.get_json",
                      "request.cookies", "request.headers", "request.data", "request.files", "request.GET",
                      "request.POST", "request.body", "request.query_params", "request.path_params")
URL_RE = re.compile(r"^https?://([^/\s:'\"]+)")
IGNORED_HOSTS = re.compile(r"(?i)(^localhost$|^127\.|^0\.0\.0\.0$|example\.(com|org|net)$|\.example$|"
                           r"(^|\.)w3\.org$|json-schema\.org$|schemas\.|xmlns|^github\.com$|^www\.apache\.org$|"
                           r"opensource\.org$|^docs\.|readthedocs)")


SQL_STATEMENT = re.compile(r"(?is)^\s*(select\s.+?\sfrom\s|insert\s+into\s|update\s+[\w.\"`]+\s+set\s|"
                           r"delete\s+from\s|create\s+(?:temp\w*\s+)?table\s|alter\s+table\s)")


def _h(text):
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


# ---------------------------------------------------------------------------------------------
# clone fingerprints (MinHash over token 4-grams)
# ---------------------------------------------------------------------------------------------

MINHASH_SEEDS = tuple(range(1, 17))
MIN_CLONE_TOKENS = 40


def clone_signature(tokens):
    """(exact hash, 16-value minhash) for a normalised token sequence, or None when it is too short."""
    if len(tokens) < MIN_CLONE_TOKENS:
        return None
    tokens = tokens[:4000]
    exact = _h(" ".join(tokens))[:16]
    shingles = {" ".join(tokens[i:i + 4]) for i in range(len(tokens) - 3)}
    hashed = [int(_h(s)[:8], 16) for s in shingles]
    sig = [min(((x * (2 * seed + 1) + seed * 0x9E3779B1) & 0xFFFFFFFF) for x in hashed) for seed in MINHASH_SEEDS]
    return exact, sig


# PEP 758 (Python 3.14): `except A, B:` without parentheses. Older parsers reject it; the parenthesised form
# means the same thing and keeps every line number, so it is rewritten for reading only.
EXCEPT_NO_PARENS = re.compile(r"^([ \t]*except\*?[ \t]+)(?!\()([A-Za-z_][\w.]*(?:[ \t]*,[ \t]*[A-Za-z_][\w.]*)+)"
                              r"([ \t]*:)", re.M)


def parse_python(text, filename="<unknown>"):
    """ast.parse with one fallback for syntax newer than the running interpreter. Returns (tree, notes);
    raises the original SyntaxError when the fallback does not apply or does not help."""
    import ast
    try:
        return ast.parse(text, filename=filename), []
    except SyntaxError as first:
        fixed, n = EXCEPT_NO_PARENS.subn(r"\1(\2)\3", text)
        if not n:
            raise
        try:
            tree = ast.parse(fixed, filename=filename)
        except SyntaxError:
            raise first from None
        return tree, [f"{filename}: Python 3.14 syntax (PEP 758 'except A, B:' in {n} place(s)) read by "
                      "rewriting it to 'except (A, B):'; the file needs Python 3.14+ to run"]

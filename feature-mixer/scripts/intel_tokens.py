"""Tokenizer for C-family languages (JS/TS, Go, Java, Kotlin) and token helpers. Lexical, not a parser.

Part of code_intel.py (Feature Mixer 3.0); intel_lang.py re-exports every name.
Nothing here imports or executes the code it reads. Standard library only, Python 3.8+.
"""

import re

from intel_common import clone_signature  # noqa: F401

# ---------------------------------------------------------------------------------------------
# a tokenizer for C-family languages (JS/TS, Go, Java, Kotlin)
# ---------------------------------------------------------------------------------------------

_TOK = re.compile(r"""
  (?P<nl>\n)
 |(?P<ws>[ \t\r\f\v]+)
 |(?P<lc>//[^\n]*)
 |(?P<bc>/\*.*?(?:\*/|\Z))
 |(?P<str>'(?:\\.|[^'\\\n])*'?|"(?:\\.|[^"\\\n])*"?)
 |(?P<tpl>`(?:\\.|[^`\\])*`?)
 |(?P<num>\d[\w.]*)
 |(?P<id>[A-Za-z_$][\w$]*)
 |(?P<punc>=>|\.\.\.|::|:=|[{}()\[\];,.:?=<>!+\-*/%&|^~@#])
 |(?P<other>.)
""", re.S | re.X)
_REGEX_LIT = re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*")
_REGEX_PREV = set("(,=:[!&|?{};+-*%<>~^") | {"return", "typeof", "case", "do", "else", "in", "of", "=>", "void",
                                              "delete", "throw", "new", "yield", "await"}


class Tok:
    __slots__ = ("kind", "value", "line")

    def __init__(self, kind, value, line):
        self.kind, self.value, self.line = kind, value, line

    def __repr__(self):  # pragma: no cover
        return f"Tok({self.kind},{self.value!r},{self.line})"


def tokenize(text, regex_literals=True):
    """Significant tokens (no whitespace or comments) with line numbers."""
    toks = []
    pos, line, n = 0, 1, len(text)
    prev = None
    while pos < n:
        if regex_literals and text[pos] == "/" and (prev is None or prev.value in _REGEX_PREV) \
                and not text.startswith(("//", "/*"), pos):
            m = _REGEX_LIT.match(text, pos)
            if m:
                t = Tok("regex", m.group(0), line)
                toks.append(t)
                prev = t
                pos = m.end()
                continue
        m = _TOK.match(text, pos)
        kind = m.lastgroup
        val = m.group(0)
        if kind == "nl":
            line += 1
        elif kind in ("ws",):
            pass
        elif kind in ("lc",):
            pass
        elif kind == "bc":
            line += val.count("\n")
        else:
            if kind in ("str", "tpl"):
                t = Tok(kind, val, line)
                line += val.count("\n")
            else:
                t = Tok(kind, val, line)
            toks.append(t)
            prev = t
        pos = m.end()
    return toks


def str_value(tok):
    """The text of a string token without quotes; template literals only when they have no ${}."""
    if tok is None:
        return None
    if tok.kind == "str" and len(tok.value) >= 2:
        return tok.value[1:-1]
    if tok.kind == "tpl" and "${" not in tok.value and len(tok.value) >= 2:
        return tok.value[1:-1]
    return None


def match_brace(toks, i):
    """Index of the token closing the bracket at toks[i] (or len(toks)-1 when unbalanced)."""
    pairs = {"{": "}", "(": ")", "[": "]"}
    open_, close = toks[i].value, pairs.get(toks[i].value)
    depth = 0
    for j in range(i, len(toks)):
        v = toks[j].value
        if toks[j].kind == "punc":
            if v == open_:
                depth += 1
            elif v == close:
                depth -= 1
                if depth == 0:
                    return j
    return len(toks) - 1


def _next_brace(toks, i, limit=400):
    for j in range(i, min(len(toks), i + limit)):
        if toks[j].kind == "punc" and toks[j].value == "{":
            return j
        if toks[j].kind == "punc" and toks[j].value == ";":
            return None
    return None


def _norm_tokens(toks, a, b):
    out = []
    for t in toks[a:b + 1]:
        if t.kind == "id":
            out.append("ID" if t.value not in JS_KEYWORDS else t.value)
        elif t.kind in ("str", "tpl"):
            out.append("S")
        elif t.kind == "num":
            out.append("N")
        else:
            out.append(t.value)
    return out


JS_KEYWORDS = {"if", "for", "while", "switch", "catch", "function", "return", "const", "let", "var", "new",
               "await", "async", "class", "else", "try", "throw", "typeof", "import", "export", "default", "from",
               "this", "super", "null", "undefined", "true", "false", "of", "in", "do", "break", "continue",
               "case", "yield", "static", "get", "set", "extends", "interface", "type", "enum", "public",
               "private", "protected", "readonly", "func", "go", "defer", "struct", "package", "range", "map",
               "chan", "select", "void", "final", "abstract", "synchronized", "fun", "val", "object"}
CALLISH_NOT_METHODS = {"if", "for", "while", "switch", "catch", "function", "return", "typeof", "super", "await",
                       "new", "import", "require", "constructor"} - {"constructor"}
JS_ROUTER_FACTORIES = re.compile(r"^(express|Router|fastify|Fastify|Hono|Koa|KoaRouter|createRouter|polka|"
                                 r"restify|express\.Router|createServer)$")
JS_COMMON_RECEIVERS = {"app", "router", "server", "api", "routes", "r", "fastify", "route", "apiRouter", "v1",
                       "authRouter", "userRouter", "usersRouter", "publicRouter", "protectedRouter", "admin"}


def _js_enforces(toks, a, b):
    """True when a function body can refuse a request: a 401/403 status or a redirect to a login page."""
    for q in range(a, min(b + 1, len(toks))):
        t = toks[q]
        if t.kind == "num" and t.value in ("401", "403"):
            return True
        if t.value == "redirect" and q + 2 <= b and toks[q + 1].value == "(":
            s = str_value(toks[q + 2]) or ""
            if re.search(r"(?i)login|signin|sign-in|auth", s):
                return True
    return False


def _clone(out, toks, name, a, b):
    sig = clone_signature(_norm_tokens(toks, a, b))
    if sig:
        out["clones"].append({"symbol": name, "line": toks[a].line, "end_line": toks[b].line, "exact": sig[0],
                              "minhash": sig[1]})

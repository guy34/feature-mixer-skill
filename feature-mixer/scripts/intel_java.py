"""Java / Kotlin extractor (lexical): classes, Spring routes, JPA entities, Spring Security rules.

Part of code_intel.py (Feature Mixer 3.0); intel_lang.py re-exports every name.
Nothing here imports or executes the code it reads. Standard library only, Python 3.8+.
"""

import re

from intel_common import IGNORED_HOSTS, URL_RE  # noqa: F401
from intel_tokens import CALLISH_NOT_METHODS, _clone, _next_brace, match_brace, str_value, tokenize  # noqa: F401

JAVA_MAPPINGS = {"GetMapping": "GET", "PostMapping": "POST", "PutMapping": "PUT", "PatchMapping": "PATCH",
                 "DeleteMapping": "DELETE", "RequestMapping": "ANY"}


def _annotation_args(toks, q):
    """Value of an annotation's first string argument (or value= / path=), and named args."""
    n = len(toks)
    if q >= n or toks[q].value != "(":
        return None, {}
    close = match_brace(toks, q)
    first, named = None, {}
    k = q + 1
    while k < close:
        if toks[k].kind == "id" and k + 1 < close and toks[k + 1].value == "=":
            val = toks[k + 2] if k + 2 < close else None
            if val is not None and val.value == "{" and k + 3 < close:
                val = toks[k + 3]
            named[toks[k].value] = str_value(val) if val is not None and str_value(val) is not None else \
                "".join(x.value for x in toks[k + 2:min(close, k + 6)])
            k += 3
            continue
        if first is None and str_value(toks[k]) is not None:
            first = str_value(toks[k])
        if toks[k].value == "{" and first is None and k + 1 < close and str_value(toks[k + 1]) is not None:
            first = str_value(toks[k + 1])
        k += 1
    return first or named.get("value") or named.get("path"), named


def java_extract(text, path):
    toks = tokenize(text, regex_literals=False)
    out = {"symbols": [], "routes": [], "entities": [], "env_vars": [], "urls": [], "tasks": [], "auth_signals": [],
           "mounts": [], "router_prefixes": {}, "clones": [], "uses_session": [], "sql_strings": []}
    n = len(toks)
    pending = []
    class_stack = []  # (name, end index, prefix, entity info)
    i = 0
    while i < n:
        t = toks[i]
        while class_stack and i > class_stack[-1]["end"]:
            c = class_stack.pop()
            if c["entity"] is not None:
                out["entities"].append({"name": c["name"], "table": c["entity"] or None, "kind": "jpa",
                                        "persistent": True, "fields": c["fields"], "line": c["line"],
                                        "end_line": c["end_line"]})
        if t.value == "@" and i + 1 < n and toks[i + 1].kind == "id":
            name = toks[i + 1].value
            arg, named = _annotation_args(toks, i + 2)
            pending.append((name, arg, named))
            i = match_brace(toks, i + 2) + 1 if i + 2 < n and toks[i + 2].value == "(" else i + 2
            continue
        if t.value in ("class", "interface", "enum", "record") and t.kind == "id" and i + 1 < n and \
                toks[i + 1].kind == "id" and (i == 0 or toks[i - 1].value != "."):
            name = toks[i + 1].value
            body = _next_brace(toks, i, 200)
            end = match_brace(toks, body) if body is not None else i
            names = [p[0] for p in pending]
            prefix = next((p[1] or "" for p in pending if p[0] == "RequestMapping"), "")
            entity = None
            if "Entity" in names:
                entity = next((p[2].get("name") or p[1] or "" for p in pending if p[0] == "Table"), "")
            out["symbols"].append({"kind": t.value, "name": name, "qualname": name, "line": t.line,
                                   "end_line": toks[end].line, "public": i > 0 and toks[i - 1].value == "public",
                                   "exported": True, "decorators": names})
            class_stack.append({"name": name, "end": end, "prefix": prefix,
                                "controller": any(x in names for x in ("RestController", "Controller")),
                                "entity": entity, "fields": [], "line": t.line, "end_line": toks[end].line,
                                "depth_open": body})
            pending = []
            i = (body + 1) if body is not None else i + 2
            continue
        if class_stack and t.kind == "id" and i + 1 < n and toks[i + 1].value == "(" and \
                t.value not in CALLISH_NOT_METHODS and (toks[i - 1].kind == "id" or toks[i - 1].value in (">", "]")) and \
                toks[i - 1].value not in ("new", "return", "throw", "else"):
            close = match_brace(toks, i + 1)
            body = _next_brace(toks, close + 1, 40)
            if body is not None and all(toks[x].value != ";" for x in range(close + 1, body)):
                end = match_brace(toks, body)
                c = class_stack[-1]
                mods = {toks[x].value for x in range(max(0, i - 6), i)}
                qual = f"{c['name']}.{t.value}"
                out["symbols"].append({"kind": "method", "name": t.value, "qualname": qual, "line": t.line,
                                       "end_line": toks[end].line, "public": "public" in mods,
                                       "exported": "public" in mods, "decorators": [p[0] for p in pending]})
                for pname, parg, pnamed in pending:
                    if pname in JAVA_MAPPINGS:
                        method = JAVA_MAPPINGS[pname]
                        if pname == "RequestMapping" and "method" in pnamed:
                            mm = re.search(r"(GET|POST|PUT|PATCH|DELETE)", pnamed["method"] or "")
                            method = mm.group(1) if mm else "ANY"
                        sub = parg or ""
                        full = "/" + "/".join(x.strip("/") for x in (c["prefix"], sub) if x and x.strip("/"))
                        out["routes"].append({"method": method, "path": full, "handler": qual, "line": t.line,
                                              "end_line": toks[end].line, "router": c["name"],
                                              "framework": "spring", "decorators": [p[0] for p in pending],
                                              "middleware": [p[0] for p in pending if p[0] in (
                                                  "PreAuthorize", "Secured", "RolesAllowed")]})
                _clone(out, toks, qual, body, end)
                pending = []
                i = end + 1
                continue
        if class_stack and class_stack[-1]["entity"] is not None and t.kind == "id" and i + 2 < n and \
                toks[i + 1].kind == "id" and toks[i + 2].value in (";", "="):
            names = [p[0] for p in pending]
            if t.value not in ("return", "new", "static", "final", "private", "public", "protected") and \
                    "Transient" not in names:
                typ = t.value
                col = next((p[2] for p in pending if p[0] == "Column"), {})
                canon = {"Long": "integer", "long": "integer", "Integer": "integer", "int": "integer",
                         "String": "text", "Boolean": "boolean", "boolean": "boolean", "UUID": "uuid",
                         "LocalDateTime": "timestamp", "Instant": "timestamp", "Date": "timestamp",
                         "LocalDate": "date", "BigDecimal": "number", "Double": "number", "double": "number"}.get(
                    typ, "reference" if any(x in names for x in ("ManyToOne", "OneToOne")) else "unknown")
                class_stack[-1]["fields"].append({
                    "name": col.get("name") or toks[i + 1].value, "type": canon, "source_type": typ,
                    "nullable": str(col.get("nullable", "true")).lower() != "false" and "Id" not in names,
                    "primary_key": "Id" in names, "unique": str(col.get("unique", "false")).lower() == "true",
                    "line": t.line})
            pending = []
        if t.value == "getenv" and i >= 2 and toks[i - 2].value == "System" and i + 2 < n:
            s = str_value(toks[i + 2])
            if s:
                out["env_vars"].append({"name": s, "line": t.line})
        if t.kind == "str":
            s = str_value(t) or ""
            m = URL_RE.match(s)
            if m and not IGNORED_HOSTS.search(m.group(1)):
                out["urls"].append({"host": m.group(1).lower(), "line": t.line})
        if t.value in (";", "}"):
            pending = []
        i += 1
    while class_stack:
        c = class_stack.pop()
        if c["entity"] is not None:
            out["entities"].append({"name": c["name"], "table": c["entity"] or None, "kind": "jpa",
                                    "persistent": True, "fields": c["fields"], "line": c["line"],
                                    "end_line": c["end_line"]})
    out["spring_security"] = _spring_security(toks)
    return out


SPRING_ACCESS = {"permitAll": "public", "anonymous": "public", "authenticated": "required", "hasRole": "required",
                 "hasAnyRole": "required", "hasAuthority": "required", "hasAnyAuthority": "required",
                 "fullyAuthenticated": "required", "denyAll": "denied", "access": "required"}


def _spring_security(toks):
    """Ordered Spring Security rules: .antMatchers / .requestMatchers / .mvcMatchers(...).permitAll() etc.,
    and .anyRequest().authenticated(). First match wins, as in Spring."""
    rules = []
    n = len(toks)
    for i in range(n - 3):
        v = toks[i].value
        if v in ("antMatchers", "requestMatchers", "mvcMatchers") and toks[i + 1].value == "(":
            close = match_brace(toks, i + 1)
            method = None
            pats = []
            for k in range(i + 2, close):
                if toks[k].value == "HttpMethod" and k + 2 < close and toks[k + 1].value == ".":
                    method = toks[k + 2].value
                s = str_value(toks[k])
                if s is not None:
                    pats.append(s)
            if close + 2 < n and toks[close + 1].value == "." and toks[close + 2].value in SPRING_ACCESS:
                rules.append({"method": method, "patterns": pats or ["/**"],
                              "access": SPRING_ACCESS[toks[close + 2].value], "line": toks[i].line})
        if v == "anyRequest" and i + 4 < n and toks[i + 1].value == "(" and toks[i + 3].value == "." and \
                toks[i + 4].value in SPRING_ACCESS:
            rules.append({"method": None, "patterns": ["/**"], "access": SPRING_ACCESS[toks[i + 4].value],
                          "line": toks[i].line})
    return rules

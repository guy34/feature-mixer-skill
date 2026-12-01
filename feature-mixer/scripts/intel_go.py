"""Go extractor (lexical): functions, structs, net/http / gin / echo / chi / gorilla routes, groups.

Part of code_intel.py (Feature Mixer 3.0); intel_lang.py re-exports every name.
Nothing here imports or executes the code it reads. Standard library only, Python 3.8+.
"""

import re

from intel_common import IGNORED_HOSTS, SQL_STATEMENT, URL_RE  # noqa: F401
from intel_tokens import _clone, _next_brace, match_brace, str_value, tokenize  # noqa: F401

# ---------------------------------------------------------------------------------------------
# Go and Java/Kotlin (lexical)
# ---------------------------------------------------------------------------------------------

GO_METHOD_CALLS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "Any", "Get", "Post", "Put",
                   "Patch", "Delete", "Head", "Options", "HandleFunc", "Handle", "Group", "Route"}



GO_SCALAR_TYPES = {"string", "bool", "byte", "rune", "int", "int8", "int16", "int32", "int64", "uint", "uint8",
                   "uint16", "uint32", "uint64", "float32", "float64", "interface{}", "any", "error"}
GO_VALUE_TYPES = {"time.Time", "uuid.UUID", "gorm.DeletedAt", "datatypes.JSON", "datatypes.Date", "decimal.Decimal",
                  "json.RawMessage", "sql.NullString", "sql.NullInt64", "sql.NullInt32", "sql.NullBool",
                  "sql.NullFloat64", "sql.NullTime", "pq.StringArray", "time.Duration"}


def _snake(name):
    """GORM's default column naming: AuthorID -> author_id, UserModelID -> user_model_id."""
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name)
    return re.sub(r"([a-z\d])([A-Z])", r"\1_\2", s).lower()


def _plural(name):
    if re.search(r"(s|x|z|ch|sh)$", name):
        return name + "es"
    if re.search(r"[^aeiou]y$", name):
        return name[:-1] + "ies"
    return name + "s"


def go_extract(text, path):
    toks = tokenize(text, regex_literals=False)
    out = {"symbols": [], "routes": [], "entities": [], "env_vars": [], "urls": [], "tasks": [], "auth_signals": [],
           "mounts": [], "router_prefixes": {}, "clones": [], "uses_session": [], "sql_strings": []}
    n = len(toks)
    groups = {}
    group_parent = {}
    funcs = []
    out["go_calls"], out["go_uses"], out["go_group_parent"] = [], [], group_parent
    for i, t in enumerate(toks):
        v = t.value
        if v == "func" and t.kind == "id" and i + 2 < n and toks[i + 1].kind == "id" and toks[i + 2].value == "(":
            close = match_brace(toks, i + 2)
            params = []
            seg = []
            for q in range(i + 3, close + 1):
                if toks[q].value in (",", ")"):
                    ids = [x.value for x in seg if x.kind == "id"]
                    if len(ids) >= 2 and re.search(r"Router|Group|Engine|Mux|Echo|App$", ids[-1]):
                        params.append(ids[0])
                    seg = []
                else:
                    seg.append(toks[q])
            body = _next_brace(toks, close, 200)
            if body is not None:
                funcs.append({"name": toks[i + 1].value, "params": params, "start": body,
                              "end": match_brace(toks, body)})
        if v == "Use" and i >= 2 and toks[i - 1].value == "." and i + 1 < n and toks[i + 1].value == "(":
            close = match_brace(toks, i + 1)
            text = "".join(x.value for x in toks[i + 2:close])
            text = re.sub(r"\(false\)$", "(optional)", text)
            out["go_uses"].append({"var": toks[i - 2].value, "middleware": text, "tok": i, "line": t.line})
        if t.kind == "id" and i + 1 < n and toks[i + 1].value == "(" and (i == 0 or toks[i - 1].value != "func") \
                and v[:1].isupper() and v not in GO_METHOD_CALLS:
            # F(base.Group("/x")) or pkg.F(group)
            close = match_brace(toks, i + 1)
            arg = toks[i + 2:close]
            if len(arg) >= 6 and arg[0].kind == "id" and arg[1].value == "." and arg[2].value == "Group" and \
                    arg[3].value == "(" and str_value(arg[4]) is not None:
                out["go_calls"].append({"callee": v, "base": arg[0].value, "prefix": str_value(arg[4]), "tok": i,
                                        "line": t.line})
            elif len(arg) == 1 and arg[0].kind == "id":
                out["go_calls"].append({"callee": v, "base": arg[0].value, "prefix": "", "tok": i, "line": t.line})
        if v == "func" and t.kind == "id":
            k = i + 1
            recv = None
            if k < n and toks[k].value == "(":
                close = match_brace(toks, k)
                ids = [x.value for x in toks[k + 1:close] if x.kind == "id"]
                recv = ids[-1] if ids else None
                k = close + 1
            if k < n and toks[k].kind == "id":
                name = toks[k].value
                body = _next_brace(toks, k, 200)
                end = match_brace(toks, body) if body is not None else k
                q = f"{recv}.{name}" if recv else name
                out["symbols"].append({"kind": "method" if recv else "function", "name": name, "qualname": q,
                                       "line": t.line, "end_line": toks[end].line, "public": name[:1].isupper(),
                                       "exported": name[:1].isupper()})
                if body is not None:
                    _clone(out, toks, q, body, end)
        elif v == "type" and t.kind == "id" and i + 2 < n and toks[i + 1].kind == "id" and \
                toks[i + 2].value in ("struct", "interface"):
            name = toks[i + 1].value
            body = _next_brace(toks, i + 2, 5)
            end = match_brace(toks, body) if body is not None else i
            kind = "struct" if toks[i + 2].value == "struct" else "interface"
            out["symbols"].append({"kind": kind, "name": name, "qualname": name, "line": t.line,
                                   "end_line": toks[end].line, "public": name[:1].isupper(),
                                   "exported": name[:1].isupper()})
            if kind == "struct" and body is not None:
                fields, relations, persistent = [], [], False
                line_toks = {}
                for q in range(body + 1, end):
                    line_toks.setdefault(toks[q].line, []).append(toks[q])
                for ln, lt in sorted(line_toks.items()):
                    if not lt or lt[0].kind != "id":
                        continue
                    tag = next((x.value for x in lt if x.kind == "tpl"), "")
                    plain = [x for x in lt if x.kind != "tpl"]
                    if "gorm" in tag or "db:" in tag:
                        persistent = True
                    # an embedded type: `gorm.Model`, `Base`, `*Base`
                    if len(plain) == 1 or (len(plain) == 3 and plain[1].value == "."):
                        emb = "".join(x.value for x in plain)
                        if emb == "gorm.Model":
                            persistent = True
                            fields += [{"name": "id", "type": "integer", "source_type": "uint (gorm.Model)",
                                        "nullable": False, "primary_key": True, "line": ln, "embedded": emb},
                                       *({"name": c, "type": "timestamp", "source_type": "time.Time (gorm.Model)",
                                          "nullable": c == "deleted_at", "primary_key": False, "line": ln,
                                          "embedded": emb} for c in ("created_at", "updated_at", "deleted_at"))]
                        else:
                            relations.append({"embeds": emb, "line": ln})
                        continue
                    if len(plain) < 2:
                        continue
                    gt = " ".join(x.value for x in plain[1:])
                    compact = gt.replace(" ", "")
                    base = compact.lstrip("*[]")
                    if base and base not in GO_SCALAR_TYPES and (base[:1].isupper() or (
                            "." in base and base.split(".")[-1][:1].isupper())) and base not in GO_VALUE_TYPES:
                        relations.append({"field": lt[0].value, "type": base.split(".")[-1],
                                          "many": compact.startswith("[]") or "many2many" in tag, "line": ln})
                        continue
                    col = re.search(r'(?:column:|db:")([^";,]+)', tag)
                    jcol = re.search(r'json:"([^",]+)', tag)
                    gorm_struct = "gorm" in tag or "gorm.Model" in text or "gorm.io" in text
                    cname = col.group(1) if col else _snake(lt[0].value) if gorm_struct else (
                        jcol.group(1) if jcol else lt[0].value)
                    canon = "integer" if re.search(r"\bu?int\d*\b", gt) else "text" if "string" in gt else \
                        "boolean" if "bool" in gt else "number" if "float" in gt else "timestamp" if \
                        "time.Time" in compact or "DeletedAt" in compact else "uuid" if "UUID" in gt else "unknown"
                    f = {"name": cname, "type": canon, "source_type": gt, "nullable": gt.startswith("*") or
                         "Null" in compact or "DeletedAt" in compact,
                         "primary_key": "primaryKey" in tag or "primary_key" in tag or lt[0].value == "ID",
                         "line": ln}
                    if cname != lt[0].value:
                        f["source_name"] = lt[0].value
                    if re.search(r"(?i)\bunique", tag):
                        f["unique"] = True
                    if "not null" in tag.lower():
                        f["nullable"] = False
                    fields.append(f)
                for r in relations:  # AuthorID next to `Author ArticleUserModel` is a foreign key to it
                    if r.get("field") and not r["many"]:
                        fk = next((f for f in fields if f.get("source_name", f["name"]) == r["field"] + "ID"), None)
                        if fk is not None:
                            fk["references"] = {"entity": r["type"], "field": "id", "on_delete": None}
                if persistent or (fields and any(f["name"].lower() == "id" for f in fields) and
                                  "gorm.Model" in text):
                    tm = re.search(r"func\s*\(\s*\w*\s*\*?" + re.escape(name) +
                                   r"\s*\)\s*TableName\s*\(\s*\)\s*string\s*\{\s*return\s*\"([^\"]+)\"", text)
                    is_gorm = "gorm" in text
                    out["entities"].append({"name": name, "table": tm.group(1) if tm else (
                        _plural(_snake(name)) if is_gorm else None), "kind": "gorm" if is_gorm else "go-struct",
                        "persistent": True, "fields": fields, "relations": relations, "line": t.line,
                        "end_line": toks[end].line})
        elif v in GO_METHOD_CALLS and i >= 2 and toks[i - 1].value == "." and i + 2 < n and \
                toks[i + 1].value == "(":
            s = str_value(toks[i + 2])
            if s is None:
                continue
            recv = toks[i - 2].value
            if v in ("Group", "Route"):
                # g := r.Group("/api")
                if i >= 4 and toks[i - 3].value in (":=", "=") and toks[i - 4].kind == "id":
                    groups[toks[i - 4].value] = groups.get(recv, "") + s
                    group_parent[toks[i - 4].value] = {"base": recv, "prefix": s, "tok": i}
                continue
            method = None
            p = s
            if v in ("HandleFunc", "Handle"):
                m = re.match(r"^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(/.*)$", s)
                if m:
                    method, p = m.group(1), m.group(2)
                else:
                    close = match_brace(toks, i + 1)
                    if close + 3 < n and toks[close + 1].value == "." and toks[close + 2].value == "Methods":
                        ms = str_value(toks[close + 4]) if close + 4 < n else None
                        method = (ms or "ANY").upper()
                    else:
                        method = "ANY"
            else:
                method = v.upper().replace("ANY", "ANY")
            if not (p.startswith("/") or p == ""):
                continue
            close = match_brace(toks, i + 1)
            ids = [x.value for x in toks[i + 3:close] if x.kind == "id"]
            fn = next((f for f in funcs if f["start"] < i < f["end"]), None)
            out["routes"].append({"method": method, "path": groups.get(recv, "") + p,
                                  "handler": ids[-1] if ids else "", "line": t.line, "end_line": toks[close].line,
                                  "router": recv, "middleware": ids[:-1], "tok": i,
                                  "func": fn["name"] if fn and recv in fn["params"] else None})
        elif v in ("Getenv", "LookupEnv") and i >= 2 and toks[i - 2].value == "os" and i + 2 < n:
            s = str_value(toks[i + 2])
            if s:
                out["env_vars"].append({"name": s, "line": t.line})
        elif t.kind in ("str", "tpl"):
            s = str_value(t) or ""
            m = URL_RE.match(s)
            if m and not IGNORED_HOSTS.search(m.group(1)):
                out["urls"].append({"host": m.group(1).lower(), "line": t.line})
            if SQL_STATEMENT.match(s):
                out["sql_strings"].append({"line": t.line, "sql": s[:400]})
    return out

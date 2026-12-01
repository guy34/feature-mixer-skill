"""SQL DDL, Prisma, YAML subset, OpenAPI and README endpoint extractors.

Part of code_intel.py (Feature Mixer 3.0); intel_lang.py re-exports every name.
Nothing here imports or executes the code it reads. Standard library only, Python 3.8+.
"""

import json
import re

from intel_common import HTTP_METHODS  # noqa: F401

# ---------------------------------------------------------------------------------------------
# SQL DDL
# ---------------------------------------------------------------------------------------------

_SQL_TOK = re.compile(r"""
  (?P<nl>\n)|(?P<ws>[ \t\r\f\v]+)|(?P<lc>--[^\n]*)|(?P<bc>/\*.*?(?:\*/|\Z))
 |(?P<str>'(?:''|[^'])*'?)|(?P<qid>"(?:""|[^"])*"|`[^`]*`|\[[^\]]*\])
 |(?P<word>[A-Za-z_][\w$]*)|(?P<num>\d[\w.]*)|(?P<punc>[(),;.=])|(?P<other>.)
""", re.S | re.X)
SQL_TYPES = {"int": "integer", "integer": "integer", "bigint": "integer", "smallint": "integer",
             "tinyint": "integer", "serial": "integer", "bigserial": "integer", "smallserial": "integer",
             "int2": "integer", "int4": "integer", "int8": "integer", "mediumint": "integer",
             "text": "text", "varchar": "text", "char": "text", "character": "text", "nvarchar": "text",
             "nchar": "text", "citext": "text", "clob": "text", "string": "text", "uuid": "uuid",
             "uniqueidentifier": "uuid", "boolean": "boolean", "bool": "boolean", "bit": "boolean",
             "timestamp": "timestamp", "timestamptz": "timestamp", "datetime": "timestamp", "datetime2": "timestamp",
             "date": "date", "time": "time", "real": "number", "float": "number", "double": "number",
             "decimal": "number", "numeric": "number", "money": "number", "json": "json", "jsonb": "json",
             "blob": "binary", "bytea": "binary", "binary": "binary", "varbinary": "binary", "enum": "enum",
             "interval": "interval"}


def _sql_tokens(text):
    out, line = [], 1
    for m in _SQL_TOK.finditer(text):
        k, v = m.lastgroup, m.group(0)
        if k == "nl":
            line += 1
            continue
        if k in ("ws", "lc"):
            continue
        if k == "bc":
            line += v.count("\n")
            continue
        if k == "qid":
            out.append(("id", v[1:-1], line))
        elif k == "word":
            out.append(("word", v, line))
        else:
            out.append((k, v, line))
        line += v.count("\n") if k == "str" else 0
    return out


def _sql_split(tokens):
    parts, cur, depth = [], [], 0
    for tk in tokens:
        if tk[1] == "(":
            depth += 1
        elif tk[1] == ")":
            depth -= 1
        if depth == 0 and tk[1] == ",":
            parts.append(cur)
            cur = []
        else:
            cur.append(tk)
    if cur:
        parts.append(cur)
    return parts


def _sql_name(tokens, k):
    """A possibly schema-qualified name starting at k: (name, next index)."""
    name = tokens[k][1]
    k += 1
    while k + 1 < len(tokens) and tokens[k][1] == "." and tokens[k + 1][0] in ("word", "id"):
        name = tokens[k + 1][1]
        k += 2
    return name, k


def _paren_words(tokens, k):
    """Names inside (a, b) at tokens[k] == '(' -> ([a, b], index after ')')."""
    names, depth = [], 0
    j = k
    while j < len(tokens):
        if tokens[j][1] == "(":
            depth += 1
        elif tokens[j][1] == ")":
            depth -= 1
            if depth == 0:
                return names, j + 1
        elif depth == 1 and tokens[j][0] in ("word", "id"):
            names.append(tokens[j][1])
        j += 1
    return names, j


def _on_delete(tokens, k):
    for j in range(k, min(len(tokens) - 2, k + 12)):
        if tokens[j][1].upper() == "ON" and tokens[j + 1][1].upper() == "DELETE":
            a = tokens[j + 2][1].upper()
            if a == "SET" and j + 3 < len(tokens):
                return "set " + tokens[j + 3][1].lower()
            if a == "NO" and j + 3 < len(tokens):
                return "no action"
            return a.lower()
    return None


def _column(part, enums):
    if not part or part[0][0] not in ("word", "id"):
        return None
    name = part[0][1]
    col = {"name": name, "line": part[0][2], "nullable": True, "primary_key": False}
    k = 1
    tparts = []
    while k < len(part) and part[k][0] in ("word", "id") and part[k][1].upper() not in (
            "PRIMARY", "NOT", "NULL", "UNIQUE", "DEFAULT", "REFERENCES", "CHECK", "CONSTRAINT", "GENERATED",
            "COLLATE", "AUTOINCREMENT", "AUTO_INCREMENT", "IDENTITY"):
        tparts.append(part[k][1])
        k += 1
    if k < len(part) and part[k][1] == "(":
        _, k2 = _paren_words(part, k)
        if tparts and tparts[0].lower() == "enum":
            col["enum"] = [s[1][1:-1].replace("''", "'") for s in part[k:k2] if s[0] == "str"]
        k = k2
    src_type = " ".join(tparts)
    base = (tparts[0].lower() if tparts else "")
    col["source_type"] = src_type or "(none)"
    col["type"] = SQL_TYPES.get(base, "enum" if src_type in enums else "unknown")
    if src_type in enums:
        col["enum"] = enums[src_type]
    upper = [t[1].upper() for t in part]
    for j in range(k, len(part)):
        u = upper[j]
        if u == "PRIMARY":
            col["primary_key"] = True
            col["nullable"] = False
        elif u == "NOT" and j + 1 < len(part) and upper[j + 1] == "NULL":
            col["nullable"] = False
        elif u == "UNIQUE":
            col["unique"] = True
        elif u == "DEFAULT" and j + 1 < len(part):
            v = part[j + 1]
            col["default"] = v[1][1:-1] if v[0] == "str" else v[1]
        elif u == "REFERENCES" and j + 1 < len(part):
            tname, nk = _sql_name(part, j + 1)
            field = None
            if nk < len(part) and part[nk][1] == "(":
                fs, _ = _paren_words(part, nk)
                field = fs[0] if fs else None
            col["references"] = {"entity": tname, "field": field or "id", "on_delete": _on_delete(part, j)}
        elif u == "CHECK" and j + 1 < len(part) and part[j + 1][1] == "(":
            vals = [t[1][1:-1].replace("''", "'") for t in part[j + 1:] if t[0] == "str"]
            if vals and "IN" in upper[j:]:
                col["enum"] = vals
    return col


def _sql_literal(tokens):
    for t in tokens:
        if t[0] == "str":
            return t[1][1:-1].replace("''", "'")
        if t[0] in ("num", "word") and t[1].upper() not in ("E", "N", "B", "X"):
            return t[1]
    return None


def _alter_action(part, enums):
    """One action of ALTER TABLE as an event, or None for what does not change columns or keys."""
    if not part:
        return None
    w = [t[1].upper() for t in part]
    if w[0] == "ADD":
        j = 1
        if j < len(part) and w[j] == "CONSTRAINT":
            j += 2
        if j < len(part) and w[j] == "FOREIGN" and j + 2 < len(part):
            cols, nk = _paren_words(part, j + 2)
            if nk < len(part) and w[nk] == "REFERENCES":
                tname, nk2 = _sql_name(part, nk + 1)
                rcols = _paren_words(part, nk2)[0] if nk2 < len(part) and part[nk2][1] == "(" else ["id"]
                return {"kind": "add_fk", "columns": cols, "ref_table": tname, "ref_columns": rcols,
                        "on_delete": _on_delete(part, nk2)}
            return None
        if j < len(part) and w[j] == "PRIMARY" and j + 2 < len(part):
            return {"kind": "add_pk", "columns": _paren_words(part, j + 2)[0]}
        if j < len(part) and w[j] == "UNIQUE":
            cols = _paren_words(part, j + 1)[0] if j + 1 < len(part) and part[j + 1][1] == "(" else []
            return {"kind": "add_unique", "columns": cols}
        if j < len(part) and w[j] in ("CHECK", "EXCLUDE", "INDEX", "KEY"):
            return None
        if j < len(part) and w[j] == "COLUMN":
            j += 1
        if j + 2 < len(part) and w[j] == "IF" and w[j + 1] == "NOT":
            j += 3
        col = _column(part[j:], enums)
        return {"kind": "add_column", "column": col} if col else None
    if w[0] == "DROP":
        j = 1
        if j < len(part) and w[j] in ("CONSTRAINT", "INDEX", "PRIMARY", "FOREIGN"):
            return None
        if j < len(part) and w[j] == "COLUMN":
            j += 1
        if j + 1 < len(part) and w[j] == "IF":
            j += 2
        return {"kind": "drop_column", "name": part[j][1].strip('"`[]')} if j < len(part) else None
    if w[0] in ("ALTER", "MODIFY", "CHANGE") and len(part) > 2:
        j = 2 if len(part) > 1 and w[1] == "COLUMN" else 1
        col = part[j][1].strip('"`[]')
        rest = w[j + 1:]
        if rest[:2] == ["SET", "DEFAULT"]:
            return {"kind": "set_default", "name": col, "default": _sql_literal(part[j + 3:])}
        if rest[:2] == ["DROP", "DEFAULT"]:
            return {"kind": "drop_default", "name": col}
        if rest[:3] == ["SET", "NOT", "NULL"]:
            return {"kind": "nullable", "name": col, "nullable": False}
        if rest[:3] == ["DROP", "NOT", "NULL"]:
            return {"kind": "nullable", "name": col, "nullable": True}
        if rest[:1] == ["TYPE"] or rest[:3] == ["SET", "DATA", "TYPE"]:
            t = _column([part[j]] + part[j + (2 if rest[:1] == ["TYPE"] else 4):], enums)
            return {"kind": "set_type", "name": col, "type": t["type"] if t else "unknown"}
        return None
    if w[0] == "RENAME":
        if len(part) > 3 and w[1] == "COLUMN" and w[3] == "TO":
            return {"kind": "rename_column", "name": part[2][1].strip('"`[]'), "new": part[4][1].strip('"`[]')}
        if len(part) > 2 and w[1] == "TO":
            return {"kind": "rename_table", "new": _sql_name(part, 2)[0]}
    return None


def natural_key(path):
    """V2__x.sql before V10__x.sql: digit runs compare as numbers."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", path.lower())]


def replay_sql(files):
    """Apply every SQL file's events in natural path order: tables created, altered, renamed and dropped across
    migration files. files is [(path, sql_extract output)]. Returns (entities, notes)."""
    state, notes = {}, []
    for path, r in sorted(files, key=lambda x: natural_key(x[0])):
        for ev in r.get("sql_events", []):
            where = f"{path}:{ev.get('line')}"
            if ev["kind"] == "create":
                ent = json.loads(json.dumps(ev["entity"]))
                ent["path"] = path
                ent.setdefault("history", []).append(f"created {where}")
                state[ev["table"]] = ent
                continue
            ent = state.get(ev["table"])
            if ent is None:
                notes.append(f"{where}: {ev['kind']} on {ev['table']}, which no earlier SQL file creates")
                continue
            by = {f["name"]: f for f in ent["fields"]}
            k = ev["kind"]
            if k == "drop_table":
                del state[ev["table"]]
                notes.append(f"{where}: {ent['name']} dropped (created at {ent['history'][0][8:]})")
                continue
            if k == "add_column":
                ent["fields"].append(ev["column"])
            elif k == "drop_column":
                ent["fields"] = [f for f in ent["fields"] if f["name"] != ev["name"]]
            elif k == "add_fk":
                for a, b in zip(ev["columns"], ev["ref_columns"] or ["id"] * len(ev["columns"])):
                    if a in by:
                        by[a]["references"] = {"entity": ev["ref_table"], "field": b, "on_delete": ev["on_delete"]}
            elif k == "add_pk":
                for c in ev["columns"]:
                    if c in by:
                        by[c].update(primary_key=True, nullable=False)
                if len(ev["columns"]) > 1:
                    ent["composite_key"] = ev["columns"]
            elif k == "add_unique" and len(ev["columns"]) == 1 and ev["columns"][0] in by:
                by[ev["columns"][0]]["unique"] = True
            elif k in ("set_default", "drop_default", "nullable", "set_type", "rename_column") and ev["name"] in by:
                f = by[ev["name"]]
                if k == "set_default":
                    f["default"] = ev["default"]
                elif k == "drop_default":
                    f.pop("default", None)
                elif k == "nullable":
                    f["nullable"] = ev["nullable"]
                elif k == "set_type":
                    f["type"] = ev["type"]
                else:
                    f["name"] = ev["new"]
            elif k == "rename_table":
                del state[ev["table"]]
                ent["name"] = ent["table"] = ev["new"]
                state[ev["new"].lower()] = ent
            else:
                continue
            ent["history"].append(f"{k} {where}")
    return list(state.values()), notes


def sql_extract(text, path):
    toks = _sql_tokens(text)
    out = {"entities": [], "symbols": [], "routes": [], "env_vars": [], "urls": [], "tasks": [], "auth_signals": [],
           "mounts": [], "router_prefixes": {}, "clones": [], "uses_session": [], "sql_strings": [],
           "statements": {"create_table": 0, "alter_table": 0, "create_index": 0, "drop_table": 0, "unparsed": 0},
           "sql_events": []}
    enums = {}
    n = len(toks)
    i = 0
    tables = {}
    while i < n:
        u = toks[i][1].upper() if toks[i][0] == "word" else ""
        if u == "CREATE":
            j = i + 1
            while j < n and toks[j][1].upper() in ("TEMP", "TEMPORARY", "UNLOGGED", "OR", "REPLACE", "GLOBAL",
                                                   "LOCAL", "UNIQUE"):
                j += 1
            kw = toks[j][1].upper() if j < n else ""
            if kw == "TYPE" and j + 1 < n:
                name, k = _sql_name(toks, j + 1)
                if k + 2 < n and toks[k][1].upper() == "AS" and toks[k + 1][1].upper() == "ENUM":
                    vals, k2 = [], k + 2
                    depth = 0
                    while k2 < n:
                        if toks[k2][1] == "(":
                            depth += 1
                        elif toks[k2][1] == ")":
                            depth -= 1
                            if depth == 0:
                                break
                        elif toks[k2][0] == "str":
                            vals.append(toks[k2][1][1:-1])
                        k2 += 1
                    enums[name] = vals
                i = j + 1
                continue
            if kw == "INDEX":
                out["statements"]["create_index"] += 1
            if kw == "TABLE":
                k = j + 1
                if k + 2 < n and toks[k][1].upper() == "IF" and toks[k + 1][1].upper() == "NOT":
                    k += 3
                if k >= n:
                    break
                name, k = _sql_name(toks, k)
                if k < n and toks[k][1] == "(":
                    depth, e = 0, k
                    while e < n:
                        if toks[e][1] == "(":
                            depth += 1
                        elif toks[e][1] == ")":
                            depth -= 1
                            if depth == 0:
                                break
                        e += 1
                    fields, pk_cols, uniques, fks = [], [], [], []
                    for part in _sql_split(toks[k + 1:e]):
                        if not part:
                            continue
                        head = part[0][1].upper() if part[0][0] == "word" else ""
                        if head == "CONSTRAINT" and len(part) > 2:
                            part = part[2:]
                            head = part[0][1].upper()
                        if head == "PRIMARY" and len(part) > 2:
                            cols, _ = _paren_words(part, 2)
                            pk_cols += cols
                        elif head == "UNIQUE":
                            cols, _ = _paren_words(part, 1)
                            uniques.append(cols)
                        elif head == "FOREIGN" and len(part) > 2:
                            cols, nk = _paren_words(part, 2)
                            if nk < len(part) and part[nk][1].upper() == "REFERENCES":
                                tname, nk2 = _sql_name(part, nk + 1)
                                rcols = _paren_words(part, nk2)[0] if nk2 < len(part) and part[nk2][1] == "(" \
                                    else ["id"]
                                fks.append((cols, tname, rcols, _on_delete(part, nk2)))
                        elif head in ("CHECK", "INDEX", "KEY", "EXCLUDE"):
                            continue
                        else:
                            col = _column(part, enums)
                            if col:
                                fields.append(col)
                    by = {f["name"]: f for f in fields}
                    for c in pk_cols:
                        if c in by:
                            by[c]["primary_key"] = True
                            by[c]["nullable"] = False
                    for cols in uniques:
                        if len(cols) == 1 and cols[0] in by:
                            by[cols[0]]["unique"] = True
                    for cols, tname, rcols, od in fks:
                        for a, b in zip(cols, rcols or ["id"] * len(cols)):
                            if a in by:
                                by[a]["references"] = {"entity": tname, "field": b, "on_delete": od}
                    ent = {"name": name, "table": name, "kind": "sql-table", "persistent": True, "fields": fields,
                           "line": toks[i][2], "end_line": toks[min(e, n - 1)][2]}
                    if len(pk_cols) > 1:
                        ent["composite_key"] = pk_cols
                    out["entities"].append(ent)
                    tables[name.lower()] = ent
                    out["sql_events"].append({"kind": "create", "table": name.lower(),
                                              "entity": json.loads(json.dumps(ent)), "line": toks[i][2]})
                    out["statements"]["create_table"] += 1
                    i = e + 1
                    continue
                out["statements"]["unparsed"] += 1
        elif u == "ALTER" and i + 2 < n and toks[i + 1][1].upper() == "TABLE":
            k = i + 2
            if k + 1 < n and toks[k][1].upper() == "IF":
                k += 2
            if k < n and toks[k][1].upper() == "ONLY":
                k += 1
            name, k = _sql_name(toks, k)
            out["statements"]["alter_table"] += 1
            e = k
            while e < n and toks[e][1] != ";":
                e += 1
            for action in _sql_split(toks[k:e]):
                op = _alter_action(action, enums)
                if op:
                    op.update(table=name.lower(), line=toks[i][2])
                    out["sql_events"].append(op)
            i = e
        elif u == "DROP" and i + 2 < n and toks[i + 1][1].upper() == "TABLE":
            k = i + 2
            if k + 1 < n and toks[k][1].upper() == "IF":
                k += 2
            e = k
            while e < n and toks[e][1] != ";":
                e += 1
            for part in _sql_split(toks[k:e]):
                if part and part[0][1].upper() not in ("CASCADE", "RESTRICT"):
                    tname, _ = _sql_name(part, 0)
                    out["sql_events"].append({"kind": "drop_table", "table": tname.lower(), "line": toks[i][2]})
                    out["statements"]["drop_table"] += 1
            i = e
        i += 1
    # this file on its own: its tables with its own ALTER / DROP statements applied (code_intel replays all SQL
    # files together, in migration order, from sql_events)
    out["entities"], out["sql_notes"] = replay_sql([(path, {"sql_events": out["sql_events"]})])
    for e in out["entities"]:
        e.pop("path", None)
    return out


# ---------------------------------------------------------------------------------------------
# Prisma
# ---------------------------------------------------------------------------------------------

PRISMA_TYPES = {"String": "text", "Int": "integer", "BigInt": "integer", "Boolean": "boolean", "DateTime":
                "timestamp", "Float": "number", "Decimal": "number", "Json": "json", "Bytes": "binary"}


def prisma_extract(text, path):
    out = {"entities": [], "symbols": [], "routes": [], "env_vars": [], "urls": [], "tasks": [], "auth_signals": [],
           "mounts": [], "router_prefixes": {}, "clones": [], "uses_session": [], "sql_strings": []}
    lines = text.split("\n")
    enums = {}
    for m in re.finditer(r"(?ms)^\s*enum\s+(\w+)\s*\{(.*?)^\s*\}", text):
        enums[m.group(1)] = [w for w in re.findall(r"^\s*(\w+)", m.group(2), re.M)]
    for m in re.finditer(r'env\("([A-Z0-9_]+)"\)', text):
        out["env_vars"].append({"name": m.group(1), "line": text[:m.start()].count("\n") + 1})
    i = 0
    while i < len(lines):
        mm = re.match(r"^\s*model\s+(\w+)\s*\{", lines[i])
        if not mm:
            i += 1
            continue
        start = i
        name = mm.group(1)
        fields, table = [], None
        i += 1
        while i < len(lines) and not re.match(r"^\s*\}", lines[i]):
            ln = lines[i].split("//")[0].strip()
            mt = re.match(r'^@@map\("([^"]+)"\)', ln)
            if mt:
                table = mt.group(1)
            fm = re.match(r"^(\w+)\s+(\w+)(\[\])?(\?)?\s*(.*)$", ln)
            if fm and not ln.startswith("@@"):
                fname, ftype, arr, opt, attrs = fm.groups()
                col = re.search(r'@map\("([^"]+)"\)', attrs)
                f = {"name": fname, "line": i + 1, "source_type": ftype + (arr or "") + (opt or ""),
                     "nullable": bool(opt), "primary_key": "@id" in attrs}
                if ftype in PRISMA_TYPES:
                    f["type"] = PRISMA_TYPES[ftype]
                elif ftype in enums:
                    f["type"] = "enum"
                    f["enum"] = enums[ftype]
                else:
                    f["type"] = "relation-list" if arr else "relation"
                if re.search(r"@default\((uuid|cuid)\(\)\)", attrs):
                    f["type"] = "uuid" if "uuid" in attrs else "text"
                    f["default"] = "uuid()" if "uuid" in attrs else "cuid()"
                elif re.search(r"@default\(autoincrement\(\)\)", attrs):
                    f["default"] = "autoincrement()"
                else:
                    dm = re.search(r"@default\(([^)]*)\)", attrs)
                    if dm:
                        f["default"] = dm.group(1).strip('"')
                if "@unique" in attrs:
                    f["unique"] = True
                rel = re.search(r"@relation\(([^)]*)\)", attrs)
                if rel:
                    fl = re.search(r"fields:\s*\[([^\]]*)\]", rel.group(1))
                    rf = re.search(r"references:\s*\[([^\]]*)\]", rel.group(1))
                    od = re.search(r"onDelete:\s*(\w+)", rel.group(1))
                    f["relation"] = {"entity": ftype, "fields": [x.strip() for x in (fl.group(1) if fl else "")
                                                                  .split(",") if x.strip()],
                                     "references": [x.strip() for x in (rf.group(1) if rf else "").split(",")
                                                    if x.strip()],
                                     "on_delete": od.group(1).lower() if od else None}
                if col:
                    f["column"] = col.group(1)
                fields.append(f)
            i += 1
        # copy relation info onto the scalar FK fields
        by = {f["name"]: f for f in fields}
        for f in fields:
            r = f.get("relation")
            if r:
                for a, b in zip(r["fields"], r["references"] or ["id"] * len(r["fields"])):
                    if a in by:
                        by[a]["references"] = {"entity": r["entity"], "field": b, "on_delete": r["on_delete"]}
        out["entities"].append({"name": name, "table": table or name, "kind": "prisma", "persistent": True,
                                "fields": [f for f in fields if f["type"] not in ("relation", "relation-list")],
                                "relations": [{"name": f["name"], "entity": f["source_type"].rstrip("[]?"),
                                               "list": f["type"] == "relation-list"} for f in fields
                                              if f["type"] in ("relation", "relation-list")],
                                "line": start + 1, "end_line": i + 1})
        i += 1
    return out


# ---------------------------------------------------------------------------------------------
# YAML subset and OpenAPI
# ---------------------------------------------------------------------------------------------

class YamlError(ValueError):
    pass


def _yaml_scalar(s):
    s = s.strip()
    if not s:
        return None
    if s[0] in "'\"":
        q = s[0]
        end = s.rfind(q)
        if end <= 0:
            raise YamlError("unterminated quoted scalar")
        body = s[1:end]
        return body.replace("''", "'") if q == "'" else body.replace('\\"', '"')
    if s[0] in "[{":
        try:
            return json.loads(s)
        except ValueError:
            inner = s[1:-1].strip()
            if s[0] == "[":
                return [_yaml_scalar(x) for x in _split_flow(inner)] if inner else []
            out = {}
            for x in _split_flow(inner):
                if ":" in x:
                    k, _, v = x.partition(":")
                    out[k.strip().strip("'\"")] = _yaml_scalar(v)
            return out
    if s[0] in "&*!":
        raise YamlError("anchors, aliases and tags are not supported")
    low = s.lower()
    if low in ("true", "yes", "on"):
        return True
    if low in ("false", "no", "off"):
        return False
    if low in ("null", "~"):
        return None
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d*", s):
        return float(s)
    return s


def _split_flow(s):
    parts, depth, cur, q = [], 0, "", None
    for ch in s:
        if q:
            cur += ch
            if ch == q:
                q = None
            continue
        if ch in "'\"":
            q = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur.strip())
    return parts


def _strip_comment(line):
    q = None
    for i, ch in enumerate(line):
        if q:
            if ch == q:
                q = None
        elif ch in "'\"":
            q = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
    return line.rstrip()


def yaml_load(text):
    """Parse a block-YAML subset (mappings, sequences, scalars, flow collections, | and > blocks).
    Returns (data, line_of) where line_of maps a tuple path to its 1-based line."""
    raw = text.replace("\t", "    ").split("\n")
    lines = []
    i = 0
    while i < len(raw):
        ln = raw[i]
        if ln.strip().startswith("---") and not lines:
            i += 1
            continue
        if ln.strip() in ("...",):
            break
        stripped = _strip_comment(ln)
        if stripped.strip():
            lines.append((len(stripped) - len(stripped.lstrip(" ")), stripped.strip(), i + 1))
        i += 1
    line_of = {}
    pos = [0]

    def block_scalar(indent, style):
        out = []
        while pos[0] < len(lines) and lines[pos[0]][0] > indent:
            out.append(lines[pos[0]][1])
            pos[0] += 1
        return ("\n" if style.startswith("|") else " ").join(out)

    def parse(indent, path):
        if pos[0] >= len(lines):
            return None
        ind, content, _ = lines[pos[0]]
        if content.startswith("- ") or content == "-":
            seq = []
            while pos[0] < len(lines):
                ind2, c2, ln2 = lines[pos[0]]
                if ind2 != ind or not (c2.startswith("- ") or c2 == "-"):
                    break
                rest = c2[1:].strip()
                line_of[path + (len(seq),)] = ln2
                if not rest:
                    pos[0] += 1
                    seq.append(parse(ind2 + 1, path + (len(seq),)) if pos[0] < len(lines) and
                               lines[pos[0]][0] > ind2 else None)
                elif re.match(r"^[^'\"\[{][^:]*:(\s|$)", rest) or re.match(r"^['\"][^'\"]*['\"]\s*:(\s|$)", rest):
                    # a mapping starting on the dash line: re-read it as a mapping at the item's indent
                    new_ind = ind2 + (len(c2) - len(rest))
                    lines[pos[0]] = (new_ind, rest, ln2)
                    seq.append(parse(new_ind, path + (len(seq),)))
                else:
                    seq.append(_yaml_scalar(rest))
                    pos[0] += 1
            return seq
        mapping = {}
        while pos[0] < len(lines):
            ind2, c2, ln2 = lines[pos[0]]
            if ind2 < ind:
                break
            if ind2 > ind:
                raise YamlError(f"line {ln2}: unexpected indentation")
            if c2.startswith("- "):
                break
            m = re.match(r"^(\"[^\"]*\"|'[^']*'|[^:]+?)\s*:(?:\s+(.*))?$", c2)
            if not m:
                raise YamlError(f"line {ln2}: cannot read '{c2[:40]}'")
            key = m.group(1).strip().strip("'\"")
            val = m.group(2)
            line_of[path + (key,)] = ln2
            pos[0] += 1
            if val is None or val == "":
                if pos[0] < len(lines) and (lines[pos[0]][0] > ind2 or (
                        lines[pos[0]][0] == ind2 and lines[pos[0]][1].startswith("- "))):
                    mapping[key] = parse(lines[pos[0]][0], path + (key,))
                else:
                    mapping[key] = None
            elif val.startswith(("|", ">")):
                mapping[key] = block_scalar(ind2, val)
            else:
                mapping[key] = _yaml_scalar(val)
        return mapping

    if not lines:
        return {}, line_of
    data = parse(lines[0][0], ())
    if pos[0] < len(lines):
        raise YamlError(f"line {lines[pos[0]][2]}: content after the document could not be read")
    return data, line_of


def openapi_extract(text, path):
    """Paths and operations of an OpenAPI / Swagger document (JSON or YAML)."""
    out = {"documented_routes": [], "security_schemes": [], "global_security": False, "doc_kind": None}
    line_of = {}
    if path.lower().endswith(".json"):
        data = json.loads(text)
    else:
        data, line_of = yaml_load(text)
    if not isinstance(data, dict) or not (data.get("openapi") or data.get("swagger")):
        return None
    out["doc_kind"] = "openapi " + str(data.get("openapi") or data.get("swagger"))
    out["global_security"] = bool(data.get("security"))
    comps = (data.get("components") or {}).get("securitySchemes") or data.get("securityDefinitions") or {}
    if isinstance(comps, dict):
        out["security_schemes"] = [{"name": k, "type": (v or {}).get("type"), "scheme": (v or {}).get("scheme"),
                                    "in": (v or {}).get("in")} for k, v in comps.items() if isinstance(v, dict)]
    base = ""
    servers = data.get("servers")
    if isinstance(servers, list) and servers and isinstance(servers[0], dict):
        u = str(servers[0].get("url") or "")
        mm = re.match(r"^(?:https?://[^/]+)?(/.*)?$", u)
        base = (mm.group(1) or "").rstrip("/") if mm else ""
    if data.get("basePath"):
        base = str(data["basePath"]).rstrip("/")
    for p, ops in (data.get("paths") or {}).items():
        if not isinstance(ops, dict):
            continue
        for m, op in ops.items():
            if m.lower() not in HTTP_METHODS:
                continue
            op = op if isinstance(op, dict) else {}
            req_fields, req_required = [], []
            body = op.get("requestBody") or {}
            content = (body.get("content") or {}) if isinstance(body, dict) else {}
            for media in content.values() if isinstance(content, dict) else []:
                sch = (media or {}).get("schema") or {}
                if isinstance(sch, dict):
                    req_fields = sorted((sch.get("properties") or {}).keys()) if isinstance(
                        sch.get("properties"), dict) else []
                    req_required = list(sch.get("required") or [])
                    if sch.get("$ref"):
                        req_fields = ["$ref:" + str(sch["$ref"]).split("/")[-1]]
                break
            sec = op.get("security")
            out["documented_routes"].append({
                "method": m.upper(), "path": base + p, "line": line_of.get(("paths", p, m)) or
                line_of.get(("paths", p)) or 0, "operation_id": op.get("operationId"),
                "auth": "required" if (sec if sec is not None else out["global_security"]) else "none",
                "request_fields": req_fields, "request_required": req_required,
                "responses": sorted(str(k) for k in (op.get("responses") or {}).keys())})
    return out


README_ENDPOINT = re.compile(r"(?<![\w/])(GET|POST|PUT|PATCH|DELETE)\s+`?(/[A-Za-z0-9_\-./{}:<>\[\]]*)")


def markdown_endpoints(text):
    out = []
    for i, line in enumerate(text.split("\n"), 1):
        for m in README_ENDPOINT.finditer(line):
            out.append({"method": m.group(1), "path": m.group(2).rstrip(".`,)"), "line": i})
    return out

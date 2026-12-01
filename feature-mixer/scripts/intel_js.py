"""JavaScript / TypeScript extractor (lexical): symbols, exports, routes, mounts, NestJS, models.

Part of code_intel.py (Feature Mixer 3.0); intel_lang.py re-exports every name.
Nothing here imports or executes the code it reads. Standard library only, Python 3.8+.
"""

import re

from intel_common import AUTH_NAME, HTTP_METHODS, IGNORED_HOSTS, SQL_STATEMENT, URL_RE  # noqa: F401
from intel_tokens import CALLISH_NOT_METHODS, JS_COMMON_RECEIVERS, JS_ROUTER_FACTORIES, _clone, _js_enforces, _next_brace, match_brace, str_value, tokenize  # noqa: F401

def js_extract(text, path, typescript=False):
    toks = tokenize(text, regex_literals=True)
    out = {"symbols": [], "routes": [], "entities": [], "env_vars": [], "urls": [], "tasks": [], "auth_signals": [],
           "mounts": [], "router_prefixes": {}, "clones": [], "exports": [], "router_vars": [], "imports_bind": {},
           "uses_session": [], "sql_strings": [], "default_export": None}
    n = len(toks)
    router_vars = set()
    exported = set()
    i = 0
    while i < n:
        t = toks[i]
        v = t.value
        nxt = toks[i + 1] if i + 1 < n else None
        # import bindings: import X from './x' / const X = require('./x')
        if v == "import" and t.kind == "id" and nxt is not None and nxt.kind == "id" and nxt.value not in ("type",):
            if i + 3 < n and toks[i + 2].value == "from":
                s = str_value(toks[i + 3])
                if s:
                    out["imports_bind"][nxt.value] = s
        if v in ("const", "let", "var") and nxt is not None and nxt.kind == "id" and i + 2 < n \
                and toks[i + 2].value == "=":
            name = nxt.value
            j = i + 3
            if j < n and toks[j].value == "require" and j + 2 < n:
                s = str_value(toks[j + 2])
                if s:
                    out["imports_bind"][name] = s
            # router factories: express(), express.Router(), Router(), fastify(), new Hono()
            k = j + 1 if j < n and toks[j].value == "new" else j
            callee = []
            while k < n and (toks[k].kind == "id" or toks[k].value == "."):
                callee.append(toks[k].value)
                k += 1
            if k < n and toks[k].value == "(" and JS_ROUTER_FACTORIES.match("".join(callee)):
                router_vars.add(name)
                # Koa router prefix: new Router({ prefix: '/x' })
                if k + 4 < n and toks[k + 1].value == "{" and toks[k + 2].value == "prefix":
                    s = str_value(toks[k + 4])
                    if s:
                        out["router_prefixes"][name] = s
            if "require" in callee and k < n:
                pass
            # functions assigned to consts
            if j < n and (toks[j].value in ("function", "async") or toks[j].value == "("):
                arrow = None
                k2 = j + 1 if toks[j].value == "async" else j
                if k2 < n and toks[k2].value == "function":
                    body = _next_brace(toks, k2)
                elif k2 < n and toks[k2].value == "(":
                    close = match_brace(toks, k2)
                    arrow = close + 1 if close + 1 < n and toks[close + 1].value == "=>" else None
                    body = arrow + 1 if arrow is not None and arrow + 1 < n and toks[arrow + 1].value == "{" \
                        else None
                else:
                    body = None
                if body is not None or arrow is not None:
                    end = match_brace(toks, body) if body is not None else min(n - 1, (arrow or i) + 1)
                    out["symbols"].append({"kind": "function", "name": name, "qualname": name, "line": t.line,
                                           "end_line": toks[end].line, "public": False, "exported": False,
                                           "async": toks[j].value == "async",
                                           "enforces_auth": body is not None and _js_enforces(toks, body, end)})
                    if body is not None:
                        _clone(out, toks, name, body, end)
        if v == "function" and t.kind == "id" and nxt is not None and nxt.kind == "id":
            body = _next_brace(toks, i)
            end = match_brace(toks, body) if body is not None else i
            out["symbols"].append({"kind": "function", "name": nxt.value, "qualname": nxt.value, "line": t.line,
                                   "end_line": toks[end].line, "public": False, "exported": False,
                                   "async": i > 0 and toks[i - 1].value == "async",
                                   "enforces_auth": body is not None and _js_enforces(toks, body, end)})
            if body is not None:
                _clone(out, toks, nxt.value, body, end)
        if v in ("class", "interface") and t.kind == "id" and nxt is not None and nxt.kind == "id" and \
                (i == 0 or toks[i - 1].value != "."):
            body = _next_brace(toks, i)
            end = match_brace(toks, body) if body is not None else i
            decos = []
            k = i - 1
            while k >= 0 and toks[k].value in ("export", "default", "abstract", "declare"):
                k -= 1
            # decorators like @Entity() / @Controller('x') just before the class
            entity = controller = None
            back = k
            while back >= 1 and toks[back].value == ")":
                # walk back to the matching '(' then the '@ name'
                depth, q = 0, back
                while q >= 0:
                    if toks[q].value == ")":
                        depth += 1
                    elif toks[q].value == "(":
                        depth -= 1
                        if depth == 0:
                            break
                    q -= 1
                if q >= 2 and toks[q - 2].value == "@":
                    dname = toks[q - 1].value
                    decos.append(dname)
                    if dname == "Entity":
                        entity = str_value(toks[q + 1]) if q + 1 < n else None
                        entity = entity or ""
                    if dname in ("Controller", "RestController", "RequestMapping"):
                        controller = str_value(toks[q + 1]) if q + 1 < n else ""
                    back = q - 3
                else:
                    break
            sym = {"kind": "interface" if v == "interface" else "class", "name": nxt.value, "qualname": nxt.value,
                   "line": t.line, "end_line": toks[end].line, "public": False, "exported": False,
                   "decorators": decos}
            out["symbols"].append(sym)
            if body is not None and v == "class":
                _js_class_members(out, toks, body, end, nxt.value, entity, controller, path)
        if v in ("type", "enum") and typescript and t.kind == "id" and nxt is not None and nxt.kind == "id" and \
                i + 2 < n and toks[i + 2].value in ("=", "{", "<"):
            out["symbols"].append({"kind": "type" if v == "type" else "enum", "name": nxt.value,
                                   "qualname": nxt.value, "line": t.line, "end_line": t.line, "public": False,
                                   "exported": False})
        # exports
        if v == "export" and t.kind == "id" and nxt is not None:
            k = i + 1
            if toks[k].value == "default":
                k += 1
                if k < n and toks[k].kind == "id" and toks[k].value not in ("function", "class", "async"):
                    out["default_export"] = toks[k].value
            while k < n and toks[k].value in ("async", "declare", "abstract"):
                k += 1
            if k + 1 < n and toks[k].value in ("function", "class", "const", "let", "var", "interface", "type",
                                               "enum"):
                if toks[k + 1].kind == "id":
                    exported.add(toks[k + 1].value)
            elif k < n and toks[k].value == "{":
                close = match_brace(toks, k)
                for q in range(k + 1, close):
                    if toks[q].kind == "id" and toks[q].value != "as" and toks[q - 1].value != "as":
                        exported.add(toks[q].value)
        if v in ("module", "exports") and t.kind == "id":
            # module.exports = X / module.exports = { a, b } / exports.x = / module.exports.x =
            k = i
            chain = []
            while k < n and (toks[k].kind == "id" or toks[k].value == "."):
                chain.append(toks[k].value)
                k += 1
            joined = "".join(chain)
            if k < n and toks[k].value == "=" and (joined.startswith("module.exports") or
                                                   joined.startswith("exports.")):
                if joined in ("module.exports",):
                    if k + 1 < n and toks[k + 1].value == "{":
                        close = match_brace(toks, k + 1)
                        for q in range(k + 2, close):
                            if toks[q].kind == "id" and toks[q - 1].value in ("{", ",") and \
                                    toks[q + 1].value in (",", "}", ":"):
                                exported.add(toks[q].value)
                    elif k + 1 < n and toks[k + 1].kind == "id":
                        exported.add(toks[k + 1].value)
                        out["default_export"] = toks[k + 1].value
                else:
                    exported.add(chain[-1])
        # env vars
        if v == "process" and i + 4 < n and toks[i + 1].value == "." and toks[i + 2].value == "env":
            if toks[i + 3].value == "." and toks[i + 4].kind == "id":
                out["env_vars"].append({"name": toks[i + 4].value, "line": t.line})
            elif toks[i + 3].value == "[" and str_value(toks[i + 4]):
                out["env_vars"].append({"name": str_value(toks[i + 4]), "line": t.line})
        if v == "env" and i >= 2 and toks[i - 1].value == "." and toks[i - 2].value == "meta" and i + 2 < n \
                and toks[i + 1].value == "." and toks[i + 2].kind == "id":
            out["env_vars"].append({"name": toks[i + 2].value, "line": t.line})
        if t.kind in ("str", "tpl"):
            s = str_value(t) or ""
            m = URL_RE.match(s)
            if m and not IGNORED_HOSTS.search(m.group(1)):
                out["urls"].append({"host": m.group(1).lower(), "line": t.line})
            if SQL_STATEMENT.match(s):
                out["sql_strings"].append({"line": t.line, "sql": s[:400]})
        # routes: X.get('/path', ...)
        if t.kind == "id" and nxt is not None and nxt.value == "." and i + 3 < n and \
                toks[i + 2].value in HTTP_METHODS + ("all", "use", "route") and toks[i + 3].value == "(":
            _js_route(out, toks, i, router_vars)
        # mongoose / sequelize models
        if v == "model" and nxt is not None and nxt.value == "(" and i + 2 < n and str_value(toks[i + 2]):
            if i >= 2 and toks[i - 1].value == "." and toks[i - 2].value == "mongoose" or \
                    (i >= 1 and toks[i - 1].value != "."):
                out["entities"].append({"name": str_value(toks[i + 2]), "table": None, "kind": "mongoose",
                                        "persistent": True, "fields": [], "line": t.line, "end_line": t.line})
        if v == "define" and i >= 2 and toks[i - 1].value == "." and nxt is not None and nxt.value == "(" and \
                i + 2 < n and str_value(toks[i + 2]):
            fields = []
            if i + 4 < n and toks[i + 3].value == "," and toks[i + 4].value == "{":
                close = match_brace(toks, i + 4)
                fields = _object_fields(toks, i + 4, close)
            out["entities"].append({"name": str_value(toks[i + 2]), "table": None, "kind": "sequelize",
                                    "persistent": True, "fields": fields, "line": t.line, "end_line": t.line})
        if v in ("session", "cookieSession") and nxt is not None and nxt.value == "(":
            out["uses_session"].append(t.line)
        i += 1
    out["js_mounts"] = _js_mounts(toks)
    for i in range(n - 2):
        if toks[i].value == "setGlobalPrefix" and toks[i + 1].value == "(" and str_value(toks[i + 2]) is not None:
            out["global_prefix"] = str_value(toks[i + 2])
        if toks[i].value == "forRoutes" and toks[i + 1].value == "(":
            close = match_brace(toks, i + 1)
            routes = []
            q = i + 2
            while q < close:
                if toks[q].value == "{":
                    e = match_brace(toks, q)
                    body = toks[q + 1:e]
                    path = method = None
                    for k in range(len(body) - 2):
                        if body[k].value == "path" and body[k + 1].value == ":":
                            path = str_value(body[k + 2])
                        if body[k].value == "method" and body[k + 1].value == ":":
                            method = body[k + 4].value if k + 4 < len(body) and body[k + 3].value == "." else None
                    if path is not None:
                        routes.append(((method or "ALL").upper().replace("ALL", "ANY"), path))
                    q = e
                elif str_value(toks[q]) is not None:
                    routes.append(("ANY", str_value(toks[q])))
                q += 1
            mids = []
            j = _chain_head(toks, i - 2)
            for k in range(j, i):
                if toks[k].value == "apply" and k + 1 < n and toks[k + 1].value == "(":
                    mids = [x.value for x in toks[k + 2:match_brace(toks, k + 1)] if x.kind == "id"]
            out.setdefault("nest_middleware", []).append({"middleware": mids, "routes": routes,
                                                          "line": toks[i].line})
    if any(m["owner"] == "default" for m in out["js_mounts"]) and out["default_export"] is None:
        out["default_export"] = "default"
    out["router_vars"] = sorted(router_vars)
    for s in out["symbols"]:
        if s["name"] in exported or s["name"] == out["default_export"]:
            s["exported"] = s["public"] = True
    out["exports"] = sorted(exported)
    return out


def _match_back(toks, j):
    """Index of the '(' matching the ')' at toks[j]."""
    depth = 0
    for k in range(j, -1, -1):
        if toks[k].kind == "punc" and toks[k].value == ")":
            depth += 1
        elif toks[k].kind == "punc" and toks[k].value == "(":
            depth -= 1
            if depth == 0:
                return k
    return 0


def _chain_head(toks, j):
    """Index of the first token of the call chain that ends at toks[j] (a.b().c(x).d -> a)."""
    while j >= 0:
        if toks[j].kind == "punc" and toks[j].value == ")":
            j = _match_back(toks, j) - 1
            continue
        if toks[j].kind == "id":
            if j >= 1 and toks[j - 1].value == ".":
                j -= 2
                continue
            return j
        return j + 1
    return 0


def _js_mounts(toks):
    """Every X.use(...) call, also in chains (Router().use(a).use('/p', b)), with the router that owns it:
    the receiver variable, the variable the chain is assigned to, or 'default' for export default."""
    out = []
    n = len(toks)
    for i in range(2, n - 1):
        if not (toks[i].value == "use" and toks[i - 1].value == "." and toks[i + 1].value == "("):
            continue
        head = _chain_head(toks, i - 2)
        owner = None
        if head >= 0 and toks[head].kind == "id" and (head + 1 < n and toks[head + 1].value == "."):
            owner = toks[head].value
        if head >= 2 and toks[head - 1].value == "=" and toks[head - 2].kind == "id":
            owner = toks[head - 2].value
        if head >= 2 and toks[head - 1].value == "default" and toks[head - 2].value == "export":
            owner = "default"
        if head >= 1 and toks[head - 1].value == "new" and head >= 3 and toks[head - 2].value == "=":
            owner = toks[head - 3].value
        close = match_brace(toks, i + 1)
        args, cur, depth = [], [], 0
        for q in range(i + 2, close):
            t = toks[q]
            if t.kind == "punc" and t.value in "([{":
                depth += 1
            elif t.kind == "punc" and t.value in ")]}":
                depth -= 1
            if depth == 0 and t.kind == "punc" and t.value == ",":
                args.append(cur)
                cur = []
            else:
                cur.append(t)
        if cur:
            args.append(cur)
        prefix = str_value(args[0][0]) if args and len(args[0]) == 1 else None
        rest = args[1:] if prefix is not None else args
        targets, middleware = [], []
        for a in rest:
            if len(a) == 1 and a[0].kind == "id":
                targets.append(a[0].value)
            elif len(a) == 4 and a[0].value == "require" and str_value(a[2]):
                targets.append("require:" + str_value(a[2]))
            else:
                middleware.append("".join(x.value for x in a)[:80])
        out.append({"owner": owner, "prefix": prefix, "targets": targets, "middleware": middleware,
                    "line": toks[i].line})
    return out


def _object_fields(toks, a, b):
    """Top-level keys of an object literal toks[a]..toks[b] with a rough type."""
    fields = []
    depth = 0
    q = a
    while q < b:
        tv = toks[q].value
        if toks[q].kind == "punc" and tv in "{[(":
            depth += 1
        elif toks[q].kind == "punc" and tv in "}])":
            depth -= 1
        elif depth == 1 and toks[q].kind in ("id", "str") and q + 1 < b and toks[q + 1].value == ":" and \
                toks[q - 1].value in ("{", ","):
            name = str_value(toks[q]) if toks[q].kind == "str" else tv
            typ = ""
            r = q + 2
            while r < b and toks[r].value not in (",", "}") and len(typ) < 60:
                typ += toks[r].value
                if toks[r].value in ("{", "[", "("):
                    r = match_brace(toks, r)
                    typ += "..."
                r += 1
            canon = "text" if re.search(r"(?i)string|text|char", typ) else "integer" if re.search(
                r"(?i)integer|int\b|bigint", typ) else "number" if re.search(r"(?i)number|float|decimal|double",
                                                                             typ) else "boolean" if re.search(
                r"(?i)bool", typ) else "timestamp" if re.search(r"(?i)date", typ) else "uuid" if re.search(
                r"(?i)uuid", typ) else "json" if re.search(r"(?i)json|mixed|object", typ) else "unknown"
            required = bool(re.search(r"required:true|allowNull:false", typ.replace(" ", "")))
            fields.append({"name": name, "type": canon, "source_type": typ[:60], "nullable": not required,
                           "primary_key": "primaryKey:true" in typ.replace(" ", ""), "line": toks[q].line})
        q += 1
    return fields


def _js_class_members(out, toks, body, end, cls, entity, controller, path):
    n = len(toks)
    depth = 0
    q = body
    fields = []
    pending = []
    while q < end:
        t = toks[q]
        if t.kind == "punc" and t.value == "{":
            depth += 1
        elif t.kind == "punc" and t.value == "}":
            depth -= 1
        elif depth == 1 and t.value == "@" and q + 1 < n and toks[q + 1].kind == "id":
            dname = toks[q + 1].value
            arg = str_value(toks[q + 3]) if q + 3 < n and toks[q + 2].value == "(" else None
            pending.append((dname, arg, toks[q + 2].value == "(" and q + 2 < n))
            if q + 2 < n and toks[q + 2].value == "(":
                q = match_brace(toks, q + 2)
            q += 1
            continue
        elif depth == 1 and t.kind == "id" and q + 1 < n and toks[q + 1].value == "(" and \
                t.value not in CALLISH_NOT_METHODS and toks[q - 1].value not in (".", "new"):
            close = match_brace(toks, q + 1)
            if close + 1 < n and (toks[close + 1].value == "{" or toks[close + 1].value == ":"):
                b = _next_brace(toks, close + 1, 60)
                e = match_brace(toks, b) if b is not None else close
                name = f"{cls}.{t.value}"
                out["symbols"].append({"kind": "method", "name": t.value, "qualname": name, "line": t.line,
                                       "end_line": toks[e].line, "public": not t.value.startswith(("_", "#")),
                                       "exported": False, "decorators": [p[0] for p in pending]})
                for dname, arg, _ in pending:
                    if dname.lower() in HTTP_METHODS or dname in ("All",):
                        prefix = "/" + (controller or "").strip("/") if controller else ""
                        sub = "/" + (arg or "").strip("/") if arg else ""
                        out["routes"].append({"method": dname.upper(), "path": (prefix + sub) or "/",
                                              "handler": name, "line": t.line, "end_line": toks[e].line,
                                              "router": cls, "framework": "nestjs",
                                              "middleware": [p[0] for p in pending if AUTH_NAME.search(p[0])],
                                              "decorators": [p[0] for p in pending]})
                if b is not None:
                    _clone(out, toks, name, b, e)
                    q = e
                pending = []
        elif depth == 1 and entity is not None and t.kind == "id" and q + 1 < n and \
                toks[q + 1].value in (":", "?", "!") and pending:
            optional = toks[q + 1].value == "?"
            k = q + 2 if toks[q + 1].value != ":" else q + 2
            if toks[q + 1].value in ("?", "!") and k < n and toks[k].value == ":":
                k += 1
            typ = toks[k].value if k < n else ""
            names = [p[0] for p in pending]
            if any(nm in ("Column", "PrimaryGeneratedColumn", "PrimaryColumn", "CreateDateColumn",
                          "UpdateDateColumn", "ManyToOne", "OneToMany", "OneToOne", "ManyToMany", "JoinColumn")
                   for nm in names):
                canon = {"string": "text", "number": "number", "boolean": "boolean", "Date": "timestamp"}.get(
                    typ, "reference" if any(nm in ("ManyToOne", "OneToOne") for nm in names) else "unknown")
                if "PrimaryGeneratedColumn" in names:
                    canon = "uuid" if any(p[1] == "uuid" for p in pending) else "integer"
                fields.append({"name": t.value, "type": canon, "source_type": typ, "nullable": optional,
                               "primary_key": any(nm.startswith("Primary") for nm in names), "line": t.line})
            pending = []
        q += 1
    if entity is not None:
        out["entities"].append({"name": cls, "table": entity or None, "kind": "typeorm", "persistent": True,
                                "fields": fields, "line": toks[body].line, "end_line": toks[end].line})


def _js_route(out, toks, i, router_vars):
    n = len(toks)
    recv = toks[i].value
    meth = toks[i + 2].value
    open_ = i + 3
    close = match_brace(toks, open_)
    first = toks[open_ + 1] if open_ + 1 < n else None
    path = str_value(first)
    # receiver must look like a router
    if recv not in router_vars and recv not in JS_COMMON_RECEIVERS:
        return
    # split top-level args
    args, cur, depth = [], [], 0
    for q in range(open_ + 1, close):
        tv = toks[q]
        if tv.kind == "punc" and tv.value in "([{":
            depth += 1
        elif tv.kind == "punc" and tv.value in ")]}":
            depth -= 1
        if depth == 0 and tv.kind == "punc" and tv.value == ",":
            args.append(cur)
            cur = []
        else:
            cur.append(tv)
    if cur:
        args.append(cur)
    if meth == "use":
        if path is not None and len(args) >= 2:
            last = args[-1]
            target = "".join(x.value for x in last) if all(x.kind == "id" or x.value == "." for x in last) else None
            if target is None and last and last[0].value == "require" and len(last) >= 3:
                target = "require:" + (str_value(last[2]) or "")
            mids = ["".join(x.value for x in a) for a in args[1:-1]]
            out["mounts"].append({"router": recv, "prefix": path, "target": target, "kind": "express-use",
                                  "middleware": mids, "line": toks[i].line})
        elif path is None and args:
            mids = ["".join(x.value for x in a)[:80] for a in args]
            out["mounts"].append({"router": recv, "prefix": None, "target": None, "kind": "express-middleware",
                                  "middleware": mids, "line": toks[i].line})
        return
    if meth == "route":
        if path is None:
            return
        # chained: router.route('/x').get(h).post(h)
        q = close + 1
        while q + 2 < n and toks[q].value == "." and toks[q + 1].value in HTTP_METHODS + ("all",) and \
                toks[q + 2].value == "(":
            c2 = match_brace(toks, q + 2)
            inner = [x for x in toks[q + 3:c2] if x.kind == "id"]
            mids = [x.value for x in inner[:-1]] if len(inner) > 1 else []
            out["routes"].append({"method": toks[q + 1].value.upper().replace("ALL", "ANY"), "path": path,
                                  "handler": inner[-1].value if inner else "", "line": toks[q].line,
                                  "end_line": toks[c2].line, "router": recv, "middleware": mids})
            q = c2 + 1
        return
    if path is None or not (path.startswith("/") or path == "*"):
        return
    middles = []
    handler = ""
    for a in args[1:]:
        text = "".join(x.value for x in a)
        if a and a[0].value in ("function", "async", "(") or "=>" in text:
            handler = handler or "(inline)"
            continue
        middles.append(text[:80])
    if middles and not handler:
        handler = middles.pop()
    out["routes"].append({"method": "ANY" if meth == "all" else meth.upper(), "path": path, "handler": handler,
                          "line": toks[i].line, "end_line": toks[close].line, "router": recv,
                          "middleware": middles})

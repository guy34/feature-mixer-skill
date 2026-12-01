"""Python extractor (standard ast module): symbols, routes, models, env vars, auth markers.

Part of code_intel.py (Feature Mixer 3.0); intel_lang.py re-exports every name.
Nothing here imports or executes the code it reads. Standard library only, Python 3.8+.
"""

import ast
import re

from intel_common import HTTP_METHODS, IGNORED_HOSTS, SQL_STATEMENT, URL_RE, clone_signature, parse_python  # noqa: F401

def py_clone_tokens(node):
    out = []
    for n in ast.walk(node):
        name = type(n).__name__
        if name in ("Load", "Store", "Del"):
            continue
        if isinstance(n, ast.Constant):
            out.append("C:" + type(n.value).__name__)
        elif isinstance(n, ast.Attribute):
            out.append("A:" + n.attr)
        else:
            out.append(name)
    return out


# ---------------------------------------------------------------------------------------------
# Python (ast)
# ---------------------------------------------------------------------------------------------

def _dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    if isinstance(node, ast.Call):
        return _dotted(node.func)
    if isinstance(node, ast.Subscript):
        return _dotted(node.value)
    return ""


def subscript_key(node):
    """The index node of a Subscript on every Python version (3.8 wraps it in ast.Index)."""
    sl = node.slice
    if type(sl).__name__ == "Index":  # Python 3.8
        sl = sl.value
    return sl


def _const_str(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _ann(node):
    """A short text form of a type annotation (ast.unparse is 3.9+)."""
    if node is None:
        return ""
    if hasattr(ast, "unparse"):
        try:
            return ast.unparse(node)  # novermin (guarded by hasattr; 3.8 uses the fallback below)
        except Exception:  # pragma: no cover - defensive
            pass
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _dotted(node)
    if isinstance(node, ast.Subscript):
        inner = subscript_key(node)
        return f"{_dotted(node.value)}[{_ann(inner)}]"
    if isinstance(node, ast.Constant):
        return "None" if node.value is None else repr(node.value)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):  # X | None
        return f"{_ann(node.left)} | {_ann(node.right)}"
    if isinstance(node, ast.Tuple):  # Dict[str, int]
        return ", ".join(_ann(e) for e in node.elts)
    return type(node).__name__


def _signature(fn):
    a = fn.args
    parts = [x.arg for x in getattr(a, "posonlyargs", [])] + [x.arg for x in a.args]
    nd = len(a.defaults)
    if nd:
        parts = parts[:-nd] + [p + "=..." for p in parts[-nd:]]
    if a.vararg:
        parts.append("*" + a.vararg.arg)
    parts += [k.arg + ("=..." if d is not None else "") for k, d in zip(a.kwonlyargs, a.kw_defaults)]
    if a.kwarg:
        parts.append("**" + a.kwarg.arg)
    return f"{fn.name}({', '.join(parts)})"


def _kw(call, name):
    for k in call.keywords:
        if k.arg == name:
            return k.value
    return None


def _str_list(node):
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return [v for v in (_const_str(e) for e in node.elts) if v is not None]
    s = _const_str(node)
    return [s] if s is not None else []


def _literal(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        return None


PY_FIELD_TYPES = {"Integer": "integer", "BigInteger": "integer", "SmallInteger": "integer", "String": "text",
                  "Text": "text", "Unicode": "text", "UnicodeText": "text", "Boolean": "boolean", "DateTime":
                  "timestamp", "Date": "date", "Time": "time", "Float": "number", "Numeric": "number",
                  "Decimal": "number", "JSON": "json", "JSONB": "json", "LargeBinary": "binary", "UUID": "uuid",
                  "Uuid": "uuid", "Enum": "enum", "ARRAY": "array", "Interval": "interval",
                  # Django
                  "AutoField": "integer", "BigAutoField": "integer", "IntegerField": "integer",
                  "BigIntegerField": "integer", "SmallIntegerField": "integer", "PositiveIntegerField": "integer",
                  "CharField": "text", "TextField": "text", "EmailField": "text", "SlugField": "text",
                  "URLField": "text", "BooleanField": "boolean", "DateTimeField": "timestamp", "DateField": "date",
                  "FloatField": "number", "DecimalField": "number", "JSONField": "json", "UUIDField": "uuid",
                  "BinaryField": "binary", "FileField": "text", "ImageField": "text", "ForeignKey": "reference",
                  "OneToOneField": "reference", "ManyToManyField": "many-to-many", "TimeField": "time"}


DJANGO_MODEL_BASES = {"AbstractBaseUser", "AbstractUser"}
# columns Django's own abstract bases add (django.contrib.auth.base_user / models; stable since Django 1.x)
_PW = [("password", "text", False, None), ("last_login", "timestamp", True, None)]
_PERM = [("is_superuser", "boolean", False, False)]
_USER = [("username", "text", False, None), ("first_name", "text", False, ""), ("last_name", "text", False, ""),
         ("email", "text", False, ""), ("is_staff", "boolean", False, False), ("is_active", "boolean", False, True),
         ("date_joined", "timestamp", False, "now")]
DJANGO_BUILTIN_FIELDS = {"AbstractBaseUser": _PW, "PermissionsMixin": _PERM, "AbstractUser": _PW + _PERM + _USER}


def _py_model_field(name, call, line):
    fname = _dotted(call.func).split(".")[-1]
    f = {"name": name, "line": line}
    if fname in ("Column", "mapped_column"):
        typ = None
        ref = None
        for arg in call.args:
            if isinstance(arg, ast.Call) and _dotted(arg.func).split(".")[-1] == "ForeignKey":
                target = _const_str(arg.args[0]) if arg.args else None
                ondel = _const_str(_kw(arg, "ondelete")) if _kw(arg, "ondelete") is not None else None
                if target:
                    t, _, c = target.partition(".")
                    ref = {"entity": t, "field": c or "id", "on_delete": (ondel or "").lower() or None}
            elif typ is None:
                tname = _dotted(arg).split(".")[-1]
                if tname in PY_FIELD_TYPES:
                    typ = tname
                    if tname == "Enum" and isinstance(arg, ast.Call):
                        vals = [v for v in (_const_str(a) for a in arg.args) if v is not None]
                        if vals:
                            f["enum"] = vals
        f["type"] = PY_FIELD_TYPES.get(typ or "", (typ or "unknown").lower())
        f["source_type"] = typ
        pk = _literal(_kw(call, "primary_key")) if _kw(call, "primary_key") is not None else False
        f["primary_key"] = bool(pk)
        nullable = _kw(call, "nullable")
        f["nullable"] = (not pk) if nullable is None else bool(_literal(nullable))
        if _kw(call, "unique") is not None:
            f["unique"] = bool(_literal(_kw(call, "unique")))
        if _kw(call, "default") is not None:
            d = _literal(_kw(call, "default"))
            f["default"] = d if isinstance(d, (str, int, float, bool)) else "(expression)"
        if ref:
            f["references"] = ref
        return f
    if fname in ("Field", "Relationship", "relationship", "PrivateAttr"):
        return None  # pydantic / SQLModel: read from the annotation by the caller
    if fname.endswith("Field") or fname in ("ForeignKey", "OneToOneField", "ManyToManyField"):
        f["source_type"] = fname
        f["type"] = PY_FIELD_TYPES.get(fname, "unknown")
        f["primary_key"] = bool(_literal(_kw(call, "primary_key"))) if _kw(call, "primary_key") is not None else \
            fname in ("AutoField", "BigAutoField")
        null = _kw(call, "null")
        f["nullable"] = bool(_literal(null)) if null is not None else False
        if _kw(call, "unique") is not None:
            f["unique"] = bool(_literal(_kw(call, "unique")))
        if _kw(call, "default") is not None:
            d = _literal(_kw(call, "default"))
            f["default"] = d if isinstance(d, (str, int, float, bool)) else "(expression)"
        elif any(_literal(_kw(call, k)) is True for k in ("auto_now", "auto_now_add") if _kw(call, k) is not None):
            f["default"] = "now"  # set by Django on save
        choices = _literal(_kw(call, "choices")) if _kw(call, "choices") is not None else None
        if isinstance(choices, (list, tuple)):
            vals = [c[0] for c in choices if isinstance(c, (list, tuple)) and c]
            if vals:
                f["enum"] = [str(v) for v in vals]
        if fname in ("ForeignKey", "OneToOneField", "ManyToManyField") and call.args:
            target = _const_str(call.args[0]) or _dotted(call.args[0])
            ondel = _dotted(_kw(call, "on_delete")).split(".")[-1].lower() if _kw(call, "on_delete") else None
            f["references"] = {"entity": target, "field": "id", "on_delete": ondel}
            if fname == "ManyToManyField":
                f["relation"] = "many-to-many"  # a join table, not a column of this table
            else:
                dbc = _const_str(_kw(call, "db_column")) if _kw(call, "db_column") is not None else None
                f["column"] = dbc or name + "_id"
        return f
    return None


def _enforces_auth(fn):
    """True when a hook can refuse a request: abort(401/403), a 401/403 response, or a redirect to a login page.
    Loading the current user (g.user = ...) is not enforcement."""
    for n in ast.walk(fn):
        if isinstance(n, ast.Call):
            name = _dotted(n.func).split(".")[-1]
            if name in ("abort", "HTTPException", "Unauthorized", "Forbidden") and any(
                    isinstance(a, ast.Constant) and a.value in (401, 403) for a in n.args) or name in (
                    "Unauthorized", "Forbidden", "PermissionDenied"):
                return True
            if name == "redirect" and re.search(r"(?i)login|signin|sign_in|auth", ast.dump(n)):
                return True
        if isinstance(n, ast.Return) and isinstance(n.value, ast.Tuple) and any(
                isinstance(e, ast.Constant) and e.value in (401, 403) for e in n.value.elts):
            return True
    return False


class _PyVisitor(ast.NodeVisitor):
    def __init__(self, path, text):
        self.path = path
        self.flask_sqlalchemy = "flask_sqlalchemy" in text
        self.lines = text.count("\n") + 1
        self.out = {"symbols": [], "routes": [], "entities": [], "env_vars": [], "urls": [], "tasks": [],
                    "auth_signals": [], "mounts": [], "router_prefixes": {}, "before_request_auth": [],
                    "clones": [], "cli": [], "all": None, "uses_session": [], "sql_strings": []}
        self.stack = []
        self.class_fields = {}
        self.class_kind = {}

    # -- helpers
    def _loc(self, node):
        return {"line": getattr(node, "lineno", 0), "end_line": getattr(node, "end_lineno", None) or
                getattr(node, "lineno", 0)}

    def visit_Module(self, node):
        for st in node.body:
            if isinstance(st, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in st.targets):
                vals = _literal(st.value)
                if isinstance(vals, (list, tuple)):
                    self.out["all"] = [str(v) for v in vals]
        self.generic_visit(node)

    def visit_Assign(self, node):
        if isinstance(node.value, ast.Call):
            fname = _dotted(node.value.func)
            short = fname.split(".")[-1]
            for t in node.targets:
                if not isinstance(t, ast.Name):
                    continue
                if short == "Blueprint":
                    prefix = _const_str(_kw(node.value, "url_prefix")) if _kw(node.value, "url_prefix") else ""
                    self.out["router_prefixes"][t.id] = prefix or ""
                elif short == "APIRouter":
                    prefix = _const_str(_kw(node.value, "prefix")) if _kw(node.value, "prefix") else ""
                    self.out["router_prefixes"][t.id] = prefix or ""
                elif short in ("DefaultRouter", "SimpleRouter"):
                    self.out.setdefault("drf_routers", []).append(t.id)
        if any(isinstance(t, ast.Name) and t.id == "REST_FRAMEWORK" for t in node.targets) and \
                isinstance(node.value, ast.Dict):
            for k, v in zip(node.value.keys, node.value.values):
                if _const_str(k) == "DEFAULT_PERMISSION_CLASSES":
                    self.out["drf_default_permissions"] = [x.split(".")[-1] for x in _str_list(v)] or \
                        [_dotted(e).split(".")[-1] for e in getattr(v, "elts", [])]
        # Django urlpatterns
        if any(isinstance(t, ast.Name) and t.id == "urlpatterns" for t in node.targets) or (
                isinstance(node, ast.AugAssign)):
            self._django_urls(node.value)
        self.generic_visit(node)

    def visit_AugAssign(self, node):
        if isinstance(node.target, ast.Name) and node.target.id == "urlpatterns":
            self._django_urls(node.value)
        self.generic_visit(node)

    def _django_urls(self, value):
        if not isinstance(value, (ast.List, ast.Tuple)):
            return
        for e in value.elts:
            if not isinstance(e, ast.Call):
                continue
            fn = _dotted(e.func).split(".")[-1]
            if fn not in ("path", "re_path", "url") or not e.args:
                continue
            route = _const_str(e.args[0])
            if route is None:
                continue
            target = e.args[1] if len(e.args) > 1 else None
            if isinstance(target, ast.Call) and _dotted(target.func).split(".")[-1] == "include":
                arg = target.args[0] if target.args else None
                if isinstance(arg, ast.Tuple) and arg.elts:  # include(('app.urls', 'app'))
                    arg = arg.elts[0]
                mod = _const_str(arg) if arg is not None else None
                prefix = "/" + route.lstrip("^").rstrip("$")
                if mod:
                    self.out["mounts"].append({"prefix": prefix, "module": mod, "kind": "django-include",
                                               "line": e.lineno})
                elif isinstance(arg, ast.Attribute) and arg.attr == "urls":  # include(router.urls)
                    self.out["mounts"].append({"prefix": prefix, "router": _dotted(arg.value), "kind": "drf-include",
                                               "line": e.lineno})
                continue
            handler = _dotted(target) if target is not None else ""
            if handler.endswith(".as_view"):
                handler = handler[:-len(".as_view")]
            self.out["routes"].append({"method": "ANY", "path": "/" + route.lstrip("^").rstrip("$"),
                                       "handler": handler, "line": e.lineno, "end_line": e.lineno,
                                       "framework": "django", "router": None, "decorators": []})

    def _func(self, node, is_async):
        qual = ".".join([s for s in self.stack] + [node.name])
        decos = [_dotted(d) for d in node.decorator_list]
        sym = {"kind": "method" if self.stack else "function", "name": node.name, "qualname": qual,
               "signature": _signature(node), "decorators": decos, "async": is_async,
               "public": not node.name.startswith("_") or (node.name.startswith("__") and node.name.endswith("__")),
               "enforces_auth": _enforces_auth(node), **self._loc(node)}
        self.out["symbols"].append(sym)
        sig = clone_signature(py_clone_tokens(node))
        if sig:
            self.out["clones"].append({"symbol": qual, "line": node.lineno, "end_line": sym["end_line"],
                                       "exact": sig[0], "minhash": sig[1]})
        for d in node.decorator_list:
            self._route_decorator(d, node, decos)
            dn = _dotted(d)
            short = dn.split(".")[-1]
            if short in ("task", "shared_task", "periodic_task", "actor"):
                self.out["tasks"].append({"name": qual, "kind": "background-task", "line": node.lineno})
            if short in ("command", "group") and ("click" in dn or "cli" in dn):
                self.out["cli"].append({"name": qual, "line": node.lineno})
            if short in ("before_request", "before_app_request") and _enforces_auth(node):
                self.out["before_request_auth"].append({"router": dn.rsplit(".", 1)[0], "handler": qual,
                                                        "line": node.lineno, "app_wide": short ==
                                                        "before_app_request"})
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    def visit_FunctionDef(self, node):
        self._func(node, False)

    def visit_AsyncFunctionDef(self, node):
        self._func(node, True)

    def _route_decorator(self, d, fn, decos):
        if not isinstance(d, ast.Call) or not isinstance(d.func, ast.Attribute):
            return
        attr = d.func.attr
        router = _dotted(d.func.value)
        if attr not in HTTP_METHODS + ("route", "api_route", "websocket"):
            return
        path = _const_str(d.args[0]) if d.args else None
        if path is None:
            path = _const_str(_kw(d, "path")) or _const_str(_kw(d, "rule"))
        if path is None or not (path.startswith("/") or path == ""):
            return
        if attr in ("route", "api_route"):
            methods = [m.upper() for m in _str_list(_kw(d, "methods"))] if _kw(d, "methods") is not None else \
                (["GET"] if attr == "route" else ["ANY"])
        elif attr == "websocket":
            methods = ["WEBSOCKET"]
        else:
            methods = [attr.upper()]
        deps = []
        for a in fn.args.args + fn.args.kwonlyargs:
            ann = _ann(a.annotation) if a.annotation is not None else ""
            if re.search(r"(?i)current_?(user|active|superuser|account)|Depends\(.*(auth|user|token)", ann) or \
                    re.fullmatch(r"(?i)current_?(user|active_user|superuser|account)", a.arg):
                deps.append(f"param:{a.arg}: {ann}".strip(": "))
        for default in list(fn.args.defaults) + [x for x in fn.args.kw_defaults if x is not None]:
            if isinstance(default, ast.Call) and _dotted(default.func).split(".")[-1] in ("Depends", "Security"):
                target = default.args[0] if default.args else None
                name = _dotted(target) if target is not None else "Depends"
                if isinstance(target, ast.Call) and any(
                        (k.arg in ("required", "auto_error") and _literal(k.value) is False) or
                        (k.arg == "optional" and _literal(k.value) is True) for k in target.keywords):
                    name += "(optional)"  # e.g. Depends(get_current_user(required=False))
                deps.append(name)
        for dep in d.keywords:
            if dep.arg == "dependencies":
                for e in getattr(dep.value, "elts", []):
                    if isinstance(e, ast.Call) and e.args:
                        deps.append(_dotted(e.args[0]))
        params = re.findall(r"[{<]([^}>]+)[}>]", path)
        for m in methods:
            self.out["routes"].append({"method": m, "path": path, "handler": ".".join(self.stack + [fn.name]),
                                       "line": d.lineno, "end_line": getattr(fn, "end_lineno", fn.lineno),
                                       "router": router, "decorators": [x for x in decos if x != _dotted(d)],
                                       "dependencies": deps, "params": [p.split(":")[-1] for p in params],
                                       "body_auth": self._body_auth(fn)})

    @staticmethod
    def _body_auth(fn):
        text = ast.dump(fn)
        return bool(re.search(r"(?i)'(current_user|g\.user|login_required|abort)'|attr='user'|"
                              r"Constant\(value=40[13][,)]|has_permission|check_permission|is_authenticated", text))

    def visit_ClassDef(self, node):
        bases = [_dotted(b) for b in node.bases]
        perms = None
        for st in node.body:
            if isinstance(st, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "permission_classes"
                                                  for t in st.targets):
                perms = [_dotted(e).split(".")[-1] for e in getattr(st.value, "elts", [st.value])]
        if any(re.search(r"Settings$|Config$|^BaseSettings$", b.split(".")[-1]) for b in bases) or \
                re.search(r"Settings$|Config$", node.name):
            for st in node.body:
                tgt = st.target if isinstance(st, ast.AnnAssign) else (st.targets[0] if isinstance(st, ast.Assign) and
                                                                      len(st.targets) == 1 else None)
                val = getattr(st, "value", None)
                if isinstance(tgt, ast.Name) and _const_str(val) is not None:
                    self.out.setdefault("settings_defaults", {})[tgt.id] = {"value": val.value, "line": st.lineno,
                                                                           "class": node.name}
        self.out.setdefault("classes", {})[node.name] = {
            "bases": [b.split(".")[-1] for b in bases], "line": node.lineno,
            "methods": [x.name for x in node.body if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))],
            "permission_classes": perms}
        self.class_keywords = {k.arg: _literal(k.value) for k in node.keywords if k.arg}
        decos = [_dotted(d) for d in node.decorator_list]
        sym = {"kind": "class", "name": node.name, "qualname": ".".join(self.stack + [node.name]),
               "bases": bases, "decorators": decos, "public": not node.name.startswith("_"), **self._loc(node)}
        self.out["symbols"].append(sym)
        self._model(node, bases, decos)
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    def _core_table(self, node):
        """sa.Table('followers', metadata, sa.Column('follower_id', sa.Integer, sa.ForeignKey('user.id'), ...))"""
        fields = []
        for col in node.args[2:]:
            if not (isinstance(col, ast.Call) and _dotted(col.func).split(".")[-1] == "Column" and col.args):
                continue
            name = _const_str(col.args[0])
            if not name:
                continue
            rest = ast.Call(func=col.func, args=col.args[1:], keywords=col.keywords)
            f = _py_model_field(name, rest, col.lineno)
            if f:
                fields.append(f)
        if fields:
            self.out["entities"].append({"name": _const_str(node.args[0]), "table": _const_str(node.args[0]),
                                         "kind": "sqlalchemy-table", "persistent": True, "fields": fields,
                                         **self._loc(node)})

    def _model(self, node, bases, decos):
        short = [b.split(".")[-1] for b in bases]
        tablename = None
        fields = []
        for st in node.body:
            if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
                name = st.targets[0].id
                if name == "__tablename__":
                    tablename = _const_str(st.value)
                elif isinstance(st.value, ast.Call):
                    f = _py_model_field(name, st.value, st.lineno)
                    if f:
                        fields.append(f)
            elif isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name):
                name = st.target.id
                ann = _ann(st.annotation)
                f = _py_model_field(name, st.value, st.lineno) if isinstance(st.value, ast.Call) else None
                if isinstance(st.value, ast.Call) and _dotted(st.value.func).split(".")[-1] in (
                        "Relationship", "relationship"):
                    continue  # a relation, not a column
                if f is None:
                    inner = ann.replace(" ", "")
                    for _ in range(3):  # so.Mapped[Optional[datetime]] -> datetime
                        inner = re.sub(r"^(?:\w+\.)*(Mapped|Optional|Union)\[(.*)\]$", r"\2", inner)
                    parts = [x for x in re.split(r"[|,]", inner) if x and x != "None"]
                    base = (parts[0] if parts else inner).split("[")[0].split(".")[-1].strip()
                    pytype = {"int": "integer", "str": "text", "EmailStr": "text", "HttpUrl": "text",
                              "AnyUrl": "text", "float": "number", "bool": "boolean",
                              "datetime": "timestamp", "date": "date", "UUID": "uuid", "dict": "json",
                              "list": "array", "List": "array", "Dict": "json", "Decimal": "number",
                              "bytes": "binary"}.get(base, "unknown")
                    f = {"name": name, "line": st.lineno, "type": pytype, "source_type": ann,
                         "nullable": "Optional[" in ann or "None" in ann, "primary_key": False}
                    if isinstance(st.value, ast.Call) and _kw(st.value, "nullable") is not None:
                        f["nullable"] = bool(_literal(_kw(st.value, "nullable")))
                    if isinstance(st.value, ast.Call) and _dotted(st.value.func).split(".")[-1] == "Field":
                        if _literal(_kw(st.value, "primary_key")):
                            f["primary_key"] = True
                        fk = _const_str(_kw(st.value, "foreign_key")) if _kw(st.value, "foreign_key") else None
                        if fk:
                            t, _, c = fk.partition(".")
                            od = _const_str(_kw(st.value, "ondelete")) if _kw(st.value, "ondelete") else None
                            f["references"] = {"entity": t, "field": c or "id", "on_delete": (od or "").lower()
                                               or None}
                        if _kw(st.value, "unique") is not None:
                            f["unique"] = bool(_literal(_kw(st.value, "unique")))
                    elif st.value is not None and _literal(st.value) is not None:
                        f["default"] = _literal(st.value) if isinstance(_literal(st.value), (str, int, float, bool)) \
                            else "(expression)"
                else:
                    f["source_type"] = f.get("source_type") or ann
                    optional = "Optional[" in ann or re.search(r"\|\s*None\b|\bNone\s*\|", ann) is not None
                    if "Mapped[" in ann.replace(" ", ""):
                        # SQLAlchemy 2: the annotation gives the type and nullability unless mapped_column says
                        # otherwise (Mapped[str] is NOT NULL, Mapped[Optional[str]] is NULL)
                        if f.get("type") in (None, "unknown"):
                            inner = re.sub(r"^.*?Mapped\[(.*)\]$", r"\1", ann.replace(" ", ""))
                            inner = re.sub(r"^Optional\[(.*)\]$", r"\1", inner)
                            base = [x for x in re.split(r"[|,]", inner) if x and x != "None"]
                            base = (base[0] if base else inner).split("[")[0].split(".")[-1]
                            f["type"] = {"int": "integer", "str": "text", "float": "number", "bool": "boolean",
                                         "datetime": "timestamp", "date": "date", "time": "time", "UUID": "uuid",
                                         "uuid": "uuid", "dict": "json", "Decimal": "number", "bytes": "binary",
                                         "list": "array"}.get(base, f.get("type") or "unknown")
                        if not (isinstance(st.value, ast.Call) and _kw(st.value, "nullable") is not None) and \
                                not f.get("primary_key"):
                            f["nullable"] = optional
                    elif optional:
                        f["nullable"] = True
                fields.append(f)
        # fields inherited from classes defined earlier in the same file
        own = {f["name"] for f in fields}
        for b in short:
            for f in self.class_fields.get(b, []):
                if f["name"] not in own:
                    fields.append(dict(f, inherited_from=b))
                    own.add(f["name"])
        self.class_fields[node.name] = fields
        kind = None
        if tablename or any(b in ("Model",) and "db" in full for b, full in zip(short, bases)) or \
                any(b in ("Base", "DeclarativeBase") for b in short):
            kind = "sqlalchemy"
        if getattr(self, "class_keywords", {}).get("table") is True:
            kind = "sqlmodel"
            tablename = tablename or node.name.lower()
        elif "SQLModel" in short or any(self.class_kind.get(b) in ("sqlmodel-schema", "sqlmodel") for b in short):
            kind = "sqlmodel-schema"
        if any(full.endswith("models.Model") for full in bases) or any(b in DJANGO_MODEL_BASES for b in short) or \
                any(self.class_kind.get(b) == "django" for b in short):
            kind = "django"
        self.class_kind[node.name] = kind
        db_table = None
        for st in node.body:
            if isinstance(st, ast.ClassDef) and st.name == "Meta":
                for a in st.body:
                    if isinstance(a, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "db_table"
                                                         for t in a.targets):
                        db_table = _const_str(a.value)
        abstract = kind == "django" and any(
            isinstance(st, ast.ClassDef) and st.name == "Meta" and any(
                isinstance(a, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "abstract" for t in a.targets)
                and _literal(a.value) is True for a in st.body) for st in node.body)
        if kind is None and "BaseModel" in short:
            kind = "pydantic"
        if kind is None and any(d.split(".")[-1] == "dataclass" for d in decos):
            kind = "dataclass"
        if kind is None and "TypedDict" in short:
            kind = "typeddict"
        if kind is None and fields and [b for b in short if b not in ("object", "ABC", "Enum")]:
            # a model whose base class lives in another file (class Article(TimestampedModel)); code_intel
            # resolves it once every file has been read
            self.out.setdefault("model_candidates", []).append(
                {"name": node.name, "bases": short, "fields": fields, "db_table": db_table, "abstract_meta": any(
                    isinstance(st, ast.ClassDef) and st.name == "Meta" and "abstract" in ast.dump(st)
                    for st in node.body), **self._loc(node)})
        if kind is None or (kind in ("sqlalchemy",) and not fields and not tablename):
            return
        if kind == "django":
            own = {f["name"] for f in fields}
            for b in short:
                for fname, ftype, nullable, default in DJANGO_BUILTIN_FIELDS.get(b, []):
                    if fname not in own:
                        fields.append({"name": fname, "type": ftype, "nullable": nullable, "primary_key": False,
                                       "source_type": f"{b} (django built-in)", "line": node.lineno,
                                       "inherited_from": b, **({"default": default} if default is not None else {})})
                        own.add(fname)
            table = db_table or node.name.lower()  # code_intel adds the app label: <app>_<model>
            if not any(f.get("primary_key") for f in fields):
                fields.insert(0, {"name": "id", "type": "integer", "source_type": "AutoField (implicit)",
                                  "primary_key": True, "nullable": False, "line": node.lineno, "implicit": True})
        else:
            table = tablename
            if kind == "sqlalchemy" and not table and any(full.endswith("db.Model") or (
                    full == "Model" and self.flask_sqlalchemy) for full in bases):
                # Flask-SQLAlchemy names the table after the class: User -> user, PostTag -> post_tag
                table = re.sub(r"(?<=[a-z0-9])([A-Z])|(?<=[A-Z])([A-Z])(?=[a-z])", r"_\1\2", node.name).lower()
                self.table_naming = "flask-sqlalchemy default (class name in snake_case)"
        if kind == "sqlmodel":
            for f in fields:
                if f["name"] == "id" and not any(x.get("primary_key") for x in fields):
                    f["primary_key"] = True
        naming = getattr(self, "table_naming", None)
        self.table_naming = None
        ent = {"name": node.name, "table": None if abstract else table, "kind": kind,
               "persistent": kind in ("sqlalchemy", "django", "sqlmodel") and not abstract,
               "fields": fields, **self._loc(node)}
        if abstract:
            ent["abstract"] = True
        if kind == "django" and db_table:
            ent["db_table"] = True
        if naming:
            ent["table_naming"] = naming
        self.out["entities"].append(ent)

    def visit_Call(self, node):
        fn = _dotted(node.func)
        short = fn.split(".")[-1]
        if short == "Table" and len(node.args) >= 2 and _const_str(node.args[0]):
            self._core_table(node)
        # env vars
        if fn in ("os.getenv", "getenv", "os.environ.get", "environ.get", "os.environ.setdefault"):
            name = _const_str(node.args[0]) if node.args else None
            if name:
                self.out["env_vars"].append({"name": name, "line": node.lineno})
        # mounts
        if short == "register_blueprint" and node.args:
            pk = _kw(node, "url_prefix")
            prefix = _const_str(pk) if pk is not None else None
            self.out["mounts"].append({"target": _dotted(node.args[0]), "prefix": prefix, "kind": "flask-blueprint",
                                       "line": node.lineno, "router": _dotted(node.func.value) if isinstance(
                                           node.func, ast.Attribute) else "",
                                       "unresolved_prefix": _dotted(pk) or "(expression)" if pk is not None and
                                       prefix is None else None})
        if short == "include_router" and node.args:
            pk = _kw(node, "prefix")
            prefix = _const_str(pk) if pk is not None else None
            self.out["mounts"].append({"target": _dotted(node.args[0]), "prefix": prefix, "kind": "fastapi-router",
                                       "line": node.lineno, "router": _dotted(node.func.value) if isinstance(
                                           node.func, ast.Attribute) else "",
                                       "unresolved_prefix": _dotted(pk) or "(expression)" if pk is not None and
                                       prefix is None else None})
        if short == "register" and isinstance(node.func, ast.Attribute) and len(node.args) >= 2 and \
                _dotted(node.func.value) in (self.out.get("drf_routers") or []):
            pfx = _const_str(node.args[0])
            if pfx is not None:
                self.out.setdefault("drf_register", []).append({"router": _dotted(node.func.value), "prefix": pfx,
                                                               "viewset": _dotted(node.args[1]).split(".")[-1],
                                                               "line": node.lineno})
        if short == "add_url_rule" and node.args:
            rule = _const_str(node.args[0])
            if rule:
                methods = [m.upper() for m in _str_list(_kw(node, "methods"))] or ["GET"]
                vf = _kw(node, "view_func")
                for m in methods:
                    self.out["routes"].append({"method": m, "path": rule, "handler": _dotted(vf) if vf else "",
                                               "line": node.lineno, "end_line": node.lineno,
                                               "router": _dotted(node.func.value) if isinstance(node.func,
                                                                                               ast.Attribute) else "",
                                               "decorators": [], "dependencies": [], "params": []})
        if fn in ("session.get", "session.clear", "session.pop") or short in ("login_user", "logout_user"):
            self.out["uses_session"].append(node.lineno)
        if short in ("execute", "executemany", "executescript", "text", "raw") and node.args:
            s = _const_str(node.args[0])
            if s and SQL_STATEMENT.match(s):
                self.out["sql_strings"].append({"line": node.lineno, "sql": s[:400]})
        self.generic_visit(node)

    def visit_Subscript(self, node):
        # os.environ["X"]
        if _dotted(node.value) in ("os.environ", "environ"):
            name = _const_str(subscript_key(node))
            if name:
                self.out["env_vars"].append({"name": name, "line": node.lineno})
        if _dotted(node.value) == "session":
            self.out["uses_session"].append(node.lineno)
        self.generic_visit(node)

    def visit_Constant(self, node):
        if isinstance(node.value, str) and len(node.value) < 2048:
            m = URL_RE.match(node.value)
            if m and not IGNORED_HOSTS.search(m.group(1)):
                self.out["urls"].append({"host": m.group(1).lower(), "line": getattr(node, "lineno", 0)})


def python_extract(text, path):
    """Facts from one Python file. Raises SyntaxError (and friends) when it does not parse."""
    tree, notes = parse_python(text, path)
    v = _PyVisitor(path, text)
    v.visit(tree)
    out = v.out
    if notes:
        out["parse_notes"] = notes
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports += [{"module": a.name, "line": node.lineno} for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = "." * (node.level or 0) + (node.module or "")
            imports.append({"module": base, "names": [a.name for a in node.names], "line": node.lineno,
                            "asnames": {a.asname: a.name for a in node.names if a.asname}})
    out["imports"] = imports
    if out["all"] is not None:
        allowed = set(out["all"])
        for s in out["symbols"]:
            if s["kind"] in ("function", "class") and "." not in s["qualname"]:
                s["public"] = s["name"] in allowed
    return out

"""3.0: repository intelligence, dependency graph, compatibility matrix and resolution options."""

import json
import os
import shutil
import sys
import tempfile
import unittest

from _helpers import SCRIPTS, run_script, try_symlink

sys.path.insert(0, SCRIPTS)

import code_intel  # noqa: E402
import compat_matrix  # noqa: E402
import dep_graph  # noqa: E402
import intel_lang as L  # noqa: E402
import resolve_conflicts as RC  # noqa: E402


def tree(base, files):
    for rel, text in files.items():
        p = os.path.join(base, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
    return base


class Tmp(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)


class LanguageExtractorsTest(unittest.TestCase):
    def test_tokenizer_ignores_comments_and_strings(self):
        toks = L.tokenize("// app.get('/x')\nconst s = '}'; /* { */ const r = /a{2}/; app.get('/y', h)\n")
        values = [t.value for t in toks]
        self.assertNotIn("'/x'", values)
        self.assertIn("'/y'", values)
        self.assertEqual(sum(1 for t in toks if t.value == "{"), 0)  # braces inside strings/regex/comments

    def test_sql_ddl(self):
        out = L.sql_extract("CREATE TABLE IF NOT EXISTS public.t (\n id uuid PRIMARY KEY,\n p_id integer NOT NULL "
                            "REFERENCES p(id) ON DELETE SET NULL,\n s text CHECK (s IN ('a','b')),\n"
                            " CONSTRAINT u UNIQUE (s)\n);\nALTER TABLE t ADD COLUMN z boolean DEFAULT false;\n", "x.sql")
        e = out["entities"][0]
        f = {x["name"]: x for x in e["fields"]}
        self.assertEqual(e["table"], "t")
        self.assertTrue(f["id"]["primary_key"])
        self.assertEqual(f["id"]["type"], "uuid")
        self.assertEqual(f["p_id"]["references"], {"entity": "p", "field": "id", "on_delete": "set null"})
        self.assertEqual(f["s"]["enum"], ["a", "b"])
        self.assertTrue(f["s"]["unique"])
        self.assertEqual(f["z"]["type"], "boolean")

    def test_prisma(self):
        out = L.prisma_extract('enum Role {\n  USER\n  ADMIN\n}\nmodel Post {\n  id String @id @default(uuid())\n'
                               '  author User @relation(fields: [authorId], references: [id], onDelete: Cascade)\n'
                               '  authorId String\n  role Role\n  @@map("posts")\n}\n', "s.prisma")
        e = out["entities"][0]
        f = {x["name"]: x for x in e["fields"]}
        self.assertEqual(e["table"], "posts")
        self.assertEqual(f["id"]["type"], "uuid")
        self.assertEqual(f["authorId"]["references"]["on_delete"], "cascade")
        self.assertEqual(f["role"]["enum"], ["USER", "ADMIN"])

    def test_yaml_subset_and_openapi(self):
        data, lines = L.yaml_load("a: 1\nb:\n  - x\n  - {k: v}\nc: |\n  line1\n  line2\nd: [1, 2]\n")
        self.assertEqual(data, {"a": 1, "b": ["x", {"k": "v"}], "c": "line1\nline2", "d": [1, 2]})
        with self.assertRaises(L.YamlError):
            L.yaml_load("a: &anchor 1\nb: *anchor\n")
        oa = L.openapi_extract("openapi: 3.0.0\nsecurity:\n  - bearer: []\npaths:\n  /x/{id}:\n    get:\n"
                               "      security: []\n    post:\n      responses: {}\n", "o.yaml")
        by = {r["method"]: r for r in oa["documented_routes"]}
        self.assertEqual(by["GET"]["auth"], "none")
        self.assertEqual(by["POST"]["auth"], "required")

    def test_python_routes_models_and_auth(self):
        out = L.python_extract(
            "from flask import Blueprint\nfrom flask_login import login_required\n"
            "bp = Blueprint('a', __name__, url_prefix='/a')\n\n"
            "@bp.before_app_request\ndef load():\n    g.user = None\n\n"
            "@bp.route('/x', methods=['GET', 'POST'])\n@login_required\ndef x():\n    return 1\n\n"
            "class U(db.Model):\n    __tablename__ = 'users'\n    id = db.Column(db.Integer, primary_key=True)\n"
            "    org_id = db.Column(db.Integer, db.ForeignKey('orgs.id', ondelete='CASCADE'))\n", "a.py")
        self.assertEqual(out["router_prefixes"], {"bp": "/a"})
        self.assertEqual(sorted(r["method"] for r in out["routes"]), ["GET", "POST"])
        self.assertEqual(out["before_request_auth"], [])  # loading the user is not enforcing auth
        e = out["entities"][0]
        self.assertEqual((e["kind"], e["table"]), ("sqlalchemy", "users"))
        self.assertEqual(e["fields"][1]["references"]["on_delete"], "cascade")

    def test_env_vars_by_subscript_and_call(self):
        out = L.python_extract("import os\na = os.environ['DB_URL']\nb = os.getenv('K')\n"
                               "c = os.environ.get('J', 'x')\n", "a.py")
        self.assertEqual(sorted(e["name"] for e in out["env_vars"]), ["DB_URL", "J", "K"])

    def test_norm_route(self):
        for p in ("/u/<int:id>/", "/u/:id", "/u/{id}", "/u/[id]"):
            self.assertEqual(code_intel.norm_route(p), "/u/{}")


class CodeIntelTest(Tmp):
    def test_scan_mounts_drift_cache_and_links(self):
        src = tree(os.path.join(self.d, "app"), {
            "server.js": "const express = require('express');\nconst app = express();\nconst api = require('./api');\n"
                         "app.use('/v1', api);\n",
            "api.js": "const express = require('express');\nconst router = express.Router();\n"
                      "function guard(req, res, next) { if (!req.user) return res.status(401).end(); next(); }\n"
                      "router.get('/items', guard, (req, res) => res.json([]));\nrouter.get('/open', (q, s) => 1);\n"
                      "module.exports = router;\n",
            "README.md": "Use `GET /v1/items` and `DELETE /v1/items/:id`.\n",
            "package.json": json.dumps({"name": "x", "dependencies": {"express": "^4"}})})
        outside = os.path.join(self.d, "secret.txt")
        with open(outside, "w") as f:
            f.write("TOP SECRET")
        linked = try_symlink(outside, os.path.join(src, "link.txt"))
        cache = os.path.join(self.d, "cache.json")
        a = code_intel.scan(src, "A", cache)
        routes = {(r["method"], r["path"]): r for r in a["routes"]}
        self.assertEqual(routes[("GET", "/v1/items")]["auth"], "required")
        self.assertEqual(routes[("GET", "/v1/open")]["auth"], "none-detected")
        if linked:
            self.assertIn("link.txt", a["coverage"]["skipped"])
        self.assertNotIn("TOP SECRET", json.dumps(a))
        kinds = {(d["kind"], d["method"]) for d in a["documentation"]["drift"]}
        self.assertIn(("documented-not-implemented", "DELETE"), kinds)
        self.assertEqual(a["frameworks"][0]["name"], "Express")
        b = code_intel.scan(src, "A", cache)
        self.assertEqual(b["cache"]["misses"], 0)
        self.assertEqual([r["path"] for r in a["routes"]], [r["path"] for r in b["routes"]])

    def test_compare_finds_shared_endpoint_and_entity_differences(self):
        a = code_intel.scan(tree(os.path.join(self.d, "a"), {
            "s.sql": "CREATE TABLE users (id INTEGER PRIMARY KEY, role TEXT CHECK (role IN ('x','y')));\n",
            "app.py": "from flask import Flask\napp = Flask(__name__)\n\n@app.get('/users/<id>')\ndef u(id):\n"
                      "    return id\n"}), "A")
        b = code_intel.scan(tree(os.path.join(self.d, "b"), {
            "s.sql": "CREATE TABLE users (id UUID PRIMARY KEY, role TEXT CHECK (role IN ('x','z')));\n",
            "i.js": "const app = require('express')();\napp.get('/users/:id', (q, s) => 1);\n"}), "B")
        c = code_intel.compare({"A": a, "B": b})
        self.assertTrue(c["shared_endpoints"][0]["cross_language"])
        kinds = {d["kind"] for d in c["shared_entities"][0]["differences"]}
        self.assertEqual(kinds, {"primary-key", "enum"})

    def test_duplicate_code_across_sources(self):
        body = ("def total(items, tax):\n    s = 0\n    for it in items:\n        if it.qty > 0:\n"
                "            s += it.price * it.qty\n    s = s * (1 + tax)\n    if s > 1000:\n        s -= 10\n"
                "    return round(s, 2)\n")
        renamed = body.replace("total", "order_sum").replace("items", "lines").replace("s ", "acc ").replace(
            "s +=", "acc +=").replace("(s", "(acc").replace("s =", "acc =")
        a = code_intel.scan(tree(os.path.join(self.d, "a"), {"x.py": body}), "A")
        b = code_intel.scan(tree(os.path.join(self.d, "b"), {"y.py": renamed, "z.py": "def other():\n    return 1\n"}),
                            "B")
        dup = code_intel.compare({"A": a, "B": b})["duplicates"]
        self.assertEqual(len(dup), 1)
        self.assertEqual({i["symbol"] for i in dup[0]["items"]}, {"total", "order_sum"})

    def routes(self, files):
        it = code_intel.scan(tree(os.path.join(self.d, "r%d" % len(os.listdir(self.d))), files), "X")
        return {(r["method"], r["path_normalized"]): r["auth"] for r in it["routes"]}, it

    def test_drf_router_viewsets_apiviews_and_permissions(self):
        got, _ = self.routes({
            "proj/urls.py": "from django.conf.urls import include, url\n"
                            "urlpatterns = [url(r'^api/', include('app.urls'))]\n",
            "app/__init__.py": "",
            "app/urls.py": "from django.conf.urls import include, url\nfrom rest_framework.routers import DefaultRouter\n"
                           "from .views import AViewSet, FavView, ListView\nrouter = DefaultRouter(trailing_slash=False)\n"
                           "router.register(r'articles', AViewSet)\nurlpatterns = [url(r'^', include(router.urls)),\n"
                           "    url(r'^articles/(?P<slug>[-\\w]+)/fav/?$', FavView.as_view()),\n"
                           "    url(r'^tags/?$', ListView.as_view())]\n",
            "app/views.py": "from rest_framework import mixins, viewsets, generics\nfrom rest_framework.views import APIView\n"
                            "class AViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):\n"
                            "    permission_classes = (IsAuthenticatedOrReadOnly,)\n    def update(self, request, slug):\n"
                            "        pass\nclass FavView(APIView):\n    permission_classes = (IsAuthenticated,)\n"
                            "    def post(self, request, slug=None):\n        pass\n"
                            "class ListView(generics.ListAPIView):\n    permission_classes = (AllowAny,)\n"})
        self.assertEqual(got[("GET", "/api/articles")], "optional")
        self.assertEqual(got[("PUT", "/api/articles/{}")], "required")
        self.assertNotIn(("PATCH", "/api/articles/{}"), got)  # no partial_update: DRF routes no PATCH
        self.assertNotIn(("DELETE", "/api/articles/{}"), got)
        self.assertEqual(got[("POST", "/api/articles/{}/fav")], "required")
        self.assertEqual(got[("GET", "/api/tags")], "none-detected")

    def test_gin_groups_passed_to_functions_and_middleware_order(self):
        got, _ = self.routes({
            "main.go": "package main\nfunc main() {\n\tr := gin.Default()\n\tv1 := r.Group(\"/api\")\n"
                       "\tusers.Open(v1.Group(\"/users\"))\n\tv1.Use(users.AuthMiddleware(false))\n"
                       "\tusers.Soft(v1.Group(\"/feed\"))\n\tv1.Use(users.AuthMiddleware(true))\n"
                       "\tusers.Locked(v1.Group(\"/user\"))\n}\n",
            "users/routers.go": "package users\nfunc Open(router *gin.RouterGroup) {\n\trouter.POST(\"\", Reg)\n}\n"
                                "func Soft(router *gin.RouterGroup) {\n\trouter.GET(\"/:id\", Feed)\n}\n"
                                "func Locked(router *gin.RouterGroup) {\n\trouter.PUT(\"/\", Upd)\n}\n",
            "users/unit_test.go": "package users\nfunc TestX() {\n\tOpen(r.Group(\"/elsewhere\"))\n}\n"})
        self.assertEqual(got, {("POST", "/api/users"): "none-detected", ("GET", "/api/feed/{}"): "optional",
                               ("PUT", "/api/user"): "required"})

    def test_nestjs_global_prefix_and_consumer_middleware(self):
        got, _ = self.routes({
            "src/main.ts": "async function boot() { const app = await NestFactory.create(M); app.setGlobalPrefix('api'); }\n",
            "src/a.controller.ts": "@Controller('articles')\nexport class A {\n  @Get('feed')\n  feed() { return 1; }\n"
                                   "  @Get(':slug')\n  one() { return 1; }\n}\n",
            "src/a.module.ts": "export class M { configure(consumer) { consumer.apply(AuthMiddleware).forRoutes("
                               "{path: 'articles/feed', method: RequestMethod.GET}); } }\n"})
        self.assertEqual(got, {("GET", "/api/articles/feed"): "required", ("GET", "/api/articles/{}"): "none-detected"})

    def test_spring_security_rules_and_generic_return_types(self):
        got, _ = self.routes({
            "src/main/resources/application.properties": "server.servlet.context-path=/v2\n",
            "src/main/java/A.java": "@RestController\n@RequestMapping(path = \"/articles/{slug}\")\npublic class A {\n"
                                    "  @GetMapping\n  public ResponseEntity<?> get(@PathVariable String slug) { return null; }\n"
                                    "  @PutMapping\n  public ResponseEntity<?> put(@PathVariable String slug) { return null; }\n}\n",
            "src/main/java/S.java": "public class S { void c(HttpSecurity http) { http.authorizeRequests()"
                                    ".antMatchers(HttpMethod.GET, \"/articles/**\").permitAll()"
                                    ".anyRequest().authenticated(); } }\n"})
        self.assertEqual(got, {("GET", "/v2/articles/{}"): "none-detected", ("PUT", "/v2/articles/{}"): "required"})

    def test_fastapi_optional_dependency_settings_prefix_and_test_routes(self):
        got, it = self.routes({
            "app/settings.py": "class AppSettings(BaseSettings):\n    api_prefix: str = '/api'\n",
            "app/main.py": "from fastapi import FastAPI\nfrom app.routes import router\napp = FastAPI()\n"
                           "app.include_router(router, prefix=settings.api_prefix)\n",
            "app/routes.py": "from fastapi import APIRouter, Depends\nrouter = APIRouter()\n\n@router.get('/a')\n"
                             "def a(u=Depends(get_current_user(required=False))):\n    pass\n\n@router.get('/b')\n"
                             "def b(u=Depends(get_current_user())):\n    pass\n",
            "tests/test_x.py": "@app.get('/wrong')\ndef w():\n    pass\n"})
        self.assertEqual(got, {("GET", "/api/a"): "optional", ("GET", "/api/b"): "required"})
        self.assertIn("by default", it["routes"][0]["unresolved_prefix"][0])
        self.assertEqual([r["path"] for r in it["test_routes"]], ["/wrong"])

    def test_cli(self):
        src = tree(os.path.join(self.d, "s"), {"a.py": "def f():\n    return 1\n"})
        r = run_script("code_intel.py", "scan", src, "--out", os.path.join(self.d, "i.json"), "--md",
                       os.path.join(self.d, "i.md"))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("lexical", open(os.path.join(self.d, "i.md")).read())


class DepGraphTest(Tmp):
    def test_lockfiles_missing_transitive_and_cycles(self):
        a = tree(os.path.join(self.d, "a"), {
            "requirements.txt": "flask==3.0.0\n    # via -r requirements.in\nwerkzeug==3.0.1\n    # via flask\n",
            "app.py": "import flask\nimport werkzeug\nimport requests\nfrom . import b\n",
            "pkg/__init__.py": "", "pkg/x.py": "from pkg import y\n", "pkg/y.py": "from pkg import x\n"})
        b = tree(os.path.join(self.d, "b"), {
            "package.json": json.dumps({"name": "b", "dependencies": {"express": "^4.18.0"}}),
            "package-lock.json": json.dumps({"lockfileVersion": 3, "packages": {
                "": {"name": "b"}, "node_modules/express": {"version": "4.18.2", "dependencies": {"qs": "^6"}},
                "node_modules/qs": {"version": "6.11.0"}}}),
            "i.js": "require('express'); require('qs'); require('left-pad');\n"})
        rep = dep_graph.build({"A": dep_graph.app_facts("A", a), "B": dep_graph.app_facts("B", b)})
        ids = {c["id"] for c in rep["conflicts"]}
        self.assertIn("dependency:missing-dependency:A:requests", ids)
        self.assertIn("dependency:missing-dependency:B:left-pad", ids)
        self.assertIn("dependency:transitive-only:B:qs", ids)
        self.assertNotIn("dependency:missing-dependency:A:werkzeug", ids)
        self.assertTrue(any(i.startswith("dependency:circular-import:A:pkg/") for i in ids))
        self.assertEqual(rep["per_app"]["B"]["indirect"]["qs"]["via"], "express")
        self.assertIn("graph LR", dep_graph.to_mermaid(rep))

    def test_genuine_lockfiles(self):
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "lockfiles")
        want = {"yarn": ({"debug"}, {"ms": "debug"}), "pnpm": ({"debug"}, {"ms": "debug"}),
                "cargo": ({"itoa"}, {}), "pipenv": ({"requests"}, {"urllib3": None, "idna": None}),
                "pdm": ({"flask"}, {"werkzeug": "flask", "jinja2": "flask", "click": "flask"})}
        for name, (direct, indirect) in want.items():
            c = dep_graph.classify_app(dep_graph.app_facts(name, os.path.join(base, name)))
            self.assertEqual(set(c["direct"]), direct, name)
            for pkg, via in indirect.items():
                self.assertEqual(c["indirect"][pkg]["via"], via, f"{name}: {pkg}")
            self.assertEqual(c["unlocked"], [], name)

    def test_go_mod_indirect(self):
        d = tree(os.path.join(self.d, "g"), {
            "go.mod": "module example.com/g\n\ngo 1.21\n\nrequire (\n\tgithub.com/spf13/cobra v1.8.0\n"
                      "\tgithub.com/spf13/pflag v1.0.5 // indirect\n)\n",
            "main.go": "package main\nimport _ \"github.com/spf13/cobra\"\nfunc main() {}\n"})
        locks, _ = dep_graph.read_lockfiles(d)
        self.assertEqual(sorted(locks["go"]["packages"]), ["github.com/spf13/pflag"])

    def test_version_conflict_and_poetry_lock_reader(self):
        rows, how = dep_graph._toml_packages('[[package]]\nname = "a"\nversion = "1.0"\n\n[package.dependencies]\n'
                                             'b = ">=1"\n\n[[package]]\nname = "b"\nversion = "2.0"\n')
        self.assertEqual([r["name"] for r in rows], ["a", "b"])
        self.assertEqual(rows[0]["dependencies"], ["b"])
        a = tree(os.path.join(self.d, "a"), {"requirements.txt": "django>=4.2,<5\n"})
        b = tree(os.path.join(self.d, "b"), {"requirements.txt": "django==3.2\n"})
        rep = dep_graph.build({"A": dep_graph.app_facts("A", a), "B": dep_graph.app_facts("B", b)})
        self.assertIn("dependency:version:django", {c["id"] for c in rep["conflicts"]})


def intel_for(base, files, app):
    return code_intel.scan(tree(os.path.join(base, app), files), app)


class CompatMatrixTest(Tmp):
    APP = {"requirements.txt": "flask>=3\n",
           "app.py": "from flask import Flask, session\napp = Flask(__name__)\n\n@app.get('/{n}')\ndef h():\n"
                     "    if not session.get('u'):\n        return 'no', 401\n    return 'ok'\n",
           "s.sql": "CREATE TABLE {n} (id INTEGER PRIMARY KEY);\n"}

    def app(self, n):
        return {k: v.replace("{n}", n) for k, v in self.APP.items()}

    def build(self, apps, invariants=None, rebuilt=()):
        intels = {a: intel_for(self.d, files, a) for a, files in apps.items()}
        facts = {a: dep_graph.app_facts(a, os.path.join(self.d, a), intels[a]) for a in apps}
        return compat_matrix.build(sorted(apps), intels, deps=dep_graph.build(facts), invariants=invariants,
                                   rebuilt=rebuilt)

    def test_compatible_needs_evidence(self):
        m = self.build({"A": self.app("notes"), "B": self.app("tags")})
        self.assertEqual(m["verdict"], "COMPATIBLE")
        bare = compat_matrix.build(["A", "B"], {"A": intel_for(self.d, self.app("notes"), "A")})
        self.assertEqual(bare["verdict"], "INSUFFICIENT_EVIDENCE")  # B was never looked at

    def test_partial_and_incompatible(self):
        m = self.build({"A": self.app("users"), "B": dict(self.app("users"), **{
            "s.sql": "CREATE TABLE users (id UUID PRIMARY KEY);\n"})})
        self.assertEqual(m["verdict"], "PARTIALLY_COMPATIBLE")
        c = next(c for c in m["conflicts"] if c["kind"] == "primary-key")
        for key in ("where", "why", "required_modifications", "verification", "safest_option", "options"):
            self.assertTrue(c[key], key)
        inv = [{"app": "A", "key": "k", "value": 1}, {"app": "B", "key": "k", "value": 2}]
        self.assertEqual(self.build({"A": self.app("a"), "B": self.app("b")}, inv)["verdict"], "INCOMPATIBLE")

    def test_rebuilt_sources_do_not_need_stack_evidence(self):
        docs = {"openapi.yaml": "openapi: 3.0.0\npaths:\n  /x:\n    get:\n      responses: {}\n"}
        m = self.build({"A": self.app("a"), "C": docs}, rebuilt=["C"])
        self.assertEqual(m["dimensions"]["runtime"]["evidence"]["C"]["status"], "n/a")

    def test_reasoned_conflicts_absorb_code_duplicates(self):
        v22 = {"conflicts": [dict(compat_matrix._c("primary-key", "User", ["A", "B"], "critical", "x"),
                                  source="source-reports", status="resolved", resolution={"decision": "uuid"})]}
        code = compat_matrix._c("primary-key", "user", ["A", "B"], "critical", "code", ["A:s.sql:1"])
        m = compat_matrix.build(["A", "B"], {}, v22=v22, extra=[code])
        pk = [c for c in m["conflicts"] if c["kind"] == "primary-key"]
        self.assertEqual(len(pk), 1)
        self.assertEqual(pk[0]["where"], ["A:s.sql:1"])

    def test_risk_score_bounds(self):
        m = self.build({"A": self.app("a"), "B": self.app("b")})
        self.assertTrue(0 <= m["risk"]["score"] <= 100)


class ResolutionTest(unittest.TestCase):
    def test_every_kind_is_consistent(self):
        for kind, info in RC.D.items():
            self.assertIn(info["dimension"], compat_matrix.DIMENSIONS, kind)
            for s in info["strategies"]:
                self.assertIn(s, RC.STRATEGIES, kind)

    def test_safest_is_never_give_up_when_alternatives_exist(self):
        o = RC.options({"id": "x", "kind": "field-type", "severity": "high"})
        self.assertTrue(o["integrable"])
        self.assertNotIn(o["safest"], RC.GIVE_UP)
        inv = RC.options({"id": "y", "kind": "invariant-conflict", "severity": "critical", "integrable": False})
        self.assertFalse(inv["integrable"])

    def test_architecture_constraint_raises_risk(self):
        o = RC.options({"id": "x", "kind": "runtime-mix"}, {"architecture_style": "modular-monolith"})
        sep = next(s for s in o["strategies"] if s["id"] == "separate-service")
        self.assertEqual(sep["risk"], "high")


if __name__ == "__main__":
    unittest.main()

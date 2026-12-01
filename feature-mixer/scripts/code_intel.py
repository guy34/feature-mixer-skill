#!/usr/bin/env python3
"""Repository intelligence: what the code of a source actually contains (Feature Mixer 3.0).

Usage:
    python3 code_intel.py scan SOURCE_DIR --out mixer/sources/A-app/intel.json [--md intel.md]
        [--cache mixer/cache/intel-A.json] [--app A] [--max-files N] [--max-file-mb 5]
    python3 code_intel.py compare A=mixer/sources/A-x/intel.json B=... --out mixer/compat/cross-intel.json [--md ...]

scan reads every file once (safe walk: no links followed, no special files
opened, limits reported) and writes, with file and line for every fact:

  languages       files, lines and how each language was read (ast, ddl
                  parser, lexical, not supported)
  frameworks      web, frontend, ORM, database, queue, auth, test frameworks,
                  read from manifests and imports
  symbols         classes, functions, methods, structs, interfaces, with
                  line ranges and whether they are public or exported
  public_api      exported / public symbols of package entry points
  routes          HTTP routes (Flask, FastAPI, Django, Express, Koa, Fastify,
                  NestJS, Next.js file routes, Go net/http, gin, echo, chi,
                  gorilla, Spring) with blueprint / router prefixes applied
                  and the auth markers found on each route
  entities        tables and models (SQL DDL, SQLAlchemy, Django, SQLModel,
                  Prisma, TypeORM, Sequelize, Mongoose, GORM, JPA) and data
                  structures (Pydantic, dataclasses)
  env_vars, external_services, auth, deployment, tasks, cli
  architecture    patterns found (layered, MVC, client/server, monorepo,
                  multi-service, file-based routes, app factory, async) with
                  the paths that show them; these are inferences
  integration_points  routes, public API, tables, env vars, tasks, CLIs
  duplicates      exact and near-duplicate functions (MinHash over
                  normalised tokens), routes declared twice, tables defined
                  in two places
  documentation   endpoints documented in OpenAPI files and READMEs, and
                  drift against the routes found in code
  coverage        what could not be read, and why

--cache keeps per-file results keyed by SHA-256 and extractor version, so a
re-scan only parses files that changed (the cache never changes a result).

compare reads several intel.json files and reports cross-repository facts:
shared and competing frameworks, languages, architecture differences, the
same endpoint in several sources (with auth and contract differences), the
same entity in several sources (with field-level differences), env-var and
port collisions, and duplicated functionality across sources.

Nothing is executed or imported from the source. Static extraction is
evidence, not proof: see each section's "method".
Exit codes: 0 written, 1 written but coverage is incomplete, 2 bad input.
Standard library only, Python 3.8+, no network.
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import intel_lang as L  # noqa: E402
from index_repo import JAVA_IMPORT, LANG, Walker, go_imports, js_imports  # noqa: E402

TOOL_VERSION = "3.2.0"

FRAMEWORKS = {
    # package or import name: (framework, layer)
    "flask": ("Flask", "web"), "django": ("Django", "web"), "fastapi": ("FastAPI", "web"),
    "starlette": ("Starlette", "web"), "tornado": ("Tornado", "web"), "aiohttp": ("aiohttp", "web"),
    "bottle": ("Bottle", "web"), "pyramid": ("Pyramid", "web"), "sanic": ("Sanic", "web"),
    "sqlalchemy": ("SQLAlchemy", "orm"), "flask_sqlalchemy": ("SQLAlchemy", "orm"), "sqlmodel": ("SQLModel", "orm"),
    "peewee": ("peewee", "orm"), "tortoise": ("Tortoise ORM", "orm"), "pymongo": ("MongoDB driver", "database"),
    "motor": ("MongoDB driver", "database"), "psycopg2": ("PostgreSQL driver", "database"),
    "psycopg": ("PostgreSQL driver", "database"), "asyncpg": ("PostgreSQL driver", "database"),
    "sqlite3": ("SQLite", "database"), "pymysql": ("MySQL driver", "database"), "redis": ("Redis", "cache"),
    "celery": ("Celery", "queue"), "rq": ("RQ", "queue"), "kombu": ("Kombu", "queue"),
    "pytest": ("pytest", "test"), "jinja2": ("Jinja2", "templating"), "pydantic": ("Pydantic", "validation"),
    "flask_login": ("Flask-Login", "auth"), "flask_jwt_extended": ("Flask-JWT-Extended", "auth"),
    "authlib": ("Authlib", "auth"), "passlib": ("passlib", "auth"), "jwt": ("PyJWT", "auth"),
    "jose": ("python-jose", "auth"), "bcrypt": ("bcrypt", "auth"), "graphene": ("Graphene", "api"),
    "strawberry": ("Strawberry GraphQL", "api"), "grpc": ("gRPC", "api"),
    # node
    "express": ("Express", "web"), "koa": ("Koa", "web"), "fastify": ("Fastify", "web"),
    "@nestjs/core": ("NestJS", "web"), "next": ("Next.js", "web"), "nuxt": ("Nuxt", "web"),
    "@hapi/hapi": ("hapi", "web"), "hono": ("Hono", "web"), "@koa/router": ("Koa", "web"),
    "koa-router": ("Koa", "web"), "react": ("React", "frontend"), "vue": ("Vue", "frontend"),
    "@angular/core": ("Angular", "frontend"), "svelte": ("Svelte", "frontend"),
    "@prisma/client": ("Prisma", "orm"), "prisma": ("Prisma", "orm"), "typeorm": ("TypeORM", "orm"),
    "sequelize": ("Sequelize", "orm"), "mongoose": ("Mongoose", "orm"), "knex": ("Knex", "orm"),
    "drizzle-orm": ("Drizzle", "orm"), "pg": ("PostgreSQL driver", "database"),
    "mysql2": ("MySQL driver", "database"), "better-sqlite3": ("SQLite", "database"),
    "sqlite3_node": ("SQLite", "database"), "ioredis": ("Redis", "cache"), "passport": ("Passport", "auth"),
    "jsonwebtoken": ("jsonwebtoken", "auth"), "express-session": ("express-session", "auth"),
    "cookie-session": ("cookie-session", "auth"), "bcryptjs": ("bcrypt", "auth"), "next-auth": ("NextAuth", "auth"),
    "jest": ("Jest", "test"), "mocha": ("Mocha", "test"), "vitest": ("Vitest", "test"),
    "socket.io": ("Socket.IO", "realtime"), "bull": ("Bull", "queue"), "bullmq": ("BullMQ", "queue"),
    "kafkajs": ("Kafka", "queue"), "amqplib": ("RabbitMQ", "queue"), "graphql": ("GraphQL", "api"),
    "@apollo/server": ("Apollo GraphQL", "api"), "apollo-server": ("Apollo GraphQL", "api"),
    # go
    "github.com/gin-gonic/gin": ("Gin", "web"), "github.com/labstack/echo": ("Echo", "web"),
    "github.com/labstack/echo/v4": ("Echo", "web"), "github.com/go-chi/chi": ("chi", "web"),
    "github.com/go-chi/chi/v5": ("chi", "web"), "github.com/gorilla/mux": ("gorilla/mux", "web"),
    "github.com/gofiber/fiber": ("Fiber", "web"), "github.com/gofiber/fiber/v2": ("Fiber", "web"),
    "gorm.io/gorm": ("GORM", "orm"), "github.com/jackc/pgx": ("PostgreSQL driver", "database"),
    "github.com/golang-jwt/jwt": ("golang-jwt", "auth"), "net/http": ("net/http", "web"),
    # java
    "org.springframework": ("Spring", "web"), "jakarta.persistence": ("JPA", "orm"),
    "javax.persistence": ("JPA", "orm"), "org.hibernate": ("Hibernate", "orm"),
    "io.jsonwebtoken": ("jjwt", "auth"), "org.springframework.security": ("Spring Security", "auth"),
}
SERVICES = {
    "stripe": "Stripe", "boto3": "AWS", "botocore": "AWS", "aws-sdk": "AWS", "@aws-sdk": "AWS", "twilio": "Twilio",
    "sendgrid": "SendGrid", "@sendgrid/mail": "SendGrid", "nodemailer": "SMTP email", "smtplib": "SMTP email",
    "openai": "OpenAI", "anthropic": "Anthropic", "@anthropic-ai/sdk": "Anthropic", "firebase_admin": "Firebase",
    "firebase-admin": "Firebase", "firebase": "Firebase", "google.cloud": "Google Cloud", "@google-cloud": "Google Cloud",
    "azure": "Azure", "@azure": "Azure", "slack_sdk": "Slack", "@slack/web-api": "Slack", "redis": "Redis",
    "ioredis": "Redis", "kafkajs": "Kafka", "confluent_kafka": "Kafka", "pika": "RabbitMQ", "amqplib": "RabbitMQ",
    "elasticsearch": "Elasticsearch", "@elastic/elasticsearch": "Elasticsearch", "sentry_sdk": "Sentry",
    "@sentry/node": "Sentry", "algoliasearch": "Algolia", "pusher": "Pusher", "web-push": "Web Push",
    "pywebpush": "Web Push", "paypalrestsdk": "PayPal", "@paypal/checkout-server-sdk": "PayPal",
    "mailgun": "Mailgun", "postmark": "Postmark", "auth0": "Auth0", "@auth0/auth0-react": "Auth0",
    "github.com/stripe/stripe-go": "Stripe", "github.com/aws/aws-sdk-go": "AWS",
}
ENV_SERVICE_HINTS = [(re.compile(p), s) for p, s in (
    (r"^STRIPE_", "Stripe"), (r"^AWS_|^S3_", "AWS"), (r"^TWILIO_", "Twilio"), (r"^SENDGRID_", "SendGrid"),
    (r"^SMTP_|^MAIL_|^EMAIL_HOST", "SMTP email"), (r"^OPENAI_", "OpenAI"), (r"^ANTHROPIC_", "Anthropic"),
    (r"^REDIS_", "Redis"), (r"^DATABASE_URL$|^DB_URL$|^POSTGRES_|^PG(HOST|USER|PASSWORD|DATABASE)$", "Database"),
    (r"^MONGO", "MongoDB"), (r"^SLACK_", "Slack"), (r"^GOOGLE_|^GCP_|^GCLOUD_", "Google Cloud"),
    (r"^FIREBASE_", "Firebase"), (r"^SENTRY_", "Sentry"), (r"^AUTH0_", "Auth0"), (r"^GITHUB_(CLIENT|TOKEN)", "GitHub"),
    (r"^VAPID_", "Web Push"), (r"^KAFKA_", "Kafka"), (r"^RABBIT|^AMQP_", "RabbitMQ"))]
AUTH_KINDS = {
    "session-cookie": ("flask.session", "express-session", "cookie-session", "django.contrib.sessions",
                       "flask_login", "starlette.middleware.sessions", "gorilla/sessions"),
    "jwt": ("jwt", "jsonwebtoken", "jose", "flask_jwt_extended", "github.com/golang-jwt/jwt", "io.jsonwebtoken",
            "@nestjs/jwt", "passport-jwt", "fastapi.security.oauth2"),
    "oauth": ("authlib", "oauthlib", "passport-google-oauth20", "passport-github2", "next-auth", "social_django",
              "requests_oauthlib", "golang.org/x/oauth2", "allauth"),
    "basic": ("flask_httpauth", "basic-auth", "express-basic-auth", "HTTPBasic"),
    "password-hashing": ("werkzeug.security", "bcrypt", "bcryptjs", "passlib", "argon2", "hashlib.pbkdf2_hmac",
                         "django.contrib.auth.hashers", "golang.org/x/crypto/bcrypt"),
    "framework-auth": ("django.contrib.auth", "spring-security", "org.springframework.security", "passport",
                       "@nestjs/passport"),
}
CODE_EXTRACT = {"python": "ast", "javascript": "lexical", "typescript": "lexical", "go": "lexical",
                "java": "lexical", "kotlin": "lexical", "sql": "ddl-parser"}
MAX_TEXT_FOR_ANALYSIS = 2 * 1024 * 1024


# ---------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------

def norm_route(path):
    """'/users/<int:id>/', '/users/:id', '/users/{id}', '/users/[id]' -> '/users/{}'."""
    p = (path or "").strip()
    if not p.startswith("/"):
        p = "/" + p
    p = re.sub(r"\(\?P<\w+>(?:\[[^\]]*\]|[^)])*\)", "{}", p)  # Django regex groups first
    p = re.sub(r"<(?:[^:>]+:)?[^>]+>", "{}", p)
    p = re.sub(r"\{[^}]*\}", "{}", p)
    p = re.sub(r"\[\.\.\.[^\]]+\]|\[[^\]]+\]", "{}", p)
    p = re.sub(r"(?<=/):[A-Za-z_]\w*\??", "{}", p)
    p = re.sub(r"\(\?P<\w+>[^)]*\)", "{}", p)
    p = p.replace("^", "").replace("$", "").replace("/?", "/").rstrip("?")
    p = re.sub(r"/+", "/", p)
    if len(p) > 1:
        p = p.rstrip("/")
    return p


def _join(prefix, path):
    if not prefix:
        return path or "/"
    return "/" + "/".join(x.strip("/") for x in (prefix, path) if x and x.strip("/")) if (prefix + path).strip("/") \
        else "/"


def _ev(path, line, end_line=None, **extra):
    d = {"path": path, "line": line}
    if end_line and end_line != line:
        d["end_line"] = end_line
    d.update(extra)
    return d


def _framework_for(name):
    if name in FRAMEWORKS:
        return FRAMEWORKS[name]
    for k, v in FRAMEWORKS.items():
        if "/" in k and name.startswith(k + "/"):
            return v
        if "." in k and (name.startswith(k + ".")):
            return v
    top = name.split(".")[0]
    if top in FRAMEWORKS and "/" not in top:
        return FRAMEWORKS[top]
    return None


def _service_for(name):
    if name in SERVICES:
        return SERVICES[name]
    for k, v in SERVICES.items():
        if name.startswith(k + "/") or name.startswith(k + ".") or (k.startswith("@") and name.startswith(k)):
            return v
    return None


# ---------------------------------------------------------------------------------------------
# cache
# ---------------------------------------------------------------------------------------------

class Cache:
    def __init__(self, path):
        self.path = path
        self.data = {}
        self.hits = self.misses = 0
        if path and os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    raw = json.load(f)
                if raw.get("extractor") == L.EXTRACTOR_VERSION:
                    self.data = raw.get("files", {})
            except (OSError, ValueError):
                self.data = {}

    def get(self, sha, lang):
        v = self.data.get(f"{lang}:{sha}")
        if v is not None:
            self.hits += 1
        return v

    def put(self, sha, lang, value):
        self.misses += 1
        self.data[f"{lang}:{sha}"] = value

    def save(self, used_keys):
        if not self.path:
            return
        os.makedirs(os.path.dirname(os.path.abspath(self.path)) or ".", exist_ok=True)
        keep = {k: v for k, v in self.data.items() if k in used_keys}
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"extractor": L.EXTRACTOR_VERSION, "files": keep}, f, separators=(",", ":"))
        os.replace(tmp, self.path)


# ---------------------------------------------------------------------------------------------
# scanning one repository
# ---------------------------------------------------------------------------------------------

def _extract(rel, lang, text):
    base = os.path.basename(rel).lower()
    if lang == "python":
        return L.python_extract(text, rel)
    if lang in ("javascript", "typescript"):
        r = L.js_extract(text, rel, typescript=lang == "typescript")
        specs, _ = js_imports(text)
        r["imports"] = [{"module": s, "line": 0} for s in sorted(set(specs))]
        return r
    if lang == "go":
        r = L.go_extract(text, rel)
        r["imports"] = [{"module": s, "line": 0} for s in sorted(set(go_imports(text)))]
        return r
    if lang in ("java", "kotlin"):
        r = L.java_extract(text, rel)
        r["imports"] = [{"module": s, "line": 0} for s in sorted(set(JAVA_IMPORT.findall(text)))]
        return r
    if lang == "sql":
        return L.sql_extract(text, rel)
    if base.endswith(".prisma"):
        return L.prisma_extract(text, rel)
    return None


def _is_openapi_candidate(rel, text):
    base = os.path.basename(rel).lower()
    if not base.endswith((".yaml", ".yml", ".json")):
        return False
    head = text[:4000]
    return bool(re.search(r'(?m)^\s*"?(openapi|swagger)"?\s*:', head))


def scan(root, app=None, cache_path=None, max_files=200000, max_file_mb=5.0, max_depth=64):
    w = Walker(root, int(max_file_mb * 1048576), MAX_TEXT_FOR_ANALYSIS, max_files, max_depth)
    cache = Cache(cache_path)
    used = set()
    files, per_file = {}, {}
    languages = {}
    parse_failures, parse_notes = [], []
    manifests = {}
    docs = []
    deploy = {"dockerfiles": [], "compose_services": [], "procfile": [], "platform_files": [], "ci": [],
              "runtime_pins": [], "env_examples": []}
    texts_small = {}
    for rel, read in w.walk():
        info = read()
        if info is None:
            continue
        head = info["head"]
        binary = b"\x00" in head[:8192]
        ext = os.path.splitext(rel.lower())[1]
        base = os.path.basename(rel)
        lang = LANG.get(ext, "other")
        if base.endswith(".prisma"):
            lang = "prisma"
        files[rel] = {"sha256": info["sha256"], "language": lang, "lines": info["lines"], "size": info["size"],
                      "truncated": info["truncated"]}
        if binary:
            continue
        text = head.decode("utf-8", errors="replace")
        st = languages.setdefault(lang, {"files": 0, "lines": 0})
        st["files"] += 1
        st["lines"] += info["lines"]
        low = base.lower()
        if low in ("package.json", "requirements.txt", "pyproject.toml", "go.mod", "pom.xml", "build.gradle",
                   "cargo.toml", "pipfile", "setup.cfg", "pnpm-workspace.yaml", "build.gradle.kts") or \
                re.fullmatch(r"requirements[\w.-]*\.txt", low):
            manifests[rel] = text[:200000]
        if low == "dockerfile" or low.startswith("dockerfile.") or low.endswith(".dockerfile"):
            deploy["dockerfiles"].append(_dockerfile(rel, text))
        if low in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
            deploy["compose_services"] += _compose(rel, text)
        if low == "procfile":
            deploy["procfile"].append({"path": rel, "processes": re.findall(r"(?m)^(\w+):", text)})
        if low in ("vercel.json", "netlify.toml", "fly.toml", "app.yaml", "serverless.yml", "serverless.yaml",
                   "render.yaml", "railway.json", "heroku.yml", "app.json") or rel.startswith(("k8s/", "helm/")):
            deploy["platform_files"].append(rel)
        if rel.startswith(".github/workflows/") or low in (".gitlab-ci.yml", "jenkinsfile", ".travis.yml"):
            deploy["ci"].append(rel)
        if low in (".python-version", ".nvmrc", ".node-version", "runtime.txt", ".tool-versions"):
            deploy["runtime_pins"].append({"path": rel, "value": text.strip()[:60]})
        if low in (".env.example", ".env.sample", ".env.template", "env.example", ".env.dist"):
            deploy["env_examples"].append({"path": rel, "keys": re.findall(r"(?m)^\s*(?:export\s+)?([A-Z][A-Z0-9_]*)\s*=",
                                                                          text)})
        if lang == "markdown" or low.endswith((".md", ".rst", ".txt")) and "readme" in low:
            eps = L.markdown_endpoints(text)
            if eps:
                docs.append({"path": rel, "kind": "readme", "routes": eps})
        if _is_openapi_candidate(rel, text):
            try:
                oa = L.openapi_extract(text, rel)
                if oa:
                    docs.append({"path": rel, "kind": "openapi", **oa})
            except (ValueError, L.YamlError, RecursionError) as e:
                parse_failures.append({"path": rel, "language": "openapi", "error": str(e)[:200]})
        if lang in CODE_EXTRACT or lang == "prisma":
            key = f"{lang}:{info['sha256']}"
            used.add(key)
            res = cache.get(info["sha256"], lang)
            if res is None:
                try:
                    res = _extract(rel, lang, text)
                    if res is not None and info["truncated"]:
                        res["truncated"] = True
                except (SyntaxError, ValueError, RecursionError, MemoryError) as e:
                    res = {"error": f"{type(e).__name__}: {str(e)[:160]}"}
                cache.put(info["sha256"], lang, res)
            if res is not None:
                if "error" in res:
                    parse_failures.append({"path": rel, "language": lang, "error": res["error"]})
                else:
                    per_file[rel] = res
                    parse_notes.extend(res.get("parse_notes", []))
        if low in ("next.config.js", "next.config.mjs", "next.config.ts", "nest-cli.json", "manage.py",
                   "settings.py", "wsgi.py", "asgi.py", "app.py", "main.py", "server.js", "index.js", "main.go",
                   "application.properties", "application.yml"):
            texts_small[rel] = text[:20000]
    cache.save(used)

    result = _assemble(root, app, w, files, per_file, languages, parse_failures, manifests, docs, deploy,
                       texts_small, parse_notes)
    result["cache"] = {"path": cache_path, "hits": cache.hits, "misses": cache.misses} if cache_path else None
    return result


def _dockerfile(rel, text):
    out = {"path": rel, "from": [], "expose": [], "user": None, "line": {}}
    for i, ln in enumerate(text.split("\n"), 1):
        s = ln.strip()
        m = re.match(r"(?i)^FROM\s+(?:--platform=\S+\s+)?(\S+)", s)
        if m:
            out["from"].append(m.group(1))
            out["line"].setdefault("from", i)
        m = re.match(r"(?i)^EXPOSE\s+(.+)$", s)
        if m:
            out["expose"] += re.findall(r"\d+", m.group(1))
        m = re.match(r"(?i)^USER\s+(\S+)", s)
        if m:
            out["user"] = m.group(1)
            out["line"]["user"] = i
    return out


def _compose(rel, text):
    try:
        data, line_of = L.yaml_load(text)
    except (L.YamlError, ValueError, RecursionError):
        return [{"path": rel, "error": "compose file could not be read by the YAML subset parser"}]
    services = (data or {}).get("services") if isinstance(data, dict) else None
    out = []
    for name, svc in (services or {}).items():
        svc = svc if isinstance(svc, dict) else {}
        ports = []
        for p in svc.get("ports") or []:
            m = re.match(r"^(?:[\d.]+:)?(\d+)(?::(\d+))?", str(p))
            if m:
                ports.append(m.group(1))
        out.append({"path": rel, "service": name, "image": svc.get("image"), "build": bool(svc.get("build")),
                    "ports": ports, "line": line_of.get(("services", name), 0)})
    return out


def _resolve_module_file(spec, from_file, files):
    """A repo file for a relative JS import or a Python dotted module."""
    if spec.startswith("."):
        base = os.path.normpath(os.path.join(os.path.dirname(from_file), spec)).replace("\\", "/")
        for c in [base] + [base + e for e in (".js", ".ts", ".mjs", ".cjs", ".jsx", ".tsx")] + \
                [f"{base}/index{e}" for e in (".js", ".ts")]:
            if c in files:
                return c
        return None
    cand = spec.replace(".", "/")
    for c in (cand + ".py", cand + "/__init__.py"):
        for f in files:
            if f == c or f.endswith("/" + c):
                return f
    return None


TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)/|(^|/)test_[^/]*\.py$|_test\.(go|py)$|"
                       r"\.(test|spec)\.(js|ts|jsx|tsx)$|(^|/)conftest\.py$")
DRF_GENERIC = {"ListAPIView": {"GET"}, "CreateAPIView": {"POST"}, "ListCreateAPIView": {"GET", "POST"},
               "RetrieveAPIView": {"GET"}, "DestroyAPIView": {"DELETE"}, "UpdateAPIView": {"PUT", "PATCH"},
               "RetrieveUpdateAPIView": {"GET", "PUT", "PATCH"}, "RetrieveDestroyAPIView": {"GET", "DELETE"},
               "RetrieveUpdateDestroyAPIView": {"GET", "PUT", "PATCH", "DELETE"}}
DRF_ACTIONS = {"list": ("list", "GET"), "create": ("list", "POST"), "retrieve": ("detail", "GET"),
               "update": ("detail", "PUT"), "partial_update": ("detail", "PATCH"), "destroy": ("detail", "DELETE")}
DRF_MIXINS = {"ListModelMixin": "list", "CreateModelMixin": "create", "RetrieveModelMixin": "retrieve",
              "UpdateModelMixin": "update", "DestroyModelMixin": "destroy"}
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def _drf_auth(perms, method):
    """Auth markers for a DRF view from its permission classes (None = not set on the class)."""
    if not perms:
        return []
    out = []
    for p in perms:
        if p in ("AllowAny",):
            continue
        if p == "IsAuthenticatedOrReadOnly":
            out.append(f"drf-auth:{p}" + ("(optional)" if method in SAFE_METHODS else ""))
        else:
            out.append(f"drf-auth:{p}")
    return out


def _drf_routes(per_file, files):
    """Routes Django REST framework generates: class-based views in urlpatterns and router-registered ViewSets.
    Returns {file: [route dicts]} replacing the file's ANY routes for class-based views."""
    classes = {}
    defaults = None
    for rel, r in per_file.items():
        if files[rel]["language"] != "python":
            continue
        for name, c in (r.get("classes") or {}).items():
            classes.setdefault(name, dict(c, path=rel))
        if r.get("drf_default_permissions"):
            defaults = r["drf_default_permissions"]

    def ancestry(name, depth=0):
        c = classes.get(name)
        if not c or depth > 6:
            return [name], [], None
        names, methods, perms = [name], list(c["methods"]), c["permission_classes"]
        for b in c["bases"]:
            bn, bm, bp = ancestry(b, depth + 1)
            names += bn
            methods += bm
            perms = perms if perms is not None else bp
        return names, methods, perms

    out = {}
    for rel, r in per_file.items():
        if files[rel]["language"] != "python":
            continue
        new = []
        for rt in r.get("routes", []):
            handler = (rt.get("handler") or "").split(".")[-1]
            if rt.get("framework") == "django" and rt["method"] == "ANY" and handler in classes:
                names, methods, perms = ancestry(handler)
                verbs = {m.upper() for m in methods if m in ("get", "post", "put", "patch", "delete")}
                for n in names:
                    verbs |= DRF_GENERIC.get(n, set())
                if not verbs:
                    new.append(rt)
                    continue
                for v in sorted(verbs):
                    new.append(dict(rt, method=v, framework="django-rest-framework", dependencies=_drf_auth(
                        perms if perms is not None else defaults, v), handler=f"{handler}.{v.lower()}"))
            else:
                new.append(rt)
        for m in r.get("mounts", []):
            if m.get("kind") != "drf-include":
                continue
            for reg in r.get("drf_register", []):
                if reg["router"] != m["router"]:
                    continue
                names, methods, perms = ancestry(reg["viewset"])
                actions = {DRF_MIXINS[n] for n in names if n in DRF_MIXINS} | {x for x in methods if x in DRF_ACTIONS}
                if "ModelViewSet" in names:
                    actions |= set(DRF_ACTIONS)
                if "ReadOnlyModelViewSet" in names:
                    actions |= {"list", "retrieve"}
                if "UpdateModelMixin" in names or "ModelViewSet" in names:
                    actions.add("partial_update")  # DRF routes PATCH only when partial_update exists
                base = _join(m["prefix"], reg["prefix"].strip("^$"))
                for a in sorted(actions):
                    kind, verb = DRF_ACTIONS[a]
                    path = base if kind == "list" else _join(base, "{lookup}")
                    new.append({"method": verb, "path": path, "handler": f"{reg['viewset']}.{a}", "line": reg["line"],
                                "end_line": reg["line"], "framework": "django-rest-framework", "router": None,
                                "decorators": [], "dependencies": _drf_auth(perms if perms is not None else defaults,
                                                                           verb), "params": []})
        out[rel] = new
    return out


def _ant_match(pattern, path):
    rx = re.escape(pattern.rstrip("/") or "/").replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
    return re.fullmatch(rx, path.rstrip("/") or "/") is not None or (pattern.endswith("/**") and
                                                                       path.rstrip("/") == pattern[:-3].rstrip("/"))


class MountGraph:
    """Routers and where they are mounted, across files: Flask blueprints, FastAPI routers, Django include(),
    Express / Koa routers (also chained Router().use(...)), resolved through imports and aliases."""

    def __init__(self, per_file, files, files_set):
        self.pf, self.files, self.fs = per_file, files, files_set
        self.parents = {}
        self.defaults = {}
        for rel, r in per_file.items():
            for k, v in (r.get("settings_defaults") or {}).items():
                self.defaults.setdefault(k, []).append(dict(v, path=rel))
        for rel, r in per_file.items():
            lang = files[rel]["language"]
            if lang == "python":
                for m in r.get("mounts", []):
                    self._py_mount(rel, r, m)
            elif lang in ("javascript", "typescript"):
                for m in r.get("js_mounts", []):
                    if not m.get("owner"):
                        continue
                    parent = (rel, m["owner"])
                    names = m["targets"]
                    for idx, t in enumerate(names):
                        child = self.js_node(rel, t)
                        if child is None:
                            continue
                        self.parents.setdefault(child, []).append(
                            {"parent": parent, "prefix": m["prefix"] or "", "mode": "prepend",
                             "middleware": names[:idx] + m["middleware"], "unresolved": None})

    # -- python
    @staticmethod
    def _abs(rel, base):
        if not base.startswith("."):
            return base
        pkg = os.path.dirname(rel).replace("/", ".")
        up = len(base) - len(base.lstrip("."))
        parts = pkg.split(".") if pkg else []
        parts = parts[:len(parts) - (up - 1)] if up > 1 else parts
        return ".".join(parts + ([base.lstrip(".")] if base.lstrip(".") else []))

    def _py_source(self, rel, name):
        for im in self.pf[rel].get("imports", []):
            names = im.get("names") or []
            asn = im.get("asnames") or {}
            if name in asn:
                return self._abs(rel, im["module"]), asn[name]
            if name in names:
                return self._abs(rel, im["module"]), name
        return None

    def py_node(self, rel, var, depth=0):
        r = self.pf.get(rel) or {}
        if not var or var in (r.get("router_prefixes") or {}) or depth > 5:
            return (rel, var or "*")
        src = self._py_source(rel, var)
        if src:
            f = _resolve_module_file(src[0], rel, self.fs)
            if f and f in self.pf:
                return self.py_node(f, src[1], depth + 1)
            f2 = _resolve_module_file(src[0] + "." + src[1], rel, self.fs)
            if f2 and f2 in self.pf:
                return (f2, "*")
        return (rel, var)

    def _py_mount(self, rel, r, m):
        kind = m.get("kind")
        if kind == "django-include":
            f = _resolve_module_file(m["module"], rel, self.fs)
            if f:
                self.parents.setdefault((f, "*"), []).append(
                    {"parent": (rel, "*"), "prefix": m["prefix"], "mode": "prepend", "middleware": [],
                     "unresolved": None})
            return
        if kind not in ("flask-blueprint", "fastapi-router") or not m.get("target"):
            return
        target = m["target"]
        mod, _, var = target.rpartition(".")
        if mod:
            head, _, rest = mod.partition(".")
            src = self._py_source(rel, head)
            module = (src[0] + "." + src[1] if src else head) + ("." + rest if rest else "")
            f = _resolve_module_file(module, rel, self.fs)
            child = self.py_node(f, var) if f and f in self.pf else None
        else:
            child = self.py_node(rel, var)
        if child is None:
            return
        parent = self.py_node(rel, m.get("router") or "app")
        self.parents.setdefault(child, []).append(
            {"parent": parent, "prefix": m.get("prefix"), "mode": "replace" if kind == "flask-blueprint" else
             "prepend", "middleware": [], "unresolved": m.get("unresolved_prefix")})

    # -- javascript
    def js_node(self, rel, name):
        r = self.pf.get(rel) or {}
        if name.startswith("require:"):
            spec = name[len("require:"):]
        elif name in (r.get("imports_bind") or {}):
            spec = r["imports_bind"][name]
        else:
            return (rel, name)
        if not spec.startswith("."):
            return None
        f = _resolve_module_file(spec, rel, self.fs)
        if not f or f not in self.pf:
            return None
        return (f, self.pf[f].get("default_export") or "default")

    def go_prefixes(self, rel, rt):
        """Routes registered inside F(router *gin.RouterGroup) take the prefix and the middleware of every
        call site F(base.Group("/x")), including Use(...) calls made on base (or its parents) before the call."""
        out = []
        for crel, r in self.pf.items():
            if self.files[crel]["language"] != "go":
                continue
            if TEST_FILE.search(crel):
                continue  # test harnesses register routes too; they are not the app's surface
            parents = r.get("go_group_parent") or {}
            for call in r.get("go_calls", []):
                if call["callee"] != rt["func"]:
                    continue
                chain, var, prefix = [], call["base"], call["prefix"]
                seen = set()
                while var in parents and var not in seen:
                    seen.add(var)
                    chain.append(var)
                    prefix = parents[var]["prefix"] + prefix
                    var = parents[var]["base"]
                chain.append(var)
                mws = [u["middleware"] for u in r.get("go_uses", []) if u["var"] in chain and u["tok"] < call["tok"]]
                out.append((prefix, [], mws))
        return out

    def own_prefix(self, node):
        return ((self.pf.get(node[0]) or {}).get("router_prefixes") or {}).get(node[1], "") or ""

    def prefixes(self, rel, router, lang, framework=None):
        """[(prefix, unresolved expressions, middleware on the way)] for a route on `router` in `rel`."""
        if lang == "python":
            node = self.py_node(rel, router) if router else (rel, "*")
        elif lang in ("javascript", "typescript"):
            node = (rel, router or "")
            de = (self.pf.get(rel) or {}).get("default_export")
            if router and de == router and (rel, "default") in self.parents:
                node = (rel, "default")
        else:
            return [("", [], [])]
        return self._chain(node, self.own_prefix(node), 0, set()) or [("", [], [])]

    def _chain(self, node, own, depth, seen):
        edges = self.parents.get(node)
        if (node[1] != "default" and (node[0], "default") in self.parents and
                (self.pf.get(node[0]) or {}).get("default_export") == node[1]):
            edges = (edges or []) + self.parents[(node[0], "default")]
        if not edges or depth > 6 or node in seen:
            return [(own, [], [])]
        out = []
        for e in edges[:4]:
            if e["mode"] == "replace":
                base = e["prefix"] if e["prefix"] is not None else own
            else:
                base = _join(e["prefix"] or "", own) if (e["prefix"] or own) else ""
            parent = e["parent"]
            note = []
            if e["unresolved"]:
                attr = e["unresolved"].split(".")[-1]
                found = {d["value"] for d in self.defaults.get(attr, [])}
                if len(found) == 1 and e["mode"] == "prepend":
                    d = self.defaults[attr][0]
                    base = _join(d["value"], own) if (d["value"] or own) else ""
                    note = [f"{e['unresolved']} = {d['value']!r} by default ({d['path']}:{d['line']}); "
                            "the environment can override it"]
                else:
                    note = [e["unresolved"]]
            for pp, un, mw in self._chain(parent, self.own_prefix(parent), depth + 1, seen | {node}):
                out.append((_join(pp, base) if pp else base, un + note, mw + e["middleware"]))
        return out


def _assemble(root, app, w, files, per_file, languages, parse_failures, manifests, docs, deploy, texts_small,
              parse_notes=()):
    for lang, st in languages.items():
        st["method"] = CODE_EXTRACT.get(lang, "prisma-blocks" if lang == "prisma" else "not analysed")
    # ---- imports and manifests -> frameworks, services, auth
    imports = {}  # name -> [(path, line)]
    for rel, r in per_file.items():
        lang = files[rel]["language"]
        for im in r.get("imports", []):
            mod = im["module"]
            if not mod or mod.startswith(".") or mod.startswith("/"):
                continue
            if mod.startswith("node:"):
                mod = mod[5:]
            imports.setdefault(mod, []).append((rel, im["line"]))
            for nm in im.get("names", []) or []:
                imports.setdefault(f"{mod}.{nm}", []).append((rel, im["line"]))
    declared = {}
    for rel, text in manifests.items():
        base = os.path.basename(rel).lower()
        if base == "package.json":
            try:
                pkg = json.loads(text)
            except ValueError:
                parse_failures.append({"path": rel, "language": "json", "error": "package.json does not parse"})
                continue
            for sec in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                for name in (pkg.get(sec) or {}):
                    declared.setdefault(name, []).append((rel, sec))
        elif base.startswith("requirements") or base in ("pipfile",):
            for ln in text.split("\n"):
                m = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)", ln)
                if m and not ln.strip().startswith(("#", "-")):
                    declared.setdefault(m.group(1).lower().replace("-", "_"), []).append((rel, "requirements"))
        elif base == "pyproject.toml":
            for m in re.finditer(r'(?m)^\s*"([A-Za-z0-9][A-Za-z0-9._-]*)[^"]*"\s*,?\s*$', text):
                declared.setdefault(m.group(1).lower().replace("-", "_"), []).append((rel, "pyproject"))
            for m in re.finditer(r"(?m)^([A-Za-z0-9][A-Za-z0-9._-]*)\s*=\s*[\"{]", text):
                if m.group(1).lower() not in ("name", "version", "description", "python", "readme", "license",
                                              "requires-python", "build-backend"):
                    declared.setdefault(m.group(1).lower().replace("-", "_"), []).append((rel, "pyproject"))
        elif base == "go.mod":
            for m in re.finditer(r"(?m)^\s*(?:require\s+)?([a-z0-9.\-]+\.[a-z]+/[^\s]+)\s+v[\d.]", text):
                declared.setdefault(m.group(1), []).append((rel, "go.mod"))
        elif base in ("pom.xml", "build.gradle", "build.gradle.kts"):
            for m in re.finditer(r"<groupId>([^<]+)</groupId>\s*<artifactId>([^<]+)</artifactId>", text):
                declared.setdefault(m.group(1), []).append((rel, "maven"))
            for m in re.finditer(r"['\"]([\w.\-]+):([\w.\-]+):?[^'\"]*['\"]", text):
                declared.setdefault(m.group(1), []).append((rel, "gradle"))
    # go / java imports: read cheaply from the per-file facts we keep (routes etc. do not need them) -> derive
    # from file text again only for go/java manifests-less repos is not needed: frameworks come from manifests.
    frameworks = {}

    def add_fw(name, path, line, via):
        fw = _framework_for(name)
        if not fw:
            return
        key = fw
        e = frameworks.setdefault(key, {"name": fw[0], "layer": fw[1], "evidence": []})
        if len(e["evidence"]) < 5:
            e["evidence"].append({"path": path, "line": line, "via": via, "name": name})

    for name, locs in sorted(declared.items()):
        for rel, sec in locs[:2]:
            add_fw(name, rel, 0, f"manifest ({sec})")
    for name, locs in sorted(imports.items()):
        for rel, line in locs[:2]:
            add_fw(name, rel, line, "import")
    # sqlite3 for node vs python share the key; handled by name
    services = {}

    def add_svc(service, path, line, via):
        e = services.setdefault(service, {"service": service, "evidence": []})
        if len(e["evidence"]) < 5:
            e["evidence"].append({"path": path, "line": line, "via": via})

    for name, locs in sorted(list(declared.items()) + list(imports.items())):
        s = _service_for(name)
        if s:
            for loc in locs[:2]:
                add_svc(s, loc[0], loc[1] if isinstance(loc[1], int) else 0, f"package {name}")
    env_vars = {}
    urls = {}
    for rel, r in sorted(per_file.items()):
        for e in r.get("env_vars", []):
            env_vars.setdefault(e["name"], []).append(_ev(rel, e["line"]))
        for u in r.get("urls", []):
            urls.setdefault(u["host"], []).append(_ev(rel, u["line"]))
    for name, locs in env_vars.items():
        for pat, svc in ENV_SERVICE_HINTS:
            if pat.search(name):
                add_svc(svc, locs[0]["path"], locs[0]["line"], f"env var {name}")
    for host, locs in urls.items():
        add_svc("host:" + host, locs[0]["path"], locs[0]["line"], "URL in code")
    auth = {}
    for kind, markers in AUTH_KINDS.items():
        for m in markers:
            for name, locs in list(imports.items()) + list(declared.items()):
                if name == m or name.startswith(m + ".") or name.startswith(m + "/"):
                    e = auth.setdefault(kind, {"kind": kind, "evidence": []})
                    loc = locs[0]
                    if len(e["evidence"]) < 5:
                        e["evidence"].append({"path": loc[0], "line": loc[1] if isinstance(loc[1], int) else 0,
                                              "via": name})
    for rel, r in per_file.items():
        if r.get("uses_session") and files[rel]["language"] in ("python", "javascript", "typescript"):
            e = auth.setdefault("session-cookie", {"kind": "session-cookie", "evidence": []})
            if len(e["evidence"]) < 5:
                e["evidence"].append({"path": rel, "line": r["uses_session"][0], "via": "session use"})

    # ---- routes with prefixes and mounts (a graph of routers across files)
    routes = []
    files_set = set(files)
    mg = MountGraph(per_file, files, files_set)
    app_middleware_auth = []
    for rel, r in per_file.items():
        for b in r.get("before_request_auth", []):
            if b.get("app_wide"):
                app_middleware_auth.append(_ev(rel, b["line"], middleware=[b["handler"]], scope="python"))
    for rel, r in per_file.items():
        for m in r.get("mounts", []):
            if m.get("kind") == "express-middleware" and any(L.AUTH_NAME.search(x) for x in m.get("middleware", [])):
                app_middleware_auth.append(_ev(rel, m["line"], middleware=m["middleware"]))
    drf = _drf_routes(per_file, files)
    nest_prefix = next((r["global_prefix"] for r in per_file.values() if r.get("global_prefix")), "")
    nest_mw = [m for r in per_file.values() for m in r.get("nest_middleware", [])]
    spring_rules = [x for r in per_file.values() for x in (r.get("spring_security") or [])]
    context_path = ""
    for _rel, text in texts_small.items():
        m = re.search(r"(?m)^\s*server\.servlet\.context-path\s*[=:]\s*(\S+)", text) or \
            re.search(r"(?ms)^server:.*?^\s+context-path:\s*(\S+)", text)
        if m:
            context_path = m.group(1).strip("'\"")
    enforcing = {}  # name -> files defining a function whose body refuses requests
    for rel, r in per_file.items():
        for sym in r.get("symbols", []):
            if sym.get("enforces_auth") and sym.get("kind") in ("function", "method"):
                enforcing.setdefault(sym["name"], set()).add(rel)
    for rel, r in sorted(per_file.items()):
        lang = files[rel]["language"]
        method = "ast" if lang == "python" else "lexical"
        fw_hint = None
        if lang == "python":
            mods = {im["module"].split(".")[0] for im in r.get("imports", []) if im.get("module")}
            fw_hint = "flask" if "flask" in mods else "fastapi" if "fastapi" in mods else \
                "django" if "django" in mods else None
        br_auth = {b["router"] for b in r.get("before_request_auth", []) if not b.get("app_wide")}
        for rt in drf.get(rel, r.get("routes", [])):
            router = rt.get("router")
            mids = list(rt.get("middleware") or [])
            extra_markers = []
            variants = mg.prefixes(rel, router, lang, rt.get("framework"))
            if lang == "go" and rt.get("func"):
                variants = mg.go_prefixes(rel, rt) or variants
            if rt.get("framework") == "nestjs":
                local = norm_route(rt["path"])
                for m in nest_mw:
                    if any((meth in ("ANY", rt["method"])) and norm_route(p) == local for meth, p in m["routes"]):
                        extra_markers += m["middleware"]
                if nest_prefix:
                    variants = [(_join(nest_prefix, pp) if pp else nest_prefix, un, mw) for pp, un, mw in variants]
            if rt.get("framework") == "spring":
                for rule in spring_rules:
                    if rule["method"] in (None, rt["method"]) or rt["method"] == "ANY":
                        if any(_ant_match(pat, re.sub(r"\{[^}]+\}", "x", rt["path"])) for pat in rule["patterns"]):
                            if rule["access"] == "required":
                                extra_markers.append(f"spring-security:{rule['patterns'][0]}(auth)")
                            elif rule["access"] == "public":
                                extra_markers.append("spring-security:permitAll(public)")
                            break
                if context_path:
                    variants = [(_join(context_path, pp) if pp else context_path, un, mw) for pp, un, mw in variants]
            uniq = []
            for v in variants:
                if (v[0], tuple(v[2])) not in [(u[0], tuple(u[2])) for u in uniq]:
                    uniq.append(v)
            for prefix, unresolved, chain_mw in uniq:
                full = _join(prefix, rt["path"]) if prefix else rt["path"]
                mw = mids + chain_mw + extra_markers

                def is_auth(name):
                    if re.search(r"(?i)optional|\(public\)", name):
                        return False
                    last = name.split(".")[-1].split("(")[0]
                    return bool(L.AUTH_NAME.search(name)) or last in enforcing

                markers = [d for d in (rt.get("decorators") or []) if is_auth(d)] + \
                          [x for x in mw if is_auth(x)] + \
                          [x for x in (rt.get("dependencies") or []) if is_auth(x)]
                optional = [x for x in mw + (rt.get("decorators") or []) + (rt.get("dependencies") or [])
                            if re.search(r"(?i)optional", x) and L.AUTH_NAME.search(x)]
                if router and router in br_auth:
                    markers.append(f"{router}.before_request")
                if markers:
                    auth_status = "required"
                elif optional:
                    auth_status = "optional"
                elif rt.get("body_auth"):
                    auth_status = "in-handler-check"
                elif any((m.get("scope") == "python") == (lang == "python") for m in app_middleware_auth):
                    auth_status = "app-middleware"
                else:
                    auth_status = "none-detected"
                routes.append({"method": rt["method"], "path": full, "path_normalized": norm_route(full),
                               "handler": rt.get("handler", ""), "path_file": rel, "line": rt["line"],
                               "end_line": rt.get("end_line", rt["line"]),
                               "framework": rt.get("framework") or fw_hint or ("express-like" if lang in (
                                   "javascript", "typescript") else lang),
                               "auth": auth_status, "auth_markers": sorted(set(markers + optional)),
                               "method_extraction": method,
                               "params": rt.get("params", []),
                               **({"unresolved_prefix": sorted(set(unresolved))} if unresolved else {})})
    # Next.js file routes
    for rel in files:
        m = re.match(r"^(?:src/)?pages/(api/.+)\.(?:js|ts|jsx|tsx)$", rel)
        if m:
            p = "/" + re.sub(r"/index$", "", m.group(1))
            routes.append({"method": "ANY", "path": p, "path_normalized": norm_route(p), "handler": "default",
                           "path_file": rel, "line": 1, "end_line": 1, "framework": "next.js (file route)",
                           "auth": "none-detected", "auth_markers": [], "method_extraction": "file-path",
                           "params": []})
        m = re.match(r"^(?:src/)?app/(.*)/route\.(?:js|ts)$", rel)
        if m:
            p = "/" + re.sub(r"\([^)]*\)/?", "", m.group(1))
            r = per_file.get(rel) or {}
            meths = [s["name"] for s in r.get("symbols", []) if s["name"] in
                     ("GET", "POST", "PUT", "PATCH", "DELETE") and s.get("exported")] or ["ANY"]
            for mm in meths:
                routes.append({"method": mm, "path": p, "path_normalized": norm_route(p), "handler": mm,
                               "path_file": rel, "line": 1, "end_line": 1, "framework": "next.js (file route)",
                               "auth": "none-detected", "auth_markers": [], "method_extraction": "file-path",
                               "params": []})
    test_routes = [r for r in routes if TEST_FILE.search(r["path_file"])]
    routes = [r for r in routes if not TEST_FILE.search(r["path_file"])]
    routes.sort(key=lambda x: (x["path_normalized"], x["method"], x["path_file"], x["line"]))

    # ---- symbols, public api, entities
    symbols, entities, tasks, clis = [], [], [], []
    for rel, r in sorted(per_file.items()):
        lang = files[rel]["language"]
        for s in r.get("symbols", []):
            d = dict(s)
            d["path"] = rel
            d["method_extraction"] = "ast" if lang == "python" else "lexical"
            symbols.append(d)
        if lang == "sql" and "sql_events" in r:
            continue  # replayed below, across files, in migration order
        for e in r.get("entities", []):
            d = dict(e)
            d["path"] = rel
            d["method_extraction"] = {"python": "ast", "sql": "ddl-parser", "prisma": "prisma-blocks"}.get(
                lang, "lexical")
            entities.append(d)
        for t in r.get("tasks", []):
            tasks.append(_ev(rel, t["line"], name=t["name"], kind=t["kind"]))
        for c in r.get("cli", []):
            clis.append(_ev(rel, c["line"], name=c["name"]))
    sql_files = [(rel, r) for rel, r in per_file.items() if files[rel]["language"] == "sql" and "sql_events" in r]
    sql_entities, sql_notes = L.replay_sql(sql_files)
    for e in sql_entities:
        e["method_extraction"] = "ddl-parser"
    entities += sql_entities
    entities += _resolve_model_candidates(per_file, entities)
    for e in entities:  # Django's default table name is <app label>_<model>, the app label being the app's folder
        if e.get("kind") == "django" and e.get("table") and not e.get("db_table") and not e.get("abstract"):
            parts = e["path"].replace("\\", "/").split("/")
            folder = parts[-3] if len(parts) >= 3 and parts[-2] == "models" else parts[-2] if len(parts) >= 2 else ""
            if folder:
                e["table"] = f"{folder.lower()}_{e['name'].lower()}"
                e["table_naming"] = "django default <app>_<model> (app label taken from the folder)"
    public_api = [{"name": s["qualname"], "kind": s["kind"], "path": s["path"], "line": s["line"]}
                  for s in symbols if (s.get("exported") or (s.get("public") and s["kind"] in ("function", "class")
                                                              and files[s["path"]]["language"] in ("python", "go")))
                  and "." not in s["qualname"] and not re.search(r"(^|/)(tests?|__tests__|spec)/|test_|_test\.|"
                                                                    r"\.test\.|\.spec\.", s["path"])]
    # ---- duplicates
    duplicates = _duplicates(per_file, routes, entities)

    # ---- documentation drift
    documented = []
    for d in docs:
        for rt in d.get("routes", []) or d.get("documented_routes", []):
            documented.append({"method": rt["method"], "path": rt["path"], "path_normalized": norm_route(rt["path"]),
                               "doc": d["path"], "line": rt.get("line", 0), "kind": d["kind"],
                               "auth": rt.get("auth"), "request_fields": rt.get("request_fields"),
                               "request_required": rt.get("request_required")})
    drift = []
    if documented and routes:
        code_keys = {(r["method"], r["path_normalized"]) for r in routes}
        code_paths = {r["path_normalized"] for r in routes if r["method"] == "ANY"}
        doc_keys = {(d["method"], d["path_normalized"]) for d in documented}
        doc_paths = {d["path_normalized"] for d in documented}
        for d in documented:
            if (d["method"], d["path_normalized"]) not in code_keys and d["path_normalized"] not in code_paths:
                drift.append({"kind": "documented-not-implemented", "method": d["method"], "path": d["path"],
                              "doc": _ev(d["doc"], d["line"]), "code": None})
        if any(d["kind"] == "openapi" for d in docs):
            for r in routes:
                if r["method"] in ("ANY", "WEBSOCKET"):
                    if r["path_normalized"] not in doc_paths:
                        drift.append({"kind": "implemented-not-documented", "method": r["method"], "path": r["path"],
                                      "doc": None, "code": _ev(r["path_file"], r["line"])})
                elif (r["method"], r["path_normalized"]) not in doc_keys:
                    drift.append({"kind": "implemented-not-documented", "method": r["method"], "path": r["path"],
                                  "doc": None, "code": _ev(r["path_file"], r["line"])})
        for d in documented:
            if d.get("auth") in ("required", "none"):
                for r in routes:
                    if (r["method"], r["path_normalized"]) == (d["method"], d["path_normalized"]):
                        if d["auth"] == "required" and r["auth"] == "none-detected":
                            drift.append({"kind": "auth-differs", "method": d["method"], "path": d["path"],
                                          "doc": _ev(d["doc"], d["line"]), "code": _ev(r["path_file"], r["line"]),
                                          "detail": "documented as requiring auth; no auth marker found in code"})
    drift.sort(key=lambda x: (x["kind"], x["path"], x["method"]))

    # ---- architecture patterns
    dirs = {p.split("/")[i] for p in files for i in range(len(p.split("/")) - 1)}
    layer_names = {d.lower() for d in dirs}
    patterns = []

    def pat(name, evidence, confidence="medium"):
        patterns.append({"name": name, "confidence": confidence, "basis": "inferred", "evidence": sorted(evidence)[:6]})

    ctrl = layer_names & {"controllers", "controller", "handlers", "routes", "api", "endpoints", "views"}
    svc = layer_names & {"services", "service", "usecases", "domain"}
    repo = layer_names & {"repositories", "repository", "repos", "dao", "models", "entities", "store", "db"}
    if ctrl and svc and repo:
        pat("layered (controller / service / data)", ctrl | svc | repo, "high")
    elif ctrl and repo:
        pat("two-layer (routes / data)", ctrl | repo)
    django_apps = sorted({os.path.dirname(p) for p in files if p.endswith("/models.py") and
                          os.path.dirname(p) + "/views.py" in files})
    if django_apps or (layer_names & {"models"} and layer_names & {"views", "templates"}):
        pat("MVC / MTV", django_apps or ["models", "views/templates"])
    fe = {f["name"] for f in frameworks.values() if f["layer"] == "frontend"}
    be = {f["name"] for f in frameworks.values() if f["layer"] == "web"}
    split_dirs = layer_names & {"client", "frontend", "web", "ui"}
    srv_dirs = layer_names & {"server", "backend", "api"}
    if fe and be and split_dirs and srv_dirs:
        pat("client / server split", split_dirs | srv_dirs, "high")
    elif fe and not be:
        pat("frontend only", sorted(fe))
    pkg_manifests = [p for p in manifests if os.path.basename(p) == "package.json" and "/" in p]
    if any("workspaces" in manifests.get(p, "") for p in manifests if p == "package.json") or \
            any(p.endswith("pnpm-workspace.yaml") for p in manifests) or len(pkg_manifests) >= 2:
        pat("monorepo / workspaces", pkg_manifests or ["package.json"], "high")
    built = [s for s in deploy["compose_services"] if s.get("build")]
    if len(deploy["dockerfiles"]) >= 2 or len(built) >= 2:
        pat("multi-service", [d["path"] for d in deploy["dockerfiles"]] + [s["path"] for s in built], "high")
    if any(r["method_extraction"] == "file-path" for r in routes):
        pat("file-based routes (Next.js)", [r["path_file"] for r in routes if r["method_extraction"] == "file-path"])
    if any(s["name"] == "create_app" for s in symbols if s["kind"] == "function"):
        pat("application factory", [s["path"] for s in symbols if s["name"] == "create_app"], "high")
    py_handlers = {(r["path_file"], r["handler"]) for r in routes if r["method_extraction"] == "ast"}
    async_h = [s for s in symbols if s.get("async") and (s["path"], s["qualname"]) in py_handlers]
    if py_handlers:
        share = len(async_h) / len(py_handlers)
        if share > 0.5:
            pat("async request handlers", [s["path"] for s in async_h])
        elif share > 0:
            pat("mixed sync / async handlers", [s["path"] for s in async_h])
    orm = [e for e in entities if e.get("persistent") and e["kind"] != "sql-table"]
    raw_sql = [rel for rel, r in per_file.items() if r.get("sql_strings")]
    if orm and raw_sql:
        pat("data access: ORM and raw SQL", [e["path"] for e in orm][:3] + raw_sql[:3])
    elif orm:
        pat("data access: ORM", [e["path"] for e in orm])
    elif raw_sql:
        pat("data access: raw SQL", raw_sql)
    graphql = [p for p in files if p.endswith((".graphql", ".gql"))] + \
        [f["evidence"][0]["path"] for f in frameworks.values() if f["layer"] == "api"]
    if graphql:
        pat("GraphQL / RPC API", graphql)
    proto = [p for p in files if p.endswith(".proto")]
    if proto:
        pat("gRPC / protobuf", proto)

    code_files = sum(st["files"] for lang, st in languages.items() if lang in CODE_EXTRACT and lang != "sql")
    fp = {
        "languages": sorted(lang for lang, st in languages.items() if lang in CODE_EXTRACT and lang != "sql"),
        "web_frameworks": sorted(be), "frontend_frameworks": sorted(fe),
        "orms": sorted({f["name"] for f in frameworks.values() if f["layer"] == "orm"}),
        "databases": sorted({f["name"] for f in frameworks.values() if f["layer"] == "database"}),
        "auth": sorted(auth),
        "data_access": "orm+raw-sql" if orm and raw_sql else "orm" if orm else "raw-sql" if raw_sql else "none-found",
        "handler_model": "async" if py_handlers and len(async_h) / len(py_handlers) > 0.5 else
        "mixed" if async_h else "sync" if py_handlers else "unknown",
        "api_style": "graphql/rpc" if graphql or proto else "rest" if routes else "none-found",
        "patterns": sorted(p["name"] for p in patterns),
    }

    unsupported = {lang: st["files"] for lang, st in languages.items()
                   if lang in L_CODE_LANGS and lang not in CODE_EXTRACT}
    complete = not (w.errors or w.limits_hit or parse_failures)
    out = {
        "tool": "code_intel.py", "version": TOOL_VERSION, "extractor": L.EXTRACTOR_VERSION,
        "app": app, "root": os.path.realpath(root),
        "scanned_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "totals": {"files": len(files), "code_files": code_files, "routes": len(routes), "entities": len(entities),
                   "symbols": len(symbols), "public_api": len(public_api)},
        "languages": dict(sorted(languages.items())),
        "frameworks": sorted(frameworks.values(), key=lambda f: (f["layer"], f["name"])),
        "architecture": {"patterns": patterns, "fingerprint": fp},
        "routes": routes,
        "test_routes": [{"method": r["method"], "path": r["path"], "path_file": r["path_file"], "line": r["line"]}
                        for r in test_routes],
        "entities": sorted(entities, key=lambda e: (e["path"], e["line"])),
        "symbols": sorted(symbols, key=lambda s: (s["path"], s["line"], s["qualname"])),
        "public_api": sorted(public_api, key=lambda s: (s["path"], s["line"])),
        "env_vars": [{"name": k, "locations": v[:10]} for k, v in sorted(env_vars.items())],
        "external_services": sorted(services.values(), key=lambda s: s["service"]),
        "auth": {"mechanisms": sorted(auth.values(), key=lambda a: a["kind"]),
                 "app_middleware": app_middleware_auth},
        "deployment": deploy,
        "tasks": tasks, "cli": clis,
        "integration_points": {
            "http_routes": len(routes), "public_api": len(public_api),
            "tables": sorted({(e.get("table") or e["name"]) for e in entities if e.get("persistent")}),
            "env_vars": sorted(env_vars), "background_tasks": [t["name"] for t in tasks],
            "cli_commands": [c["name"] for c in clis],
            "external_services": sorted(services),
        },
        "duplicates": duplicates,
        "documentation": {"documents": [{"path": d["path"], "kind": d["kind"],
                                         "routes": len(d.get("routes", []) or d.get("documented_routes", [])),
                                         **({"security_schemes": d["security_schemes"]} if d.get("security_schemes")
                                            else {})} for d in docs],
                          "documented_routes": documented, "drift": drift},
        "coverage": {"complete": complete, "errors": w.errors, "limits_hit": w.limits_hit,
                     "skipped": dict(sorted(w.skipped.items())), "parse_failures": parse_failures,
                     "parse_notes": list(parse_notes), "sql_migration_notes": sql_notes,
                     "unsupported_languages": unsupported,
                     "methods": {"ast": "parsed by a real parser", "ddl-parser": "SQL DDL tokens",
                                 "lexical": "tokenizer + brace matching + patterns; not semantic",
                                 "file-path": "derived from file location"}},
        "_clones": {rel: r.get("clones", []) for rel, r in per_file.items() if r.get("clones")},
    }
    return out


L_CODE_LANGS = {"python", "javascript", "typescript", "ruby", "go", "java", "kotlin", "csharp", "php", "rust",
                "swift", "vue", "svelte", "scala", "elixir", "dart", "c", "cpp", "objective-c"}


ORM_KINDS = ("django", "sqlalchemy", "sqlmodel")


def _resolve_model_candidates(per_file, entities):
    """Classes whose model base class is defined in another file: class Article(TimestampedModel) with
    TimestampedModel(models.Model) in core/models.py. Resolved by base-class name, repeatedly, so chains of
    bases work. Fields of the base are inherited; Django's implicit id is added."""
    known = {e["name"]: e for e in entities if e.get("kind") in ORM_KINDS}
    for e in entities:  # models found in their own file can still inherit from a base in another file
        if e.get("kind") not in ORM_KINDS:
            continue
        info = (per_file.get(e["path"], {}).get("classes") or {}).get(e["name"]) or {}
        own = {f["name"] for f in e["fields"]}
        for b in info.get("bases", []):
            base = known.get(b)
            if base is None or base is e or base["path"] == e["path"]:
                continue
            for f in base["fields"]:
                if f["name"] not in own and not f.get("implicit"):
                    e["fields"].append(dict(f, inherited_from=b))
                    own.add(f["name"])
    pending = [(rel, c) for rel, r in sorted(per_file.items()) for c in r.get("model_candidates", [])]
    added = []
    changed = True
    while changed and pending:
        changed = False
        for item in list(pending):
            rel, c = item
            base = next((known[b] for b in c["bases"] if b in known), None)
            if base is None:
                continue
            pending.remove(item)
            changed = True
            kind = base["kind"]
            fields = [dict(f) for f in c["fields"]]
            own = {f["name"] for f in fields}
            for b in c["bases"]:
                for f in (known[b]["fields"] if b in known else []):
                    if f["name"] not in own and not f.get("implicit"):
                        fields.append(dict(f, inherited_from=b))
                        own.add(f["name"])
            abstract = bool(c.get("abstract_meta"))
            if kind == "django" and not any(f.get("primary_key") for f in fields):
                fields.insert(0, {"name": "id", "type": "integer", "source_type": "AutoField (implicit)",
                                  "primary_key": True, "nullable": False, "line": c["line"], "implicit": True})
            e = {"name": c["name"], "table": None if abstract else (
                    (c.get("db_table") or c["name"].lower()) if kind == "django" else None),
                 "kind": kind, "persistent": not abstract and kind in ORM_KINDS, "fields": fields,
                 "line": c["line"], "end_line": c.get("end_line", c["line"]), "path": rel, "method_extraction": "ast",
                 "base_resolved_by": "class name across files (" + base["name"] + " in " + base["path"] + ")"}
            if abstract:
                e["abstract"] = True
            if c.get("db_table"):
                e["db_table"] = True
            known[c["name"]] = e
            added.append(e)
    return added


def _duplicates(per_file, routes, entities, threshold=0.85):
    out = []
    exact = {}
    sigs = []
    for rel, r in sorted(per_file.items()):
        if re.search(r"(^|/)(tests?|__tests__|migrations)/", rel):
            continue
        for c in r.get("clones", []):
            exact.setdefault(c["exact"], []).append({"path": rel, "symbol": c["symbol"], "line": c["line"],
                                                    "end_line": c["end_line"]})
            sigs.append((rel, c))
    for _h, items in sorted(exact.items()):
        if len(items) > 1:
            out.append({"kind": "exact-clone", "similarity": 1.0, "items": items})
    out += _near_clones([(None, rel, c) for rel, c in sigs], threshold, exact_seen={k for k, v in exact.items()
                                                                                    if len(v) > 1})
    seen = {}
    for r in routes:
        seen.setdefault((r["method"], r["path_normalized"]), []).append(r)
    for (m, p), items in sorted(seen.items()):
        files = {(i["path_file"], i["line"]) for i in items}
        if len(files) > 1:
            out.append({"kind": "duplicate-route", "method": m, "path": p,
                        "items": [_ev(i["path_file"], i["line"], handler=i["handler"]) for i in items]})
    by = {}
    for e in entities:
        if e.get("persistent"):
            by.setdefault((e.get("table") or e["name"]).lower(), []).append(e)
    for name, items in sorted(by.items()):
        if len(items) > 1:
            out.append({"kind": "entity-defined-twice", "entity": name,
                        "items": [_ev(i["path"], i["line"], kind=i["kind"]) for i in items]})
    return out


def _near_clones(entries, threshold, exact_seen=()):
    """entries: [(app, path, clone)] -> near-duplicate pairs using 4 bands of 4 minhash values."""
    buckets = {}
    for idx, (_, _, c) in enumerate(entries):
        sig = c["minhash"]
        for b in range(4):
            buckets.setdefault((b, tuple(sig[b * 4:(b + 1) * 4])), []).append(idx)
    pairs = set()
    for idxs in buckets.values():
        if 1 < len(idxs) <= 50:
            for i in range(len(idxs)):
                for j in range(i + 1, len(idxs)):
                    pairs.add((idxs[i], idxs[j]))
    out = []
    for i, j in sorted(pairs):
        a, b = entries[i], entries[j]
        if a[2]["exact"] == b[2]["exact"] and (a[0] == b[0]) and a[2]["exact"] in exact_seen:
            continue
        if a[1] == b[1] and a[0] == b[0] and a[2]["symbol"] == b[2]["symbol"]:
            continue
        est = sum(1 for x, y in zip(a[2]["minhash"], b[2]["minhash"]) if x == y) / 16.0
        if est >= threshold:
            out.append({"kind": "exact-clone" if a[2]["exact"] == b[2]["exact"] else "near-clone",
                        "similarity": round(est, 3),
                        "items": [dict({"app": e[0]} if e[0] else {}, path=e[1], symbol=e[2]["symbol"],
                                       line=e[2]["line"], end_line=e[2]["end_line"]) for e in (a, b)]})
    return out


# ---------------------------------------------------------------------------------------------
# cross-repository comparison
# ---------------------------------------------------------------------------------------------

def compare(intels):
    """intels: {app: intel dict} -> cross-repository facts."""
    apps = sorted(intels)
    out = {"tool": "code_intel.py compare", "version": TOOL_VERSION, "apps": apps,
           "languages": {a: intels[a]["architecture"]["fingerprint"]["languages"] for a in apps},
           "architecture": {a: intels[a]["architecture"]["fingerprint"] for a in apps},
           "frameworks": {}, "shared_endpoints": [], "shared_entities": [], "env_collisions": [],
           "port_collisions": [], "duplicates": [], "auth": {}, "architecture_differences": [],
           "coverage": {a: intels[a]["coverage"]["complete"] for a in apps}}
    layers = {}
    for a in apps:
        for f in intels[a]["frameworks"]:
            layers.setdefault(f["layer"], {}).setdefault(f["name"], []).append(
                {"app": a, "evidence": f["evidence"][:2]})
    out["frameworks"] = {layer: dict(sorted(v.items())) for layer, v in sorted(layers.items())}
    out["auth"] = {a: [m["kind"] for m in intels[a]["auth"]["mechanisms"]] for a in apps}
    keys = ("web_frameworks", "data_access", "handler_model", "api_style", "orms", "auth")
    for k in keys:
        vals = {a: intels[a]["architecture"]["fingerprint"].get(k) for a in apps}
        norm = {a: tuple(v) if isinstance(v, list) else v for a, v in vals.items()}
        known = {a: v for a, v in norm.items() if v not in ((), "unknown", "none-found", None)}
        if len(set(known.values())) > 1:
            out["architecture_differences"].append({"aspect": k, "values": vals})
    # endpoints
    by = {}
    for a in apps:
        for r in intels[a]["routes"]:
            by.setdefault((r["method"], r["path_normalized"]), []).append(dict(r, app=a))
        for d in intels[a]["documentation"]["documented_routes"]:
            if d["kind"] == "openapi":
                by.setdefault((d["method"], d["path_normalized"]), []).append(
                    {"app": a, "method": d["method"], "path": d["path"], "path_normalized": d["path_normalized"],
                     "path_file": d["doc"], "line": d["line"], "auth": "required" if d.get("auth") == "required"
                     else "none-detected" if d.get("auth") == "none" else "unknown", "handler": "",
                     "method_extraction": "openapi", "request_fields": d.get("request_fields") or [],
                     "request_required": d.get("request_required") or []})
    for (m, p), items in sorted(by.items()):
        involved = sorted({i["app"] for i in items})
        if len(involved) < 2:
            continue
        auths = {i["app"]: i["auth"] for i in items}
        diffs = []
        if len({v for v in auths.values() if v != "unknown"}) > 1:
            diffs.append("auth differs: " + ", ".join(f"{k}={v}" for k, v in sorted(auths.items())))
        req = {i["app"]: tuple(sorted(i.get("request_required") or [])) for i in items if i.get("request_required")}
        if len(set(req.values())) > 1:
            diffs.append("required request fields differ: " + "; ".join(f"{k}: {', '.join(v) or '-'}"
                                                                          for k, v in sorted(req.items())))
        langs = {i["app"]: intels[i["app"]]["architecture"]["fingerprint"]["languages"] for i in items}
        cross_lang = len({tuple(v) for v in langs.values()}) > 1
        out["shared_endpoints"].append({"method": m, "path": p, "apps": involved, "cross_language": cross_lang,
                                        "differences": diffs,
                                        "locations": [_ev(i["path_file"], i["line"], app=i["app"],
                                                          handler=i.get("handler", ""),
                                                          via=i.get("method_extraction")) for i in items]})
    # entities
    ents = {}
    for a in apps:
        for e in intels[a]["entities"]:
            if not e.get("persistent"):
                continue
            key = (e.get("table") or e["name"]).lower().rstrip("s")
            ents.setdefault(key, []).append(dict(e, app=a))
    for key, items in sorted(ents.items()):
        involved = sorted({i["app"] for i in items})
        if len(involved) < 2:
            continue
        per_app = {}
        for i in items:
            per_app.setdefault(i["app"], i)
        diffs = []
        fields = {a: {f["name"].lower(): f for f in e["fields"]} for a, e in per_app.items()}
        pk = {a: next((f for f in e["fields"] if f.get("primary_key")), None) for a, e in per_app.items()}
        pk_types = {a: (f or {}).get("type") for a, f in pk.items() if f}
        if len(set(pk_types.values())) > 1:
            diffs.append({"kind": "primary-key", "detail": "primary key types differ: " +
                          ", ".join(f"{a}={t}" for a, t in sorted(pk_types.items()))})
        names = set()
        for fs in fields.values():
            names |= set(fs)
        for fname in sorted(names):
            have = {a: fs[fname] for a, fs in fields.items() if fname in fs}
            if len(have) < 2:
                continue
            types = {a: f.get("type") for a, f in have.items() if f.get("type") not in ("unknown", None)}
            if len(set(types.values())) > 1 and not (len(set(pk_types.values())) > 1 and all(
                    f.get("primary_key") for f in have.values())):
                diffs.append({"kind": "field-type", "field": fname, "detail": ", ".join(
                    f"{a}={t}" for a, t in sorted(types.items()))})
            nulls = {a: f.get("nullable") for a, f in have.items()}
            if len(set(nulls.values())) > 1:
                diffs.append({"kind": "nullability", "field": fname, "detail": ", ".join(
                    f"{a}={'null' if v else 'not null'}" for a, v in sorted(nulls.items()))})
            enums = {a: tuple(sorted(f["enum"])) for a, f in have.items() if f.get("enum")}
            if len(enums) > 1 and len(set(enums.values())) > 1:
                diffs.append({"kind": "enum", "field": fname, "detail": "; ".join(
                    f"{a}: {', '.join(v)}" for a, v in sorted(enums.items()))})
            refs = {a: (f.get("references") or {}).get("on_delete") for a, f in have.items() if f.get("references")}
            if len(refs) > 1 and len(set(refs.values())) > 1:
                diffs.append({"kind": "delete-policy", "field": fname, "detail": ", ".join(
                    f"{a}={v or 'default'}" for a, v in sorted(refs.items()))})
        only = {a: sorted(set(fs) - set().union(*[set(o) for b, o in fields.items() if b != a]))
                for a, fs in fields.items()}
        out["shared_entities"].append({
            "entity": key, "apps": involved, "differences": diffs, "fields_only_in": {a: v for a, v in only.items()
                                                                                     if v},
            "locations": [_ev(i["path"], i["line"], i.get("end_line"), app=i["app"], kind=i["kind"],
                              name=i["name"]) for i in items]})
    # env vars and ports
    env = {}
    for a in apps:
        for e in intels[a]["env_vars"]:
            env.setdefault(e["name"], []).append({"app": a, **e["locations"][0]})
    for name, locs in sorted(env.items()):
        if len({x["app"] for x in locs}) > 1:
            out["env_collisions"].append({"name": name, "locations": locs})
    ports = {}
    for a in apps:
        dep = intels[a]["deployment"]
        for d in dep["dockerfiles"]:
            for p in d["expose"]:
                ports.setdefault(p, []).append({"app": a, "path": d["path"], "via": "EXPOSE"})
        for s in dep["compose_services"]:
            for p in s.get("ports", []):
                ports.setdefault(p, []).append({"app": a, "path": s["path"], "via": f"compose {s.get('service')}"})
    for p, locs in sorted(ports.items()):
        if len({x["app"] for x in locs}) > 1:
            out["port_collisions"].append({"port": p, "locations": locs})
    # duplicates across apps
    entries = []
    for a in apps:
        for rel, clones in sorted(intels[a].get("_clones", {}).items()):
            if re.search(r"(^|/)(tests?|__tests__|migrations)/", rel):
                continue
            for c in clones:
                entries.append((a, rel, c))
    exact = {}
    for a, rel, c in entries:
        exact.setdefault(c["exact"], []).append((a, rel, c))
    for _h, items in sorted(exact.items()):
        if len({x[0] for x in items}) > 1:
            out["duplicates"].append({"kind": "exact-clone", "similarity": 1.0, "items": [
                {"app": x[0], "path": x[1], "symbol": x[2]["symbol"], "line": x[2]["line"],
                 "end_line": x[2]["end_line"]} for x in items]})
    for d in _near_clones(entries, 0.85):
        apps_in = {x.get("app") for x in d["items"]}
        if len(apps_in) > 1 and d["kind"] == "near-clone":
            out["duplicates"].append(d)
    return out


# ---------------------------------------------------------------------------------------------
# markdown
# ---------------------------------------------------------------------------------------------

def to_markdown(intel):
    t = intel["totals"]
    lines = [f"# Repository intelligence: {intel.get('app') or os.path.basename(intel['root'])}", "",
             f"{t['files']} files, {t['code_files']} code files, {t['symbols']} symbols, {t['routes']} routes, "
             f"{t['entities']} entities. Coverage complete: {'yes' if intel['coverage']['complete'] else 'NO'}.", "",
             "## Languages", "", "| language | files | lines | how it was read |", "|---|---|---|---|"]
    for lang, st in intel["languages"].items():
        if st["files"]:
            lines.append(f"| {lang} | {st['files']} | {st['lines']} | {st['method']} |")
    lines += ["", "## Frameworks", "", "| layer | framework | evidence |", "|---|---|---|"]
    for f in intel["frameworks"]:
        ev = f["evidence"][0]
        lines.append(f"| {f['layer']} | {f['name']} | {ev['path']}{':' + str(ev['line']) if ev['line'] else ''} "
                     f"({ev['via']}) |")
    lines += ["", "## Architecture (inferred)", ""]
    for p in intel["architecture"]["patterns"]:
        lines.append(f"- **{p['name']}** ({p['confidence']}): {', '.join(p['evidence'][:4])}")
    if not intel["architecture"]["patterns"]:
        lines.append("- no pattern recognised")
    lines += ["", "## Routes", "", "| method | path | handler | auth | where |", "|---|---|---|---|---|"]
    for r in intel["routes"][:200]:
        lines.append(f"| {r['method']} | `{r['path']}` | {r['handler']} | {r['auth']} | {r['path_file']}:{r['line']} |")
    if len(intel["routes"]) > 200:
        lines.append(f"| ... | {len(intel['routes']) - 200} more | | | |")
    lines += ["", "## Entities", ""]
    for e in intel["entities"][:100]:
        pk = ", ".join(f["name"] for f in e["fields"] if f.get("primary_key")) or "-"
        lines.append(f"- **{e['name']}** ({e['kind']}, {e['path']}:{e['line']}): {len(e['fields'])} fields, key {pk}")
    lines += ["", "## External services and configuration", ""]
    for s in intel["external_services"]:
        ev = s["evidence"][0]
        lines.append(f"- {s['service']}: {ev['path']}:{ev['line']} ({ev['via']})")
    if intel["env_vars"]:
        lines.append("- env vars: " + ", ".join(e["name"] for e in intel["env_vars"][:60]))
    lines += ["", "## Authentication", ""]
    for m in intel["auth"]["mechanisms"]:
        ev = m["evidence"][0]
        lines.append(f"- {m['kind']}: {ev['path']}:{ev['line']} ({ev['via']})")
    lines += ["", "## Duplicates", ""]
    for d in intel["duplicates"][:40]:
        where = "; ".join(f"{i['path']}:{i['line']}" + (f" {i.get('symbol')}" if i.get("symbol") else "")
                          for i in d["items"][:4])
        lines.append(f"- {d['kind']}" + (f" ({d['similarity']})" if "similarity" in d else "") + f": {where}")
    if not intel["duplicates"]:
        lines.append("- none found")
    drift = intel["documentation"]["drift"]
    lines += ["", "## Documentation vs code", ""]
    if not intel["documentation"]["documents"]:
        lines.append("- no OpenAPI file or README endpoint list found")
    for d in drift[:60]:
        loc = d["doc"] or d["code"]
        lines.append(f"- {d['kind']}: {d['method']} `{d['path']}` ({loc['path']}:{loc['line']})")
    cov = intel["coverage"]
    lines += ["", "## Coverage", "",
              f"- unreadable: {len(cov['errors'])}; limits hit: {len(cov['limits_hit'])}; parse failures: "
              f"{len(cov['parse_failures'])}"]
    if cov["unsupported_languages"]:
        lines.append("- not analysed (no extractor): " + ", ".join(f"{k} ({v} files)" for k, v in
                                                                    cov["unsupported_languages"].items()))
    lines.append("- JS/TS, Go and Java/Kotlin facts are lexical (tokens and patterns), not parsed; Python is "
                 "parsed with ast; SQL with a DDL parser.")
    return "\n".join(lines) + "\n"


def compare_markdown(c):
    lines = ["# Cross-repository comparison", "", "Apps: " + ", ".join(c["apps"]), "", "## Frameworks per layer", ""]
    for layer, fws in c["frameworks"].items():
        lines.append(f"- {layer}: " + "; ".join(f"{name} ({', '.join(sorted({x['app'] for x in v}))})"
                                               for name, v in fws.items()))
    lines += ["", "## Architecture differences", ""]
    for d in c["architecture_differences"]:
        lines.append(f"- {d['aspect']}: " + "; ".join(f"{a}={v}" for a, v in d["values"].items()))
    if not c["architecture_differences"]:
        lines.append("- none found")
    lines += ["", "## Endpoints in more than one source", ""]
    for e in c["shared_endpoints"]:
        lines.append(f"- {e['method']} `{e['path']}` in {', '.join(e['apps'])}" +
                     (" (cross-language)" if e["cross_language"] else "") +
                     (": " + "; ".join(e["differences"]) if e["differences"] else ""))
    lines += ["", "## Entities in more than one source", ""]
    for e in c["shared_entities"]:
        lines.append(f"- {e['entity']} in {', '.join(e['apps'])}: " +
                     ("; ".join(f"{d['kind']} {d.get('field', '')} ({d['detail']})" for d in e["differences"])
                      or "no field-level differences found"))
    lines += ["", "## Collisions", ""]
    for e in c["env_collisions"]:
        lines.append(f"- env var {e['name']}: " + ", ".join(sorted({x['app'] for x in e['locations']})))
    for p in c["port_collisions"]:
        lines.append(f"- port {p['port']}: " + ", ".join(sorted({x['app'] for x in p['locations']})))
    lines += ["", "## Duplicated functionality across sources", ""]
    for d in c["duplicates"][:40]:
        lines.append(f"- {d['kind']} ({d['similarity']}): " + "; ".join(
            f"{i.get('app')}:{i['path']}:{i['line']} {i['symbol']}" for i in d["items"]))
    if not c["duplicates"]:
        lines.append("- none found")
    return "\n".join(lines) + "\n"


def _write(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        if isinstance(data, str):
            f.write(data)
        else:
            json.dump(data, f, indent=1, sort_keys=False)
            f.write("\n")
    os.replace(tmp, path)


def load_intel(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Repository intelligence for Feature Mixer.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scan")
    p.add_argument("source")
    p.add_argument("--out", required=True)
    p.add_argument("--md")
    p.add_argument("--cache")
    p.add_argument("--app")
    p.add_argument("--max-files", type=int, default=200000)
    p.add_argument("--max-file-mb", type=float, default=5)
    p.add_argument("--max-depth", type=int, default=64)
    c = sub.add_parser("compare")
    c.add_argument("intel", nargs="+", metavar="APP=INTEL_JSON")
    c.add_argument("--out", required=True)
    c.add_argument("--md")
    args = parser.parse_args(argv)
    if args.cmd == "scan":
        if not os.path.isdir(args.source):
            print(f"error: not a folder: {args.source!r}")
            return 2
        intel = scan(args.source, args.app, args.cache, args.max_files, args.max_file_mb, args.max_depth)
        _write(args.out, intel)
        if args.md:
            _write(args.md, to_markdown(intel))
        t = intel["totals"]
        cache = intel.get("cache") or {}
        print(f"{t['files']} files, {t['symbols']} symbols, {t['routes']} routes, {t['entities']} entities, "
              f"{len(intel['frameworks'])} frameworks -> {args.out}" +
              (f" (cache: {cache['hits']} reused, {cache['misses']} parsed)" if cache else ""))
        cov = intel["coverage"]
        if not cov["complete"]:
            print(f"NOT complete: {len(cov['errors'])} unreadable, {len(cov['limits_hit'])} limit(s), "
                  f"{len(cov['parse_failures'])} parse failure(s)")
            return 1
        return 0
    intels = {}
    for item in args.intel:
        if "=" not in item:
            print(f"error: expected APP=PATH, got {item!r}")
            return 2
        a, path = item.split("=", 1)
        try:
            intels[a] = load_intel(path)
        except (OSError, ValueError) as e:
            print(f"error: cannot read {path}: {e}")
            return 2
    res = compare(intels)
    _write(args.out, res)
    if args.md:
        _write(args.md, compare_markdown(res))
    print(f"{len(res['shared_endpoints'])} shared endpoint(s), {len(res['shared_entities'])} shared entit(ies), "
          f"{len(res['duplicates'])} cross-source duplicate(s), {len(res['architecture_differences'])} architecture "
          f"difference(s) -> {args.out}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main())

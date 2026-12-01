#!/usr/bin/env python3
"""Check code_intel.py against real open-source repositories with known answers.

    git clone https://github.com/pallets/flask && git -C flask checkout 49943b5a94413a530761350f04e896f76e8d620e
    ... (the other repositories and commits are listed in REPOS below)
    python3 benchmarks/engine/realworld.py --repos /path/to/clones [--out RESULTS-realworld.json]

Needs the repositories cloned locally (nothing is downloaded here). Repositories that are missing are
reported as skipped, never as passed. Ground truth:

  flaskr, fsft, express-auth, express-route-separation
            written by reading the code (routes, methods, prefixes, which routes require auth, tables)
            during 3.0 development. These repositories were ALSO used to find and fix defects, so their
            scores are not a held-out measurement.
  microblog, node-realworld
            held out: not looked at until the extractor was finished. Their reference is computed here by a
            different method (plain text scan of decorators / router calls, written for these repos), not by
            the tool. The first measurement, before any fix, is recorded in HELD_OUT_FIRST_RUN.

Route matching is by method and normalised path (parameters as {}). Auth is compared on matched routes:
"required" versus anything else ("optional", "none-detected", "in-handler-check").
"""

import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(HERE)), "feature-mixer", "scripts")
sys.path.insert(0, SCRIPTS)
import code_intel  # noqa: E402

REPOS = {
    "flask": ("https://github.com/pallets/flask", "49943b5a94413a530761350f04e896f76e8d620e"),
    "express": ("https://github.com/expressjs/express", "43fca52d28a422c8be48fd489cbd4f2d6152bab6"),
    "full-stack-fastapi-template": ("https://github.com/fastapi/full-stack-fastapi-template",
                                    "aabb90126964a164e02aff39e7c385bb0598236d"),
    "microblog": ("https://github.com/miguelgrinberg/microblog", "a975ef64864354867c88e0ed3a17ba7d17dca752"),
    "node-express-realworld-example-app": ("https://github.com/gothinkster/node-express-realworld-example-app",
                                           "30b68e1e881462b2f4164ea09ab4c4f5699c7b0b"),
    # round 2 (held out): five RealWorld implementations scored against the RealWorld OpenAPI spec
    "realworld": ("https://github.com/gothinkster/realworld", "25588846c314b15a5e427ffe816e6b4af7be68c7"),
    "django-realworld-example-app": ("https://github.com/gothinkster/django-realworld-example-app",
                                     "29c9d42831fa0cfc5a4aa7561f674396eacf20a2"),
    "golang-gin-realworld-example-app": ("https://github.com/gothinkster/golang-gin-realworld-example-app",
                                         "a41289b2a4951e7cc09066f86742a27f85121c9b"),
    "spring-boot-realworld-example-app": ("https://github.com/gothinkster/spring-boot-realworld-example-app",
                                          "ee17e31aafe733d98c4853c8b9a74d7f2f6c924a"),
    "nestjs-realworld-example-app": ("https://github.com/lujakob/nestjs-realworld-example-app",
                                     "c1c2cc4e448b279ff083272df1ac50d20c3304fa"),
    "fastapi-realworld-example-app": ("https://github.com/nsidnev/fastapi-realworld-example-app",
                                      "029eb7781c60d5f563ee8990a0cbfb79b244538c"),
}

# The 19 endpoints of realworld/specs/api/openapi.yml, read with PyYAML (not the tool's parser) at the commit
# above; True = the spec requires auth (operations whose security allows {} are optional, i.e. False).
SPEC = [("DELETE", "/api/articles/{}", True), ("DELETE", "/api/articles/{}/comments/{}", True),
        ("DELETE", "/api/articles/{}/favorite", True), ("DELETE", "/api/profiles/{}/follow", True),
        ("GET", "/api/articles", False), ("GET", "/api/articles/feed", True), ("GET", "/api/articles/{}", False),
        ("GET", "/api/articles/{}/comments", False), ("GET", "/api/profiles/{}", False), ("GET", "/api/tags", False),
        ("GET", "/api/user", True), ("POST", "/api/articles", True), ("POST", "/api/articles/{}/comments", True),
        ("POST", "/api/articles/{}/favorite", True), ("POST", "/api/profiles/{}/follow", True),
        ("POST", "/api/users", False), ("POST", "/api/users/login", False), ("PUT", "/api/articles/{}", True),
        ("PUT", "/api/user", True)]
SPEC_NO_API = [(m, p[4:], a) for m, p, a in SPEC]

R = lambda m, p, auth=False: (m, p, auth)  # noqa: E731
GROUND_TRUTH = {
    "flaskr": {"path": "flask/examples/tutorial", "held_out": False, "routes": [
        R("GET", "/hello"), R("GET", "/"), R("GET", "/"), R("GET", "/auth/register"), R("POST", "/auth/register"),
        R("GET", "/auth/login"), R("POST", "/auth/login"), R("GET", "/auth/logout"),
        R("GET", "/create", True), R("POST", "/create", True), R("GET", "/{}/update", True),
        R("POST", "/{}/update", True), R("POST", "/{}/delete", True)],
        "tables": {"user": "integer", "post": "integer"}},
    "fsft": {"path": "full-stack-fastapi-template", "held_out": False, "routes": [
        R("GET", "/api/v1/items", True), R("POST", "/api/v1/items", True), R("GET", "/api/v1/items/{}", True),
        R("PUT", "/api/v1/items/{}", True), R("DELETE", "/api/v1/items/{}", True), R("POST", "/api/v1/login/access-token"),
        R("POST", "/api/v1/login/test-token", True), R("POST", "/api/v1/password-recovery/{}"), R("POST", "/api/v1/reset-password"),
        R("POST", "/api/v1/password-recovery-html-content/{}", True), R("POST", "/api/v1/private/users"),
        R("GET", "/api/v1/users", True), R("POST", "/api/v1/users", True), R("GET", "/api/v1/users/me", True),
        R("PATCH", "/api/v1/users/me", True), R("DELETE", "/api/v1/users/me", True), R("PATCH", "/api/v1/users/me/password", True),
        R("POST", "/api/v1/users/signup"), R("GET", "/api/v1/users/{}", True), R("PATCH", "/api/v1/users/{}", True),
        R("DELETE", "/api/v1/users/{}", True), R("POST", "/api/v1/utils/test-email", True), R("GET", "/api/v1/utils/health-check")],
        "tables": {"user": "uuid", "item": "uuid"}, "unresolved_prefix": "settings.API_V1_STR = '/api/v1' by default"},
    "express-auth": {"path": "express/examples/auth", "held_out": False, "routes": [
        R("GET", "/"), R("GET", "/restricted", True), R("GET", "/logout"), R("GET", "/login"), R("POST", "/login")]},
    "express-route-separation": {"path": "express/examples/route-separation", "held_out": False, "routes": [
        R("GET", "/"), R("GET", "/users"), R("ANY", "/user/{}{}"), R("GET", "/user/{}"), R("GET", "/user/{}/view"),
        R("GET", "/user/{}/edit"), R("PUT", "/user/{}/edit"), R("GET", "/posts")]},
    "microblog": {"path": "microblog", "held_out": True, "reference": "text-scan"},
    "rw-django": {"path": "django-realworld-example-app", "held_out": True, "reference": "openapi-spec",
                  "routes": [r for r in SPEC if r[:2] != ("DELETE", "/api/articles/{}")],
                  "extra_in_code": [("ANY", "/admin", False, "conduit/urls.py:20 Django admin"),
                                    ("PATCH", "/api/user", True, "RetrieveUpdateAPIView serves PATCH")],
                  "note": "ArticleViewSet has no destroy action: DELETE /api/articles/{slug} is not implemented",
                  # columns: from grep of conduit/apps/*/models.py, with Django's documented conventions applied by
                  # hand (implicit id, <field>_id for ForeignKey/OneToOne, ManyToMany is a join table, table
                  # <app label>_<model>, AbstractBaseUser adds password/last_login, PermissionsMixin is_superuser)
                  "columns_reference": "grep of models.py + Django naming conventions (hand-applied, 3.2)",
                  "columns_before_fix": "3.1 extractor on the same reference: 0/35 columns, 0/5 tables (found only the "
                                        "abstract TimestampedModel; models with a base class in another file missed)",
                  "columns": {
                      "articles_article": ["id", "slug", "title", "description", "body", "author_id", "created_at",
                                           "updated_at"],
                      "articles_comment": ["id", "body", "article_id", "author_id", "created_at", "updated_at"],
                      "articles_tag": ["id", "tag", "slug", "created_at", "updated_at"],
                      "authentication_user": ["id", "username", "email", "is_active", "is_staff", "password",
                                              "last_login", "is_superuser", "created_at", "updated_at"],
                      "profiles_profile": ["id", "user_id", "bio", "image", "created_at", "updated_at"]}},
    "rw-gin": {"path": "golang-gin-realworld-example-app", "held_out": True, "reference": "openapi-spec",
               "routes": SPEC, "extra_in_code": [("GET", "/api/ping", False, "hello.go testAuth group")],
               # columns: from grep of */models.go, with GORM's documented conventions applied by hand (gorm.Model
               # = id, created_at, updated_at, deleted_at; snake_case columns unless column:; struct and slice
               # fields are associations, not columns; table = snake_case plural of the struct name)
               "columns_reference": "grep of models.go + GORM naming conventions (hand-applied, 3.2)",
               "columns_before_fix": "3.1 extractor on the same reference: 0/44 columns, 0/7 tables (structs found but "
                                     "no table names, Go field names, gorm.Model and associations read as columns)",
               "columns": {
                   "article_models": ["id", "created_at", "updated_at", "deleted_at", "slug", "title", "description",
                                      "body", "author_id"],
                   "article_user_models": ["id", "created_at", "updated_at", "deleted_at", "user_model_id"],
                   "favorite_models": ["id", "created_at", "updated_at", "deleted_at", "favorite_id",
                                       "favorite_by_id"],
                   "tag_models": ["id", "created_at", "updated_at", "deleted_at", "tag"],
                   "comment_models": ["id", "created_at", "updated_at", "deleted_at", "article_id", "author_id",
                                      "body"],
                   "user_models": ["id", "username", "email", "bio", "image", "password"],
                   "follow_models": ["id", "created_at", "updated_at", "deleted_at", "following_id",
                                     "followed_by_id"]}},
    "rw-spring": {"path": "spring-boot-realworld-example-app", "held_out": True, "reference": "openapi-spec",
                  "routes": SPEC_NO_API, "note": "serves the API without the /api prefix (no context path is set)"},
    "rw-nestjs": {"path": "nestjs-realworld-example-app", "held_out": True, "reference": "openapi-spec",
                  "routes": SPEC, "extra_in_code": [("DELETE", "/api/users/{}", False, "user.controller.ts:37"),
                                                    ("GET", "/api", False, "app.controller.ts:5")]},
    "rw-fastapi": {"path": "fastapi-realworld-example-app", "held_out": True, "reference": "openapi-spec",
                   "routes": SPEC, "unresolved_prefix": "settings.api_prefix = '/api' by default"},
    "node-realworld": {"path": "node-express-realworld-example-app", "held_out": True, "reference": "text-scan"},
}
HELD_OUT_FIRST_RUN = {
    "rw-django": {"reference_routes": 18, "exact_path_tp": 0, "ignoring_prefix_tp": 0,
                  "cause": "regex url() patterns, class-based views (method unknown), DRF router ViewSets"},
    "rw-gin": {"reference_routes": 19, "exact_path_tp": 0, "ignoring_prefix_tp": 0,
               "cause": "groups passed into registration functions; ':=' not a token; empty paths dropped"},
    "rw-spring": {"reference_routes": 19, "exact_path_tp": 16, "ignoring_prefix_tp": 16, "auth_on_matched": "6/16",
                  "cause": "methods returning generic types missed; Spring Security rules not read"},
    "rw-nestjs": {"reference_routes": 19, "exact_path_tp": 0, "ignoring_prefix_tp": 19, "auth_on_matched": "7/19",
                  "cause": "setGlobalPrefix and consumer.apply(...).forRoutes(...) not read"},
    "rw-fastapi": {"reference_routes": 19, "exact_path_tp": 0, "ignoring_prefix_tp": 19, "auth_on_matched": "17/19",
                   "cause": "prefix from a settings default (flagged unresolved); Depends(...(required=False)) read as "
                            "required"},
    "microblog": {"reference_routes": 35, "found_any_path": 35, "exact_path_tp": 18, "auth_correct_on_matched": "18/18",
                  "cause": "blueprints imported under aliases and defined in another file: /auth and /api prefixes "
                           "were not applied"},
    "node-realworld": {"reference_routes": 19, "found_any_path": 19, "exact_path_tp": 0,
                       "auth_correct_on_matched": "n/a (no exact matches)",
                       "cause": "routers mounted through chained Router().use(...) without a path: the /api prefix "
                                "was not applied; auth.optional would also have been read as required"},
}


def norm(p):
    return code_intel.norm_route(p)


def text_scan_reference(name, root):
    out = []
    if name == "microblog":
        for dp, _, fn in os.walk(os.path.join(root, "app")):
            for f in fn:
                if not f.endswith(".py"):
                    continue
                p = os.path.join(dp, f)
                pkg = os.path.relpath(p, os.path.join(root, "app")).split(os.sep)[0]
                prefix = {"auth": "/auth", "api": "/api"}.get(pkg, "")
                lines = open(p, encoding="utf-8").read().split("\n")
                for i, line in enumerate(lines):
                    m = re.match(r"\s*@bp\.route\('([^']*)'(?:,\s*methods=\[([^\]]*)\])?\)", line)
                    if m:
                        block = " ".join(lines[i:i + 4])
                        for meth in re.findall(r"'(\w+)'", m.group(2) or "'GET'"):
                            out.append((meth, prefix + m.group(1), "login_required" in block))
    elif name == "node-realworld":
        base = os.path.join(root, "src", "app", "routes")
        for f in ("auth/auth.controller.ts", "profile/profile.controller.ts", "article/article.controller.ts",
                  "tag/tag.controller.ts"):
            s = open(os.path.join(base, f), encoding="utf-8").read()
            for m in re.finditer(r"router\.(get|post|put|delete)\(\s*'([^']+)',\s*(auth\.\w+)?", s):
                out.append((m.group(1).upper(), "/api" + m.group(2), m.group(3) == "auth.required"))
        main = open(os.path.join(root, "src", "main.ts"), encoding="utf-8").read()
        for m in re.finditer(r"\bapp\.(get|post|put|delete)\(\s*'([^']+)'", main):
            out.append((m.group(1).upper(), m.group(2), False))
    return out


def head_of(path):
    try:
        return subprocess.run(["git", "-C", path, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    except OSError:
        return None


def evaluate(name, spec, repos):
    root = os.path.join(repos, spec["path"])
    if not os.path.isdir(root):
        return {"name": name, "status": "skipped", "reason": f"{root} not found"}
    top = spec["path"].split("/")[0]
    want_commit = REPOS.get(top, (None, None))[1]
    have_commit = head_of(os.path.join(repos, top))
    intel = code_intel.scan(root, name)
    ref = list(spec.get("routes") or text_scan_reference(name, root))
    ref += [x[:3] for x in spec.get("extra_in_code", [])]  # real routes beyond the spec, each checked in the code
    want = {}
    for m, p, a in ref:
        want.setdefault((m, norm(p)), a)
    got = {}
    for r in intel["routes"]:
        got.setdefault((r["method"], r["path_normalized"]), r)
    tp = set(want) & set(got)
    fn, fp = sorted(set(want) - set(got)), sorted(set(got) - set(want))
    auth_ok = sum(1 for k in tp if (got[k]["auth"] == "required") == bool(want[k]))
    auth_fp = sorted(k for k in tp if got[k]["auth"] == "required" and not want[k])
    auth_fn = sorted(k for k in tp if got[k]["auth"] != "required" and want[k])
    res = {"name": name, "held_out": spec["held_out"], "commit_expected": want_commit, "commit_found": have_commit,
           "commit_matches": want_commit == have_commit, "reference": spec.get("reference", "hand-written"),
           "routes": {"reference": len(want), "found": len(got), "tp": len(tp), "fn": len(fn), "fp": len(fp),
                      "missed": [" ".join(k) for k in fn][:10], "extra": [" ".join(k) for k in fp][:10]},
           "auth": {"compared": len(tp), "correct": auth_ok, "false_required": [" ".join(k) for k in auth_fp],
                    "missed_required": [" ".join(k) for k in auth_fn]}}
    if spec.get("tables"):
        tables = {(e.get("table") or e["name"]).lower(): next((f["type"] for f in e["fields"] if f.get("primary_key")),
                                                              None) for e in intel["entities"] if e.get("persistent")}
        res["tables"] = {t: {"expected_key": k, "found_key": tables.get(t)} for t, k in spec["tables"].items()}
        res["tables_ok"] = all(tables.get(t) == k for t, k in spec["tables"].items())
    if spec.get("columns"):
        got_cols = {}
        for e in intel["entities"]:
            if e.get("persistent") and e.get("table"):
                got_cols[e["table"]] = sorted((f.get("column") or f["name"]) for f in e["fields"]
                                              if not f.get("relation") and f.get("type") != "many-to-many")
        want_t, got_t = set(spec["columns"]), set(got_cols)
        col_tp = col_fn = col_fp = 0
        diffs = {}
        for t in want_t | got_t:
            w, g = set(spec["columns"].get(t, [])), set(got_cols.get(t, []))
            col_tp += len(w & g)
            col_fn += len(w - g)
            col_fp += len(g - w)
            if w != g:
                diffs[t] = {"missed": sorted(w - g), "extra": sorted(g - w)}
        res["columns"] = {"reference": spec.get("columns_reference"), "before_fix": spec.get("columns_before_fix"),
                          "not_held_out": "the extractor was fixed on these repos before this reference was scored",
                          "tables_expected": len(want_t),
                          "tables_found": len(want_t & got_t), "extra_tables": sorted(got_t - want_t),
                          "tp": col_tp, "fn": col_fn, "fp": col_fp, "diffs": diffs}
        res["tables_ok"] = res.get("tables_ok", True) and not diffs
    if spec.get("unresolved_prefix"):
        flagged = sum(1 for r in intel["routes"] if any(spec["unresolved_prefix"] in x for x in
                                                         (r.get("unresolved_prefix") or [])))
        res["unresolved_prefix_flagged"] = f"{flagged}/{len(intel['routes'])}"
    if name in HELD_OUT_FIRST_RUN:
        res["first_run_before_fixes"] = HELD_OUT_FIRST_RUN[name]
    if spec.get("note"):
        res["note"] = spec["note"]
    res["status"] = "pass" if not fn and not fp and not auth_fp and not auth_fn and res.get("tables_ok", True) \
        else "fail"
    return res


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--repos", required=True)
    p.add_argument("--out", default=os.path.join(HERE, "RESULTS-realworld.json"))
    args = p.parse_args(argv)
    results = [evaluate(n, s, args.repos) for n, s in GROUND_TRUTH.items()]
    done = [r for r in results if r["status"] != "skipped"]
    tot = {k: sum(r["routes"][k] for r in done) for k in ("reference", "tp", "fn", "fp")}
    auth = (sum(r["auth"]["correct"] for r in done), sum(r["auth"]["compared"] for r in done))
    held = [r for r in done if r["held_out"]]
    summary = {"repositories": len(results), "evaluated": len(done), "passed": sum(r["status"] == "pass" for r in done),
               "routes": tot, "route_precision": round(tot["tp"] / (tot["tp"] + tot["fp"]), 3) if tot["tp"] else None,
               "route_recall": round(tot["tp"] / (tot["tp"] + tot["fn"]), 3) if tot["tp"] else None,
               "auth_accuracy": f"{auth[0]}/{auth[1]}",
               "held_out_first_run_exact_route_recall": f"{sum(v['exact_path_tp'] for v in HELD_OUT_FIRST_RUN.values())}"
                                                         f"/{sum(v['reference_routes'] for v in HELD_OUT_FIRST_RUN.values())}",
               "unresolved_or_default_prefix_flagged": {r["name"]: r.get("unresolved_prefix_flagged") for r in done
                                                        if r.get("unresolved_prefix_flagged")},
               "columns": {r["name"]: f"{r['columns']['tp']}/{r['columns']['tp'] + r['columns']['fn']} columns, "
                                      f"fp {r['columns']['fp']}, tables {r['columns']['tables_found']}/"
                                      f"{r['columns']['tables_expected']}" for r in done if r.get("columns")},
               "held_out_now": {r["name"]: f"{r['routes']['tp']}/{r['routes']['reference']} routes, auth "
                                           f"{r['auth']['correct']}/{r['auth']['compared']}" for r in held}}
    with open(args.out, "w") as f:
        json.dump({"summary": summary, "results": results}, f, indent=1)
        f.write("\n")
    for r in results:
        if r["status"] == "skipped":
            print(f"SKIP {r['name']}: {r['reason']}")
            continue
        print(f"{r['status'].upper():4} {r['name']}{' (held out)' if r['held_out'] else ''}: routes "
              f"{r['routes']['tp']}/{r['routes']['reference']} (fp {r['routes']['fp']}), auth {r['auth']['correct']}/"
              f"{r['auth']['compared']}" + ("" if r["commit_matches"] else " [commit differs]") +
              (f" missed {r['routes']['missed'][:3]} extra {r['routes']['extra'][:3]}" if r["status"] == "fail" else "")
              + (f" authFP {r['auth']['false_required'][:3]} authFN {r['auth']['missed_required'][:3]}"
                 if r["auth"]["false_required"] or r["auth"]["missed_required"] else "")
              + (f", columns {r['columns']['tp']}/{r['columns']['tp'] + r['columns']['fn']} (fp {r['columns']['fp']})"
                 + (f" diffs {r['columns']['diffs']}" if r["columns"]["diffs"] else "") if r.get("columns") else ""))
    print(json.dumps(summary))
    return 0 if summary["passed"] == summary["evaluated"] else 1


if __name__ == "__main__":
    sys.exit(main())

"""Writes source.json + report.md for both sources from one definition (the e2e operator's recon write-up)."""
import json, os, sys
MIXER = sys.argv[1]
TODAY = "2026-11-10"

def ev(i, sid, loc, summary, basis="observed"):
    return {"id": f"{sid}-E{i:02d}", "source": f"{sid}-R01", "basis": basis, "locator": loc, "summary": summary}

def feat(i, sid, name, desc, evs, behaviour, logic, data, conf="high", depends=None):
    f = {"id": f"{sid}-F{i:02d}", "name": name, "description": desc, "evidence": evs, "basis": "observed",
         "confidence": conf, "observed_behaviour": behaviour, "business_logic": logic, "data": [data]}
    if depends:
        f["depends_on"] = depends
    return f

A = {"app": {"id": "A", "name": "Flaskr"}, "coverage": "complete", "size": "S",
     "sources_used": [{"ref": "A-R01", "kind": "local-directory", "location": "sources/flaskr", "accessed": TODAY,
                       "notes": "pallets/flask examples/tutorial, BSD-3-Clause (LICENSE.txt)"}],
     "evidence": [
        ev(1, "A", "sources/flaskr/flaskr/schema.sql:7", "user table: integer id, unique username, password hash"),
        ev(2, "A", "sources/flaskr/flaskr/schema.sql:13", "post table: integer id, author_id -> user.id, created (default now), title, body"),
        ev(3, "A", "sources/flaskr/flaskr/auth.py:46", "register: username and password required, password hashed with werkzeug generate_password_hash, duplicate username refused"),
        ev(4, "A", "sources/flaskr/flaskr/auth.py:84", "login: check_password_hash; on success session['user_id'] is set"),
        ev(5, "A", "sources/flaskr/flaskr/auth.py:19", "login_required redirects anonymous users to auth.login"),
        ev(6, "A", "sources/flaskr/flaskr/blog.py:16", "index lists every post, newest first, with the author's username; no login needed"),
        ev(7, "A", "sources/flaskr/flaskr/blog.py:60", "create post: login required, title required"),
        ev(8, "A", "sources/flaskr/flaskr/blog.py:28", "get_post: 404 when the post does not exist, 403 when the current user is not the author"),
        ev(9, "A", "sources/flaskr/flaskr/blog.py:86", "update post: login required, author only, title required"),
        ev(10, "A", "sources/flaskr/flaskr/blog.py:113", "delete post: POST only, login required, author only"),
        ev(11, "A", "sources/flaskr/flaskr/auth.py:112", "logout clears the session"),
        ev(12, "A", "mixer/sources/A-flaskr/security-audit.json", "security_audit.py confirmed: literal SECRET_KEY 'dev' at flaskr/__init__.py:11 (overridden by config.py when present)")],
     "stack": {"backend": ["Python 3", "Flask 3"], "database": ["SQLite (sqlite3)"], "basis": "observed"},
     "architecture": {"backend": "Flask app factory with two blueprints (auth, blog), server-rendered Jinja templates",
                      "evidence": ["A-E05", "A-E06"], "basis": "observed"},
     "features": [
        feat(1, "A", "Register an account", "Create an account with a username and password.", ["A-E01", "A-E03"],
             "POST /auth/register with username and password; redirects to the login page; a taken username shows an error.",
             "Both fields required; usernames unique; password stored as a werkzeug hash.", "user(username, password)"),
        feat(2, "A", "Log in and log out", "Sign in with username and password; sign out.", ["A-E04", "A-E05", "A-E11"],
             "POST /auth/login sets session['user_id']; GET /auth/logout clears the session; protected pages redirect to /auth/login.",
             "Wrong username or password shows 'Incorrect username.' / 'Incorrect password.'", "user", depends=["A-F01"]),
        feat(3, "A", "Read all posts", "Everyone sees every post, newest first.", ["A-E06"],
             "GET / renders all posts with title, body, author and date.", "No pagination; no login needed.", "post join user"),
        feat(4, "A", "Write a post", "Signed-in users publish a post with a title and body.", ["A-E07"],
             "GET/POST /create; title required.", "Author is the current user.", "post(title, body, author_id)", depends=["A-F02"]),
        feat(5, "A", "Edit own post", "The author can change a post's title and body.", ["A-E08", "A-E09"],
             "GET/POST /<id>/update; someone else's post answers 403, a missing one 404.", "Author only; title required.",
             "post", depends=["A-F04"]),
        feat(6, "A", "Delete own post", "The author can delete a post.", ["A-E08", "A-E10"],
             "POST /<id>/delete; redirects to the index.", "Author only; no confirmation step on the server.", "post",
             depends=["A-F04"])],
     "entities": [{"name": "user", "fields": ["id", "username", "password"], "evidence": ["A-E01"], "basis": "observed"},
                  {"name": "post", "fields": ["id", "author_id", "created", "title", "body"], "evidence": ["A-E02"], "basis": "observed"}],
     "auth": {"mechanism": "server-side Flask session cookie, username + password", "evidence": ["A-E04", "A-E05"], "basis": "observed"},
     "unknowns": ["No password rules beyond 'required'", "No account deletion or password change"],
     "coverage_detail": {"index": "index.json", "modules_analysed": ["(root)", "flaskr"], "files_read": 6,
                         "modules_skipped": [{"module": "tests", "reason": "the source's own tests; not run, not needed for the slice"}]}}

B = {"app": {"id": "B", "name": "Microblog"}, "coverage": "partial", "size": "L",
     "sources_used": [{"ref": "B-R01", "kind": "local-directory", "location": "sources/microblog", "accessed": TODAY,
                       "notes": "miguelgrinberg/microblog at a975ef6, MIT (LICENSE); slice: following and the followed feed"}],
     "evidence": [
        ev(1, "B", "sources/microblog/app/models.py:88", "followers association table: (follower_id, followed_id), both -> user.id, composite primary key"),
        ev(2, "B", "sources/microblog/app/models.py:98", "User model: id, username, email, password_hash, about_me, last_seen, message and token fields"),
        ev(3, "B", "sources/microblog/app/models.py:142", "follow() adds only when not already following; unfollow() removes only when following"),
        ev(4, "B", "sources/microblog/app/models.py:163", "following_posts(): posts by followed users and by the user themself, newest first"),
        ev(5, "B", "sources/microblog/app/main/routes.py:114", "POST /follow/<username>: login required; unknown user -> flash + redirect to index; following yourself refused"),
        ev(6, "B", "sources/microblog/app/main/routes.py:135", "POST /unfollow/<username>: same checks as follow"),
        ev(7, "B", "sources/microblog/app/main/routes.py:25", "GET/POST / and /index: login required; shows following_posts(); POST writes a post"),
        ev(8, "B", "sources/microblog/app/main/routes.py:71", "GET /user/<username>: profile with the user's posts and follow / unfollow form"),
        ev(9, "B", "sources/microblog/app/models.py:155", "followers_count() and following_count()"),
        ev(10, "B", "sources/microblog/app/main/routes.py:54", "GET /explore: every post, login required"),
        ev(11, "B", "mixer/sources/B-microblog/security-audit.json", "security_audit.py confirmed: SECRET_KEY falls back to a literal at config.py:9; potential: shell command with a CLI argument at app/cli.py:20"),
        ev(12, "B", "mixer/sources/B-microblog/intel.json", "out of the slice (seen, not studied): private messages, notifications, full-text search (Elasticsearch), translation, REST API with tokens, password reset by email, background export (RQ)")],
     "stack": {"backend": ["Python 3", "Flask 3", "Flask-SQLAlchemy 3", "Flask-Login", "Flask-WTF"],
               "database": ["SQLAlchemy (SQLite or PostgreSQL)"], "basis": "observed"},
     "architecture": {"backend": "Flask app factory, blueprints (main, auth, api, errors), SQLAlchemy models, Jinja templates",
                      "evidence": ["B-E02", "B-E07"], "basis": "observed"},
     "features": [
        feat(1, "B", "Follow a user", "Follow another member to see their posts in your feed.", ["B-E01", "B-E03", "B-E05"],
             "POST /follow/<username> from the profile page; flash 'You are following X!'.",
             "Cannot follow yourself; following twice has no effect; unknown username refused.", "followers(follower_id, followed_id)"),
        feat(2, "B", "Unfollow a user", "Stop following a member.", ["B-E01", "B-E03", "B-E06"],
             "POST /unfollow/<username>.", "Unfollowing someone you do not follow has no effect.", "followers", depends=["B-F01"]),
        feat(3, "B", "Feed of followed posts", "The home page shows posts by people you follow and your own.", ["B-E04", "B-E07"],
             "GET / when signed in.", "Own posts included; newest first; paginated.", "post join followers", depends=["B-F01"]),
        feat(4, "B", "Follower and following counts", "Profiles show how many follow the user and how many they follow.", ["B-E08", "B-E09"],
             "GET /user/<username>.", "Counts from the followers table.", "followers", depends=["B-F01"]),
        feat(5, "B", "Explore all posts", "Signed-in users can browse every post.", ["B-E10"],
             "GET /explore; login required (A shows all posts without login).", "Newest first; paginated.", "post")],
     "entities": [{"name": "followers", "fields": ["follower_id", "followed_id"], "evidence": ["B-E01"], "basis": "observed"},
                  {"name": "user", "fields": ["id", "username", "email", "password_hash", "about_me", "last_seen"], "evidence": ["B-E02"], "basis": "observed"}],
     "auth": {"mechanism": "Flask-Login session cookie (web); bearer tokens for the API (out of slice)", "evidence": ["B-E07"], "basis": "observed"},
     "unknowns": ["Features outside the slice were listed from intel.json, not studied (B-E12)"],
     "coverage_detail": {"index": "index.json", "modules_analysed": ["(root)", "app", "app/main", "app/auth"], "files_read": 6,
                         "modules_skipped": [{"module": "app/api", "reason": "REST API with tokens: outside the slice"},
                                             {"module": "app/errors", "reason": "error pages: not part of the slice"},
                                             {"module": "app/static", "reason": "static assets: rebuilt, not reused"},
                                             {"module": "app/templates", "reason": "templates: the unified app renders its own"},
                                             {"module": "app/translations", "reason": "translations: outside the slice"},
                                             {"module": "deployment", "reason": "deployment files: no deployment in this run"},
                                             {"module": "migrations", "reason": "Alembic history: the unified app has its own schema"}]}}

def md(r, access, licence):
    a = r["app"]
    out = [f"# {a['name']} ({a['id']}): reverse-engineering report", "",
           f"App id: {a['id']} · Access: {access} · Licence: {licence} · Code reuse: allowed",
           f"Coverage: {r['coverage']} · Size: {r['size']}", "", "## Summary", "",
           {"A": "Flaskr is Flask's tutorial blog: members register, log in, write posts and edit or delete their own; "
                 "everyone can read every post. Server-rendered, SQLite, two blueprints.",
            "B": "Microblog is a Twitter-like Flask app. In the studied slice members follow and unfollow each other and "
                 "the home page shows posts from people they follow. Much else exists outside the slice (B-E12)."}[a["id"]],
           "", "## Sources used", "", "| Ref | Kind | Location | Accessed | Notes |", "| --- | --- | --- | --- | --- |"]
    out += [f"| {s['ref']} | {s['kind']} | {s['location']} | {s['accessed']} | {s.get('notes', '')} |" for s in r["sources_used"]]
    out += ["", "## Evidence", "", "| Id | Source | Basis | Locator | What it shows |", "| --- | --- | --- | --- | --- |"]
    out += [f"| {e['id']} | {e['source']} | {e['basis']} | `{e['locator']}` | {e['summary']} |" for e in r["evidence"]]
    out += ["", "## Features", ""]
    for f in r["features"]:
        out += [f"### {f['id']} {f['name']}", "", f"- **Evidence:** {', '.join(f['evidence'])}", f"- **Description:** {f['description']}",
                f"- **Observed behaviour:** {f['observed_behaviour']}", f"- **Business logic:** {f['business_logic']}",
                f"- **Data requirements:** {f['data']}", f"- **Dependencies:** {', '.join(f.get('depends_on', [])) or 'none'}",
                f"- **Basis / confidence:** {f['basis']} / {f['confidence']}", ""]
    out += ["## Data model", ""] + [f"- `{e['name']}`: {', '.join(f['name'] + ' ' + f['type'] for f in e['fields'])} ({', '.join(e['evidence'])})" for e in r["entities"]]
    out += ["", "## Security notes", "", next(e["summary"] for e in r["evidence"] if "security_audit" in e["summary"]), "",
            "## Unknowns", ""] + [f"- {u}" for u in r["unknowns"]] + [""]
    return "\n".join(out)

def typed(r, slug):
    """Entity fields with their types and keys, from the code_intel.py output for the same tables."""
    intel = json.load(open(os.path.join(MIXER, "sources", slug, "intel.json")))
    by_table = {(e.get("table") or e["name"]).lower(): e for e in intel["entities"]}
    for ent in r["entities"]:
        src = by_table[ent["name"]]
        cols = {f["name"]: f for f in src["fields"]}
        ent["fields"] = [{"name": n, "type": cols[n]["type"], "nullable": bool(cols[n].get("nullable"))} for n in ent["fields"]]
        pk = [f for f in src["fields"] if f.get("primary_key")]
        if len(pk) == 1:
            ent["primary_key"] = {"name": pk[0]["name"], "type": pk[0]["type"]}


for r, slug, access, lic in ((A, "A-flaskr", "open-source", "BSD-3-Clause"), (B, "B-microblog", "open-source", "MIT")):
    d = os.path.join(MIXER, "sources", slug)
    typed(r, slug)
    json.dump(r, open(os.path.join(d, "source.json"), "w"), indent=1)
    open(os.path.join(d, "report.md"), "w").write(md(r, access, lic))
print("written")


SUMMARIES = {
 "A-flaskr": {
  "(root)": ("pyproject.toml, LICENSE.txt and README: a Flask >= 3 package named flaskr, BSD-3-Clause.", [("(stack only)", "pyproject.toml", "A-E01 context")]),
  "flaskr": ("The whole app: app factory (__init__.py), SQLite helpers (db.py, schema.sql), the auth blueprint (register, login, logout, login_required) and the blog blueprint (index, create, update, delete).",
             [("A-F01 Register", "flaskr/auth.py", "A-E03"), ("A-F02 Log in / out", "flaskr/auth.py", "A-E04, A-E05, A-E11"),
              ("A-F03..A-F06 Posts", "flaskr/blog.py", "A-E06..A-E10"), ("data model", "flaskr/schema.sql", "A-E01, A-E02")])},
 "B-microblog": {
  "(root)": ("microblog.py entry point, config.py (SECRET_KEY fallback, B-E11), requirements.txt (Flask 3, Flask-SQLAlchemy, Flask-Login, Flask-WTF...), Dockerfile, LICENSE (MIT).", [("(stack only)", "requirements.txt", "")]),
  "app": ("Application package: models.py holds User, Post, Message, Notification, Task and the followers table (B-E01, B-E02); follow/unfollow/following_posts live on User (B-E03, B-E04). cli.py, search.py, translate.py, tasks.py, email.py are outside the slice.",
          [("B-F01, B-F02 Follow / unfollow (model)", "app/models.py", "B-E01, B-E03"), ("B-F03 Feed query", "app/models.py", "B-E04"), ("B-F04 Counts", "app/models.py", "B-E09")]),
  "app/main": ("Main blueprint: index (feed + new post), explore, user profile, follow, unfollow, edit profile, messages, notifications, search, translate. Only the follow-related views were studied.",
               [("B-F01 Follow", "app/main/routes.py", "B-E05"), ("B-F02 Unfollow", "app/main/routes.py", "B-E06"), ("B-F03 Feed", "app/main/routes.py", "B-E07"), ("B-F05 Explore", "app/main/routes.py", "B-E10")]),
  "app/auth": ("Auth blueprint: login (Flask-Login, next-page check with urlsplit), logout, register, password reset by email. Read to compare with A's accounts.", [("accounts (compared with A-F01, A-F02)", "app/auth/routes.py", "B-E07 context")])}}

for slug, mods in SUMMARIES.items():
    d = os.path.join(MIXER, "sources", slug, "summaries")
    os.makedirs(d, exist_ok=True)
    name = {"A-flaskr": "A Flaskr", "B-microblog": "B Microblog"}[slug]
    for mod, (purpose, rows) in mods.items():
        fn = "_root" if mod == "(root)" else mod.replace("/", "__")
        lines = [f"# Module summary: {mod} ({name})", "", f"Index: `index.json` · Read on: {TODAY} · Files read: the files named below", "",
                 "## Purpose", "", purpose, "", "## Features here", "", "| Feature | Files | Notes |", "| --- | --- | --- |"]
        lines += [f"| {a} | `{b}` | {c} |" for a, b, c in rows]
        open(os.path.join(d, fn + ".md"), "w").write("\n".join(lines) + "\n")
print("summaries written")

"""3.2: migration plans (plan_migration.py), including mutation tests that the verifier catches broken SQL."""

import json
import os
import shutil
import sys
import tempfile
import unittest

from _helpers import ROOT, SCRIPTS, run_script

sys.path.insert(0, SCRIPTS)

import plan_migration as PM  # noqa: E402

EXAMPLE = os.path.join(ROOT, "examples", "team-hub", "sources")


def F(name, type_, **kw):
    d = {"name": name, "type": type_, "nullable": kw.pop("nullable", True), "primary_key": kw.pop("pk", False)}
    d.update(kw)
    return d


INT_SRC = {"name": "comments", "table": "comments", "fields": [
    F("id", "integer", pk=True, nullable=False), F("request_id", "integer", nullable=False,
                                                    references={"entity": "approval_requests", "field": "id"}),
    F("parent_id", "integer", references={"entity": "comments", "field": "id"}),
    F("author_id", "integer", nullable=False, references={"entity": "users", "field": "id"}),
    F("body", "text", nullable=False)]}
UUID_TGT = {"name": "comments", "table": "comments", "fields": [
    F("id", "uuid", pk=True, nullable=False), F("task_id", "uuid", nullable=False,
                                                 references={"entity": "tasks", "field": "id"}),
    F("author_id", "uuid", nullable=False, references={"entity": "users", "field": "id"}),
    F("body", "text", nullable=False), F("created_at", "timestamp", nullable=False, default="now")]}


class PlanTest(unittest.TestCase):
    def test_missing_not_null_column_is_a_decision_and_blocks_verification(self):
        p = PM.plan(INT_SRC, UUID_TGT, "comments")
        self.assertEqual(len(p["decisions"]), 1)
        self.assertIn("task_id", p["decisions"][0])
        v = PM.verify(p, *PM.sql(p))
        self.assertFalse(v["passed"])
        self.assertIn("not run", v["steps"][0])

    def test_rekey_with_rename_verifies_and_follows_foreign_keys(self):
        p = PM.plan(INT_SRC, UUID_TGT, "comments", {"rename": {"task_id": "request_id"}})
        self.assertTrue(p["rekey"])
        self.assertEqual(p["requires"], ["tasks", "users"])
        self.assertEqual(p["archived_columns"], ["parent_id"])
        self.assertTrue(any("approval_requests" in c for c in p["checks"]))
        v = PM.verify(p, *PM.sql(p))
        self.assertTrue(v["passed"], v["steps"])
        self.assertTrue(any("1 quarantined" in s for s in v["steps"]), v["steps"])  # the 9999 parent

    def test_integer_data_column_to_uuid_is_a_decision(self):
        src = {"name": "t", "fields": [F("id", "integer", pk=True), F("code", "integer")]}
        tgt = {"name": "t", "fields": [F("id", "integer", pk=True), F("code", "uuid")]}
        p = PM.plan(src, tgt, "t")
        self.assertTrue(any("code" in d for d in p["decisions"]))

    def test_enum_mapping_text_to_integer_and_null_to_default(self):
        src = {"name": "tasks", "fields": [F("id", "integer", pk=True, nullable=False),
                                           F("status", "text", enum=["todo", "doing", "done"]),
                                           F("points", "text"), F("title", "text")]}
        tgt = {"name": "tasks", "fields": [F("id", "integer", pk=True, nullable=False),
                                           F("status", "enum", enum=["open", "closed"], nullable=False),
                                           F("points", "integer"),
                                           F("title", "text", nullable=False, default="untitled")]}
        maps = {"enum": {"status": {"todo": "open", "doing": "open", "done": "closed"}}}
        p = PM.plan(src, tgt, "tasks", maps)
        self.assertEqual(p["decisions"], [])
        title = next(c for c in p["columns"] if c["column"] == "title")
        self.assertIn("COALESCE", title["expr"])
        up, down = PM.sql(p)
        v = PM.verify(p, up, down)
        self.assertTrue(v["passed"], v["steps"])

    def test_unmapped_source_enum_value_is_reported(self):
        src = {"name": "t", "fields": [F("id", "integer", pk=True), F("s", "enum", enum=["a", "b", "c"])]}
        tgt = {"name": "t", "fields": [F("id", "integer", pk=True), F("s", "enum", enum=["a", "b"])]}
        p = PM.plan(src, tgt, "t")
        self.assertTrue(any("c" in x and "quarantine" in x for x in p["checks"]))
        self.assertTrue(PM.verify(p, *PM.sql(p))["passed"])

    def test_defaults_render_as_sql(self):
        self.assertEqual(PM.sql_default({"default": "now"}), "CURRENT_TIMESTAMP")
        self.assertIsNone(PM.sql_default({"default": "gen_random_uuid()"}))
        self.assertEqual(PM.sql_default({"default": "it's"}), "'it''s'")
        self.assertEqual(PM.sql_default({"default": True, "type": "boolean"}), "1")


class MutationTest(unittest.TestCase):
    """The verifier must fail on SQL that loses rows, changes values, or does not restore."""

    def setUp(self):
        self.p = PM.plan(INT_SRC, UUID_TGT, "comments", {"rename": {"task_id": "request_id"}})
        self.up, self.down = PM.sql(self.p)
        self.assertTrue(PM.verify(self.p, self.up, self.down)["passed"])

    def failing(self, up=None, down=None):
        v = PM.verify(self.p, up or self.up, down or self.down)
        self.assertFalse(v["passed"])
        return [s for s in v["steps"] if s.startswith("FAIL")][0]

    def test_up_that_drops_rows_silently(self):
        bad = self.up.replace("\n  FROM \"comments\" WHERE NOT (", "\n  FROM \"comments\" WHERE \"id\" > 2 AND NOT (")
        self.assertNotEqual(bad, self.up)
        self.assertIn("rows lost", self.failing(up=bad))

    def test_up_that_changes_a_copied_value(self):
        bad = self.up.replace(', "body", "id"\n', ', upper("body"), "id"\n')
        self.assertNotEqual(bad, self.up)
        self.assertIn("copied value changed", self.failing(up=bad))

    def test_down_without_guard_would_lose_new_rows(self):
        bad = "\n".join(line for line in self.down.splitlines() if "_fm_guard" not in line)
        self.assertIn("would have been lost", self.failing(down=bad))

    def test_down_that_does_not_restore(self):
        bad = self.down.replace('INSERT INTO "comments" SELECT * FROM "_fm_old_comments";',
                                'INSERT INTO "comments" SELECT * FROM "_fm_old_comments" WHERE "id" > 1;')
        self.assertNotEqual(bad, self.down)
        self.assertIn("did not restore", self.failing(down=bad))

    def test_up_that_leaves_a_dangling_foreign_key(self):
        bad = self.up.replace('(SELECT p."id" FROM "users" p WHERE p.legacy_id = "author_id"), "body"',
                              "'nobody', \"body\"")
        self.assertNotEqual(bad, self.up)
        self.assertIn("point at no users", self.failing(up=bad))


class CliTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_example_workspace_comments(self):
        a, b = os.path.join(self.d, "a.json"), os.path.join(self.d, "b.json")
        for app, path in (("taskboard", a), ("approvals", b)):
            r = run_script("code_intel.py", "scan", os.path.join(EXAMPLE, app), "--out", path)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = os.path.join(self.d, "m", "0001")
        r = run_script("plan_migration.py", "--source", f"B={b}:comments", "--target", f"A={a}:comments",
                       "--out", out, "--verify")
        self.assertEqual(r.returncode, 1, r.stdout)  # task_id is an open decision
        mp = os.path.join(self.d, "map.json")
        with open(mp, "w") as f:
            json.dump({"rename": {"task_id": "request_id"}}, f)
        r = run_script("plan_migration.py", "--source", f"B={b}:comments", "--target", f"A={a}:comments",
                       "--map", mp, "--out", out, "--verify")
        self.assertEqual(r.returncode, 0, r.stdout)
        with open(out + ".json") as f:
            self.assertTrue(json.load(f)["verification"]["passed"])
        self.assertTrue(os.path.exists(out + ".up.sql") and os.path.exists(out + ".down.sql"))

    def test_bad_spec(self):
        r = run_script("plan_migration.py", "--source", "nope", "--target", "nope", "--out",
                       os.path.join(self.d, "x"))
        self.assertEqual(r.returncode, 2)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class ModelExtractionTest(unittest.TestCase):
    """3.2 extractor fixes found on held-out repos (django- and golang-gin-realworld-example-app)."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def scan(self):
        out = os.path.join(self.d, "intel.json")
        r = run_script("code_intel.py", "scan", os.path.join(self.d, "src"), "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(out) as f:
            return {e["name"]: e for e in json.load(f)["entities"]}

    def test_django_base_class_in_another_file(self):
        write(os.path.join(self.d, "src", "core", "models.py"),
              "from django.db import models\n\n\nclass Stamped(models.Model):\n"
              "    created_at = models.DateTimeField(auto_now_add=True)\n\n    class Meta:\n        abstract = True\n")
        write(os.path.join(self.d, "src", "blog", "models.py"),
              "from django.db import models\nfrom django.contrib.auth.models import AbstractBaseUser, PermissionsMixin\n"
              "from core.models import Stamped\n\n\nclass Post(Stamped):\n    title = models.CharField(max_length=9)\n"
              "    author = models.ForeignKey('blog.User', on_delete=models.CASCADE)\n"
              "    tags = models.ManyToManyField('blog.Tag')\n\n\n"
              "class User(AbstractBaseUser, PermissionsMixin, Stamped):\n    email = models.EmailField(unique=True)\n")
        ents = self.scan()
        self.assertTrue(ents["Stamped"].get("abstract"))
        self.assertFalse(ents["Stamped"]["persistent"])
        post = {f["name"]: f for f in ents["Post"]["fields"]}
        self.assertTrue(ents["Post"]["persistent"])
        self.assertEqual(set(post), {"id", "title", "author", "tags", "created_at"})
        self.assertEqual(post["author"]["column"], "author_id")
        self.assertEqual(post["tags"]["relation"], "many-to-many")
        self.assertEqual(post["created_at"]["default"], "now")
        user = {f["name"] for f in ents["User"]["fields"]}
        self.assertTrue({"password", "last_login", "is_superuser", "created_at", "email"} <= user, user)
        cols = [c["name"] for c in PM.columns_of(ents["Post"])]
        self.assertEqual(sorted(cols), ["author_id", "created_at", "id", "title"])

    def test_flask_sqlalchemy_model_is_not_django(self):
        write(os.path.join(self.d, "src", "app.py"),
              "from flask_sqlalchemy import SQLAlchemy\ndb = SQLAlchemy()\n\n\nclass Note(db.Model):\n"
              "    id = db.Column(db.Integer, primary_key=True)\n")
        self.assertEqual(self.scan()["Note"]["kind"], "sqlalchemy")

    def test_gorm_model_embed_relations_and_naming(self):
        write(os.path.join(self.d, "src", "models.go"),
              "package m\n\nimport \"gorm.io/gorm\"\n\ntype UserModel struct {\n\tID uint `gorm:\"primaryKey\"`\n"
              "\tPasswordHash string `gorm:\"column:password;not null\"`\n\tImage *string\n}\n\n"
              "type CommentModel struct {\n\tgorm.Model\n\tAuthor UserModel\n\tAuthorID uint\n"
              "\tTags []TagModel `gorm:\"many2many:x;\"`\n\tBody string `gorm:\"size:2048\"`\n}\n\n"
              "type TagModel struct {\n\tgorm.Model\n\tTag string `gorm:\"uniqueIndex\"`\n}\n\n"
              "func (TagModel) TableName() string { return \"tags\" }\n")
        ents = self.scan()
        c = ents["CommentModel"]
        self.assertEqual(c["table"], "comment_models")
        f = {x["name"]: x for x in c["fields"]}
        self.assertEqual(list(f), ["id", "created_at", "updated_at", "deleted_at", "author_id", "body"])
        self.assertTrue(f["id"]["primary_key"] and f["deleted_at"]["nullable"])
        self.assertEqual(f["author_id"]["references"]["entity"], "UserModel")
        self.assertEqual({r.get("field") for r in c["relations"]}, {"Author", "Tags"})
        u = {x["name"]: x for x in ents["UserModel"]["fields"]}
        self.assertEqual(set(u), {"id", "password", "image"})
        self.assertFalse(u["password"]["nullable"])
        self.assertTrue(u["image"]["nullable"])
        self.assertEqual(ents["TagModel"]["table"], "tags")
        self.assertTrue({x["name"]: x for x in ents["TagModel"]["fields"]}["tag"].get("unique"))


class SoftDeleteAndRenameTest(unittest.TestCase):
    SRC = {"name": "TagModel", "table": "tag_models", "fields": [
        F("id", "integer", pk=True, nullable=False), F("deleted_at", "timestamp"), F("tag", "text", nullable=False)]}
    TGT = {"name": "Tag", "table": "tag", "fields": [
        F("id", "integer", pk=True, nullable=False), F("tag", "text", nullable=False)]}

    def test_soft_delete_is_a_decision(self):
        p = PM.plan(self.SRC, self.TGT, "tag_models")
        self.assertTrue(any("soft-deletes" in d for d in p["decisions"]))

    def test_quarantine_soft_deleted_rows_and_land_in_target_table(self):
        p = PM.plan(self.SRC, self.TGT, "tag_models", {"soft_deleted": "quarantine"})
        self.assertEqual(p["target_table"], "tag")
        up, down = PM.sql(p)
        self.assertIn('RENAME TO "tag"', up)
        v = PM.verify(p, up, down)
        self.assertTrue(v["passed"], v["steps"])
        self.assertTrue(any("3 quarantined" in s for s in v["steps"]), v["steps"])

    def test_keep_soft_deleted_rows(self):
        p = PM.plan(self.SRC, self.TGT, "tag_models", {"soft_deleted": "keep"})
        v = PM.verify(p, *PM.sql(p))
        self.assertTrue(v["passed"])
        self.assertTrue(any("0 quarantined" in s for s in v["steps"]), v["steps"])


class NewerPythonSyntaxTest(unittest.TestCase):
    def test_pep758_except_is_read_and_noted(self):
        from intel_common import parse_python
        src = "try:\n    pass\nexcept ValueError, TypeError:\n    x = 1\n"
        tree, notes = parse_python(src, "a.py")
        self.assertEqual(len(notes), 1)
        self.assertIn("3.14", notes[0])
        handler = tree.body[0].handlers[0]
        self.assertEqual(handler.lineno, 3)

    def test_real_syntax_errors_still_fail(self):
        from intel_common import parse_python
        with self.assertRaises(SyntaxError):
            parse_python("def f(:\n    pass\n")
        with self.assertRaises(SyntaxError):  # rewrite applies but the file is still broken
            parse_python("try:\n    pass\nexcept A, B:\n    def (\n")

    def test_parenthesised_form_untouched(self):
        from intel_common import parse_python
        self.assertEqual(parse_python("try:\n    pass\nexcept (A, B):\n    pass\n")[1], [])


class E2EFindingsTest(unittest.TestCase):
    """Defects the 3.2 end-to-end run on flaskr + microblog found."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_flask_sqlalchemy_names_and_core_tables(self):
        write(os.path.join(self.d, "src", "models.py"),
              "import sqlalchemy as sa\nimport sqlalchemy.orm as so\nfrom app import db\n\n"
              "followers = sa.Table('followers', db.metadata,\n"
              "    sa.Column('follower_id', sa.Integer, sa.ForeignKey('user.id'), primary_key=True),\n"
              "    sa.Column('followed_id', sa.Integer, sa.ForeignKey('user.id'), primary_key=True))\n\n\n"
              "class User(db.Model):\n    id: so.Mapped[int] = so.mapped_column(primary_key=True)\n\n\n"
              "class PostTag(db.Model):\n    id: so.Mapped[int] = so.mapped_column(primary_key=True)\n")
        out = os.path.join(self.d, "i.json")
        self.assertEqual(run_script("code_intel.py", "scan", os.path.join(self.d, "src"), "--out", out).returncode, 0)
        with open(out) as f:
            ents = {e["name"]: e for e in json.load(f)["entities"]}
        self.assertEqual(ents["User"]["table"], "user")
        self.assertEqual(ents["PostTag"]["table"], "post_tag")
        fol = ents["followers"]
        self.assertEqual(fol["kind"], "sqlalchemy-table")
        self.assertEqual([(f["name"], f["primary_key"], f["references"]["entity"]) for f in fol["fields"]],
                         [("follower_id", True, "user"), ("followed_id", True, "user")])

    def test_internal_and_guarded_redirects_are_not_open_redirects(self):
        import security_audit as SA
        src = ("from flask import redirect, request, url_for\nfrom urllib.parse import urlsplit\n\n\n"
               "def follow(username):\n    return redirect(url_for('main.user', username=username))\n\n\n"
               "def login():\n    nxt = request.args.get('next')\n    if not nxt or urlsplit(nxt).netloc != '':\n"
               "        nxt = '/'\n    return redirect(nxt)\n\n\n"
               "def bad():\n    return redirect(request.args.get('next'))\n")
        out = SA.Findings() if hasattr(SA, "Findings") else None
        if out is None:
            self.skipTest("no Findings collector")
        SA.audit_python("app.py", src, out)
        lines = sorted(f["line"] for f in out.items if f["rule"] == "open-redirect")
        self.assertEqual(lines, [17])  # only bad(): url_for and the netloc-checked redirect are not flagged


    def test_sqlalchemy2_mapped_annotations_give_type_and_nullability(self):
        write(os.path.join(self.d, "src", "models.py"),
              "from typing import Optional\nfrom datetime import datetime\nimport sqlalchemy as sa\n"
              "import sqlalchemy.orm as so\nfrom app import db\n\n\nclass User(db.Model):\n"
              "    id: so.Mapped[int] = so.mapped_column(primary_key=True)\n"
              "    username: so.Mapped[str] = so.mapped_column(sa.String(64), unique=True)\n"
              "    bio: so.Mapped[Optional[str]] = so.mapped_column(sa.String(140))\n"
              "    seen: so.Mapped[Optional[datetime]]\n"
              "    nick: so.Mapped[str | None] = so.mapped_column(sa.String(9))\n"
              "    forced: so.Mapped[str] = so.mapped_column(sa.String(9), nullable=True)\n")
        out = os.path.join(self.d, "i.json")
        self.assertEqual(run_script("code_intel.py", "scan", os.path.join(self.d, "src"), "--out", out).returncode, 0)
        with open(out) as f:
            u = {x["name"]: x for x in next(e for e in json.load(f)["entities"] if e["name"] == "User")["fields"]}
        self.assertEqual((u["id"]["type"], u["id"]["nullable"]), ("integer", False))
        self.assertEqual((u["username"]["type"], u["username"]["nullable"]), ("text", False))
        self.assertTrue(u["bio"]["nullable"])
        self.assertEqual((u["seen"]["type"], u["seen"]["nullable"]), ("timestamp", True))
        self.assertTrue(u["nick"]["nullable"])
        self.assertTrue(u["forced"]["nullable"])  # explicit nullable= wins over the annotation

    def test_matrix_scopes_rebuilt_sources_and_unclear_auth(self):
        import compat_matrix as CM
        base = {"severity": "medium", "status": "open", "source": "dep_graph", "apps": ["B"]}
        conflicts = [
            dict(base, id="dependency:circular-import:B:a.py->b.py->a.py"),
            dict(base, id="dependency:circular-import:A:x.py->y.py->x.py", apps=["A"]),
            {"id": "api:duplicate-endpoint:GET /auth/login", "severity": "medium", "source": "code",
             "apps": ["A", "B"], "where": ["A:auth.py:84", "B:app/auth/routes.py:17"]},
            {"id": "api:duplicate-endpoint:GET /", "severity": "medium", "source": "code", "apps": ["A", "B"],
             "where": ["A:blog.py:16", "B:app/main/routes.py:25"]}]
        keep, na = CM._scope(conflicts, ["B"], {"A": [], "B": [("app/main/routes.py", "25")]})
        self.assertEqual([c["id"] for c in keep], ["dependency:circular-import:A:x.py->y.py->x.py",
                                                   "api:duplicate-endpoint:GET /"])
        self.assertEqual(len(na), 2)
        self.assertTrue(all(x["reason"] for x in na))
        keep, na = CM._scope(conflicts, [], None)  # nothing rebuilt: everything stays
        self.assertEqual(len(keep), 4)
        cross = {"shared_endpoints": [{"method": "GET", "path": "/login", "apps": ["A", "B"], "cross_language": False,
                                       "locations": [{"app": "A", "path": "a.py", "line": 1},
                                                     {"app": "B", "path": "b.py", "line": 1}],
                                       "differences": ["auth differs: A=none-detected, B=in-handler-check"]}]}
        intel = {"architecture": {"fingerprint": {}}, "routes": [], "entities": [], "symbols": [], "frameworks": []}
        kinds = {c["id"].split(":")[1]: c["severity"] for c in CM.code_conflicts({"A": intel, "B": intel}, cross)}
        self.assertEqual(kinds.get("endpoint-auth-unclear"), "low")
        self.assertNotIn("endpoint-auth", kinds)

    def test_computed_column_fills_a_required_target_column(self):
        src = {"name": "post", "fields": [F("id", "integer", pk=True, nullable=False), F("body", "text", nullable=False)]}
        tgt = {"name": "post", "fields": [F("id", "integer", pk=True, nullable=False), F("title", "text", nullable=False),
                                          F("body", "text", nullable=False)]}
        p = PM.plan(src, tgt, "post")
        self.assertTrue(any("title" in d for d in p["decisions"]))
        p = PM.plan(src, tgt, "post", {"compute": {"title": "substr(body, 1, 5)"}})
        self.assertEqual(p["decisions"], [])
        up, down = PM.sql(p)
        self.assertIn("(substr(body, 1, 5))", up)
        self.assertTrue(PM.verify(p, up, down)["passed"])
        p = PM.plan(src, tgt, "post", {"compute": {"title": "no_such_column || 'x'"}})
        v = PM.verify(p, *PM.sql(p))
        self.assertFalse(v["passed"])
        self.assertTrue(any("SQLite error" in x for x in v["steps"]))

if __name__ == "__main__":
    unittest.main()

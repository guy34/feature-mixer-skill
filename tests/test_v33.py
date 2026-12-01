"""3.3: defects found by the Node/Express, Go and Java end-to-end runs."""

import json
import os
import shutil
import tempfile
import unittest

from _helpers import SCRIPTS, run_script

import sys

sys.path.insert(0, SCRIPTS)

import intel_lang as L  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class SqlMigrationReplayTest(unittest.TestCase):
    """Found on the RealWorld Node app's Prisma migrations: foreign keys added by ALTER TABLE were missed and a
    table dropped by a later migration was still reported."""

    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def scan(self):
        out = os.path.join(self.d, "i.json")
        r = run_script("code_intel.py", "scan", os.path.join(self.d, "src"), "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(out) as f:
            d = json.load(f)
        return {e["name"]: e for e in d["entities"]}, d["coverage"]

    def test_migrations_replayed_in_order(self):
        m = os.path.join(self.d, "src", "migrations")
        write(os.path.join(m, "001_init", "migration.sql"),
              'CREATE TABLE "User" ("id" SERIAL NOT NULL, "name" TEXT, CONSTRAINT "User_pkey" PRIMARY KEY ("id"));\n'
              'CREATE TABLE "Post" ("id" SERIAL NOT NULL, "authorId" INTEGER NOT NULL, "old" TEXT, PRIMARY KEY ("id"));\n'
              'CREATE TABLE "Tags" ("postId" INTEGER NOT NULL);\n'
              'ALTER TABLE "Post" ADD CONSTRAINT "Post_author_fkey" FOREIGN KEY ("authorId") REFERENCES "User"("id") '
              'ON DELETE CASCADE ON UPDATE CASCADE;\n')
        write(os.path.join(m, "002_change", "migration.sql"),
              'DROP TABLE "Tags";\nALTER TABLE "Post" DROP COLUMN "old", ADD COLUMN "title" TEXT NOT NULL;\n'
              "ALTER TABLE \"User\" ALTER COLUMN \"name\" SET DEFAULT E'anon', ALTER COLUMN \"name\" SET NOT NULL;\n"
              'ALTER TABLE "User" RENAME COLUMN "name" TO "username";\n')
        ents, cov = self.scan()
        self.assertNotIn("Tags", ents)
        self.assertTrue(any("Tags dropped" in n for n in cov["sql_migration_notes"]))
        post = {f["name"]: f for f in ents["Post"]["fields"]}
        self.assertEqual(set(post), {"id", "authorId", "title"})
        self.assertEqual(post["authorId"]["references"], {"entity": "User", "field": "id", "on_delete": "cascade"})
        self.assertFalse(post["title"]["nullable"])
        user = {f["name"]: f for f in ents["User"]["fields"]}
        self.assertEqual(user["username"]["default"], "anon")
        self.assertFalse(user["username"]["nullable"])
        self.assertTrue(any("add_fk" in h for h in ents["Post"]["history"]))

    def test_flyway_versions_sort_naturally(self):
        self.assertLess(L.natural_key("db/V2__b.sql"), L.natural_key("db/V10__a.sql"))
        m = os.path.join(self.d, "src", "db")
        write(os.path.join(m, "V2__create.sql"), "CREATE TABLE t (id INT PRIMARY KEY);\n")
        write(os.path.join(m, "V10__drop.sql"), "DROP TABLE IF EXISTS t;\n")
        ents, _ = self.scan()
        self.assertNotIn("t", ents)

    def test_alter_on_unknown_table_is_noted_not_invented(self):
        write(os.path.join(self.d, "src", "x.sql"), "ALTER TABLE ghost ADD COLUMN a INT;\n")
        ents, cov = self.scan()
        self.assertEqual(ents, {})
        self.assertTrue(any("ghost" in n for n in cov["sql_migration_notes"]))


class MatrixRuntimeTest(unittest.TestCase):
    def test_typescript_and_javascript_share_a_runtime(self):
        import compat_matrix as CM
        intel = {"architecture": {"fingerprint": {}}, "routes": [], "entities": [], "symbols": [], "frameworks": []}
        def kinds(langs):
            cross = {"languages": langs, "shared_endpoints": []}
            return {c["id"].split(":")[1] for c in CM.code_conflicts({"A": intel, "B": intel}, cross)}
        self.assertNotIn("cross-language", kinds({"A": ["javascript"], "B": ["javascript", "typescript"]}))
        self.assertNotIn("cross-language", kinds({"A": ["java"], "B": ["kotlin"]}))
        self.assertIn("cross-language", kinds({"A": ["python"], "B": ["go"]}))

    def test_lockfile_cycles_of_a_rebuilt_source_do_not_apply(self):
        import compat_matrix as CM
        c = {"id": "dependency:circular-package:B:@nrwl/js->@nx/js->@nrwl/js", "severity": "info",
             "source": "dep_graph", "apps": ["B"], "status": "open"}
        keep, na = CM._scope([c], ["B"], None)
        self.assertEqual(keep, [])
        self.assertEqual(len(na), 1)


class MigrationParentTest(unittest.TestCase):
    def test_copied_foreign_key_into_another_parent_is_flagged(self):
        import plan_migration as PM
        src = {"name": "Article", "fields": [{"name": "id", "type": "integer", "primary_key": True, "nullable": False},
                                             {"name": "authorId", "type": "integer", "nullable": False,
                                              "references": {"entity": "User", "field": "id"}}]}
        tgt = {"name": "article", "fields": [{"name": "id", "type": "integer", "primary_key": True, "nullable": False},
                                             {"name": "author_id", "type": "integer", "nullable": False,
                                              "references": {"entity": "member", "field": "id"}}]}
        p = PM.plan(src, tgt, "Article", {"rename": {"author_id": "authorId"}})
        self.assertTrue(any("User" in c and "member" in c for c in p["checks"]), p["checks"])


class NodeBuiltinsTest(unittest.TestCase):
    def test_node_prefixed_imports_are_builtins(self):
        # found by the 3.3 Express run: require('node:sqlite') was reported as an undeclared package
        d = tempfile.mkdtemp()
        try:
            write(os.path.join(d, "src", "db.js"), "const { DatabaseSync } = require('node:sqlite');\n"
                  "const test = require('node:test');\nconst fs = require('fs');\nconst x = require('left-pad');\n")
            write(os.path.join(d, "package.json"), json.dumps({"name": "x", "dependencies": {"left-pad": "1"}}))
            out = os.path.join(d, "index.json")
            self.assertEqual(run_script("index_repo.py", d, "--out", out).returncode, 0)
            with open(out) as f:
                pkgs = set(json.load(f)["external_imports"])
            self.assertEqual(pkgs - {"fs"}, {"left-pad"})
        finally:
            shutil.rmtree(d, ignore_errors=True)


class RouteEvidenceTest(unittest.TestCase):
    def test_inline_handler_route_is_checked_by_its_path_literal(self):
        import evidence_registry as ER
        d = tempfile.mkdtemp()
        try:
            write(os.path.join(d, "r.js"), "router.get('/articles/:slug', auth.optional, async (req, res) => {\n"
                  "  res.json({});\n});\nrouter.get('/', (q, s) => s.end());\n")
            r = {"path": "/api/articles/:slug", "path_file": "r.js", "line": 1, "end_line": 3}
            self.assertEqual(ER._route_literal(d, ".", r), "'/articles/:slug'")
            self.assertEqual(ER._route_literal(d, ".", dict(r, path="/", line=4, end_line=4)), "'/'")
            self.assertIsNone(ER._route_literal(d, ".", dict(r, path="/api/other")))
        finally:
            shutil.rmtree(d, ignore_errors=True)


class OutputFolderTest(unittest.TestCase):
    def test_security_audit_creates_its_output_folder(self):
        d = tempfile.mkdtemp()
        try:
            write(os.path.join(d, "src", "a.py"), "x = 1\n")
            out = os.path.join(d, "new", "folder", "audit.json")
            r = run_script("security_audit.py", os.path.join(d, "src"), "--out", out, "--md", out[:-4] + "md")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(os.path.exists(out))
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Database migration planning with a verified, reversible plan (Feature Mixer 3.2).

Usage:
    python3 plan_migration.py --source B=mixer/sources/B-approvals/intel.json:comments \
        --target A=mixer/sources/A-taskboard/intel.json:comments [--map map.json] \
        --out mixer/migrations/0001_comments [--verify]

Reads the source and target table schemas that code_intel.py extracted and writes:

  <out>.up.sql     moves the source table's rows into the target schema
  <out>.down.sql   puts the source table back exactly as it was
  <out>.json       the plan: every target column with how it is filled, open decisions, checks, verification

What the plan does, so that nothing is lost silently:
  - a full copy of the source table is kept (_fm_old_<table>); down restores from it. down refuses to run
    (the transaction aborts) if rows were added to or removed from the migrated table since up ran, because
    restoring the copy would lose them
  - source columns the target does not have are kept in _fm_archive_<table>, keyed by the old key
  - rows that cannot be converted (non-numeric text into a number, an enum value with no mapping, a NULL into
    a NOT NULL column without a default, a foreign key with no match in the re-keyed parent) go to
    _fm_rejected_<table>; they are never dropped and the counts must add up
  - an integer primary key replaced by a uuid key keeps the old key in legacy_id
  - an integer foreign key into a table whose key became a uuid is translated through that table's
    legacy_id (the parent must be migrated first; the plan lists it under "requires")
  - anything the tool cannot decide is an open decision, and --verify fails while one is open:
    a NOT NULL target column with no default and no source column, and an integer -> uuid data column
    that is not a foreign key

--map is JSON, all keys optional:
  {"rename":   {"task_id": "request_id"},           target column <- source column of another name
   "enum":     {"status": {"todo": "open"}},         value mapping for an enum column
   "defaults": {"priority": "normal"},               a constant for a target column with no source
   "compute":  {"title": "substr(body, 1, 60)"},     an SQLite expression over source columns
   "soft_deleted": "quarantine" | "keep"}            what to do with soft-deleted source rows when the target
                                                     has no soft-delete column (an open decision otherwise)

--verify builds the source table (and a stand-in for each re-keyed parent) in a throw-away in-memory
SQLite database, fills it with generated rows (ordinary values, NULLs where allowed, every enum value and
one edge-case row), runs up, checks the target schema, that migrated + quarantined = original, that NOT NULL
columns hold no NULLs, that copied values arrived unchanged, then checks that down refuses after a row is
added, and finally runs down and compares the restored table with the original row for row and the schema
column for column. The SQL is SQLite; for PostgreSQL or MySQL it is the template for the steps, not runnable
as is. Generated rows are not your data: run the plan on a copy of the real database before production.

Exit codes: 0 plan written (and verified, with --verify), 1 verification failed or decisions open,
2 bad input. Standard library only (sqlite3), Python 3.8+, no network.
"""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from mixerlib import load_json  # noqa: E402

TOOL_VERSION = "3.2.0"
SQLITE_TYPE = {"integer": "INTEGER", "text": "TEXT", "uuid": "TEXT", "boolean": "INTEGER", "timestamp": "TEXT",
               "date": "TEXT", "time": "TEXT", "number": "REAL", "json": "TEXT", "binary": "BLOB", "enum": "TEXT",
               "interval": "TEXT", "reference": "INTEGER", "unknown": "TEXT"}
UUID_EXPR = ("lower(hex(randomblob(4)) || '-' || hex(randomblob(2)) || '-4' || substr(hex(randomblob(2)), 2) || "
             "'-' || substr('89ab', 1 + (abs(random()) % 4), 1) || substr(hex(randomblob(2)), 2) || '-' || "
             "hex(randomblob(6)))")
SOFT_DELETE_COLUMNS = {"deleted_at", "deletedat", "deleted_on", "removed_at", "is_deleted", "deleted"}
NOW_DEFAULTS = {"now", "now()", "current_timestamp", "current_timestamp()", "current_date", "current_time",
                "datetime('now')", "func.now()", "timezone.now", "datetime.utcnow", "datetime.now"}


def q(name):
    return '"' + str(name).replace('"', '""') + '"'


def lit(v):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return str(int(v))
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + str(v).replace("'", "''") + "'"


def sql_default(f):
    """The SQL text of a column default, or None when there is none that SQLite can express."""
    if "default" not in f or f["default"] is None:
        return None
    d = f["default"]
    if isinstance(d, str):
        low = d.strip().lower()
        if low in NOW_DEFAULTS:
            return "CURRENT_TIMESTAMP"
        if low in ("(expression)",) or low.endswith("()") or low.startswith("gen_random_uuid"):
            return None
        if low in ("true", "false") and f.get("type") == "boolean":
            return "1" if low == "true" else "0"
    return lit(d)


def find_entity(intel, table):
    want = table.lower()
    for e in intel.get("entities", []):
        names = {(e.get("table") or "").lower(), e["name"].lower()}
        if want in names or want + "s" in names:
            return e
    raise ValueError(f"no table or model named {table!r} in {intel.get('app') or 'intel.json'}")


def columns_of(entity):
    """The table's real columns: Django FKs under their column name (author -> author_id), many-to-many fields
    and other relations left out (they are join tables or other tables), ORM 'reference' as integer."""
    cols = []
    for f in entity.get("fields", []):
        if f.get("relation") or f.get("type") in ("many-to-many", "array"):
            continue
        c = dict(f)
        c["name"] = f.get("column") or f["name"]
        if c.get("type") == "reference":
            c["type"] = "integer"
        cols.append(c)
    return cols


def column_ddl(f):
    parts = [q(f["name"]), SQLITE_TYPE.get(f.get("type") or "unknown", "TEXT")]
    if f.get("primary_key"):
        parts.append("PRIMARY KEY")
    elif not f.get("nullable", True):
        parts.append("NOT NULL")
    if f.get("unique") and not f.get("primary_key"):
        parts.append("UNIQUE")
    d = sql_default(f)
    if d is not None:
        parts.append("DEFAULT " + (f"({d})" if d == "CURRENT_TIMESTAMP" else d))
    if f.get("enum"):
        vals = ", ".join(lit(str(v)) for v in f["enum"])
        nullable = f.get("nullable", True) and not f.get("primary_key")
        parts.append(f"CHECK ({q(f['name'])} IN ({vals}){' OR ' + q(f['name']) + ' IS NULL' if nullable else ''})")
    return " ".join(parts)


def table_ddl(name, fields):
    return f"CREATE TABLE {q(name)} (\n  " + ",\n  ".join(column_ddl(f) for f in fields) + "\n);"


def _ref_table(f):
    r = f.get("references") or {}
    return r.get("entity") if isinstance(r, dict) else None


def plan(source, target, table, maps=None):
    """A column-by-column plan from the source table to the target table."""
    maps = maps or {}
    enum_maps, defaults, rename = maps.get("enum", {}), maps.get("defaults", {}), maps.get("rename", {})
    compute = maps.get("compute", {})
    source = dict(source, fields=columns_of(source))
    target = dict(target, fields=columns_of(target))
    sfields = {f["name"].lower(): f for f in source["fields"]}
    tfields = [dict(f) for f in target["fields"]]
    tnames = {f["name"].lower() for f in tfields}
    spk = next((f for f in source["fields"] if f.get("primary_key")), None)
    tpk = next((f for f in tfields if f.get("primary_key")), None)
    columns, decisions, checks, requires = [], [], [], []
    rekey = bool(spk and tpk and spk.get("type") == "integer" and tpk.get("type") == "uuid")
    if rekey and "legacy_id" not in tnames:
        tfields.append({"name": "legacy_id", "type": "integer", "nullable": True, "unique": True,
                        "added_by_plan": True})
    used = set()
    for f in tfields:
        name = f["name"]
        src_name = rename.get(name, name)
        src = sfields.get(str(src_name).lower())
        if src is not None:
            used.add(src["name"].lower())
        d = sql_default(f)
        row = {"column": name, "target_type": f.get("type"), "nullable": f.get("nullable", True),
               "source": src["name"] if src else None}
        if f.get("added_by_plan"):
            row.update(how="old integer key, kept so references can be re-pointed", expr=q(spk["name"]))
            used.add(spk["name"].lower())
        elif rekey and f is tpk:
            row.update(how="new uuid key (old key kept in legacy_id)", expr=UUID_EXPR)
            used.add(spk["name"].lower())
        elif src is None and name in compute:
            row.update(how=f"computed: {compute[name]}", expr=f"({compute[name]})", computed=True)
        elif src is None:
            if name in defaults:
                row.update(how="constant from --map", expr=lit(defaults[name]))
            elif d is not None:
                row.update(how=f"not in the source: column default {d}", expr=None)
            elif f.get("nullable", True):
                row.update(how="not in the source: NULL", expr=None)
            else:
                row.update(how="NOT NULL, no default and no source column", expr=None, decision=True)
                decisions.append(f"{name}: NOT NULL with no default and no source column; map a source column "
                                 "(--map rename), give a constant (--map defaults) or make it nullable")
        else:
            s_t, t_t = src.get("type"), f.get("type")
            col = q(src["name"])
            reject = None
            if f.get("enum") or name in enum_maps:
                mapping = enum_maps.get(name) or {v: v for v in (f.get("enum") or [])}
                cases = " ".join(f"WHEN {lit(str(a))} THEN {lit(str(b))}" for a, b in mapping.items())
                expr = f"CASE {col} {cases} ELSE NULL END" if mapping else "NULL"
                reject = (f"{col} IS NOT NULL AND {col} NOT IN ({', '.join(lit(str(a)) for a in mapping)})"
                          if mapping else f"{col} IS NOT NULL")
                missing = sorted(set(map(str, src.get("enum") or [])) - set(map(str, mapping)))
                if missing:
                    checks.append(f"{name}: source values with no mapping go to quarantine: {', '.join(missing)}")
                row.update(how=f"enum mapping ({len(mapping)} values); unmapped values are quarantined", expr=expr)
            elif s_t == "integer" and t_t == "uuid" and _ref_table(src or {}) or (
                    s_t == "integer" and t_t == "uuid" and _ref_table(f)):
                parent = _ref_table(f) or _ref_table(src)
                pfield = (f.get("references") or {}).get("field") or "id"
                if parent == table:  # self-reference: through this table's own legacy_id after insert
                    row.update(how="self-reference; translated in a second pass through legacy_id", expr="NULL",
                               second_pass=f"(SELECT {q(pfield)} FROM {q('_fm_new_' + table)} p WHERE p.legacy_id = "
                                           f"{q('_fm_new_' + table)}.legacy_id)")
                    decisions.append(f"{name}: self-referencing key re-keyed; review the second pass")
                else:
                    lookup = f"(SELECT p.{q(pfield)} FROM {q(parent)} p WHERE p.legacy_id = {col})"
                    row.update(how=f"foreign key translated through {parent}.legacy_id "
                                   f"({parent} must be migrated first)", expr=lookup, parent=parent)
                    reject = f"{col} IS NOT NULL AND {lookup} IS NULL"
                    requires.append(parent)
                    sparent = _ref_table(src)
                    if sparent and sparent != parent:
                        checks.append(f"{name}: the source column points at {sparent}, the target at {parent}; "
                                      f"{parent}.legacy_id must hold {sparent} ids, or every row is quarantined")
            elif s_t == "integer" and t_t == "uuid":
                row.update(how="integer -> uuid on a column that is not a key or a foreign key", expr="NULL",
                           decision=True)
                decisions.append(f"{name}: integer values cannot become uuids without losing them; keep it an "
                                 "integer, or map it explicitly")
            elif s_t == t_t or t_t in ("text", "unknown", "json") or s_t == "unknown":
                row.update(how="copied" if s_t == t_t else f"{s_t} -> {t_t} as text", expr=col,
                           copied=s_t == t_t)
                sp, tp = _ref_table(src), _ref_table(f)
                if sp and tp and sp.lower() != tp.lower():
                    # found by the 3.3 Express run: RealWorld's authorId points at User, the target's at member
                    checks.append(f"{name}: the source points at {sp}, the target at {tp}; move {sp} rows into "
                                  f"{tp} with the same ids first, or every row points at the wrong {tp}")
            elif t_t in ("integer", "number", "boolean") and s_t in ("text", "json", "enum"):
                row.update(how=f"{s_t} -> {t_t}; non-numeric values are quarantined",
                           expr=f"CAST({col} AS {'REAL' if t_t == 'number' else 'INTEGER'})")
                reject = f"{col} IS NOT NULL AND (trim({col}) = '' OR trim({col}) GLOB '*[^0-9.+-]*')"
            else:
                row.update(how=f"{s_t} -> {t_t}", expr=col)
            if not f.get("nullable", True) and src.get("nullable", True) and row.get("expr") not in (None, "NULL"):
                if d is not None:
                    row["expr"] = f"COALESCE({row['expr']}, {d})"
                    row["how"] += "; NULL becomes the default"
                else:
                    nn = f"{col} IS NULL"
                    reject = f"({reject}) OR {nn}" if reject else nn
            if reject:
                row["reject"] = reject
        columns.append(row)
    archived = [f["name"] for f in source["fields"] if f["name"].lower() not in used and f["name"].lower()
                not in tnames]
    soft = next((a for a in archived if a.lower() in SOFT_DELETE_COLUMNS), None)
    if soft:
        choice = maps.get("soft_deleted")
        if choice == "quarantine":
            for c in columns:  # any column carries the row filter; put it on the first one
                c["reject"] = f"({c['reject']}) OR {q(soft)} IS NOT NULL" if c.get("reject") else f"{q(soft)} IS NOT NULL"
                break
            checks.append(f"{soft}: soft-deleted rows go to quarantine (--map soft_deleted=quarantine)")
        elif choice == "keep":
            checks.append(f"{soft}: soft-deleted rows become ordinary rows in the target (--map soft_deleted=keep)")
        else:
            decisions.append(f"{soft}: the source soft-deletes rows and the target has no such column, so deleted "
                             "rows would come back; set --map soft_deleted to quarantine or keep")
    return {"tool": "plan_migration.py", "version": TOOL_VERSION, "table": table,
            "target_table": target.get("table") or target["name"],
            "source_fields": source["fields"], "target_fields": tfields, "columns": columns,
            "archived_columns": archived, "rekey": rekey, "requires": sorted(set(requires)),
            "decisions": decisions, "checks": checks}


def sql(p):
    t, tt = p["table"], p.get("target_table") or p["table"]
    new, arch, rej, old = (f"_fm_new_{t}", f"_fm_archive_{t}", f"_fm_rejected_{t}", f"_fm_old_{t}")
    spk = next((f["name"] for f in p["source_fields"] if f.get("primary_key")), None)
    key = q(spk) if spk else "rowid"
    rejects = [c["reject"] for c in p["columns"] if c.get("reject")]
    bad = " OR ".join(f"({r})" for r in rejects) or "0"
    cols = [c for c in p["columns"] if c.get("expr")]
    up = [f"-- Feature Mixer {TOOL_VERSION} migration plan for {t} (SQLite). Generated; review before use.",
          *(f"-- requires: {r} migrated first (its legacy_id is used)" for r in p["requires"]),
          "PRAGMA foreign_keys = OFF;", "BEGIN;",
          f"CREATE TABLE {q(old)} AS SELECT * FROM {q(t)};",
          f"CREATE TABLE {q(rej)} AS SELECT * FROM {q(t)} WHERE {bad};",
          f"CREATE TABLE {q(arch)} AS SELECT {key} AS _fm_key"
          + "".join(f", {q(c)}" for c in p["archived_columns"]) + f" FROM {q(t)} WHERE NOT ({bad});",
          table_ddl(new, p["target_fields"]),
          f"INSERT INTO {q(new)} ({', '.join(q(c['column']) for c in cols)})\n  SELECT "
          f"{', '.join(c['expr'] for c in cols)}\n  FROM {q(t)} WHERE NOT ({bad});"]
    for c in p["columns"]:
        if c.get("second_pass"):
            up.append(f"-- second pass for {c['column']}: fill it from the old values once keys exist")
    up += [f"DROP TABLE {q(t)};", f"ALTER TABLE {q(new)} RENAME TO {q(tt)};", "COMMIT;", "PRAGMA foreign_keys = ON;"]
    guard = "_fm_guard"
    down = [f"-- Restores {t} exactly as it was before up, from the copy up kept ({old}).",
            "-- Aborts if rows were added or removed since up ran: restoring the copy would lose them.",
            "PRAGMA foreign_keys = OFF;", "BEGIN;",
            f"CREATE TEMP TABLE {guard} (ok INTEGER CHECK (ok = 1));",
            f"INSERT INTO {guard} SELECT (SELECT count(*) FROM {q(tt)}) + (SELECT count(*) FROM {q(rej)}) = "
            f"(SELECT count(*) FROM {q(old)});",
            f"DROP TABLE {guard};",
            f"DROP TABLE {q(tt)};",
            table_ddl(t, p["source_fields"]),
            f"INSERT INTO {q(t)} SELECT * FROM {q(old)};",
            f"DROP TABLE {q(old)};", f"DROP TABLE {q(arch)};", f"DROP TABLE {q(rej)};",
            "COMMIT;", "PRAGMA foreign_keys = ON;"]
    return "\n".join(up) + "\n", "\n".join(down) + "\n"


# ---------------------------------------------------------------------------------------------
# verification on a throw-away database
# ---------------------------------------------------------------------------------------------

ROWS = 12


def _value(f, i):
    t = f.get("type")
    if f["name"].lower() in SOFT_DELETE_COLUMNS and f.get("nullable", True):
        return None if i % 4 else ("2026-02-01 10:00:00" if t in ("timestamp", "date") else 1)  # 1 in 4 deleted
    if f.get("enum"):
        vals = list(f["enum"])
        return vals[i % len(vals)]
    if f.get("primary_key"):
        return i + 1 if t in ("integer", "reference", None) else f"00000000-0000-4000-8000-{i + 1:012d}"
    if _ref_table(f):
        return (i % 4) + 1 if t in ("integer", "reference") else f"00000000-0000-4000-8000-{(i % 4) + 1:012d}"
    if t in ("integer", "reference"):
        return (i * 7) % 100
    if t == "number":
        return i * 1.5
    if t == "boolean":
        return i % 2
    if t == "uuid":
        return f"00000000-0000-4000-8000-{i + 100:012d}"
    if t in ("timestamp", "date"):
        return f"2026-01-{(i % 28) + 1:02d} 10:00:00"
    if t == "binary":
        return bytes([i % 256])
    return str(i * 3) if i % 3 == 0 else f"{f['name']} {i}"


def _edge(f):
    """A value for the last row that should not convert cleanly, or None to leave the ordinary one."""
    if f.get("primary_key"):
        return None
    if f.get("enum"):
        return "__unmapped__"
    if _ref_table(f) and f.get("type") in ("integer", "reference"):
        return 9999  # no such parent
    if f.get("type") in ("text", "unknown"):
        return "not a number"
    return None


def seed(con, p, plan_parents=True):
    t = p["table"]
    con.execute(table_ddl(t, p["source_fields"]))
    fields = p["source_fields"]
    for i in range(ROWS):
        vals = [_value(f, i) for f in fields]
        if i == ROWS - 2:  # NULL wherever the source allows it
            vals = [None if f.get("nullable", True) and not f.get("primary_key") else v for f, v in zip(fields, vals)]
        if i == ROWS - 1:
            vals = [_edge(f) if _edge(f) is not None else v for f, v in zip(fields, vals)]
        try:
            con.execute(f"INSERT INTO {q(t)} VALUES ({', '.join('?' * len(vals))})", vals)
        except sqlite3.IntegrityError:  # the source's own constraints refuse the edge value: use ordinary values
            con.execute(f"INSERT INTO {q(t)} VALUES ({', '.join('?' * len(fields))})",
                        [_value(f, i) for f in fields])
    if plan_parents:
        for parent in p["requires"]:  # stand-in for a parent already migrated: uuid id + legacy_id 1..4
            con.execute(f"CREATE TABLE {q(parent)} (id TEXT PRIMARY KEY, legacy_id INTEGER UNIQUE)")
            con.executemany(f"INSERT INTO {q(parent)} VALUES (?, ?)",
                            [(f"aaaaaaaa-0000-4000-8000-{n:012d}", n) for n in range(1, 5)])
    con.commit()


def _snapshot(con, table):
    rows = con.execute(f"SELECT * FROM {q(table)} ORDER BY 1").fetchall()
    schema = con.execute(f"PRAGMA table_info({q(table)})").fetchall()
    return len(rows), hashlib.sha256(repr(rows).encode()).hexdigest(), schema


def verify(p, up, down):
    out = {"steps": [], "passed": False, "rows": ROWS}
    if p["decisions"]:
        out["steps"].append("not run: open decisions must be settled first: " + "; ".join(p["decisions"]))
        return out
    con = sqlite3.connect(":memory:")
    t, tt = p["table"], p.get("target_table") or p["table"]
    fail = out["steps"].append
    try:
        seed(con, p)
        n0, h0, schema0 = _snapshot(con, t)
        src_rows = {r[0]: r for r in con.execute(f"SELECT * FROM {q(t)}")}
        snames = [f["name"] for f in p["source_fields"]]
        fail(f"seeded {n0} rows (ordinary, NULLs, every enum value, one edge-case row)")
        con.executescript(up)
        got = {r[1]: r[2] for r in con.execute(f"PRAGMA table_info({q(tt)})")}
        want = {f["name"]: SQLITE_TYPE.get(f.get("type") or "unknown", "TEXT") for f in p["target_fields"]}
        if got != want:
            fail(f"FAIL target schema differs: got {got}, want {want}")
            return out
        fail("target schema matches the target app's model")
        moved = con.execute(f"SELECT count(*) FROM {q(tt)}").fetchone()[0]
        rejected = con.execute(f"SELECT count(*) FROM {q('_fm_rejected_' + t)}").fetchone()[0]
        if moved + rejected != n0:
            fail(f"FAIL rows lost: {moved} migrated + {rejected} quarantined != {n0}")
            return out
        fail(f"{moved} migrated + {rejected} quarantined = {n0}: none lost")
        for c in p["columns"]:
            if not c.get("nullable", True):
                nulls = con.execute(f"SELECT count(*) FROM {q(tt)} WHERE {q(c['column'])} IS NULL").fetchone()[0]
                if nulls:
                    fail(f"FAIL {c['column']} is NOT NULL but {nulls} migrated row(s) hold NULL")
                    return out
        key = "legacy_id" if p["rekey"] else next((f["name"] for f in p["target_fields"] if f.get("primary_key")),
                                                   None)
        copied = [c for c in p["columns"] if c.get("copied") and c.get("source")]
        if key and copied:
            names = [r[1] for r in con.execute(f"PRAGMA table_info({q(tt)})")]
            wrong = 0
            for r in con.execute(f"SELECT * FROM {q(tt)}"):
                rec = dict(zip(names, r))
                orig = dict(zip(snames, src_rows.get(rec[key], ())))
                wrong += any(orig.get(c["source"]) != rec[c["column"]] for c in copied)
            if wrong:
                fail(f"FAIL {wrong} row(s) where a copied value changed")
                return out
            fail(f"copied columns arrived unchanged ({', '.join(c['column'] for c in copied)})")
        if p["rekey"]:
            dup = con.execute(f"SELECT count(*) - count(DISTINCT legacy_id) FROM {q(tt)}").fetchone()[0]
            if dup:
                fail("FAIL legacy_id is not unique")
                return out
            fail("legacy_id holds every old key once")
        for c in p["columns"]:
            if c.get("parent"):
                orphans = con.execute(f"SELECT count(*) FROM {q(tt)} WHERE {q(c['column'])} IS NOT NULL AND "
                                      f"{q(c['column'])} NOT IN (SELECT id FROM {q(c['parent'])})").fetchone()[0]
                if orphans:
                    fail(f"FAIL {c['column']}: {orphans} value(s) point at no {c['parent']} row")
                    return out
                fail(f"{c['column']} points at real {c['parent']} rows")
        # down must refuse when the migrated table changed: add a row, try, expect the guard to abort
        tcols = [f for f in p["target_fields"] if not f.get("added_by_plan")]
        tpk = next((f for f in tcols if f.get("primary_key")), None)
        probe_key = 10 ** 6 if tpk and tpk.get("type") in ("integer", "reference") else "probe-row"
        probe = [probe_key if f is tpk else _value(f, 500) for f in tcols]
        refs = {c["column"]: c["parent"] for c in p["columns"] if c.get("parent")}
        probe = [con.execute(f"SELECT id FROM {q(refs[f['name']])} LIMIT 1").fetchone()[0] if f["name"] in refs
                 else v for f, v in zip(tcols, probe)]
        con.execute(f"INSERT INTO {q(tt)} ({', '.join(q(f['name']) for f in tcols)}) VALUES "
                    f"({', '.join('?' * len(tcols))})", probe)
        con.commit()
        try:
            con.executescript(down)
            fail("FAIL down ran although a row was added after up (it would have been lost)")
            return out
        except sqlite3.IntegrityError:
            if con.in_transaction:
                con.execute("ROLLBACK")
            if tpk:
                con.execute(f"DELETE FROM {q(tt)} WHERE {q(tpk['name'])} = ?", (probe_key,))
            else:
                con.execute(f"DELETE FROM {q(tt)} WHERE rowid = (SELECT max(rowid) FROM {q(tt)})")
            con.commit()
            fail("down refuses when rows were added after up")
        con.executescript(down)
        n1, h1, schema1 = _snapshot(con, t)
        left = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE name LIKE '\\_fm\\_%' ESCAPE '\\'")]
        if (n1, h1) != (n0, h0) or schema1 != schema0 or left:
            fail(f"FAIL down did not restore the original (rows {n1}/{n0}, same content {h1 == h0}, "
                 f"same schema {schema1 == schema0}, leftovers {left})")
            return out
        fail("down restored the original: same schema, same rows")
        out["passed"] = True
        return out
    except sqlite3.Error as e:
        fail(f"FAIL SQLite error: {e}")
        return out
    finally:
        con.close()


def _load(spec):
    m = re.match(r"^([^=]+)=(.+):([^:]+)$", spec)
    if not m:
        raise ValueError(f"expected APP=INTEL_JSON:TABLE, got {spec!r}")
    app, path, table = m.groups()
    return app, find_entity(load_json(path), table)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Reversible, verified migration plans.")
    ap.add_argument("--source", required=True, metavar="APP=INTEL_JSON:TABLE")
    ap.add_argument("--target", required=True, metavar="APP=INTEL_JSON:TABLE")
    ap.add_argument("--map")
    ap.add_argument("--out", required=True)
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args(argv)
    try:
        sapp, src = _load(args.source)
        tapp, tgt = _load(args.target)
        maps = load_json(args.map) if args.map else {}
    except (OSError, ValueError) as e:
        print(f"error: {e}")
        return 2
    table = src.get("table") or src["name"]
    p = plan(src, tgt, table, maps)
    p["source_app"], p["target_app"] = sapp, tapp
    up, down = sql(p)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out + ".up.sql", "w", encoding="utf-8") as f:
        f.write(up)
    with open(args.out + ".down.sql", "w", encoding="utf-8") as f:
        f.write(down)
    if args.verify:
        p["verification"] = verify(p, up, down)
    with open(args.out + ".json", "w", encoding="utf-8") as f:
        json.dump(p, f, indent=1)
        f.write("\n")
    print(f"{sapp}.{table} -> {tapp}.{p['target_table']}")
    for c in p["columns"]:
        print(f"  {c['column']}: {c['how']}")
    if p["archived_columns"]:
        print(f"  archived (kept in _fm_archive_{table}): {', '.join(p['archived_columns'])}")
    for x in p["checks"]:
        print("  check: " + x)
    for x in p["decisions"]:
        print("  DECISION: " + x)
    if args.verify:
        for s in p["verification"]["steps"]:
            print("  verify: " + s)
        print("verified" if p["verification"]["passed"] else "NOT verified")
        return 0 if p["verification"]["passed"] else 1
    return 1 if p["decisions"] else 0


if __name__ == "__main__":
    sys.exit(main())

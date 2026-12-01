"""The database: one SQLite file, schema applied on connect, foreign keys on."""

import os
import sqlite3

SCHEMA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")


def default_path():
    """TAGNOTES_DB, else $XDG_DATA_HOME/tagnotes.db (both sources used XDG_DATA_HOME the same way, D02)."""
    data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.environ.get("TAGNOTES_DB") or os.path.join(data, "tagnotes.db")


def connect(path=None):
    db = sqlite3.connect(path or default_path())
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    with open(SCHEMA, encoding="utf-8") as f:
        db.executescript(f.read())
    return db

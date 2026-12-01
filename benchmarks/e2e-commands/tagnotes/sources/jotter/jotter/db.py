import os
import sqlite3

SCHEMA = os.path.join(os.path.dirname(__file__), "schema.sql")


def default_path():
    data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.environ.get("JOTTER_DB") or os.path.join(data, "jotter.db")


def connect(path=None):
    db = sqlite3.connect(path or default_path())
    db.row_factory = sqlite3.Row
    with open(SCHEMA, encoding="utf-8") as f:
        db.executescript(f.read())
    return db

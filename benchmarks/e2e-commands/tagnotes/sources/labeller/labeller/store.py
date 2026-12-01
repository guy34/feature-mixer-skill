import os
import sqlite3

SCHEMA = os.path.join(os.path.dirname(__file__), "schema.sql")


def connect(path=None):
    data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    db = sqlite3.connect(path or os.environ.get("LABELLER_DB") or os.path.join(data, "labeller.db"))
    with open(SCHEMA, encoding="utf-8") as f:
        db.executescript(f.read())
    return db

"""Labels on notes (rebuilt from Labeller's labels.py: the item is now a note id, D01)."""

import re
import sqlite3

VALID = re.compile(r"^[a-z0-9][a-z0-9-]{0,29}$")


def normalise(name):
    n = re.sub(r"\s+", "-", (name or "").strip().lower())
    if not VALID.match(n):
        raise ValueError(f"'{name}' is not a label: lower case letters, digits and dashes, at most 30")
    return n


def add_label(db, note_id, name):
    """Adding a label twice has no effect; labelling a note that does not exist is an error."""
    try:
        db.execute("INSERT OR IGNORE INTO label (note_id, name) VALUES (?, ?)", (note_id, normalise(name)))
    except sqlite3.IntegrityError:
        raise KeyError(f"no note {note_id}") from None
    db.commit()


def remove_label(db, note_id, name):
    """Removing a label the note does not have has no effect."""
    db.execute("DELETE FROM label WHERE note_id = ? AND name = ?", (note_id, normalise(name)))
    db.commit()


def labels_of(db, note_id):
    return [r[0] for r in db.execute("SELECT name FROM label WHERE note_id = ? ORDER BY name", (note_id,))]


def notes_with(db, name):
    """The notes carrying a label, newest first."""
    return [dict(r) for r in db.execute(
        "SELECT n.id, n.title, n.body, n.created FROM note n JOIN label l ON l.note_id = n.id "
        "WHERE l.name = ? ORDER BY n.created DESC, n.id DESC", (normalise(name),))]

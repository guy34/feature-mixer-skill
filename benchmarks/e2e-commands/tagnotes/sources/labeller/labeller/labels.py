"""Labels: normalised names, added once, found again."""

import re

VALID = re.compile(r"^[a-z0-9][a-z0-9-]{0,29}$")


def normalise(name):
    n = re.sub(r"\s+", "-", (name or "").strip().lower())
    if not VALID.match(n):
        raise ValueError(f"'{name}' is not a label: lower case letters, digits and dashes, at most 30")
    return n


def add_label(db, item, name):
    """Adding a label twice has no effect."""
    db.execute("INSERT OR IGNORE INTO label (item, name) VALUES (?, ?)", (item, normalise(name)))
    db.commit()


def remove_label(db, item, name):
    """Removing a label the item does not have has no effect."""
    db.execute("DELETE FROM label WHERE item = ? AND name = ?", (item, normalise(name)))
    db.commit()


def items_with(db, name):
    return [r[0] for r in db.execute("SELECT item FROM label WHERE name = ? ORDER BY item", (normalise(name),))]


def counts(db):
    return db.execute("SELECT name, COUNT(*) FROM label GROUP BY name ORDER BY COUNT(*) DESC, name").fetchall()

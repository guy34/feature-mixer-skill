"""Adding, listing and deleting notes."""


def add_note(db, title, body=""):
    title = (title or "").strip()
    if not title:
        raise ValueError("a note needs a title")
    cur = db.execute("INSERT INTO note (title, body) VALUES (?, ?)", (title, body or ""))
    db.commit()
    return cur.lastrowid


def list_notes(db):
    return [dict(r) for r in db.execute("SELECT id, title, body, created FROM note ORDER BY created DESC, id DESC")]


def delete_note(db, note_id):
    cur = db.execute("DELETE FROM note WHERE id = ?", (note_id,))
    db.commit()
    if cur.rowcount == 0:
        raise KeyError(f"no note {note_id}")

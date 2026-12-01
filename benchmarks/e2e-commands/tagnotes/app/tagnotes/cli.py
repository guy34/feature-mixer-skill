"""The tagnotes command (argparse; the sources' click dependency is not needed, D03)."""

import argparse
import sys

from . import db as dbmod
from .labels import add_label, labels_of, notes_with, remove_label
from .notes import add_note, delete_note, list_notes


def build_parser():
    p = argparse.ArgumentParser(prog="tagnotes", description="Short notes with labels.")
    p.add_argument("--db", help="SQLite file (default $TAGNOTES_DB, else $XDG_DATA_HOME/tagnotes.db)")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="add a note")
    a.add_argument("title")
    a.add_argument("--body", default="")
    a.add_argument("--label", action="append", default=[])
    ls = sub.add_parser("list", help="list notes, newest first")
    ls.add_argument("--label", help="only notes with this label")
    d = sub.add_parser("delete", help="delete a note and its labels")
    d.add_argument("note_id", type=int)
    lb = sub.add_parser("label", help="label a note")
    lb.add_argument("note_id", type=int)
    lb.add_argument("name")
    ul = sub.add_parser("unlabel", help="remove a label from a note")
    ul.add_argument("note_id", type=int)
    ul.add_argument("name")
    return p


def main(argv=None, out=None):
    out = out or sys.stdout
    args = build_parser().parse_args(argv)
    db = dbmod.connect(args.db)
    try:
        if args.cmd == "add":
            nid = add_note(db, args.title, args.body)
            for name in args.label:
                add_label(db, nid, name)
            print(nid, file=out)
        elif args.cmd == "list":
            for n in (notes_with(db, args.label) if args.label else list_notes(db)):
                labels = ", ".join(labels_of(db, n["id"]))
                print(f"{n['id']}\t{n['title']}" + (f"\t[{labels}]" if labels else ""), file=out)
        elif args.cmd == "delete":
            delete_note(db, args.note_id)
        elif args.cmd == "label":
            add_label(db, args.note_id, args.name)
        elif args.cmd == "unlabel":
            remove_label(db, args.note_id, args.name)
    except (KeyError, ValueError) as e:
        print(f"tagnotes: {e.args[0]}", file=sys.stderr)
        return 1
    finally:
        db.close()
    return 0

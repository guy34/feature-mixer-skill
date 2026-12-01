import unittest

from tagnotes import db as dbmod
from tagnotes.notes import add_note, delete_note, list_notes


class NotesTest(unittest.TestCase):
    def setUp(self):
        self.db = dbmod.connect(":memory:")

    def tearDown(self):
        self.db.close()

    def test_add_needs_a_title(self):
        """features: M01
        expect: a note is saved with its title and body; an empty title is refused"""
        nid = add_note(self.db, "  Groceries ", "milk")
        self.assertEqual(list_notes(self.db)[0]["title"], "Groceries")
        self.assertEqual(list_notes(self.db)[0]["id"], nid)
        with self.assertRaises(ValueError):
            add_note(self.db, "   ")

    def test_list_is_newest_first(self):
        """features: M02
        expect: notes come back newest first"""
        first = add_note(self.db, "first")
        second = add_note(self.db, "second")
        self.assertEqual([n["id"] for n in list_notes(self.db)], [second, first])

    def test_delete(self):
        """features: M03
        expect: a deleted note is gone; deleting an unknown id is an error"""
        nid = add_note(self.db, "gone soon")
        delete_note(self.db, nid)
        self.assertEqual(list_notes(self.db), [])
        with self.assertRaises(KeyError):
            delete_note(self.db, nid)

    def test_default_path_follows_the_environment(self):
        """features: M01
        expect: TAGNOTES_DB wins, else XDG_DATA_HOME/tagnotes.db"""
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": "/data", "TAGNOTES_DB": ""}):
            self.assertEqual(dbmod.default_path(), os.path.join("/data", "tagnotes.db"))
        with mock.patch.dict(os.environ, {"TAGNOTES_DB": "/x/notes.db"}):
            self.assertEqual(dbmod.default_path(), "/x/notes.db")


if __name__ == "__main__":
    unittest.main()

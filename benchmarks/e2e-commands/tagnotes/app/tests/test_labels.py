import unittest

from tagnotes import db as dbmod
from tagnotes.labels import add_label, labels_of, normalise, notes_with, remove_label
from tagnotes.notes import add_note, delete_note


class LabelsTest(unittest.TestCase):
    def setUp(self):
        self.db = dbmod.connect(":memory:")
        self.a = add_note(self.db, "a")
        self.b = add_note(self.db, "b")

    def tearDown(self):
        self.db.close()

    def test_labels_are_normalised_and_added_once(self):
        """features: M04
        expect: 'Work Stuff' becomes work-stuff; adding twice keeps one label; bad names are refused"""
        add_label(self.db, self.a, "Work Stuff")
        add_label(self.db, self.a, "work-stuff")
        self.assertEqual(labels_of(self.db, self.a), ["work-stuff"])
        for bad in ("", "-x", "a" * 31, "semi;colon"):
            with self.assertRaises(ValueError):
                normalise(bad)

    def test_labelling_a_missing_note_is_an_error(self):
        """features: M04
        expect: a label must point at a note that exists (D01)"""
        with self.assertRaises(KeyError):
            add_label(self.db, 999, "x")

    def test_remove_is_harmless_when_missing(self):
        """features: M05
        expect: removing a label takes it off; removing a missing one does nothing"""
        add_label(self.db, self.a, "x")
        remove_label(self.db, self.a, "x")
        remove_label(self.db, self.a, "x")
        self.assertEqual(labels_of(self.db, self.a), [])

    def test_find_notes_by_label_newest_first(self):
        """features: M06
        expect: only the notes with the label, newest first"""
        add_label(self.db, self.a, "x")
        add_label(self.db, self.b, "x")
        add_label(self.db, self.b, "y")
        self.assertEqual([n["id"] for n in notes_with(self.db, "X")], [self.b, self.a])
        self.assertEqual([n["id"] for n in notes_with(self.db, "y")], [self.b])

    def test_deleting_a_note_removes_its_labels(self):
        """features: M03, M04
        expect: no label is left pointing at a deleted note (D01)"""
        add_label(self.db, self.a, "x")
        delete_note(self.db, self.a)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM label").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()

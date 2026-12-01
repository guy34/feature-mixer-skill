import io
import os
import tempfile
import unittest

from tagnotes.cli import main


class JourneyTest(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)

    def tearDown(self):
        os.remove(self.path)

    def run_cli(self, *argv):
        out = io.StringIO()
        code = main(["--db", self.path, *argv], out=out)
        return code, out.getvalue()

    def test_add_label_find_unlabel_delete(self):
        """features: M01, M02, M03, M04, M05, M06
        level: journey
        expect: the core loop through the command line, on a real database file"""
        code, out = self.run_cli("add", "Buy milk", "--label", "Errands")
        self.assertEqual(code, 0)
        milk = int(out)
        _, out = self.run_cli("add", "Write report")
        report = int(out)
        self.assertEqual(self.run_cli("label", str(report), "work")[0], 0)
        _, listing = self.run_cli("list")
        self.assertEqual([ln.split("\t")[0] for ln in listing.splitlines()], [str(report), str(milk)])
        self.assertIn("[errands]", listing)
        _, found = self.run_cli("list", "--label", "WORK")
        self.assertEqual(found.splitlines(), [f"{report}\tWrite report\t[work]"])
        self.assertEqual(self.run_cli("unlabel", str(report), "work")[0], 0)
        self.assertEqual(self.run_cli("list", "--label", "work")[1], "")
        self.assertEqual(self.run_cli("delete", str(milk))[0], 0)
        self.assertEqual(self.run_cli("delete", str(milk))[0], 1)
        self.assertEqual(self.run_cli("list", "--label", "errands")[1], "")

    def test_errors_are_reported_not_raised(self):
        """features: M01, M04
        expect: an empty title or a missing note gives exit code 1 and a message"""
        self.assertEqual(self.run_cli("add", " ")[0], 1)
        self.assertEqual(self.run_cli("label", "42", "x")[0], 1)


if __name__ == "__main__":
    unittest.main()

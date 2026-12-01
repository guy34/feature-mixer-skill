"""Shared test setup: a fresh app on a throw-away SQLite file per test."""

import os
import tempfile
import unittest

from blogmix import create_app
from blogmix.db import get_db, init_db


class AppTest(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp()
        os.close(fd)
        self.app = create_app({"TESTING": True, "DATABASE": self.path, "SECRET_KEY": "test"})
        with self.app.app_context():
            init_db()
        self.client = self.app.test_client()

    def tearDown(self):
        os.unlink(self.path)

    def register(self, username, password="pw"):
        return self.client.post("/auth/register", data={"username": username, "password": password})

    def login(self, username, password="pw"):
        return self.client.post("/auth/login", data={"username": username, "password": password})

    def logout(self):
        return self.client.get("/auth/logout")

    def query(self, sql, args=()):
        with self.app.app_context():
            db = get_db()
            rows = db.execute(sql, args).fetchall()
            db.commit()
            return rows

    def post(self, title="t", body="b"):
        return self.client.post("/create", data={"title": title, "body": body})

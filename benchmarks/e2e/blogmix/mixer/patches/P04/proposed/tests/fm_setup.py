"""fm_setup.py - how the generated route tests build the app: a test secret and a throw-away database."""

import os
import tempfile

from blogmix import create_app
from blogmix.db import init_db


def make_app():
    fd, path = tempfile.mkstemp()
    os.close(fd)
    app = create_app({"TESTING": True, "DATABASE": path, "SECRET_KEY": "test"})
    with app.app_context():
        init_db()
    return app

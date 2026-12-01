"""BlogMix: Flaskr's accounts and posts (BSD-3-Clause, see NOTICE) with Microblog's follows (MIT, see NOTICE)."""

import os

from flask import Flask


def create_app(test_config=None):
    """Create and configure the app. The secret key comes from BLOGMIX_SECRET_KEY (D07); there is no
    literal fallback outside tests."""
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("BLOGMIX_SECRET_KEY"),
        DATABASE=os.path.join(app.instance_path, "blogmix.sqlite"),
    )
    if test_config is None:
        app.config.from_pyfile("config.py", silent=True)
    else:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY"):
        raise RuntimeError("set BLOGMIX_SECRET_KEY (or SECRET_KEY in instance/config.py)")
    os.makedirs(app.instance_path, exist_ok=True)

    from . import db

    db.init_app(app)

    from . import auth
    from . import blog
    from . import social

    app.register_blueprint(auth.bp)
    app.register_blueprint(blog.bp)
    app.register_blueprint(social.bp)
    app.add_url_rule("/", endpoint="index")
    return app

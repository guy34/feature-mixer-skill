"""Follow, unfollow and the feed (U04, U05).

Rebuilt from Microblog (MIT, Copyright (c) 2017 Miguel Grinberg; see NOTICE): User.follow / unfollow /
is_following / following_posts in app/models.py and the follow, unfollow and index views in
app/main/routes.py. Written for BlogMix's sqlite3 access (D05); no code is copied.
"""

from flask import Blueprint
from flask import flash
from flask import g
from flask import redirect
from flask import render_template
from flask import url_for
from werkzeug.exceptions import abort

from .auth import login_required
from .db import get_db

bp = Blueprint("social", __name__)


def _user_or_404(username):
    user = get_db().execute("SELECT id, username FROM user WHERE username = ?", (username,)).fetchone()
    if user is None:
        abort(404, f"No user named {username}.")
    return user


def following_ids(user_id):
    """Ids of the users user_id follows."""
    rows = get_db().execute("SELECT followed_id FROM follows WHERE follower_id = ?", (user_id,)).fetchall()
    return {r["followed_id"] for r in rows}


@bp.app_context_processor
def _follow_state():
    """Lets templates show Follow or Unfollow next to an author."""
    return {"following": following_ids(g.user["id"]) if g.get("user") else set()}


@bp.route("/follow/<username>", methods=("POST",))
@login_required
def follow(username):
    user = _user_or_404(username)
    if user["id"] == g.user["id"]:
        abort(400, "You cannot follow yourself.")
    db = get_db()
    db.execute("INSERT OR IGNORE INTO follows (follower_id, followed_id) VALUES (?, ?)", (g.user["id"], user["id"]))
    db.commit()
    flash(f"You are following {username}.")
    return redirect(url_for("index"))


@bp.route("/unfollow/<username>", methods=("POST",))
@login_required
def unfollow(username):
    user = _user_or_404(username)
    if user["id"] == g.user["id"]:
        abort(400, "You cannot unfollow yourself.")
    db = get_db()
    db.execute("DELETE FROM follows WHERE follower_id = ? AND followed_id = ?", (g.user["id"], user["id"]))
    db.commit()
    flash(f"You are not following {username}.")
    return redirect(url_for("index"))


@bp.route("/feed")
@login_required
def feed():
    """Posts by the people the user follows, and the user's own, newest first."""
    posts = get_db().execute(
        "SELECT p.id, title, body, created, author_id, username"
        " FROM post p JOIN user u ON p.author_id = u.id"
        " WHERE p.author_id = ? OR p.author_id IN (SELECT followed_id FROM follows WHERE follower_id = ?)"
        " ORDER BY created DESC",
        (g.user["id"], g.user["id"]),
    ).fetchall()
    return render_template("social/feed.html", posts=posts)

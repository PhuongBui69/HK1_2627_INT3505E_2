import sqlite3
from contextlib import closing

from flask import current_app, g


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL, password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS relationships (
    source_id TEXT REFERENCES users(id), target_id TEXT REFERENCES users(id),
    status TEXT NOT NULL CHECK (status IN ('accepted', 'blocked')),
    PRIMARY KEY (source_id, target_id)
);
CREATE TABLE IF NOT EXISTS posts (
    id TEXT PRIMARY KEY, author_id TEXT NOT NULL REFERENCES users(id),
    content TEXT NOT NULL, visibility TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS refresh_families (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
    active_jti TEXT NOT NULL, expires_at INTEGER NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0
);
"""


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db(path):
    with closing(connect(path)) as db:
        db.executescript(SCHEMA)


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def get_post(post_id):
    return get_db().execute(
        """
        SELECT posts.*, users.display_name
        FROM posts JOIN users ON users.id = posts.author_id
        WHERE posts.id = ?
        """,
        (post_id,),
    ).fetchone()


def can_read(post, user_id):
    owner = post["author_id"]
    if owner == user_id:
        return True
    states = {
        row["status"]
        for row in get_db().execute(
            """
            SELECT status FROM relationships
            WHERE (source_id = ? AND target_id = ?)
               OR (source_id = ? AND target_id = ?)
            """,
            (owner, user_id, user_id, owner),
        )
    }
    return "blocked" not in states and (
        post["visibility"] == "public"
        or (post["visibility"] == "friends" and "accepted" in states)
    )

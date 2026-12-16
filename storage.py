"""
storage.py — the account database. Only used for people who create an account.

What is stored, and how:

  users        username (plain: it is the login), password hash (scrypt,
               salted, never the password itself)
  sessions     a hash of each sign-in token, so a leaked database can't be
               used to sign in
  charts       everything personal (name, birth date, time, place,
               coordinates, notes, labels) encrypted as one blob with
               Fernet (AES-128-CBC + HMAC-SHA256). Only the id, owner and
               timestamps are plain, so the server can find a user's rows.
  comparisons  references to two of the user's charts, the relationship
               type and an encrypted label. Birth data is never copied
               into a comparison.

The encryption key lives in instance/storage.key, created on first use with
owner-only permissions where the OS supports it. Anyone with both the
database and the key can read the data, so keep the instance folder private
and back it up separately from the database.

Every query that reads or changes a chart or comparison includes the
owner's user id, so one account can never reach another account's rows.
"""

import hashlib
import json
import os
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

INSTANCE = Path(__file__).resolve().parent / "instance"
MAX_CHARTS = 50
SESSION_DAYS = 30

_lock = threading.Lock()


class StorageError(RuntimeError):
    pass


class LimitReached(StorageError):
    pass


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _read_or_create_key(path, factory):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        # O_EXCL: if two processes start at once, only one creates the key.
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return path.read_bytes()
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(factory())
    return path.read_bytes()


class Store:
    def __init__(self, folder=INSTANCE):
        self.folder = Path(folder)
        self.path = self.folder / "accounts.sqlite"
        self.cipher = Fernet(_read_or_create_key(self.folder / "storage.key", Fernet.generate_key))
        with self.connect() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        """One connection per operation, always closed (autocommit unless BEGIN is used)."""
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            yield db
        finally:
            db.close()

    # ---------------- encryption ----------------

    def seal(self, data):
        return self.cipher.encrypt(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def open(self, blob):
        try:
            return json.loads(self.cipher.decrypt(blob).decode("utf-8"))
        except InvalidToken as failure:
            raise StorageError("Stored data could not be decrypted (wrong key?).") from failure

    # ---------------- users ----------------

    def create_user(self, username, password_hash):
        user_id = secrets.token_urlsafe(16)
        try:
            with self.connect() as db:
                db.execute("INSERT INTO users (id, username, password_hash, created_at) VALUES (?, ?, ?, ?)",
                           (user_id, username, password_hash, _now()))
        except sqlite3.IntegrityError as failure:
            raise StorageError("That username is taken.") from failure
        return user_id

    def user_by_name(self, username):
        with self.connect() as db:
            return db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

    def user_by_id(self, user_id):
        with self.connect() as db:
            return db.execute("SELECT id, username, created_at FROM users WHERE id = ?", (user_id,)).fetchone()

    def delete_user(self, user_id):
        """Deletes the account; charts, comparisons and sessions go with it (cascade)."""
        with self.connect() as db:
            db.execute("DELETE FROM users WHERE id = ?", (user_id,))

    # ---------------- sessions ----------------

    @staticmethod
    def _token_hash(token):
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def create_session(self, user_id):
        token = secrets.token_urlsafe(32)
        expires = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.connect() as db:
            db.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                       (self._token_hash(token), user_id, expires))
        return token

    def session_user(self, token):
        if not token or len(token) > 100:
            return None
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.connect() as db:
            row = db.execute("SELECT user_id FROM sessions WHERE token_hash = ? AND expires_at > ?",
                             (self._token_hash(token), now)).fetchone()
        return row["user_id"] if row else None

    def end_session(self, token):
        with self.connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (self._token_hash(token),))

    # ---------------- charts ----------------

    def _chart(self, row):
        return {"id": row["id"], "created_at": row["created_at"], "updated_at": row["updated_at"],
                **self.open(row["data"])}

    def list_charts(self, user_id):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM charts WHERE user_id = ? ORDER BY created_at DESC, rowid DESC",
                              (user_id,)).fetchall()
        return [self._chart(row) for row in rows]

    def count_charts(self, user_id):
        with self.connect() as db:
            return db.execute("SELECT COUNT(*) FROM charts WHERE user_id = ?", (user_id,)).fetchone()[0]

    def get_chart(self, user_id, chart_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM charts WHERE id = ? AND user_id = ?", (chart_id, user_id)).fetchone()
        return self._chart(row) if row else None

    def add_chart(self, user_id, data):
        chart_id = secrets.token_urlsafe(12)
        now = _now()
        # The count and the insert happen in one write transaction, so two
        # requests at once can't both squeeze in as the 50th chart.
        with _lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                count = db.execute("SELECT COUNT(*) FROM charts WHERE user_id = ?", (user_id,)).fetchone()[0]
                if count >= MAX_CHARTS:
                    raise LimitReached(f"You can save up to {MAX_CHARTS} charts. Delete one to add another.")
                if data.get("is_self"):
                    self._clear_self(db, user_id)
                db.execute("INSERT INTO charts (id, user_id, data, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                           (chart_id, user_id, self.seal(data), now, now))
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
        return chart_id

    def _clear_self(self, db, user_id):
        """Only one chart can be marked as the account holder's own."""
        for row in db.execute("SELECT id, data FROM charts WHERE user_id = ?", (user_id,)).fetchall():
            data = self.open(row["data"])
            if data.get("is_self"):
                data["is_self"] = False
                db.execute("UPDATE charts SET data = ? WHERE id = ? AND user_id = ?",
                           (self.seal(data), row["id"], user_id))

    def update_chart(self, user_id, chart_id, data):
        with _lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                exists = db.execute("SELECT 1 FROM charts WHERE id = ? AND user_id = ?",
                                    (chart_id, user_id)).fetchone()
                if not exists:
                    db.execute("ROLLBACK")
                    return False
                if data.get("is_self"):
                    self._clear_self(db, user_id)
                db.execute("UPDATE charts SET data = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                           (self.seal(data), _now(), chart_id, user_id))
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
        return True

    def delete_chart(self, user_id, chart_id):
        with self.connect() as db:
            cursor = db.execute("DELETE FROM charts WHERE id = ? AND user_id = ?", (chart_id, user_id))
        return cursor.rowcount > 0

    # ---------------- comparisons ----------------

    def list_comparisons(self, user_id):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM comparisons WHERE user_id = ? ORDER BY created_at DESC, rowid DESC",
                              (user_id,)).fetchall()
        return [{"id": r["id"], "chart_a": r["chart_a"], "chart_b": r["chart_b"],
                 "relationship_type": r["relationship_type"], "created_at": r["created_at"],
                 **self.open(r["data"])} for r in rows]

    def add_comparison(self, user_id, chart_a, chart_b, relationship_type, label):
        # Both charts must belong to this user: checked inside the insert.
        comparison_id = secrets.token_urlsafe(12)
        with self.connect() as db:
            owned = db.execute("SELECT COUNT(*) FROM charts WHERE user_id = ? AND id IN (?, ?)",
                               (user_id, chart_a, chart_b)).fetchone()[0]
            if owned != (1 if chart_a == chart_b else 2):
                return None
            db.execute("INSERT INTO comparisons (id, user_id, chart_a, chart_b, relationship_type, data, created_at)"
                       " VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (comparison_id, user_id, chart_a, chart_b, relationship_type,
                        self.seal({"label": label}), _now()))
        return comparison_id

    def update_comparison(self, user_id, comparison_id, relationship_type, label):
        with self.connect() as db:
            cursor = db.execute("UPDATE comparisons SET relationship_type = ?, data = ? WHERE id = ? AND user_id = ?",
                                (relationship_type, self.seal({"label": label}), comparison_id, user_id))
        return cursor.rowcount > 0

    def delete_comparison(self, user_id, comparison_id):
        with self.connect() as db:
            cursor = db.execute("DELETE FROM comparisons WHERE id = ? AND user_id = ?", (comparison_id, user_id))
        return cursor.rowcount > 0


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS charts (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    data BLOB NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS charts_by_user ON charts(user_id);
CREATE TABLE IF NOT EXISTS comparisons (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    chart_a TEXT NOT NULL REFERENCES charts(id) ON DELETE CASCADE,
    chart_b TEXT NOT NULL REFERENCES charts(id) ON DELETE CASCADE,
    relationship_type TEXT NOT NULL,
    data BLOB NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS comparisons_by_user ON comparisons(user_id);
"""

"""Small durable job/document store for a single-server AudioDoc installation."""
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


class RuntimeStore:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS records (
                kind TEXT, id TEXT, owner TEXT NOT NULL, payload TEXT NOT NULL,
                created REAL NOT NULL, PRIMARY KEY(kind, id))""")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            with db:
                yield db
        finally:
            db.close()

    def put(self, kind, record_id, owner, payload, created=None):
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO records VALUES (?, ?, ?, ?, ?)",
                (kind, record_id, owner, json.dumps(payload), time.time() if created is None else created),
            )

    def get(self, kind, record_id, owner):
        with self.connect() as db:
            row = db.execute(
                "SELECT payload FROM records WHERE kind=? AND id=? AND owner=?",
                (kind, record_id, owner),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def records(self, kind, owner=None):
        with self.connect() as db:
            query = "SELECT id, owner, payload, created FROM records WHERE kind=?"
            params = [kind]
            if owner is not None:
                query += " AND owner=?"
                params.append(owner)
            rows = db.execute(query, params).fetchall()
        return [(key, owner, json.loads(payload), created) for key, owner, payload, created in rows]

    def delete(self, kind, record_id):
        with self.connect() as db:
            db.execute("DELETE FROM records WHERE kind=? AND id=?", (kind, record_id))

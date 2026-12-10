"""A small namespaced JSON store for session metadata and local experiment state."""
import json
import sqlite3
from pathlib import Path
from threading import RLock


class SQLiteStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        with self._connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS kv (namespace TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(namespace,key))")

    def _connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def get(self, namespace: str, key: str, default=None):
        with self._lock, self._connect() as db:
            row = db.execute("SELECT value FROM kv WHERE namespace=? AND key=?", (namespace, key)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, namespace: str, key: str, value) -> None:
        encoded = json.dumps(value, ensure_ascii=False)
        with self._lock, self._connect() as db:
            db.execute("INSERT INTO kv VALUES(?,?,?) ON CONFLICT(namespace,key) DO UPDATE SET value=excluded.value", (namespace, key, encoded))

    def delete(self, namespace: str, key: str) -> bool:
        with self._lock, self._connect() as db:
            cursor = db.execute("DELETE FROM kv WHERE namespace=? AND key=?", (namespace, key))
            return cursor.rowcount > 0

"""Bounded local storage for completed evidence collection."""

from hashlib import sha256
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from time import time


CHECKPOINT_PATH = Path(__file__).resolve().parents[1] / "logs" / "research-checkpoints.db"
MAX_BYTES = 256_000
TTL_SECONDS = 86_400
MAX_CHECKPOINTS = 32
SCHEMA_VERSION = 2


class ResearchCheckpoints:
    def __init__(self, path: Path) -> None:
        self.path = path

    @staticmethod
    def key(request: str, workspace: str, directory: str) -> str:
        return sha256(json.dumps([SCHEMA_VERSION, workspace, directory, request]).encode()).hexdigest()

    def _open(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=1)
        db.execute("CREATE TABLE IF NOT EXISTS checkpoint (key TEXT PRIMARY KEY, saved REAL NOT NULL, payload TEXT NOT NULL)")
        return db

    def load(self, key: str) -> dict | None:
        if not self.path.is_file():
            return None
        with closing(self._open()) as db:
            row = db.execute("SELECT payload FROM checkpoint WHERE key=? AND saved>=?", (key, time() - TTL_SECONDS)).fetchone()
        return json.loads(row[0]) if row and len(row[0]) <= MAX_BYTES else None

    def save(self, key: str, payload: dict) -> None:
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if len(encoded.encode("utf-8")) > MAX_BYTES:
            raise ValueError("Research checkpoint exceeds its storage limit")
        with closing(self._open()) as db, db:
            db.execute("DELETE FROM checkpoint WHERE saved<?", (time() - TTL_SECONDS,))
            db.execute("INSERT OR REPLACE INTO checkpoint VALUES (?, ?, ?)", (key, time(), encoded))
            db.execute("DELETE FROM checkpoint WHERE key IN (SELECT key FROM checkpoint ORDER BY saved DESC LIMIT -1 OFFSET ?)",
                       (MAX_CHECKPOINTS,))

    def remove(self, key: str) -> None:
        if not self.path.is_file():
            return
        with closing(self._open()) as db, db:
            db.execute("DELETE FROM checkpoint WHERE key=?", (key,))

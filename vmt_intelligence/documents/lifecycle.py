"""Document registry and durable ingestion queue for VMT Intelligence."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
from threading import Event, Lock, Thread
import time
from typing import Callable
from uuid import uuid4


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class DocumentStore:
    """Small, durable single-host document registry and job queue.

    SQLite connections are scoped to individual operations. The store is
    intentionally single-host; use a shared queue/database service before
    scaling ingestion workers across machines.
    """

    def __init__(self, database: Path, documents_root: Path, archive_root: Path):
        self.database = Path(database)
        self.documents_root = Path(documents_root).resolve()
        self.archive_root = Path(archive_root).resolve()
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.documents_root.mkdir(parents=True, exist_ok=True)
        self.archive_root.mkdir(parents=True, exist_ok=True)
        self._init_lock = Lock()
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    relative_path TEXT NOT NULL,
                    storage_path TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL CHECK(size_bytes >= 0),
                    sha256 TEXT NOT NULL,
                    classification TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    version INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    archived_at TEXT,
                    error TEXT
                );
                CREATE INDEX IF NOT EXISTS documents_status_idx
                    ON documents(status, updated_at);
                CREATE TABLE IF NOT EXISTS ingestion_jobs (
                    id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL REFERENCES documents(id),
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL DEFAULT 3,
                    available_at REAL NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    error TEXT
                );
                CREATE INDEX IF NOT EXISTS ingestion_jobs_claim_idx
                    ON ingestion_jobs(status, available_at, created_at);
            """)

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.database, timeout=30)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA busy_timeout=30000")
            db.execute("PRAGMA journal_mode=WAL")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _document(row):
        if row is None:
            return None
        return {key: row[key] for key in (
            "id", "filename", "relative_path", "content_type", "size_bytes",
            "sha256", "classification", "description", "status", "version",
            "created_at", "updated_at", "archived_at", "error"
        )}

    def create_document(self, *, document_id: str, filename: str, relative_path: str,
                        storage_path: Path, content_type: str, size_bytes: int,
                        sha256: str, classification: str, description: str,
                        max_attempts: int = 3):
        now = utc_now()
        job_id = uuid4().hex
        with self._connect() as db:
            db.execute(
                """INSERT INTO documents
                (id, filename, relative_path, storage_path, content_type, size_bytes,
                 sha256, classification, description, status, version, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', 1, ?, ?)""",
                (document_id, filename, relative_path, str(storage_path), content_type,
                 size_bytes, sha256, classification, description, now, now),
            )
            db.execute(
                """INSERT INTO ingestion_jobs
                (id, document_id, status, attempts, max_attempts, available_at, created_at, updated_at)
                VALUES (?, ?, 'queued', 0, ?, ?, ?, ?)""",
                (job_id, document_id, max_attempts, time.time(), now, now),
            )
        return self.get_document(document_id)

    def get_document(self, document_id: str):
        with self._connect() as db:
            return self._document(db.execute(
                "SELECT * FROM documents WHERE id=?", (document_id,)
            ).fetchone())

    def get_storage_path(self, document_id: str) -> Path | None:
        with self._connect() as db:
            row = db.execute("SELECT storage_path FROM documents WHERE id=?",
                             (document_id,)).fetchone()
        return Path(row["storage_path"]) if row else None

    def list_documents(self, *, status: str | None = None, limit: int = 50, offset: int = 0):
        query = "SELECT * FROM documents"
        args = []
        if status:
            query += " WHERE status=?"
            args.append(status)
        query += " ORDER BY created_at DESC, id LIMIT ? OFFSET ?"
        args.extend((limit, offset))
        with self._connect() as db:
            rows = db.execute(query, args).fetchall()
        return [self._document(row) for row in rows]

    def list_jobs(self, *, limit: int = 50):
        with self._connect() as db:
            rows = db.execute(
                """SELECT j.id, j.document_id, j.status, j.attempts, j.max_attempts,
                          j.created_at, j.updated_at, j.error
                   FROM ingestion_jobs j ORDER BY j.created_at DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def claim_job(self, *, lease_seconds: int = 900):
        now = time.time()
        stamp = utc_now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT * FROM ingestion_jobs
                   WHERE attempts < max_attempts AND (
                     (status='queued' AND available_at <= ?) OR
                     (status='running' AND updated_at <= ?)
                   )
                   ORDER BY created_at LIMIT 1""",
                (now, datetime.fromtimestamp(now - lease_seconds, timezone.utc).isoformat()),
            ).fetchone()
            if row is None:
                return None
            db.execute(
                "UPDATE ingestion_jobs SET status='running', attempts=attempts+1, updated_at=?, error=NULL WHERE id=?",
                (stamp, row["id"]),
            )
            db.execute(
                "UPDATE documents SET status='processing', updated_at=?, error=NULL WHERE id=?",
                (stamp, row["document_id"]),
            )
            claimed = db.execute("SELECT * FROM ingestion_jobs WHERE id=?",
                                 (row["id"],)).fetchone()
            return dict(claimed)

    def complete_job(self, job_id: str, document_id: str):
        now = utc_now()
        with self._connect() as db:
            changed = db.execute(
                "UPDATE ingestion_jobs SET status='succeeded', updated_at=?, error=NULL WHERE id=? AND status='running'",
                (now, job_id),
            ).rowcount
            if changed:
                db.execute("UPDATE documents SET status='indexed', updated_at=?, error=NULL WHERE id=? AND status='processing'",
                           (now, document_id))

    def fail_job(self, job: dict, error: str):
        now = utc_now()
        retry = job["attempts"] < job["max_attempts"]
        status = "queued" if retry else "failed"
        delay = min(2 ** job["attempts"], 300) if retry else 0
        message = error[:1000]
        with self._connect() as db:
            changed = db.execute(
                "UPDATE ingestion_jobs SET status=?, available_at=?, updated_at=?, error=? WHERE id=? AND status='running'",
                (status, time.time() + delay, now, message, job["id"]),
            ).rowcount
            if changed:
                db.execute(
                    "UPDATE documents SET status=?, updated_at=?, error=? WHERE id=? AND status != 'archived'",
                    (status, now, message, job["document_id"]),
                )

    def retry_document(self, document_id: str, *, max_attempts: int = 3):
        now = utc_now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status FROM documents WHERE id=?", (document_id,)).fetchone()
            if row is None:
                return None
            if row["status"] not in {"failed"}:
                raise ValueError("Only failed documents can be retried.")
            job_id = uuid4().hex
            db.execute(
                """INSERT INTO ingestion_jobs
                (id, document_id, status, attempts, max_attempts, available_at, created_at, updated_at)
                VALUES (?, ?, 'queued', 0, ?, ?, ?, ?)""",
                (job_id, document_id, max_attempts, time.time(), now, now),
            )
            db.execute("UPDATE documents SET status='queued', updated_at=?, error=NULL WHERE id=?",
                       (now, document_id))
        return self.get_document(document_id)

    def archive_document(self, document_id: str):
        """Move source out of the indexed tree before marking it archived."""
        with self._connect() as db:
            row = db.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
        if row is None:
            return None
        if row["status"] == "archived":
            return self._document(row)
        source = Path(row["storage_path"]).resolve()
        if not source.is_relative_to(self.documents_root):
            raise ValueError("Document storage path is outside the managed document directory.")
        target_dir = self.archive_root / document_id
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / row["filename"]
        if source.exists():
            os.replace(source, target)
        now = utc_now()
        try:
            with self._connect() as db:
                db.execute(
                    """UPDATE documents SET storage_path=?, status='archived',
                       archived_at=?, updated_at=?, error=NULL WHERE id=?""",
                    (str(target), now, now, document_id),
                )
                db.execute(
                    "UPDATE ingestion_jobs SET status='cancelled', updated_at=? WHERE document_id=? AND status IN ('queued','running')",
                    (now, document_id),
                )
        except Exception:
            if target.exists() and not source.exists():
                source.parent.mkdir(parents=True, exist_ok=True)
                os.replace(target, source)
            raise
        return self.get_document(document_id)


class DocumentWorker:
    """Single-host background worker consuming the durable SQLite job queue."""

    def __init__(self, store: DocumentStore, engine_factory: Callable, service_lock,
                 *, poll_seconds: float = 1.0):
        self.store = store
        self.engine_factory = engine_factory
        self.service_lock = service_lock
        self.poll_seconds = poll_seconds
        self._stop = Event()
        self._thread: Thread | None = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = Thread(target=self._run, name="vmt-document-ingestion", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)

    def _run(self):
        while not self._stop.is_set():
            job = self.store.claim_job()
            if job is None:
                self._stop.wait(self.poll_seconds)
                continue
            try:
                document = self.store.get_document(job["document_id"])
                if document is None:
                    raise RuntimeError("Queued document record no longer exists.")
                engine = self.engine_factory()
                with self.service_lock:
                    counts = engine.refresh()
                    engine.load()
                    search = getattr(engine, "search", None)
                    chunks = getattr(search, "chunks", [])
                    found = any(chunk.source == document["relative_path"] for chunk in chunks)
                if not found:
                    raise RuntimeError(
                        "The file was processed but produced no searchable text. "
                        "Check whether it is scanned, empty or unsupported by the parser."
                    )
                self.store.complete_job(job["id"], job["document_id"])
            except Exception as exc:
                self.store.fail_job(job, f"{type(exc).__name__}: {exc}")

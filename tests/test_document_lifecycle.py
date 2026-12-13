import tempfile
import unittest
from pathlib import Path
from threading import RLock
from time import monotonic, sleep
from types import SimpleNamespace

from vmt_intelligence.documents.lifecycle import DocumentStore, DocumentWorker


class DocumentStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.documents = root / "documents"
        self.archive = root / "archive"
        self.store = DocumentStore(root / "metadata.sqlite3", self.documents, self.archive)
        self.addCleanup(self.temp.cleanup)

    def create(self):
        document_id = "doc-001"
        folder = self.documents / document_id
        folder.mkdir(parents=True)
        source = folder / "policy.txt"
        source.write_text("Retention is seven years.", encoding="utf-8")
        return self.store.create_document(
            document_id=document_id, filename="policy.txt",
            relative_path="doc-001/policy.txt", storage_path=source,
            content_type="text/plain", size_bytes=25, sha256="a" * 64,
            classification="internal", description="Records policy", owner="Records Office",
        )

    def test_create_document_enqueues_durable_job(self):
        doc = self.create()
        self.assertEqual(doc["status"], "queued")
        self.assertEqual(doc["classification"], "internal")
        self.assertEqual(doc["owner"], "Records Office")
        self.assertEqual(len(self.store.list_versions(doc["id"])), 1)
        jobs = self.store.list_jobs()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["status"], "queued")

    def test_claim_and_complete_job_updates_document(self):
        doc = self.create()
        job = self.store.claim_job()
        self.assertEqual(job["document_id"], doc["id"])
        self.assertEqual(job["attempts"], 1)
        self.assertEqual(self.store.get_document(doc["id"])["status"], "processing")
        self.store.complete_job(job["id"], doc["id"])
        self.assertEqual(self.store.get_document(doc["id"])["status"], "indexed")
        self.assertEqual(self.store.list_jobs()[0]["status"], "succeeded")

    def test_failed_job_can_be_retried(self):
        doc = self.create()
        job = self.store.claim_job()
        self.store.fail_job(job, "simulated parser failure")
        self.assertEqual(self.store.get_document(doc["id"])["status"], "queued")
        with self.store._connect() as db:
            db.execute("UPDATE ingestion_jobs SET available_at=0")
        next_job = self.store.claim_job()
        self.store.fail_job(next_job, "second failure")
        with self.store._connect() as db:
            db.execute("UPDATE ingestion_jobs SET available_at=0")
        final_job = self.store.claim_job()
        self.assertIsNotNone(final_job)
        self.store.fail_job(final_job, "final failure")
        self.assertEqual(self.store.get_document(doc["id"])["status"], "failed")
        retried = self.store.retry_document(doc["id"])
        self.assertEqual(retried["status"], "queued")

    def test_archive_moves_file_outside_indexed_root(self):
        doc = self.create()
        archived = self.store.archive_document(doc["id"])
        self.assertEqual(archived["status"], "archived")
        self.assertFalse((self.documents / "doc-001" / "policy.txt").exists())
        self.assertTrue((self.archive / "doc-001" / "versions" / "v1" / "policy.txt").exists())
        self.assertEqual(self.store.archive_document(doc["id"])["status"], "archived")

    def test_acl_is_fail_closed_until_indexed_and_revoked_on_version_change(self):
        doc = self.create()
        self.assertEqual(self.store.accessible_sources("default"), set())
        self.assertEqual(self.store.accessible_sources("other"), set())
        job = self.store.claim_job()
        self.store.complete_job(job["id"], doc["id"])
        self.assertEqual(self.store.accessible_sources("default"), {"doc-001/policy.txt"})
        self.assertEqual(self.store.accessible_sources("other"), set())
        self.store.set_document_acl(doc["id"], ["other"])
        self.assertEqual(self.store.accessible_sources("default"), set())
        self.assertEqual(self.store.accessible_sources("other"), {"doc-001/policy.txt"})
        staged = self.documents / ".staging" / "replacement.upload"
        staged.parent.mkdir(parents=True)
        staged.write_text("Replacement content.", encoding="utf-8")
        self.store.add_version(doc["id"], staged, content_type="text/plain",
                               size_bytes=20, sha256="c" * 64)
        # Old passages are immediately excluded while the new version is queued.
        self.assertEqual(self.store.accessible_sources("other"), set())
        job = self.store.claim_job()
        self.store.complete_job(job["id"], doc["id"])
        self.assertEqual(self.store.accessible_sources("other"), {"doc-001/policy.txt"})
        self.store.archive_document(doc["id"])
        self.assertEqual(self.store.accessible_sources("other"), set())

    def test_list_supports_status_filter_and_pagination(self):
        self.create()
        self.assertEqual(len(self.store.list_documents(status="queued", limit=1)), 1)
        self.assertEqual(self.store.list_documents(status="indexed"), [])


    def test_background_worker_processes_queued_document(self):
        doc = self.create()
        class Engine:
            search = None
            def refresh(self):
                return {"updated": 1, "failed": 0}
            def load(self):
                self.search = SimpleNamespace(chunks=[SimpleNamespace(source=doc["relative_path"])])
                return self.search.chunks
        engine = Engine()
        worker = DocumentWorker(self.store, lambda: engine, RLock(), poll_seconds=0.02)
        worker.start()
        deadline = monotonic() + 3
        try:
            while monotonic() < deadline:
                if self.store.get_document(doc["id"])["status"] == "indexed":
                    break
                sleep(0.02)
        finally:
            worker.stop()
        self.assertEqual(self.store.get_document(doc["id"])["status"], "indexed")
        self.assertEqual(self.store.list_jobs()[0]["status"], "succeeded")


    def test_new_version_preserves_previous_file_and_updates_current(self):
        doc = self.create()
        staged = self.documents / ".staging" / "next.upload"
        staged.parent.mkdir(parents=True)
        staged.write_text("Retention is ten years.", encoding="utf-8")
        updated = self.store.add_version(
            doc["id"], staged, content_type="text/plain",
            size_bytes=23, sha256="b" * 64,
        )
        self.assertEqual(updated["version"], 2)
        self.assertEqual(updated["status"], "queued")
        self.assertEqual((self.documents / doc["relative_path"]).read_text(), "Retention is ten years.")
        self.assertEqual((self.archive / doc["id"] / "versions" / "v1" / "policy.txt").read_text(),
                         "Retention is seven years.")
        self.assertEqual([v["version"] for v in self.store.list_versions(doc["id"])], [2, 1])


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path

from vmt_intelligence.documents.lifecycle import DocumentStore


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
            content_type="text/plain", size_bytes=26, sha256="a" * 64,
            classification="internal", description="Records policy",
        )

    def test_create_document_enqueues_durable_job(self):
        doc = self.create()
        self.assertEqual(doc["status"], "queued")
        self.assertEqual(doc["classification"], "internal")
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
        self.store.fail_job(self.store.claim_job(), "final failure")
        self.assertEqual(self.store.get_document(doc["id"])["status"], "failed")
        retried = self.store.retry_document(doc["id"])
        self.assertEqual(retried["status"], "queued")

    def test_archive_moves_file_outside_indexed_root(self):
        doc = self.create()
        archived = self.store.archive_document(doc["id"])
        self.assertEqual(archived["status"], "archived")
        self.assertFalse((self.documents / "doc-001" / "policy.txt").exists())
        self.assertTrue((self.archive / "doc-001" / "policy.txt").exists())
        self.assertEqual(self.store.archive_document(doc["id"])["status"], "archived")

    def test_list_supports_status_filter_and_pagination(self):
        self.create()
        self.assertEqual(len(self.store.list_documents(status="queued", limit=1)), 1)
        self.assertEqual(self.store.list_documents(status="indexed"), [])


if __name__ == "__main__":
    unittest.main()

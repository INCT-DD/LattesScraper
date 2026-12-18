import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import AsyncMock
from zipfile import ZipFile

from lattes_pdf.batch import export_batch
from lattes_pdf.exporter import CurriculumExportError
from lattes_pdf.importer import CurriculumEntry, ImportResult
from lattes_pdf.jobs import JobConflictError, JobManager


PDF = b"%PDF-1.4 automated test content"
MANUAL_PDF = b"%PDF-1.4\nmanual test content\n%%EOF\n"


class ManualReviewTests(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.exporter = AsyncMock(
            side_effect=[
                PDF,
                CurriculumExportError("Verification required"),
                PDF,
            ],
        )

        async def runner(job, on_progress):

            return await export_batch(
                job.pending_entries,
                job.directory / "pdfs",
                self.exporter,
                delay_seconds=0,
                on_progress=on_progress,
            )

        self.manager = JobManager(
            Path(directory.name),
            runner=runner,
        )

        self.entries = tuple(
            CurriculumEntry(
                name=f"Professor {number}",
                lattes_id=f"{number:016d}",
                url=(
                    "https://busca-cv-lattes.cnpq.br/curriculo/"
                    f"{number:016d}"
                ),
            )
            for number in range(1, 4)
        )

        self.job = self.manager.create(
            ImportResult(self.entries, ())
        )

    async def pause_job(self):

        self.manager.start(self.job.id)
        await self.job.task

        self.assertEqual(self.job.status, "paused")

    async def test_resume_only_pending_curricula(self):

        await self.pause_job()

        partial = self.job.archive_path

        self.manager.attach_manual_pdf(
            self.job.id,
            self.entries[1].lattes_id,
            MANUAL_PDF,
        )

        self.assertEqual(self.job.exported, 2)

        self.manager.resume(self.job.id)
        await self.job.task

        self.assertEqual(self.job.status, "completed")
        self.assertEqual(self.job.exported, 3)
        self.assertEqual(self.exporter.await_count, 3)

        self.assertTrue(partial.is_file())
        self.assertNotEqual(partial, self.job.archive_path)

        with ZipFile(self.job.archive_path) as archive:

            self.assertIsNone(archive.testzip())

            report = json.loads(
                archive.read("relatorio.json")
            )

            self.assertEqual(
                report["curriculos"][1]["origem"],
                "manual",
            )

            self.assertEqual(
                report["resumo"]["exportados"], 3
            )

    async def test_cannot_resume_before_review(self):

        await self.pause_job()

        with self.assertRaises(JobConflictError):
            self.manager.resume(self.job.id)

        self.assertEqual(self.exporter.await_count, 2)

    async def test_invalid_manual_pdf(self):

        await self.pause_job()

        with self.assertRaises(ValueError):
            self.manager.attach_manual_pdf(
                self.job.id,
                self.entries[1].lattes_id,
                b"invalid pdf",
            )

        self.assertEqual(self.job.exported, 1)

    async def test_wrong_curriculum_rejected(self):

        await self.pause_job()

        with self.assertRaises(ValueError):
            self.manager.attach_manual_pdf(
                self.job.id,
                self.entries[0].lattes_id,
                MANUAL_PDF,
            )

    async def test_manual_upload_requires_paused_job(self):

        with self.assertRaises(JobConflictError):
            self.manager.attach_manual_pdf(
                self.job.id,
                self.entries[1].lattes_id,
                MANUAL_PDF,
            )


if __name__ == "__main__":
    unittest.main()

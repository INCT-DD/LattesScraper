import asyncio
import tempfile
import unittest

from pathlib import Path
from unittest.mock import AsyncMock
from zipfile import ZipFile

from lattes_pdf.batch import export_batch
from lattes_pdf.exporter import CurriculumExportError
from lattes_pdf.importer import CurriculumEntry, ImportResult
from lattes_pdf.jobs import JobConflictError, JobManager


PDF = b"%PDF-1.4 sample content"


def imported_curricula(count=2):

    entries = []

    for number in range(1, count + 1):

        identifier = f"{number:016d}"

        entries.append(
            CurriculumEntry(
                name=f"Professor {number}",
                lattes_id=identifier,
                url=(
                    "https://busca-cv-lattes.cnpq.br/curriculo/"
                    f"{identifier}"
                ),
            )
        )

    return ImportResult(tuple(entries), ())


async def successful_runner(job, on_progress):

    return await export_batch(
        job.imported.entries,
        job.directory / "pdfs",
        AsyncMock(return_value=PDF),
        delay_seconds=0,
        on_progress=on_progress,
    )


class JobManagerTests(unittest.IsolatedAsyncioTestCase):

    def test_create_job(self):

        with tempfile.TemporaryDirectory() as directory:

            manager = JobManager(directory)
            job = manager.create(imported_curricula())

            self.assertEqual(job.status, "ready")
            self.assertEqual(job.total, 2)
            self.assertEqual(manager.get(job.id), job)
            self.assertTrue(job.directory.is_dir())

    def test_empty_job_is_rejected(self):

        with tempfile.TemporaryDirectory() as directory:

            manager = JobManager(directory)

            with self.assertRaises(ValueError):
                manager.create(ImportResult((), ()))

    async def test_job_completion(self):

        with tempfile.TemporaryDirectory() as directory:

            manager = JobManager(
                directory,
                runner=successful_runner,
            )

            job = manager.create(imported_curricula())

            manager.start(job.id)

            self.assertEqual(job.status, "running")

            await job.task

            self.assertEqual(job.status, "completed")
            self.assertEqual(job.exported, 2)
            self.assertTrue(job.archive_path.is_file())

            with ZipFile(job.archive_path) as archive:
                self.assertIsNone(archive.testzip())

            with self.assertRaises(JobConflictError):
                manager.start(job.id)

    async def test_paused_job(self):

        async def paused_runner(job, on_progress):

            exporter = AsyncMock(
                side_effect=[
                    PDF,
                    CurriculumExportError(
                        "Verification required"
                    ),
                ]
            )

            return await export_batch(
                job.imported.entries,
                job.directory / "pdfs",
                exporter,
                delay_seconds=0,
                on_progress=on_progress,
            )

        with tempfile.TemporaryDirectory() as directory:

            manager = JobManager(
                directory,
                runner=paused_runner,
            )

            job = manager.create(imported_curricula(3))

            manager.start(job.id)

            await job.task

            self.assertEqual(job.status, "paused")
            self.assertEqual(job.exported, 1)
            self.assertTrue(job.archive_path.is_file())

            self.assertEqual(
                [item.status for item in job.items],
                ["success", "requires_review", "pending"],
            )

    async def test_only_one_active_job(self):

        gate = asyncio.Event()

        async def waiting_runner(job, on_progress):

            await gate.wait()

            return await successful_runner(
                job,
                on_progress,
            )

        with tempfile.TemporaryDirectory() as directory:

            manager = JobManager(
                directory,
                runner=waiting_runner,
            )

            first = manager.create(imported_curricula())
            second = manager.create(imported_curricula())

            manager.start(first.id)

            try:

                with self.assertRaises(JobConflictError):
                    manager.start(second.id)

                self.assertEqual(second.status, "ready")

            finally:

                gate.set()
                await first.task

    def test_unknown_job(self):

        with tempfile.TemporaryDirectory() as directory:

            manager = JobManager(directory)

            with self.assertRaises(KeyError):
                manager.get("unknown")

    async def test_job_failure(self):

        async def failing_runner(job, on_progress):
            raise RuntimeError("Simulated failure")

        with tempfile.TemporaryDirectory() as directory:

            manager = JobManager(
                directory,
                runner=failing_runner,
            )

            job = manager.create(imported_curricula())

            with self.assertLogs("lattes_pdf.jobs", level="ERROR"):

                manager.start(job.id)
                await job.task

            self.assertEqual(job.status, "failed")
            self.assertIsNotNone(job.error)


if __name__ == "__main__":
    unittest.main()

import asyncio
import importlib.util
import tempfile
import unittest

from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock
from zipfile import ZipFile


if importlib.util.find_spec("fastapi") is None:
    raise unittest.SkipTest("Install the optional web dependencies.")

import httpx
import polars as pl

from lattes_pdf.batch import export_batch
from lattes_pdf.exporter import CurriculumExportError
from lattes_pdf.jobs import JobManager
from lattes_pdf.web import create_app


PDF = b"%PDF-1.4 sample content"


class JobApiTests(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.root = Path(directory.name)

        dataframe = pl.DataFrame({
            "Nome": ["Professor A", "Professor B"],
            "Link Lattes": [
                "http://lattes.cnpq.br/0000000000000001",
                "http://lattes.cnpq.br/0000000000000002",
            ],
        })

        spreadsheet = self.root / "test.xlsx"
        dataframe.write_excel(spreadsheet)

        self.content = spreadsheet.read_bytes()
        self.exporter = AsyncMock(return_value=PDF)

        async def runner(job, on_progress):

            return await export_batch(
                job.pending_entries,
                job.directory / "pdfs",
                self.exporter,
                delay_seconds=0,
                on_progress=on_progress,
            )

        self.manager = JobManager(
            self.root / "jobs",
            runner=runner,
        )

        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(
                app=create_app(self.manager, allow_exports=True)
            ),
            base_url="http://localhost",
        )

        self.addAsyncCleanup(self.client.aclose)

    async def create_job(self):

        response = await self.client.post(
            "/api/jobs",
            files={
                "file": (
                    "test.xlsx",
                    self.content,
                )
            },
        )

        self.assertEqual(response.status_code, 201)

        return response.json()

    async def start_job(self, job_id):

        return await self.client.post(
            f"/api/jobs/{job_id}/start",
            json={"confirmado": True},
        )

    async def test_create_does_not_start_export(self):

        job = await self.create_job()

        self.assertEqual(job["status"], "ready")
        self.assertEqual(job["validos"], 2)
        self.assertEqual(job["pendentes"], 2)

        self.exporter.assert_not_awaited()

    async def test_start_requires_confirmation(self):

        job = await self.create_job()

        response = await self.client.post(
            f"/api/jobs/{job['id']}/start",
            json={"confirmado": False},
        )

        self.assertEqual(response.status_code, 400)
        self.exporter.assert_not_awaited()

    async def test_complete_export_and_download(self):

        job = await self.create_job()
        job_id = job["id"]

        response = await self.start_job(job_id)

        self.assertEqual(response.status_code, 200)

        await self.manager.get(job_id).task

        status = await self.client.get(
            f"/api/jobs/{job_id}"
        )

        self.assertEqual(
            status.json()["status"], "completed"
        )

        self.assertEqual(status.json()["exportados"], 2)

        download = await self.client.get(
            f"/api/jobs/{job_id}/download"
        )

        self.assertEqual(download.status_code, 200)

        with ZipFile(BytesIO(download.content)) as archive:
            self.assertIsNone(archive.testzip())

    async def test_download_before_start(self):

        job = await self.create_job()

        response = await self.client.get(
            f"/api/jobs/{job['id']}/download"
        )

        self.assertEqual(response.status_code, 409)

    async def test_unknown_job(self):

        response = await self.client.get(
            "/api/jobs/unknown"
        )

        self.assertEqual(response.status_code, 404)

    async def test_untrusted_origin(self):

        response = await self.client.post(
            "/api/jobs",
            headers={"Origin": "https://example.com"},
            files={"file": ("test.xlsx", self.content)},
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(len(self.manager.jobs), 0)

    async def test_paused_job_partial_download(self):

        self.exporter.side_effect = [
            PDF,
            CurriculumExportError("Verification required"),
        ]

        job = await self.create_job()
        job_id = job["id"]

        response = await self.start_job(job_id)
        self.assertEqual(response.status_code, 200)

        await self.manager.get(job_id).task

        status = await self.client.get(
            f"/api/jobs/{job_id}"
        )

        self.assertEqual(status.json()["status"], "paused")
        self.assertEqual(status.json()["exportados"], 1)
        self.assertEqual(status.json()["verificacao"], 1)

        download = await self.client.get(
            f"/api/jobs/{job_id}/download"
        )

        self.assertEqual(download.status_code, 200)

        with ZipFile(BytesIO(download.content)) as archive:

            pdfs = [
                name for name in archive.namelist()
                if name.endswith(".pdf")
            ]

            self.assertEqual(len(pdfs), 1)

    async def test_concurrent_export_is_rejected(self):

        gate = asyncio.Event()

        async def waiting_export(entry):

            await gate.wait()

            return PDF

        self.exporter.side_effect = waiting_export

        first = await self.create_job()
        second = await self.create_job()

        await self.start_job(first["id"])

        try:

            response = await self.start_job(second["id"])

            self.assertEqual(response.status_code, 409)

        finally:

            gate.set()
            await self.manager.get(first["id"]).task


    async def test_manual_review_and_resume_api(self):

        self.exporter.side_effect = [
            PDF,
            CurriculumExportError("Verification required"),
        ]

        job = await self.create_job()
        job_id = job["id"]

        await self.start_job(job_id)
        await self.manager.get(job_id).task

        manual_url = (
            f"/api/jobs/{job_id}/manual/0000000000000002"
        )

        resume_url = f"/api/jobs/{job_id}/resume"

        response = await self.client.post(
            resume_url,
            json={"confirmado": True},
        )

        self.assertEqual(response.status_code, 409)

        manual_pdf = b"%PDF-1.4\\nmanual content\\n%%EOF\\n"

        response = await self.client.post(
            manual_url,
            data={"confirmado": "false"},
            files={"file": ("manual.pdf", manual_pdf)},
        )

        self.assertEqual(response.status_code, 400)

        response = await self.client.post(
            manual_url,
            data={"confirmado": "true"},
            files={"file": ("manual.txt", manual_pdf)},
        )

        self.assertEqual(response.status_code, 400)

        response = await self.client.post(
            manual_url,
            data={"confirmado": "true"},
            files={"file": ("manual.pdf", manual_pdf)},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["retomada_disponivel"])

        response = await self.client.post(
            resume_url,
            json={"confirmado": False},
        )

        self.assertEqual(response.status_code, 400)

        response = await self.client.post(
            resume_url,
            json={"confirmado": True},
        )

        self.assertEqual(response.status_code, 200)

        await self.manager.get(job_id).task

        self.assertEqual(
            self.manager.get(job_id).status,
            "completed",
        )

        self.assertEqual(self.exporter.await_count, 2)

        download = await self.client.get(
            f"/api/jobs/{job_id}/download"
        )

        self.assertEqual(download.status_code, 200)


    async def test_unauthorized_automation_is_blocked(self):

        job = await self.create_job()

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(
                app=create_app(
                    self.manager,
                    allow_exports=False,
                )
            ),
            base_url="http://localhost",
        ) as locked_client:

            health = await locked_client.get("/api/health")

            self.assertFalse(
                health.json()["automacao_autorizada"]
            )

            response = await locked_client.post(
                f"/api/jobs/{job['id']}/start",
                json={"confirmado": True},
            )

            self.assertEqual(response.status_code, 403)

            response = await locked_client.post(
                f"/api/jobs/{job['id']}/resume",
                json={"confirmado": True},
            )

            self.assertEqual(response.status_code, 403)

        self.exporter.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()

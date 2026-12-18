import asyncio
import importlib.util
import socket
import tempfile
import unittest

from pathlib import Path
from unittest.mock import AsyncMock
from zipfile import ZipFile


if importlib.util.find_spec("fastapi") is None:
    raise unittest.SkipTest("Install the optional web dependencies.")

import polars as pl
import uvicorn

from playwright.async_api import async_playwright, expect

from lattes_pdf.batch import export_batch
from lattes_pdf.exporter import CurriculumExportError
from lattes_pdf.jobs import JobManager
from lattes_pdf.web import create_app


class FrontendTests(unittest.IsolatedAsyncioTestCase):

    async def run_frontend_flow(self, manual=False):

        with tempfile.TemporaryDirectory() as directory:

            root = Path(directory)
            spreadsheet = root / "professors.xlsx"

            pl.DataFrame({
                "Nome": [
                    "Professor A",
                    "Professor B",
                    "Professor Invalid",
                ],
                "Link Lattes": [
                    "http://lattes.cnpq.br/0000000000000001",
                    "http://lattes.cnpq.br/0000000000000002",
                    "invalid",
                ],
            }).write_excel(spreadsheet)

            exporter = AsyncMock(
                return_value=b"%PDF-1.4 sample content"
            )

            if manual:
                exporter.side_effect = [
                    b"%PDF-1.4 sample content",
                    CurriculumExportError("Verification required"),
                ]

            async def runner(job, on_progress):

                return await export_batch(
                    job.pending_entries,
                    job.directory / "pdfs",
                    exporter,
                    delay_seconds=0,
                    on_progress=on_progress,
                )

            manager = JobManager(
                root / "jobs",
                runner=runner,
            )

            with socket.socket(
                socket.AF_INET,
                socket.SOCK_STREAM,
            ) as listener:

                listener.bind(("127.0.0.1", 0))
                listener.listen(128)

                port = listener.getsockname()[1]

                server = uvicorn.Server(
                    uvicorn.Config(
                        create_app(manager, allow_exports=True),
                        host="127.0.0.1",
                        port=port,
                        log_level="error",
                        access_log=False,
                        lifespan="off",
                    )
                )

                server_task = asyncio.create_task(
                    server.serve(sockets=[listener])
                )

                async def wait_server():
                    while not server.started:
                        if server_task.done():
                            await server_task
                        await asyncio.sleep(0.05)

                try:

                    await asyncio.wait_for(
                        wait_server(),
                        timeout=10,
                    )

                    async with async_playwright() as playwright:

                        browser = await playwright.chromium.launch(
                            headless=True
                        )

                        try:
                            page = await browser.new_page(
                                accept_downloads=True
                            )

                            errors = []

                            page.on(
                                "pageerror",
                                lambda error: errors.append(str(error)),
                            )

                            await page.goto(
                                f"http://127.0.0.1:{port}"
                            )

                            await expect(
                                page.locator("#connection")
                            ).to_have_text(
                                "Servidor local conectado"
                            )

                            await page.locator(
                                "#spreadsheet"
                            ).set_input_files(spreadsheet)

                            await page.locator(
                                "#uploadButton"
                            ).click()

                            await expect(
                                page.locator("#validCount")
                            ).to_have_text("2")

                            await expect(
                                page.locator("#invalidCount")
                            ).to_have_text("1")

                            await expect(
                                page.locator("#tableRows tr")
                            ).to_have_count(2)

                            exporter.assert_not_awaited()

                            await page.locator("#search").fill(
                                "Professor A"
                            )

                            await expect(
                                page.locator("#tableRows tr")
                            ).to_have_count(1)

                            await page.locator("#search").fill("")

                            await expect(
                                page.locator("#startButton")
                            ).to_be_disabled()

                            await page.locator(
                                "#confirmation"
                            ).check()

                            await page.locator(
                                "#startButton"
                            ).click()

                            if manual:

                                await expect(
                                    page.locator("#reviewPanel")
                                ).to_be_visible(timeout=15000)

                                await expect(
                                    page.locator("#reviewName")
                                ).to_have_text("Professor B")

                                await page.locator(
                                    "#manualPdf"
                                ).set_input_files({
                                    "name": "manual.pdf",
                                    "mimeType": "application/pdf",
                                    "buffer": b"%PDF-1.4\nmanual content\n%%EOF\n",
                                })

                                await expect(
                                    page.locator("#manualButton")
                                ).to_be_disabled()

                                await page.locator(
                                    "#manualConfirmation"
                                ).check()

                                await page.locator(
                                    "#manualButton"
                                ).click()

                                await expect(
                                    page.locator("#resumeButton")
                                ).to_be_visible()

                                await expect(
                                    page.locator("#reviewPanel")
                                ).to_be_hidden()

                                await page.locator(
                                    "#confirmation"
                                ).check()

                                await page.locator(
                                    "#resumeButton"
                                ).click()

                            await expect(
                                page.locator("#jobStatus")
                            ).to_have_text(
                                "Conclu\u00eddo",
                                timeout=15000,
                            )

                            await expect(
                                page.locator("#exportedCount")
                            ).to_have_text("2")

                            async with page.expect_download() as event:

                                await page.locator(
                                    "#downloadButton"
                                ).click()

                            download = await event.value
                            downloaded_path = await download.path()

                            with ZipFile(downloaded_path) as archive:

                                self.assertIsNone(archive.testzip())

                                pdfs = [
                                    name for name in archive.namelist()
                                    if name.endswith(".pdf")
                                ]

                                self.assertEqual(len(pdfs), 2)

                            self.assertEqual(errors, [])

                        finally:
                            await browser.close()

                finally:
                    server.should_exit = True

                    await asyncio.wait_for(
                        server_task,
                        timeout=10,
                    )


    async def test_complete_frontend_flow(self):
        await self.run_frontend_flow()

    async def test_manual_review_frontend_flow(self):
        await self.run_frontend_flow(manual=True)


if __name__ == "__main__":
    unittest.main()

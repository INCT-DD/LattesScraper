import asyncio
import importlib.util
import json
import socket
import tempfile
import unittest

from pathlib import Path
from zipfile import ZipFile

if importlib.util.find_spec("fastapi") is None:
    raise unittest.SkipTest(
        "Install the optional web dependencies."
    )

import polars as pl
import uvicorn

from playwright.async_api import async_playwright, expect

from lattes_pdf.web import create_app
from test_local_import import make_entry, make_html


class JsonFrontendTests(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        self.root = Path(temporary.name)
        self.entry = make_entry(1)

        self.spreadsheet = self.root / "professors.xlsx"
        self.html = self.root / "curriculum.html"

        pl.DataFrame({
            "Nome": [self.entry.name],
            "LATTES": [self.entry.url],
        }).write_excel(self.spreadsheet)

        self.html.write_text(
            make_html(self.entry),
            encoding="utf-8",
        )

        server_socket = socket.socket()
        server_socket.bind(("127.0.0.1", 0))

        self.addCleanup(server_socket.close)

        port = server_socket.getsockname()[1]

        self.server = uvicorn.Server(
            uvicorn.Config(
                create_app(allow_exports=False),
                log_level="error",
            )
        )

        self.server_task = asyncio.create_task(
            self.server.serve(sockets=[server_socket])
        )

        self.addAsyncCleanup(self.stop_server)

        for _ in range(200):

            if self.server.started:
                break

            if self.server_task.done():
                self.server_task.result()
                raise RuntimeError("Test server stopped.")

            await asyncio.sleep(0.05)

        else:
            raise RuntimeError("Test server did not start.")

        playwright = await async_playwright().start()
        self.addAsyncCleanup(playwright.stop)

        self.browser = await playwright.chromium.launch(
            headless=True,
        )

        self.addAsyncCleanup(self.browser.close)

        self.page = await self.browser.new_page(
            accept_downloads=True,
        )

        await self.page.goto(f"http://127.0.0.1:{port}/")

    async def stop_server(self):

        self.server.should_exit = True

        await asyncio.wait_for(
            self.server_task,
            timeout=10,
        )

    async def select_files(self):

        await self.page.locator(
            "#jsonSpreadsheet"
        ).set_input_files(str(self.spreadsheet))

        await self.page.locator(
            "#jsonHtmlFiles"
        ).set_input_files(str(self.html))

    async def test_json_download_flow(self):

        button = self.page.locator("#jsonExportButton")

        await expect(button).to_be_disabled()

        await self.select_files()

        await expect(button).to_be_enabled()

        await button.click()

        download_button = self.page.locator(
            "#jsonDownloadButton"
        )

        await expect(download_button).to_be_visible(
            timeout=15000,
        )

        async with self.page.expect_download() as event:

            await download_button.click()

        download = await event.value

        self.assertEqual(
            download.suggested_filename,
            "curriculos_json.zip",
        )

        path = await download.path()

        with ZipFile(path) as archive:

            self.assertIsNone(archive.testzip())

            report = json.loads(
                archive.read("relatorio.json")
            )

            data = json.loads(
                archive.read("curriculos_consolidados.json")
            )

            self.assertEqual(
                report["resumo"]["curriculos_exportados"], 1
            )

            self.assertEqual(data["total"], 1)

            self.assertEqual(
                data["curriculos"][0]["lattes_id"],
                self.entry.lattes_id,
            )

    async def test_invalid_file_feedback(self):

        invalid = self.root / "invalid.txt"

        invalid.write_text("invalid", encoding="utf-8")

        await self.page.locator(
            "#jsonSpreadsheet"
        ).set_input_files(str(self.spreadsheet))

        await self.page.locator(
            "#jsonHtmlFiles"
        ).set_input_files(str(invalid))

        await self.page.locator(
            "#jsonExportButton"
        ).click()

        await expect(
            self.page.locator("#jsonFeedback")
        ).to_contain_text("Apenas arquivos HTML")

        await expect(
            self.page.locator("#jsonDownloadButton")
        ).to_be_hidden()


if __name__ == "__main__":
    unittest.main()

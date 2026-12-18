import importlib.util
import json
import tempfile
import unittest

from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

if importlib.util.find_spec("fastapi") is None:
    raise unittest.SkipTest(
        "Install the optional web dependencies."
    )

import httpx
import polars as pl

from lattes_pdf.web import create_app
from test_local_import import make_entry, make_html


class JsonApiTests(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):

        self.entries = [make_entry(1), make_entry(2)]

        with tempfile.TemporaryDirectory() as directory:

            path = Path(directory) / "professors.xlsx"

            pl.DataFrame({
                "Nome": [
                    entry.name for entry in self.entries
                ],
                "LATTES": [
                    entry.url for entry in self.entries
                ],
            }).write_excel(path)

            self.workbook = path.read_bytes()

        self.app = create_app(allow_exports=False)

        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app),
            base_url="http://localhost",
        )

        self.addAsyncCleanup(self.client.aclose)

    async def upload(
        self,
        documents,
        filename="professors.xlsx",
        headers=None,
    ):

        files = [
            (
                "file",
                (
                    filename,
                    self.workbook,
                    "application/octet-stream",
                ),
            )
        ]

        for name, content in documents:

            files.append((
                "html_files",
                (name, content, "text/html"),
            ))

        return await self.client.post(
            "/api/import/json",
            files=files,
            headers=headers,
        )

    async def test_local_export_without_automation(self):

        health = await self.client.get("/api/health")

        self.assertFalse(
            health.json()["automacao_autorizada"]
        )

        response = await self.upload([
            ("first.html", make_html(self.entries[0])),
            ("second.html", make_html(self.entries[1])),
        ])

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "application/zip",
            response.headers["content-type"],
        )

        with ZipFile(BytesIO(response.content)) as archive:

            self.assertIsNone(archive.testzip())

            report = json.loads(
                archive.read("relatorio.json")
            )

            self.assertEqual(
                report["resumo"]["curriculos_exportados"], 2
            )

            self.assertEqual(len(archive.namelist()), 4)

    async def test_partial_export(self):

        response = await self.upload([
            ("first.html", make_html(self.entries[0])),
        ])

        self.assertEqual(response.status_code, 200)

        with ZipFile(BytesIO(response.content)) as archive:

            report = json.loads(
                archive.read("relatorio.json")
            )

            self.assertEqual(
                report["resumo"]["curriculos_pendentes"], 1
            )

    async def test_invalid_document_reported(self):

        response = await self.upload([
            ("invalid.html", "<html></html>"),
        ])

        self.assertEqual(response.status_code, 200)

        with ZipFile(BytesIO(response.content)) as archive:

            report = json.loads(
                archive.read("relatorio.json")
            )

            self.assertEqual(
                report["resumo"]["arquivos_com_problemas"], 1
            )

            self.assertEqual(
                report["resumo"]["curriculos_exportados"], 0
            )

    async def test_invalid_html_extension(self):

        response = await self.upload([
            ("invalid.txt", "invalid"),
        ])

        self.assertEqual(response.status_code, 400)

    async def test_invalid_spreadsheet_extension(self):

        response = await self.upload(
            [("first.html", make_html(self.entries[0]))],
            filename="professors.csv",
        )

        self.assertEqual(response.status_code, 400)

    async def test_file_count_limit(self):

        with patch("lattes_pdf.web.MAX_LOCAL_FILES", 1):

            response = await self.upload([
                ("first.html", make_html(self.entries[0])),
                ("second.html", make_html(self.entries[1])),
            ])

        self.assertEqual(response.status_code, 413)

    async def test_individual_size_limit(self):

        with patch("lattes_pdf.web.MAX_HTML_BYTES", 4):

            response = await self.upload([
                ("first.html", "12345"),
            ])

        self.assertEqual(response.status_code, 413)

    async def test_total_size_limit(self):

        with patch(
            "lattes_pdf.web.MAX_LOCAL_UPLOAD_BYTES",
            4,
        ):

            response = await self.upload([
                ("first.html", "12345"),
            ])

        self.assertEqual(response.status_code, 413)

    async def test_untrusted_origin(self):

        response = await self.upload(
            [("first.html", make_html(self.entries[0]))],
            headers={"Origin": "https://example.com"},
        )

        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()

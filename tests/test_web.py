import importlib.util
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch


if importlib.util.find_spec("fastapi") is None:
    raise unittest.SkipTest("Install the optional web dependencies.")

import httpx
import polars as pl

from lattes_pdf.web import app


def workbook_bytes():

    dataframe = pl.DataFrame({
        "Nome": ["Professor A", "Professor B"],
        "Link Lattes": [
            "http://lattes.cnpq.br/0000000000000001",
            "invalid",
        ],
    })

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "professors.xlsx"
        dataframe.write_excel(path)
        return path.read_bytes()


class WebTests(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):

        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost",
        )

        self.addAsyncCleanup(self.client.aclose)

    async def upload(self, filename, content):

        return await self.client.post(
            "/api/import/preview",
            files={
                "file": (
                    filename,
                    content,
                    "application/octet-stream",
                ),
            },
        )

    async def test_health(self):

        response = await self.client.get("/api/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    async def test_valid_spreadsheet(self):

        response = await self.upload(
            "professors.xlsx",
            workbook_bytes(),
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(data["total"], 2)
        self.assertEqual(data["validos"], 1)
        self.assertEqual(data["invalidos"], 1)
        self.assertEqual(data["problemas"][0]["linha"], 3)

    async def test_invalid_extension(self):

        response = await self.upload(
            "professors.csv",
            b"invalid",
        )

        self.assertEqual(response.status_code, 400)

    async def test_empty_file(self):

        response = await self.upload(
            "professors.xlsx",
            b"",
        )

        self.assertEqual(response.status_code, 400)

    async def test_invalid_workbook(self):

        response = await self.upload(
            "professors.xlsx",
            b"not an xlsx",
        )

        self.assertEqual(response.status_code, 400)

    async def test_upload_size_limit(self):

        with patch("lattes_pdf.web.MAX_UPLOAD_BYTES", 4):

            response = await self.upload(
                "professors.xlsx",
                b"12345",
            )

        self.assertEqual(response.status_code, 413)

    async def test_expanded_size_limit(self):

        with patch("lattes_pdf.web.MAX_EXPANDED_BYTES", 1):

            response = await self.upload(
                "professors.xlsx",
                workbook_bytes(),
            )

        self.assertEqual(response.status_code, 400)

    async def test_untrusted_host(self):

        response = await self.client.get(
            "/api/health",
            headers={"host": "example.com"},
        )

        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()

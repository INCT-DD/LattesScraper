import json
import tempfile
import unittest

from pathlib import Path
from zipfile import ZipFile

import polars as pl

from playwright.async_api import async_playwright

from lattes_pdf.archive import create_batch_archive
from lattes_pdf.batch import export_batch
from lattes_pdf.exporter import export_curriculum_pdf
from lattes_pdf.importer import import_spreadsheet


HTML = r"""
<html>
<body>
    <h1>Test Professor</h1>

    <a href="#">LattesID LATTES_ID</a>

    <button id="expand">
        Expandir todas as se&ccedil;&otilde;es
    </button>

    <main id="conteudo-principal">
        <h2>
            <button id="section" aria-expanded="false">
                Academic background
            </button>
        </h2>
        <p>Synthetic curriculum content.</p>
    </main>

    <script>
        const expand = document.getElementById("expand");

        expand.addEventListener("click", () => {
            document.getElementById("section")
                .setAttribute("aria-expanded", "true");

            expand.textContent =
                "Recolher todas as se\u00e7\u00f5es";
        });
    </script>
</body>
</html>
"""


class PipelineTests(unittest.IsolatedAsyncioTestCase):

    async def run_pipeline(self, block_second=False):

        with tempfile.TemporaryDirectory() as directory:

            root = Path(directory)
            spreadsheet = root / "professors.xlsx"

            dataframe = pl.DataFrame({
                "Nome": [
                    "Professor A",
                    "Professor B",
                    "Professor C",
                    "Professor Invalid",
                ],
                "Link Lattes": [
                    "http://lattes.cnpq.br/0000000000000001",
                    "http://lattes.cnpq.br/0000000000000002",
                    "http://lattes.cnpq.br/0000000000000003",
                    "invalid",
                ],
            })

            dataframe.write_excel(spreadsheet)

            imported = import_spreadsheet(spreadsheet)

            entries = {
                entry.url: entry
                for entry in imported.entries
            }

            requests = []

            async with async_playwright() as playwright:

                browser = await playwright.chromium.launch(
                    headless=True
                )

                try:
                    page = await browser.new_page(
                        locale="pt-BR"
                    )

                    async def intercept(route):

                        entry = entries.get(route.request.url)

                        if entry is None:
                            await route.abort()
                            return

                        requests.append(entry.lattes_id)

                        if block_second and entry.lattes_id.endswith("2"):

                            await route.fulfill(
                                status=403,
                                body="Verification required",
                            )
                            return

                        await route.fulfill(
                            status=200,
                            content_type="text/html; charset=utf-8",
                            body=HTML.replace(
                                "LATTES_ID",
                                entry.lattes_id,
                            ),
                        )

                    await page.route("**/*", intercept)

                    async def export_one(entry):
                        return await export_curriculum_pdf(
                            page,
                            entry.url,
                        )

                    batch = await export_batch(
                        imported.entries,
                        root / "pdfs",
                        export_one,
                        delay_seconds=0,
                    )

                finally:
                    await browser.close()

            output = create_batch_archive(
                batch,
                root / "curriculos.zip",
                import_issues=imported.issues,
            )

            with ZipFile(output) as archive:

                self.assertIsNone(archive.testzip())

                pdf_names = [
                    name for name in archive.namelist()
                    if name.endswith(".pdf")
                ]

                for name in pdf_names:
                    self.assertTrue(
                        archive.read(name).startswith(b"%PDF-")
                    )

                report = json.loads(
                    archive.read("relatorio.json")
                )

            return batch, report, pdf_names, requests

    async def test_complete_pipeline(self):

        batch, report, files, requests = await self.run_pipeline()

        self.assertEqual(batch.success_count, 3)
        self.assertEqual(len(requests), 3)
        self.assertEqual(len(files), 3)
        self.assertEqual(
            report["resumo"]["registros_invalidos"], 1
        )
        self.assertFalse(batch.paused)

    async def test_pipeline_pauses_on_block(self):

        batch, report, files, requests = await self.run_pipeline(
            block_second=True
        )

        self.assertEqual(batch.success_count, 1)
        self.assertEqual(len(requests), 2)
        self.assertEqual(len(files), 1)
        self.assertTrue(batch.paused)

        self.assertEqual(
            report["resumo"]["requerem_verificacao"], 1
        )

        self.assertEqual(
            report["resumo"]["pendentes"], 1
        )


if __name__ == "__main__":
    unittest.main()

import unittest

from playwright.async_api import async_playwright

from lattes_pdf.exporter import CurriculumExportError
from lattes_pdf.exporter import export_curriculum_pdf


URL = "https://busca-cv-lattes.cnpq.br/curriculo/0870173066876276"


HTML = r"""
<html>
<body>
    <h1>Test Curriculum</h1>

    <a href="#">LattesID 0870173066876276</a>

    <button id="expand">
        Expandir todas as se&ccedil;&otilde;es
    </button>

    <main id="conteudo-principal">
        <h2>
            <button id="section" aria-expanded="false">
                Academic background
            </button>
        </h2>
        <div>Test curriculum content</div>
    </main>

    <script>
        const expand = document.getElementById('expand');
        const section = document.getElementById('section');

        expand.addEventListener('click', () => {
            section.setAttribute('aria-expanded', 'true');
            expand.textContent = 'Recolher todas as se\u00e7\u00f5es';
        });
    </script>
</body>
</html>
"""


class CurriculumExporterTests(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.playwright = await async_playwright().start()
        self.addAsyncCleanup(self.playwright.stop)

        self.browser = await self.playwright.chromium.launch(
            headless=True
        )
        self.addAsyncCleanup(self.browser.close)

        self.page = await self.browser.new_page()

    async def mock_page(self, html: str, status: int = 200):

        async def handle_request(route):
            if route.request.url == URL:
                await route.fulfill(
                    status=status,
                    content_type="text/html; charset=utf-8",
                    body=html,
                )
            else:
                await route.abort()

        await self.page.route("**/*", handle_request)

    async def test_successful_pdf_export(self):
        await self.mock_page(HTML)

        pdf = await export_curriculum_pdf(self.page, URL)

        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertGreater(len(pdf), 1000)

        expanded = await self.page.locator(
            "#section"
        ).get_attribute("aria-expanded")

        self.assertEqual(expanded, "true")

    async def test_http_error(self):
        await self.mock_page(
            "<html><body>Forbidden</body></html>",
            status=403,
        )

        with self.assertRaises(CurriculumExportError):
            await export_curriculum_pdf(self.page, URL)

    async def test_unavailable_curriculum(self):
        await self.mock_page(
            "<html><body>Verification required</body></html>"
        )

        with self.assertRaises(CurriculumExportError):
            await export_curriculum_pdf(
                self.page,
                URL,
                timeout_ms=1000,
            )

    async def test_incomplete_expansion(self):
        incomplete_html = HTML.replace(
            "section.setAttribute('aria-expanded', 'true');",
            "",
        )

        await self.mock_page(incomplete_html)

        with self.assertRaises(CurriculumExportError):
            await export_curriculum_pdf(
                self.page,
                URL,
                timeout_ms=1000,
            )


if __name__ == "__main__":
    unittest.main()

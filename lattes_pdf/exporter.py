import re

from playwright.async_api import Error
from playwright.async_api import Page
from playwright.async_api import expect

from lattes_pdf.urls import extract_lattes_id
from lattes_pdf.urls import normalize_lattes_url


class CurriculumExportError(RuntimeError):
    """Raised when a curriculum cannot be exported."""


async def export_curriculum_pdf(
    page: Page,
    url: str,
    timeout_ms: int = 30000,
) -> bytes:
    """Export a public Lattes curriculum as PDF."""

    curriculum_url = normalize_lattes_url(url)
    lattes_id = extract_lattes_id(url)

    try:
        response = await page.goto(
            curriculum_url,
            wait_until="domcontentloaded",
            timeout=timeout_ms,
        )

        if response is None or not response.ok:
            raise CurriculumExportError(
                "Curriculum page unavailable."
            )

        identity = page.get_by_role(
            "link",
            name=re.compile(
                rf"LattesID\s*{lattes_id}",
                re.IGNORECASE,
            ),
        )

        await identity.wait_for(
            state="visible",
            timeout=timeout_ms,
        )

        expand_button = page.get_by_role(
            "button",
            name="Expandir todas as se\u00e7\u00f5es",
            exact=True,
        )

        await expand_button.click(timeout=timeout_ms)

        collapse_button = page.get_by_role(
            "button",
            name="Recolher todas as se\u00e7\u00f5es",
            exact=True,
        )

        await collapse_button.wait_for(
            state="visible",
            timeout=timeout_ms,
        )

        collapsed_sections = page.locator(
            "#conteudo-principal h2 "
            "button[aria-expanded='false']:visible"
        )

        await expect(collapsed_sections).to_have_count(
            0,
            timeout=timeout_ms,
        )

        pdf = await page.pdf(
            format="A4",
            print_background=True,
        )

        if not pdf.startswith(b"%PDF-"):
            raise CurriculumExportError(
                "Generated file is not a valid PDF."
            )

        return pdf

    except (Error, AssertionError) as error:
        raise CurriculumExportError(
            "Unable to export curriculum. "
            "Manual verification may be required."
        ) from error

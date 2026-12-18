from dataclasses import asdict, dataclass

from bs4 import BeautifulSoup

from lattes_pdf.urls import extract_lattes_id


class CurriculumParseError(ValueError):
    """Raised when curriculum HTML cannot be parsed safely."""


@dataclass(frozen=True, slots=True)
class CurriculumSection:
    id: str
    title: str
    content: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CurriculumDocument:
    name: str
    lattes_id: str
    sections: tuple[CurriculumSection, ...]
    schema_version: int = 1

    def to_dict(self) -> dict:
        return asdict(self)


def extract_text_blocks(element) -> tuple[str, ...]:
    """Preserve document text in its original order."""

    copy = BeautifulSoup(str(element), "lxml")

    for unwanted in copy.select(
        "script, style, template, noscript"
    ):
        unwanted.decompose()

    return tuple(
        text for text in copy.stripped_strings
        if text
    )


def parse_curriculum_html(
    html: str | bytes,
    *,
    expected_lattes_id: str | None = None,
) -> CurriculumDocument:
    """Parse an already available local curriculum HTML document."""

    soup = BeautifulSoup(html, "lxml")

    main = soup.select_one("#conteudo-principal")
    identity = soup.select_one("a.id-lattes-link[href]")
    name_element = soup.select_one("h1.nome")

    if main is None or identity is None or name_element is None:
        raise CurriculumParseError(
            "Required curriculum elements not found."
        )

    try:
        lattes_id = extract_lattes_id(identity["href"])

    except ValueError as error:
        raise CurriculumParseError(
            "Invalid curriculum identity."
        ) from error

    if (
        expected_lattes_id is not None
        and expected_lattes_id != lattes_id
    ):
        raise CurriculumParseError(
            "Unexpected Lattes identifier."
        )

    name_span = name_element.find("span")

    name = (
        name_span.get_text(" ", strip=True)
        if name_span is not None
        else name_element.get_text(" ", strip=True)
    )

    if not name:
        raise CurriculumParseError(
            "Curriculum name not found."
        )

    sections = []
    seen_ids = set()

    biography = main.select_one("app-resumo")

    if biography is not None:
        sections.append(
            CurriculumSection(
                id="biografia",
                title="Biografia",
                content=extract_text_blocks(biography),
            )
        )
        seen_ids.add("biografia")

    buttons = main.select(
        "h2.accordion-heading button[aria-controls]"
    )

    if not buttons:
        raise CurriculumParseError(
            "No curriculum sections found."
        )

    for button in buttons:

        panel_id = button.get("aria-controls")

        if button.get("aria-expanded") != "true":
            raise CurriculumParseError(
                "Curriculum contains collapsed sections."
            )

        panels = main.find_all(id=panel_id)

        if len(panels) != 1:
            raise CurriculumParseError(
                "Missing or ambiguous section panel."
            )

        section_id = panel_id.removesuffix("-panel")
        title = button.get_text(" ", strip=True)

        if not section_id or not title:
            raise CurriculumParseError(
                "Invalid section metadata."
            )

        if section_id in seen_ids:
            raise CurriculumParseError(
                "Duplicate section identifier."
            )

        seen_ids.add(section_id)

        sections.append(
            CurriculumSection(
                id=section_id,
                title=title,
                content=extract_text_blocks(panels[0]),
            )
        )

    return CurriculumDocument(
        name=name,
        lattes_id=lattes_id,
        sections=tuple(sections),
    )

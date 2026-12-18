from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from lattes_pdf.importer import CurriculumEntry
from lattes_pdf.json_parser import CurriculumDocument
from lattes_pdf.json_parser import CurriculumParseError
from lattes_pdf.json_parser import parse_curriculum_html


MAX_HTML_BYTES = 20 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class LocalImportIssue:
    filename: str
    reason: str


@dataclass(frozen=True, slots=True)
class LocalImportResult:
    documents: tuple[CurriculumDocument, ...]
    issues: tuple[LocalImportIssue, ...]
    missing_ids: tuple[str, ...]

    @property
    def success_count(self) -> int:
        return len(self.documents)


def import_local_curricula(
    entries: Iterable[CurriculumEntry],
    html_files: Iterable[str | Path],
) -> LocalImportResult:
    """Parse local HTML files and match them to spreadsheet entries."""

    entries = tuple(entries)

    expected = {
        entry.lattes_id: entry
        for entry in entries
    }

    if len(expected) != len(entries):
        raise ValueError("Duplicate expected identifiers.")

    documents = {}
    issues = []

    for filename in html_files:

        path = Path(filename)

        try:
            if path.suffix.lower() not in {".html", ".htm"}:
                raise ValueError(
                    "Only HTML documents are supported."
                )

            with path.open("rb") as file:
                content = file.read(MAX_HTML_BYTES + 1)

            if len(content) > MAX_HTML_BYTES:
                raise ValueError(
                    "HTML exceeds the allowed size."
                )

            document = parse_curriculum_html(content)

            if document.lattes_id not in expected:
                raise ValueError(
                    "Curriculum is not in the spreadsheet."
                )

            if document.lattes_id in documents:
                raise ValueError(
                    "Duplicate curriculum document."
                )

            documents[document.lattes_id] = document

        except (
            OSError,
            ValueError,
            CurriculumParseError,
        ) as error:

            issues.append(
                LocalImportIssue(
                    filename=path.name,
                    reason=str(error),
                )
            )

    ordered_documents = tuple(
        documents[entry.lattes_id]
        for entry in entries
        if entry.lattes_id in documents
    )

    missing_ids = tuple(
        entry.lattes_id
        for entry in entries
        if entry.lattes_id not in documents
    )

    return LocalImportResult(
        documents=ordered_documents,
        issues=tuple(issues),
        missing_ids=missing_ids,
    )

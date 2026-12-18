from dataclasses import dataclass
from pathlib import Path

import polars as pl

from lattes_pdf.urls import extract_lattes_id
from lattes_pdf.urls import normalize_lattes_url


@dataclass(frozen=True, slots=True)
class CurriculumEntry:
    name: str
    lattes_id: str
    url: str


@dataclass(frozen=True, slots=True)
class ImportIssue:
    row_number: int
    reason: str


@dataclass(frozen=True, slots=True)
class ImportResult:
    entries: tuple[CurriculumEntry, ...]
    issues: tuple[ImportIssue, ...]

    @property
    def total_records(self) -> int:
        return len(self.entries) + len(self.issues)


def parse_curricula(dataframe: pl.DataFrame) -> ImportResult:
    """Validate and normalize curriculum spreadsheet records."""

    url_column = (
        "LATTES"
        if "LATTES" in dataframe.columns
        else "Link Lattes"
    )

    required = {"Nome", url_column}
    missing = required - set(dataframe.columns)

    if missing:
        raise ValueError(
            f"Missing required columns: {', '.join(sorted(missing))}"
        )

    entries = []
    issues = []
    seen_ids = set()

    rows = dataframe.select("Nome", url_column).iter_rows()

    for row_number, (name, url) in enumerate(rows, start=2):

        if name is None and url is None:
            continue

        if not isinstance(name, str) or not name.strip():
            issues.append(
                ImportIssue(row_number, "Missing professor name.")
            )
            continue

        try:
            lattes_id = extract_lattes_id(url)
            normalized_url = normalize_lattes_url(url)

        except ValueError as error:
            issues.append(
                ImportIssue(row_number, str(error))
            )
            continue

        if lattes_id in seen_ids:
            issues.append(
                ImportIssue(
                    row_number,
                    "Duplicate Lattes identifier.",
                )
            )
            continue

        seen_ids.add(lattes_id)

        entries.append(
            CurriculumEntry(
                name=name.strip(),
                lattes_id=lattes_id,
                url=normalized_url,
            )
        )

    return ImportResult(tuple(entries), tuple(issues))


def import_spreadsheet(path: str | Path) -> ImportResult:
    """Read an XLSX spreadsheet and validate its records."""

    path = Path(path)

    if path.suffix.lower() != ".xlsx":
        raise ValueError("Only XLSX spreadsheets are supported.")

    dataframe = pl.read_excel(
        path,
        engine="calamine",
        drop_empty_rows=False,
    )

    return parse_curricula(dataframe)

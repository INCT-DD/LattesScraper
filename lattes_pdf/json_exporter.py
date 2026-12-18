import json

from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from lattes_pdf.batch import make_pdf_filename
from lattes_pdf.importer import CurriculumEntry
from lattes_pdf.json_parser import CurriculumDocument
from lattes_pdf.urls import BASE_URL


@dataclass(frozen=True, slots=True)
class JsonExportResult:
    individual_files: tuple[Path, ...]
    consolidated_file: Path


def make_json_filename(document: CurriculumDocument) -> str:
    """Reuse the existing safe curriculum filename convention."""

    entry = CurriculumEntry(
        name=document.name,
        lattes_id=document.lattes_id,
        url=f"{BASE_URL}{document.lattes_id}",
    )

    return Path(
        make_pdf_filename(entry)
    ).with_suffix(".json").name


def serialize_json(data: dict) -> str:
    """Serialize curriculum data without losing Unicode characters."""

    return json.dumps(
        data,
        ensure_ascii=False,
        indent=2,
        allow_nan=False,
    ) + "\n"


def export_json_documents(
    documents: Iterable[CurriculumDocument],
    output_dir: str | Path,
) -> JsonExportResult:
    """Export individual and consolidated curriculum JSON files."""

    documents = tuple(documents)

    if not documents:
        raise ValueError("No curriculum documents to export.")

    identifiers = set()
    individual = []

    for document in documents:

        if document.lattes_id in identifiers:
            raise ValueError("Duplicate Lattes identifier.")

        identifiers.add(document.lattes_id)

        individual.append((
            make_json_filename(document),
            serialize_json(document.to_dict()),
        ))

    consolidated = serialize_json({
        "schema_version": 1,
        "total": len(documents),
        "curriculos": [
            document.to_dict()
            for document in documents
        ],
    })

    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=False)

    json_dir = root / "jsons"
    consolidated_path = root / "curriculos_consolidados.json"

    created_files = []
    individual_files = []

    try:
        json_dir.mkdir()

        for filename, content in individual:

            path = json_dir / filename

            with path.open("x", encoding="utf-8") as file:
                created_files.append(path)
                file.write(content)

            individual_files.append(path)

        with consolidated_path.open(
            "x",
            encoding="utf-8",
        ) as file:

            created_files.append(consolidated_path)
            file.write(consolidated)

    except Exception:

        for path in reversed(created_files):
            with suppress(OSError):
                path.unlink()

        with suppress(OSError):
            json_dir.rmdir()

        with suppress(OSError):
            root.rmdir()

        raise

    return JsonExportResult(
        individual_files=tuple(individual_files),
        consolidated_file=consolidated_path,
    )

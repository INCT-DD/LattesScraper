import json

from collections.abc import Iterable
from contextlib import suppress
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from lattes_pdf.batch import BatchResult
from lattes_pdf.batch import make_pdf_filename
from lattes_pdf.importer import ImportIssue


def create_batch_archive(
    result: BatchResult,
    output_path: str | Path,
    *,
    import_issues: Iterable[ImportIssue] = (),
) -> Path:
    """Package successful PDFs and the processing report."""

    output_path = Path(output_path)

    if output_path.suffix.lower() != ".zip":
        raise ValueError("Output must be a ZIP file.")

    issues = tuple(import_issues)
    files = []
    records = []
    seen_names = set()

    for item in result.items:
        archive_name = None

        if item.status == "success":

            if item.file_path is None or not item.file_path.is_file():
                raise FileNotFoundError("Exported PDF not found.")

            archive_name = (
                f"curriculos/{make_pdf_filename(item.entry)}"
            )

            if archive_name in seen_names:
                raise ValueError("Duplicate archive filename.")

            seen_names.add(archive_name)
            files.append((item.file_path, archive_name))

        records.append({
            "nome": item.entry.name,
            "lattes_id": item.entry.lattes_id,
            "status": item.status,
            "arquivo": archive_name,
            "erro": item.error,
            "origem": item.source,
        })

    report = {
        "resumo": {
            "total": len(result.items),
            "exportados": result.success_count,
            "falhas": sum(
                item.status == "failed"
                for item in result.items
            ),
            "requerem_verificacao": sum(
                item.status == "requires_review"
                for item in result.items
            ),
            "pendentes": sum(
                item.status == "pending"
                for item in result.items
            ),
            "registros_invalidos": len(issues),
            "processamento_pausado": result.paused,
        },
        "curriculos": records,
        "problemas_importacao": [
            {
                "linha": issue.row_number,
                "motivo": issue.reason,
            }
            for issue in issues
        ],
    }

    created = False

    try:
        with output_path.open("xb") as stream:
            created = True

            with ZipFile(
                stream,
                mode="w",
                compression=ZIP_DEFLATED,
            ) as archive:

                for path, archive_name in files:
                    archive.write(path, arcname=archive_name)

                archive.writestr(
                    "relatorio.json",
                    json.dumps(
                        report,
                        ensure_ascii=False,
                        indent=2,
                    ),
                )

    except Exception:
        if created:
            with suppress(OSError):
                output_path.unlink()

        raise

    return output_path

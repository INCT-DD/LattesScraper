from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from lattes_pdf.importer import ImportResult
from lattes_pdf.json_exporter import export_json_documents
from lattes_pdf.json_exporter import serialize_json
from lattes_pdf.local_import import LocalImportResult
from lattes_pdf.local_import import import_local_curricula


@dataclass(frozen=True, slots=True)
class JsonPipelineResult:
    archive_path: Path
    imported: LocalImportResult


def export_local_json_archive(
    spreadsheet: ImportResult,
    html_files: Iterable[str | Path],
    output_path: str | Path,
) -> JsonPipelineResult:
    """Package local curriculum JSON documents and processing report."""

    output_path = Path(output_path)

    if output_path.suffix.lower() != ".zip":
        raise ValueError("Output must be a ZIP file.")

    if output_path.exists():
        raise FileExistsError("Output archive already exists.")

    result = import_local_curricula(
        spreadsheet.entries,
        html_files,
    )

    report = {
        "resumo": {
            "registros_planilha": spreadsheet.total_records,
            "validos_planilha": len(spreadsheet.entries),
            "invalidos_planilha": len(spreadsheet.issues),
            "curriculos_exportados": result.success_count,
            "curriculos_pendentes": len(result.missing_ids),
            "arquivos_com_problemas": len(result.issues),
        },
        "pendentes": list(result.missing_ids),
        "problemas_importacao": [
            {
                "linha": issue.row_number,
                "motivo": issue.reason,
            }
            for issue in spreadsheet.issues
        ],
        "problemas_arquivos": [
            {
                "arquivo": issue.filename,
                "motivo": issue.reason,
            }
            for issue in result.issues
        ],
    }

    created = False

    try:
        with TemporaryDirectory(
            prefix="lattes-json-"
        ) as directory:

            exported = None

            if result.documents:

                exported = export_json_documents(
                    result.documents,
                    Path(directory) / "output",
                )

            with output_path.open("xb") as stream:

                created = True

                with ZipFile(
                    stream,
                    mode="w",
                    compression=ZIP_DEFLATED,
                ) as archive:

                    if exported is not None:

                        for path in exported.individual_files:

                            archive.write(
                                path,
                                arcname=f"jsons/{path.name}",
                            )

                        archive.write(
                            exported.consolidated_file,
                            arcname="curriculos_consolidados.json",
                        )

                    else:

                        archive.writestr(
                            "curriculos_consolidados.json",
                            serialize_json({
                                "schema_version": 1,
                                "total": 0,
                                "curriculos": [],
                            }),
                        )

                    archive.writestr(
                        "relatorio.json",
                        serialize_json(report),
                    )

    except Exception:

        if created:
            with suppress(OSError):
                output_path.unlink()

        raise

    return JsonPipelineResult(
        archive_path=output_path,
        imported=result,
    )

import asyncio

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from fastapi import FastAPI, HTTPException, UploadFile
from starlette.middleware.trustedhost import TrustedHostMiddleware

from lattes_pdf.importer import import_spreadsheet


MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_EXPANDED_BYTES = 100 * 1024 * 1024


app = FastAPI(
    title="LattesScraper PDF",
    version="0.1.0",
)

app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["localhost", "127.0.0.1"],
)


def validate_workbook(content: bytes) -> None:
    """Validate XLSX structure and archive size."""

    try:
        with ZipFile(BytesIO(content)) as workbook:

            entries = workbook.infolist()

            if len(entries) > 2000:
                raise ValueError("Too many workbook entries.")

            if sum(
                entry.file_size for entry in entries
            ) > MAX_EXPANDED_BYTES:
                raise ValueError("Workbook is too large.")

            names = set(workbook.namelist())

            if "xl/workbook.xml" not in names:
                raise ValueError("Invalid XLSX workbook.")

    except BadZipFile as error:
        raise ValueError("Invalid XLSX archive.") from error


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "service": "lattes-pdf",
    }


@app.post("/api/import/preview")
async def preview_spreadsheet(file: UploadFile):

    try:
        filename = file.filename or ""

        if Path(filename).suffix.lower() != ".xlsx":
            raise HTTPException(
                status_code=400,
                detail="Apenas arquivos XLSX sao aceitos.",
            )

        content = await file.read(MAX_UPLOAD_BYTES + 1)

        if not content:
            raise HTTPException(
                status_code=400,
                detail="Arquivo vazio.",
            )

        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail="Arquivo excede o limite de 10 MB.",
            )

        try:
            validate_workbook(content)

            with TemporaryDirectory(
                prefix="lattes-preview-"
            ) as directory:

                path = Path(directory) / "spreadsheet.xlsx"
                path.write_bytes(content)

                result = await asyncio.to_thread(
                    import_spreadsheet,
                    path,
                )

        except Exception as error:
            raise HTTPException(
                status_code=400,
                detail="Planilha invalida ou estrutura incorreta.",
            ) from error

        return {
            "total": result.total_records,
            "validos": len(result.entries),
            "invalidos": len(result.issues),
            "problemas": [
                {
                    "linha": issue.row_number,
                    "motivo": issue.reason,
                }
                for issue in result.issues
            ],
        }

    finally:
        await file.close()

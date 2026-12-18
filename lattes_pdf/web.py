import asyncio
import os

from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from lattes_pdf.importer import import_spreadsheet
from lattes_pdf.jobs import ExportJob, JobConflictError, JobManager


MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_EXPANDED_BYTES = 100 * 1024 * 1024

router = APIRouter()


class StartRequest(BaseModel):
    confirmado: bool = False


def validate_workbook(content: bytes) -> None:

    try:
        with ZipFile(BytesIO(content)) as workbook:

            entries = workbook.infolist()

            if len(entries) > 2000:
                raise ValueError("Too many workbook entries.")

            if sum(
                entry.file_size for entry in entries
            ) > MAX_EXPANDED_BYTES:
                raise ValueError("Workbook is too large.")

            if "xl/workbook.xml" not in workbook.namelist():
                raise ValueError("Invalid XLSX workbook.")

    except BadZipFile as error:
        raise ValueError("Invalid XLSX archive.") from error


async def read_upload(file: UploadFile):

    try:
        filename = file.filename or ""

        if Path(filename).suffix.lower() != ".xlsx":
            raise HTTPException(400, "Apenas arquivos XLSX sao aceitos.")

        content = await file.read(MAX_UPLOAD_BYTES + 1)

        if not content:
            raise HTTPException(400, "Arquivo vazio.")

        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Arquivo excede o limite de 10 MB.")

        try:
            validate_workbook(content)

            with TemporaryDirectory(
                prefix="lattes-preview-"
            ) as directory:

                path = Path(directory) / "spreadsheet.xlsx"
                path.write_bytes(content)

                return await asyncio.to_thread(
                    import_spreadsheet,
                    path,
                )

        except Exception as error:
            raise HTTPException(
                400,
                "Planilha invalida ou estrutura incorreta.",
            ) from error

    finally:
        await file.close()


def import_summary(result):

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


def job_summary(job: ExportJob):

    statuses = {
        item.entry.lattes_id: item.status
        for item in job.items
    }

    processed = sum(
        item.status != "pending"
        for item in job.items
    )

    return {
        "id": job.id,
        "status": job.status,
        **import_summary(job.imported),
        "exportados": job.exported,
        "processados": processed,
        "pendentes": job.total - processed,
        "falhas": sum(
            item.status == "failed"
            for item in job.items
        ),
        "verificacao": sum(
            item.status == "requires_review"
            for item in job.items
        ),
        "retomada_disponivel": (
            job.status == "paused"
            and not any(
                item.status == "requires_review"
                for item in job.items
            )
        ),
        "download_disponivel": (
            job.archive_path is not None
            and job.archive_path.is_file()
        ),
        "erro": job.error,
        "curriculos": [
            {
                "nome": entry.name,
                "lattes_id": entry.lattes_id,
                "url": entry.url,
                "status": statuses.get(
                    entry.lattes_id,
                    "pending",
                ),
            }
            for entry in job.imported.entries
        ],
    }


def get_manager(request: Request) -> JobManager:

    manager = request.app.state.job_manager

    if manager is None:
        raise HTTPException(503, "Servidor indisponivel.")

    return manager


def get_job(request: Request, job_id: str) -> ExportJob:

    try:
        return get_manager(request).get(job_id)

    except KeyError as error:
        raise HTTPException(404, "Tarefa nao encontrada.") from error


@router.get("/api/health")
async def health(request: Request):

    return {
        "status": "ok",
        "service": "lattes-pdf",
        "automacao_autorizada": request.app.state.automation_authorized,
    }


@router.post("/api/import/preview")
async def preview_spreadsheet(file: UploadFile):

    return import_summary(await read_upload(file))


@router.post("/api/jobs", status_code=201)
async def create_job(request: Request, file: UploadFile):

    imported = await read_upload(file)

    try:
        job = get_manager(request).create(imported)

    except ValueError as error:
        raise HTTPException(400, str(error)) from error

    return job_summary(job)


@router.post("/api/jobs/{job_id}/start")
async def start_job(
    request: Request,
    job_id: str,
    confirmation: StartRequest,
):

    get_job(request, job_id)

    if not request.app.state.automation_authorized:
        raise HTTPException(
            403,
            "Automacao desabilitada. Autorizacao do CNPq necessaria.",
        )

    if not confirmation.confirmado:
        raise HTTPException(400, "Confirme o inicio da exportacao.")

    try:
        job = get_manager(request).start(job_id)

    except JobConflictError as error:
        raise HTTPException(409, str(error)) from error

    return job_summary(job)


@router.get("/api/jobs/{job_id}")
async def job_status(request: Request, job_id: str):

    return job_summary(get_job(request, job_id))



@router.post("/api/jobs/{job_id}/manual/{lattes_id}")
async def upload_manual_pdf(
    request: Request,
    job_id: str,
    lattes_id: str,
    file: UploadFile,
    confirmado: bool = Form(False),
):

    try:
        get_job(request, job_id)

        if not confirmado:
            raise HTTPException(
                400,
                "Confirme que o PDF corresponde ao professor indicado.",
            )

        if Path(file.filename or "").suffix.lower() != ".pdf":
            raise HTTPException(
                400,
                "Apenas arquivos PDF sao aceitos.",
            )

        pdf = await file.read(20 * 1024 * 1024 + 1)

        if len(pdf) > 20 * 1024 * 1024:
            raise HTTPException(
                413,
                "PDF excede o limite de 20 MB.",
            )

        try:
            job = get_manager(request).attach_manual_pdf(
                job_id,
                lattes_id,
                pdf,
            )

        except JobConflictError as error:
            raise HTTPException(409, str(error)) from error

        except ValueError as error:
            raise HTTPException(400, str(error)) from error

        except OSError as error:
            raise HTTPException(
                500,
                "Nao foi possivel salvar o PDF.",
            ) from error

        return job_summary(job)

    finally:
        await file.close()


@router.post("/api/jobs/{job_id}/resume")
async def resume_job(
    request: Request,
    job_id: str,
    confirmation: StartRequest,
):

    get_job(request, job_id)

    if not request.app.state.automation_authorized:
        raise HTTPException(
            403,
            "Automacao desabilitada. Autorizacao do CNPq necessaria.",
        )

    if not confirmation.confirmado:
        raise HTTPException(
            400,
            "Confirme a retomada da exportacao.",
        )

    try:
        job = get_manager(request).resume(job_id)

    except JobConflictError as error:
        raise HTTPException(409, str(error)) from error

    return job_summary(job)


@router.get("/api/jobs/{job_id}/download")
async def download_job(request: Request, job_id: str):

    job = get_job(request, job_id)

    if (
        job.archive_path is None
        or not job.archive_path.is_file()
    ):
        raise HTTPException(409, "Arquivo ainda indisponivel.")

    return FileResponse(
        job.archive_path,
        media_type="application/zip",
        filename="curriculos.zip",
    )


def create_app(
    manager: JobManager | None = None,
    *,
    allow_exports: bool | None = None,
) -> FastAPI:

    @asynccontextmanager
    async def lifespan(application):

        with TemporaryDirectory(
            prefix="lattes-jobs-",
            ignore_cleanup_errors=True,
        ) as directory:

            active_manager = manager or JobManager(directory)
            application.state.job_manager = active_manager

            try:
                yield

            finally:
                tasks = [
                    job.task
                    for job in active_manager.jobs.values()
                    if job.task is not None
                    and not job.task.done()
                ]

                for task in tasks:
                    task.cancel()

                if tasks:
                    await asyncio.gather(
                        *tasks,
                        return_exceptions=True,
                    )

    application = FastAPI(
        title="LattesScraper PDF",
        version="0.1.0",
        lifespan=lifespan,
    )

    application.state.job_manager = manager

    application.state.automation_authorized = (
        allow_exports
        if allow_exports is not None
        else os.environ.get("LATTES_AUTOMATION_AUTHORIZED") == "1"
    )

    application.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["localhost", "127.0.0.1"],
    )

    @application.middleware("http")
    async def protect_local_requests(request, call_next):

        origin = request.headers.get("origin")
        expected = f"{request.url.scheme}://{request.url.netloc}"

        if request.method == "POST" and origin and origin != expected:
            return JSONResponse(
                status_code=403,
                content={"detail": "Origem nao autorizada."},
            )

        response = await call_next(request)

        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"

        return response

    static_dir = Path(__file__).with_name("static")

    application.mount(
        "/static",
        StaticFiles(directory=static_dir),
        name="static",
    )

    @application.get("/", include_in_schema=False)
    async def index():
        return FileResponse(static_dir / "index.html")

    application.include_router(router)

    return application


app = create_app()

import asyncio
import logging

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from uuid import uuid4

from playwright.async_api import async_playwright

from lattes_pdf.archive import create_batch_archive
from lattes_pdf.batch import BatchItemResult, BatchResult, export_batch
from lattes_pdf.exporter import export_curriculum_pdf
from lattes_pdf.importer import ImportResult


logger = logging.getLogger(__name__)

JobStatus = Literal[
    "ready",
    "running",
    "completed",
    "paused",
    "failed",
]


class JobConflictError(RuntimeError):
    """Raised when a job cannot be started."""


@dataclass(slots=True)
class ExportJob:
    id: str
    imported: ImportResult
    directory: Path
    status: JobStatus = "ready"
    items: list[BatchItemResult] = field(default_factory=list)
    archive_path: Path | None = None
    error: str | None = None
    task: asyncio.Task | None = None

    @property
    def total(self) -> int:
        return len(self.imported.entries)

    @property
    def exported(self) -> int:
        return sum(
            item.status == "success"
            for item in self.items
        )


JobRunner = Callable[
    [ExportJob, Callable[[BatchItemResult], None]],
    Awaitable[BatchResult],
]


async def run_browser_batch(
    job: ExportJob,
    on_progress: Callable[[BatchItemResult], None],
) -> BatchResult:

    async with async_playwright() as playwright:

        browser = await playwright.chromium.launch(
            headless=True
        )

        try:
            page = await browser.new_page(
                locale="pt-BR"
            )

            async def export_one(entry):
                return await export_curriculum_pdf(
                    page,
                    entry.url,
                )

            return await export_batch(
                job.imported.entries,
                job.directory / "pdfs",
                export_one,
                on_progress=on_progress,
            )

        finally:
            await browser.close()


class JobManager:

    def __init__(
        self,
        root: str | Path,
        runner: JobRunner = run_browser_batch,
    ):

        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

        self.runner = runner
        self.jobs: dict[str, ExportJob] = {}

    def create(self, imported: ImportResult) -> ExportJob:

        if not imported.entries:
            raise ValueError("No valid curricula.")

        job_id = uuid4().hex
        directory = self.root / job_id
        directory.mkdir()

        job = ExportJob(
            id=job_id,
            imported=imported,
            directory=directory,
        )

        self.jobs[job_id] = job

        return job

    def get(self, job_id: str) -> ExportJob:
        return self.jobs[job_id]

    def start(self, job_id: str) -> ExportJob:

        job = self.get(job_id)

        if job.status != "ready":
            raise JobConflictError("Job is not ready.")

        if any(
            item.status == "running"
            for item in self.jobs.values()
        ):
            raise JobConflictError(
                "Another export is already running."
            )

        job.status = "running"

        job.task = asyncio.create_task(
            self._execute(job)
        )

        return job

    async def _execute(self, job: ExportJob) -> None:

        try:
            result = await self.runner(
                job,
                job.items.append,
            )

            job.items = list(result.items)

            job.archive_path = await asyncio.to_thread(
                create_batch_archive,
                result,
                job.directory / "curriculos.zip",
                import_issues=job.imported.issues,
            )

            job.status = (
                "paused" if result.paused else "completed"
            )

        except asyncio.CancelledError:

            job.status = "failed"
            job.error = "Export cancelled."
            raise

        except Exception:

            logger.exception(
                "Export job failed: %s",
                job.id,
            )

            job.status = "failed"
            job.error = "Export job failed."

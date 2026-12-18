import asyncio
import logging

from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from uuid import uuid4

from playwright.async_api import async_playwright

from lattes_pdf.archive import create_batch_archive
from lattes_pdf.batch import BatchItemResult, BatchResult, export_batch, make_pdf_filename
from lattes_pdf.exporter import export_curriculum_pdf
from lattes_pdf.importer import CurriculumEntry, ImportResult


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
    run_number: int = 0

    @property
    def pending_entries(self) -> tuple[CurriculumEntry, ...]:

        handled = {
            item.entry.lattes_id
            for item in self.items
            if item.status != "pending"
        }

        return tuple(
            entry for entry in self.imported.entries
            if entry.lattes_id not in handled
        )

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

    entries = job.pending_entries

    if not entries:
        return BatchResult((), paused=False)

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
                entries,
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

    def _launch(self, job: ExportJob) -> ExportJob:

        if any(
            item.status == "running"
            for item in self.jobs.values()
        ):
            raise JobConflictError(
                "Another export is already running."
            )

        loop = asyncio.get_running_loop()

        job.status = "running"
        job.run_number += 1
        job.error = None
        job.archive_path = None

        job.task = loop.create_task(
            self._execute(job)
        )

        return job

    def start(self, job_id: str) -> ExportJob:

        job = self.get(job_id)

        if job.status != "ready":
            raise JobConflictError("Job is not ready.")

        return self._launch(job)

    def attach_manual_pdf(
        self,
        job_id: str,
        lattes_id: str,
        pdf: bytes,
    ) -> ExportJob:

        job = self.get(job_id)

        if job.status != "paused":
            raise JobConflictError("Job is not paused.")

        if (
            not pdf.startswith(b"%PDF-")
            or b"%%EOF" not in pdf[-1024:]
            or len(pdf) > 20 * 1024 * 1024
        ):
            raise ValueError("Invalid manual PDF.")

        for index, item in enumerate(job.items):

            if (
                item.entry.lattes_id == lattes_id
                and item.status == "requires_review"
            ):

                directory = job.directory / "pdfs"
                directory.mkdir(exist_ok=True)

                path = directory / make_pdf_filename(item.entry)

                created = False

                try:
                    with path.open("xb") as file:
                        created = True
                        file.write(pdf)

                except OSError:
                    if created:
                        with suppress(OSError):
                            path.unlink()

                    raise

                job.items[index] = BatchItemResult(
                    item.entry,
                    "success",
                    file_path=path,
                    source="manual",
                )

                job.archive_path = None

                return job

        raise ValueError("Curriculum does not require verification.")

    def resume(self, job_id: str) -> ExportJob:

        job = self.get(job_id)

        if job.status != "paused":
            raise JobConflictError("Job is not paused.")

        if any(
            item.status == "requires_review"
            for item in job.items
        ):
            raise JobConflictError(
                "Manual verification is still required."
            )

        return self._launch(job)

    async def _execute(self, job: ExportJob) -> None:

        try:
            previous = {
                item.entry.lattes_id: item
                for item in job.items
                if item.status in {"success", "failed"}
            }

            job.items = list(previous.values())

            result = await self.runner(
                job,
                job.items.append,
            )

            previous.update({
                item.entry.lattes_id: item
                for item in result.items
            })

            combined = BatchResult(
                tuple(
                    previous[entry.lattes_id]
                    for entry in job.imported.entries
                ),
                result.paused,
            )

            job.items = list(combined.items)

            archive_task = asyncio.create_task(
                asyncio.to_thread(
                    create_batch_archive,
                    combined,
                    job.directory / f"curriculos-{job.run_number}.zip",
                    import_issues=job.imported.issues,
                )
            )

            try:
                job.archive_path = await asyncio.shield(
                    archive_task
                )

            except asyncio.CancelledError:
                await archive_task
                raise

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

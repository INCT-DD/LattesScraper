import asyncio
import math
import re
import unicodedata

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from lattes_pdf.exporter import CurriculumExportError
from lattes_pdf.importer import CurriculumEntry


BatchStatus = Literal[
    "success",
    "failed",
    "requires_review",
    "pending",
]


@dataclass(frozen=True, slots=True)
class BatchItemResult:
    entry: CurriculumEntry
    status: BatchStatus
    file_path: Path | None = None
    error: str | None = None
    source: str | None = None


@dataclass(frozen=True, slots=True)
class BatchResult:
    items: tuple[BatchItemResult, ...]
    paused: bool

    @property
    def success_count(self) -> int:
        return sum(item.status == "success" for item in self.items)


def make_pdf_filename(entry: CurriculumEntry) -> str:
    """Create a safe and unique curriculum filename."""

    if not re.fullmatch(r"[0-9]{16}", entry.lattes_id):
        raise ValueError("Invalid Lattes identifier.")

    name = unicodedata.normalize("NFKD", entry.name)
    name = name.encode("ascii", "ignore").decode("ascii")
    name = re.sub(r"[^a-zA-Z0-9]+", "_", name)
    name = name.strip("_")[:100] or "Professor"

    return f"{name}_{entry.lattes_id}.pdf"


async def export_batch(
    entries: Iterable[CurriculumEntry],
    output_dir: str | Path,
    export_one: Callable[[CurriculumEntry], Awaitable[bytes]],
    *,
    delay_seconds: float = 3.0,
    on_progress: Callable[[BatchItemResult], None] | None = None,
) -> BatchResult:
    """Export curricula sequentially with progress tracking."""

    if not math.isfinite(delay_seconds) or delay_seconds < 0:
        raise ValueError("Invalid processing delay.")

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    results = []
    paused = False
    attempted = False

    for entry in entries:

        if paused:
            result = BatchItemResult(entry, "pending")

        else:
            try:
                filename = make_pdf_filename(entry)
                path = output_dir / filename

                if path.exists():
                    raise FileExistsError("Output file already exists.")

                if attempted:
                    await asyncio.sleep(delay_seconds)

                attempted = True
                pdf = await export_one(entry)

                if not pdf.startswith(b"%PDF-"):
                    raise CurriculumExportError("Invalid PDF.")

                with path.open("xb") as file:
                    file.write(pdf)

                result = BatchItemResult(
                    entry,
                    "success",
                    file_path=path,
                    source="automatic",
                )

            except CurriculumExportError as error:
                paused = True

                result = BatchItemResult(
                    entry,
                    "requires_review",
                    error=str(error),
                )

            except (OSError, ValueError) as error:
                result = BatchItemResult(
                    entry,
                    "failed",
                    error=str(error),
                )

        results.append(result)

        if on_progress is not None:
            on_progress(result)

    return BatchResult(tuple(results), paused)

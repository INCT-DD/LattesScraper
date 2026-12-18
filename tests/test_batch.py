import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from lattes_pdf.batch import export_batch
from lattes_pdf.batch import make_pdf_filename
from lattes_pdf.exporter import CurriculumExportError
from lattes_pdf.importer import CurriculumEntry


PDF = b"%PDF-1.4 sample test content"


def make_entry(number: int, name: str = "Professor Teste"):
    identifier = f"{number:016d}"

    return CurriculumEntry(
        name=name,
        lattes_id=identifier,
        url=(
            "https://busca-cv-lattes.cnpq.br/curriculo/"
            f"{identifier}"
        ),
    )


class BatchExporterTests(unittest.IsolatedAsyncioTestCase):

    async def test_successful_batch(self):
        entries = [make_entry(1), make_entry(2)]
        exporter = AsyncMock(return_value=PDF)
        progress = []

        with tempfile.TemporaryDirectory() as directory:

            result = await export_batch(
                entries,
                directory,
                exporter,
                delay_seconds=0,
                on_progress=progress.append,
            )

            self.assertEqual(result.success_count, 2)
            self.assertEqual(len(progress), 2)
            self.assertFalse(result.paused)
            self.assertEqual(exporter.await_count, 2)

            for item in result.items:
                self.assertTrue(item.file_path.is_file())
                self.assertEqual(item.file_path.read_bytes(), PDF)

    async def test_batch_pauses_on_access_failure(self):
        entries = [
            make_entry(1),
            make_entry(2),
            make_entry(3),
        ]

        exporter = AsyncMock(
            side_effect=[
                PDF,
                CurriculumExportError("Verification required"),
            ]
        )

        with tempfile.TemporaryDirectory() as directory:

            result = await export_batch(
                entries,
                directory,
                exporter,
                delay_seconds=0,
            )

            self.assertTrue(result.paused)
            self.assertEqual(result.success_count, 1)
            self.assertEqual(exporter.await_count, 2)

            self.assertEqual(
                [item.status for item in result.items],
                ["success", "requires_review", "pending"],
            )

            self.assertEqual(
                len(list(Path(directory).glob("*.pdf"))),
                1,
            )

    async def test_invalid_pdf(self):
        exporter = AsyncMock(return_value=b"invalid")

        with tempfile.TemporaryDirectory() as directory:

            result = await export_batch(
                [make_entry(1)],
                directory,
                exporter,
                delay_seconds=0,
            )

            self.assertTrue(result.paused)
            self.assertEqual(result.success_count, 0)
            self.assertEqual(
                list(Path(directory).glob("*.pdf")),
                [],
            )

    async def test_existing_file_is_preserved(self):
        entry = make_entry(1)
        exporter = AsyncMock(return_value=PDF)

        with tempfile.TemporaryDirectory() as directory:

            path = Path(directory) / make_pdf_filename(entry)
            path.write_bytes(b"original content")

            result = await export_batch(
                [entry],
                directory,
                exporter,
                delay_seconds=0,
            )

            self.assertEqual(result.items[0].status, "failed")
            self.assertEqual(
                path.read_bytes(),
                b"original content",
            )
            exporter.assert_not_awaited()

    async def test_invalid_delay(self):
        with self.assertRaises(ValueError):
            await export_batch(
                [],
                ".",
                AsyncMock(),
                delay_seconds=-1,
            )

    def test_safe_filename(self):
        entry = make_entry(1, "../Jo\u00e3o: Silva")

        self.assertEqual(
            make_pdf_filename(entry),
            "Joao_Silva_0000000000000001.pdf",
        )


if __name__ == "__main__":
    unittest.main()

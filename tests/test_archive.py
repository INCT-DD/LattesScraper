import json
import tempfile
import unittest

from pathlib import Path
from zipfile import ZipFile

from lattes_pdf.archive import create_batch_archive
from lattes_pdf.batch import BatchItemResult, BatchResult
from lattes_pdf.importer import CurriculumEntry, ImportIssue


ENTRY = CurriculumEntry(
    name="Professor Teste",
    lattes_id="0000000000000001",
    url=(
        "https://busca-cv-lattes.cnpq.br/curriculo/"
        "0000000000000001"
    ),
)

PDF = b"%PDF-1.4 sample test content"


class ArchiveTests(unittest.TestCase):

    def test_zip_contains_pdf_and_report(self):

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            pdf_path = root / "test.pdf"
            pdf_path.write_bytes(PDF)

            result = BatchResult(
                (
                    BatchItemResult(
                        ENTRY,
                        "success",
                        file_path=pdf_path,
                    ),
                ),
                paused=False,
            )

            output = create_batch_archive(
                result,
                root / "curriculos.zip",
                import_issues=[
                    ImportIssue(191, "Invalid URL.")
                ],
            )

            with ZipFile(output) as archive:

                self.assertIsNone(archive.testzip())

                self.assertEqual(
                    archive.read(
                        "curriculos/"
                        "Professor_Teste_0000000000000001.pdf"
                    ),
                    PDF,
                )

                report = json.loads(
                    archive.read("relatorio.json")
                )

                self.assertEqual(
                    report["resumo"]["exportados"], 1
                )

                self.assertEqual(
                    report["resumo"]["registros_invalidos"], 1
                )

                self.assertEqual(
                    report["problemas_importacao"][0]["linha"],
                    191,
                )

    def test_pending_curriculum_is_not_archived(self):

        result = BatchResult(
            (BatchItemResult(ENTRY, "pending"),),
            paused=True,
        )

        with tempfile.TemporaryDirectory() as directory:

            output = create_batch_archive(
                result,
                Path(directory) / "curriculos.zip",
            )

            with ZipFile(output) as archive:

                self.assertEqual(
                    archive.namelist(),
                    ["relatorio.json"],
                )

                report = json.loads(
                    archive.read("relatorio.json")
                )

                self.assertEqual(
                    report["resumo"]["pendentes"], 1
                )

                self.assertTrue(
                    report["resumo"]["processamento_pausado"]
                )

    def test_existing_archive_is_preserved(self):

        result = BatchResult((), paused=False)

        with tempfile.TemporaryDirectory() as directory:

            path = Path(directory) / "existing.zip"
            path.write_bytes(b"original file")

            with self.assertRaises(FileExistsError):
                create_batch_archive(result, path)

            self.assertEqual(
                path.read_bytes(),
                b"original file",
            )

    def test_missing_pdf(self):

        result = BatchResult(
            (BatchItemResult(ENTRY, "success"),),
            paused=False,
        )

        with tempfile.TemporaryDirectory() as directory:

            path = Path(directory) / "output.zip"

            with self.assertRaises(FileNotFoundError):
                create_batch_archive(result, path)

            self.assertFalse(path.exists())

    def test_duplicate_archive_filename(self):

        with tempfile.TemporaryDirectory() as directory:

            root = Path(directory)

            pdf_path = root / "test.pdf"
            pdf_path.write_bytes(PDF)

            item = BatchItemResult(
                ENTRY,
                "success",
                file_path=pdf_path,
            )

            result = BatchResult(
                (item, item),
                paused=False,
            )

            with self.assertRaises(ValueError):
                create_batch_archive(
                    result,
                    root / "output.zip",
                )

    def test_invalid_archive_extension(self):

        result = BatchResult((), paused=False)

        with self.assertRaises(ValueError):
            create_batch_archive(result, "output.txt")


if __name__ == "__main__":
    unittest.main()

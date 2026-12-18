import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from lattes_pdf.json_exporter import export_json_documents
from lattes_pdf.json_exporter import make_json_filename
from lattes_pdf.json_parser import CurriculumDocument
from lattes_pdf.json_parser import CurriculumSection


def make_document(
    number: int,
    name: str = "Professor Teste",
):
    return CurriculumDocument(
        name=name,
        lattes_id=f"{number:016d}",
        sections=(
            CurriculumSection(
                id="formacao",
                title="Forma\u00e7\u00e3o",
                content=("Universidade Teste",),
            ),
        ),
    )


class JsonExporterTests(unittest.TestCase):

    def test_individual_files(self):

        with tempfile.TemporaryDirectory() as directory:

            result = export_json_documents(
                [make_document(1), make_document(2)],
                Path(directory) / "output",
            )

            self.assertEqual(len(result.individual_files), 2)

            for path in result.individual_files:

                self.assertTrue(path.is_file())

                data = json.loads(
                    path.read_text(encoding="utf-8")
                )

                self.assertEqual(len(data["sections"]), 1)

    def test_consolidated_file(self):

        with tempfile.TemporaryDirectory() as directory:

            result = export_json_documents(
                [make_document(1), make_document(2)],
                Path(directory) / "output",
            )

            data = json.loads(
                result.consolidated_file.read_text(
                    encoding="utf-8"
                )
            )

            self.assertEqual(data["total"], 2)
            self.assertEqual(data["schema_version"], 1)

            self.assertEqual(
                [
                    item["lattes_id"]
                    for item in data["curriculos"]
                ],
                ["0000000000000001", "0000000000000002"],
            )

    def test_unicode_preservation(self):

        with tempfile.TemporaryDirectory() as directory:

            result = export_json_documents(
                [make_document(1, "Jo\u00e3o Silva")],
                Path(directory) / "output",
            )

            content = result.individual_files[0].read_text(
                encoding="utf-8"
            )

            self.assertIn("Jo\u00e3o Silva", content)
            self.assertIn("Forma\u00e7\u00e3o", content)

    def test_duplicate_identifiers_rejected(self):

        with tempfile.TemporaryDirectory() as directory:

            output = Path(directory) / "output"

            with self.assertRaises(ValueError):

                export_json_documents(
                    [make_document(1), make_document(1)],
                    output,
                )

            self.assertFalse(output.exists())

    def test_empty_export_rejected(self):

        with tempfile.TemporaryDirectory() as directory:

            output = Path(directory) / "output"

            with self.assertRaises(ValueError):
                export_json_documents([], output)

            self.assertFalse(output.exists())

    def test_existing_directory_preserved(self):

        with tempfile.TemporaryDirectory() as directory:

            output = Path(directory)

            original = output / "original.json"
            original.write_text("original", encoding="utf-8")

            with self.assertRaises(FileExistsError):

                export_json_documents(
                    [make_document(1)],
                    output,
                )

            self.assertEqual(
                original.read_text(encoding="utf-8"),
                "original",
            )

    def test_safe_filename(self):

        document = make_document(1, "../Jo\u00e3o: Silva")

        self.assertEqual(
            make_json_filename(document),
            "Joao_Silva_0000000000000001.json",
        )

    def test_partial_export_cleanup(self):

        original_open = Path.open

        def failing_open(path, *args, **kwargs):

            if path.name == "curriculos_consolidados.json":
                raise OSError("Simulated write failure.")

            return original_open(path, *args, **kwargs)

        with tempfile.TemporaryDirectory() as directory:

            output = Path(directory) / "output"

            with patch.object(Path, "open", failing_open):

                with self.assertRaises(OSError):

                    export_json_documents(
                        [make_document(1)],
                        output,
                    )

            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()

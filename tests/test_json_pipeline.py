import json
import tempfile
import unittest

from pathlib import Path
from zipfile import ZipFile

import polars as pl

from lattes_pdf.importer import import_spreadsheet
from lattes_pdf.json_pipeline import export_local_json_archive

from test_local_import import make_entry, make_html


class JsonPipelineTests(unittest.TestCase):

    def setUp(self):

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        self.root = Path(temporary.name)
        self.entries = [make_entry(1), make_entry(2)]

        spreadsheet = self.root / "professors.xlsx"

        dataframe = pl.DataFrame({
            "Nome": [
                self.entries[0].name,
                self.entries[1].name,
                "Invalid Professor",
            ],
            "LATTES": [
                self.entries[0].url,
                self.entries[1].url,
                "invalid",
            ],
        })

        dataframe.write_excel(spreadsheet)

        self.imported = import_spreadsheet(spreadsheet)
        self.output = self.root / "curriculos.zip"

    def save_html(self, entry, expanded=True):

        path = self.root / f"{entry.lattes_id}.html"

        path.write_text(
            make_html(entry, expanded),
            encoding="utf-8",
        )

        return path

    def read_archive(self, output):

        with ZipFile(output) as archive:

            self.assertIsNone(archive.testzip())

            names = archive.namelist()

            consolidated = json.loads(
                archive.read("curriculos_consolidados.json")
            )

            report = json.loads(
                archive.read("relatorio.json")
            )

        return names, consolidated, report

    def test_complete_pipeline(self):

        files = [
            self.save_html(entry)
            for entry in self.entries
        ]

        result = export_local_json_archive(
            self.imported,
            files,
            self.output,
        )

        names, data, report = self.read_archive(
            result.archive_path
        )

        self.assertEqual(result.imported.success_count, 2)
        self.assertEqual(len(names), 4)
        self.assertEqual(data["total"], 2)
        self.assertEqual(
            report["resumo"]["curriculos_exportados"], 2
        )
        self.assertEqual(
            report["resumo"]["invalidos_planilha"], 1
        )

    def test_partial_pipeline(self):

        result = export_local_json_archive(
            self.imported,
            [self.save_html(self.entries[0])],
            self.output,
        )

        names, data, report = self.read_archive(
            result.archive_path
        )

        self.assertEqual(len(names), 3)
        self.assertEqual(data["total"], 1)
        self.assertEqual(
            report["pendentes"],
            [self.entries[1].lattes_id],
        )

    def test_empty_pipeline_report(self):

        result = export_local_json_archive(
            self.imported,
            [],
            self.output,
        )

        names, data, report = self.read_archive(
            result.archive_path
        )

        self.assertEqual(len(names), 2)
        self.assertEqual(data["total"], 0)
        self.assertEqual(data["curriculos"], [])
        self.assertEqual(
            report["resumo"]["curriculos_pendentes"], 2
        )

    def test_invalid_document_reported(self):

        invalid = self.save_html(
            self.entries[0],
            expanded=False,
        )

        result = export_local_json_archive(
            self.imported,
            [invalid, self.save_html(self.entries[1])],
            self.output,
        )

        _, data, report = self.read_archive(
            result.archive_path
        )

        self.assertEqual(data["total"], 1)
        self.assertEqual(
            report["resumo"]["arquivos_com_problemas"], 1
        )
        self.assertEqual(
            report["pendentes"],
            [self.entries[0].lattes_id],
        )

    def test_existing_archive_preserved(self):

        self.output.write_bytes(b"original")

        with self.assertRaises(FileExistsError):

            export_local_json_archive(
                self.imported,
                [],
                self.output,
            )

        self.assertEqual(
            self.output.read_bytes(),
            b"original",
        )

    def test_invalid_extension_rejected(self):

        with self.assertRaises(ValueError):

            export_local_json_archive(
                self.imported,
                [],
                self.root / "invalid.txt",
            )


if __name__ == "__main__":
    unittest.main()

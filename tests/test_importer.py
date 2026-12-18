import tempfile
import unittest
from pathlib import Path

import polars as pl

from lattes_pdf.importer import import_spreadsheet
from lattes_pdf.importer import parse_curricula


URL = "http://lattes.cnpq.br/0870173066876276"


class SpreadsheetImporterTests(unittest.TestCase):

    def test_import_xlsx_file(self):
        dataframe = pl.DataFrame({
            "Nome": ["Professor Teste"],
            "Link Lattes": [URL],
        })

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "professors.xlsx"

            dataframe.write_excel(path)

            result = import_spreadsheet(path)

        self.assertEqual(result.total_records, 1)
        self.assertEqual(len(result.entries), 1)
        self.assertEqual(len(result.issues), 0)
        self.assertEqual(
            result.entries[0].lattes_id,
            "0870173066876276",
        )

    def test_v2_spreadsheet(self):
        dataframe = pl.DataFrame({
            "Nome": ["Professor Teste"],
            "LATTES": [URL],
        })

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "professors-v2.xlsx"

            dataframe.write_excel(path)
            result = import_spreadsheet(path)

        self.assertEqual(len(result.entries), 1)
        self.assertEqual(len(result.issues), 0)

    def test_v2_column_has_priority(self):
        dataframe = pl.DataFrame({
            "Nome": ["Professor Teste"],
            "Link Lattes": ["http:"],
            "LATTES": [URL],
        })

        result = parse_curricula(dataframe)

        self.assertEqual(len(result.entries), 1)
        self.assertEqual(len(result.issues), 0)

    def test_v2_invalid_url(self):
        dataframe = pl.DataFrame({
            "Nome": ["Professor Teste"],
            "LATTES": ["invalid"],
        })

        result = parse_curricula(dataframe)

        self.assertEqual(len(result.entries), 0)
        self.assertEqual(len(result.issues), 1)

    def test_v2_duplicate_identifier(self):
        dataframe = pl.DataFrame({
            "Nome": ["Professor A", "Professor B"],
            "LATTES": [URL, URL],
        })

        result = parse_curricula(dataframe)

        self.assertEqual(len(result.entries), 1)
        self.assertEqual(len(result.issues), 1)

    def test_invalid_url(self):
        dataframe = pl.DataFrame({
            "Nome": ["Professor Teste"],
            "Link Lattes": ["invalid"],
        })

        result = parse_curricula(dataframe)

        self.assertEqual(len(result.entries), 0)
        self.assertEqual(len(result.issues), 1)
        self.assertEqual(result.issues[0].row_number, 2)

    def test_duplicate_identifier(self):
        dataframe = pl.DataFrame({
            "Nome": ["Professor A", "Professor B"],
            "Link Lattes": [URL, URL],
        })

        result = parse_curricula(dataframe)

        self.assertEqual(len(result.entries), 1)
        self.assertEqual(len(result.issues), 1)
        self.assertEqual(result.issues[0].row_number, 3)

    def test_missing_name(self):
        dataframe = pl.DataFrame({
            "Nome": [""],
            "Link Lattes": [URL],
        })

        result = parse_curricula(dataframe)

        self.assertEqual(len(result.entries), 0)
        self.assertEqual(len(result.issues), 1)

    def test_missing_required_columns(self):
        dataframe = pl.DataFrame({
            "Professor": ["Professor Teste"],
        })

        with self.assertRaises(ValueError):
            parse_curricula(dataframe)

    def test_unsupported_file_format(self):
        with self.assertRaises(ValueError):
            import_spreadsheet("professors.csv")


if __name__ == "__main__":
    unittest.main()

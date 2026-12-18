import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from lattes_pdf.importer import CurriculumEntry
from lattes_pdf.local_import import import_local_curricula


def make_entry(number):
    identifier = f"{number:016d}"

    return CurriculumEntry(
        name=f"Professor {number}",
        lattes_id=identifier,
        url=(
            "https://busca-cv-lattes.cnpq.br/curriculo/"
            f"{identifier}"
        ),
    )


def make_html(entry, expanded=True):
    state = "true" if expanded else "false"

    return f"""
    <html>
        <body>
            <h1 class="nome">
                <span>{entry.name}</span>
            </h1>

            <a class="id-lattes-link" href="{entry.url}">
                LattesID {entry.lattes_id}
            </a>

            <main id="conteudo-principal">

                <h2 class="accordion-heading">
                    <button
                        aria-expanded="{state}"
                        aria-controls="formacao-panel">
                        Academic Training
                    </button>
                </h2>

                <div id="formacao-panel">
                    Universidade Teste
                </div>

            </main>
        </body>
    </html>
    """


class LocalImportTests(unittest.TestCase):

    def setUp(self):

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        self.root = Path(temporary.name)
        self.entries = [make_entry(1), make_entry(2)]

    def save_html(self, filename, entry, expanded=True):

        path = self.root / filename

        path.write_text(
            make_html(entry, expanded),
            encoding="utf-8",
        )

        return path

    def test_successful_import(self):

        files = [
            self.save_html("first.html", self.entries[0]),
            self.save_html("second.html", self.entries[1]),
        ]

        result = import_local_curricula(self.entries, files)

        self.assertEqual(result.success_count, 2)
        self.assertEqual(result.issues, ())
        self.assertEqual(result.missing_ids, ())

    def test_spreadsheet_order_preserved(self):

        files = [
            self.save_html("second.html", self.entries[1]),
            self.save_html("first.html", self.entries[0]),
        ]

        result = import_local_curricula(self.entries, files)

        self.assertEqual(
            [document.lattes_id for document in result.documents],
            [entry.lattes_id for entry in self.entries],
        )

    def test_missing_curriculum(self):

        path = self.save_html("first.html", self.entries[0])

        result = import_local_curricula(self.entries, [path])

        self.assertEqual(result.success_count, 1)
        self.assertEqual(
            result.missing_ids,
            (self.entries[1].lattes_id,),
        )

    def test_unknown_curriculum(self):

        path = self.save_html("unknown.html", make_entry(99))

        result = import_local_curricula(self.entries, [path])

        self.assertEqual(result.success_count, 0)
        self.assertEqual(len(result.issues), 1)

    def test_duplicate_curriculum(self):

        files = [
            self.save_html("first.html", self.entries[0]),
            self.save_html("duplicate.html", self.entries[0]),
        ]

        result = import_local_curricula(self.entries, files)

        self.assertEqual(result.success_count, 1)
        self.assertEqual(len(result.issues), 1)

    def test_collapsed_curriculum(self):

        path = self.save_html(
            "incomplete.html",
            self.entries[0],
            expanded=False,
        )

        result = import_local_curricula(self.entries, [path])

        self.assertEqual(result.success_count, 0)
        self.assertEqual(len(result.issues), 1)

    def test_invalid_extension(self):

        path = self.root / "curriculum.txt"
        path.write_text("invalid", encoding="utf-8")

        result = import_local_curricula(self.entries, [path])

        self.assertEqual(result.success_count, 0)
        self.assertEqual(len(result.issues), 1)

    def test_size_limit(self):

        path = self.save_html("first.html", self.entries[0])

        with patch(
            "lattes_pdf.local_import.MAX_HTML_BYTES",
            10,
        ):

            result = import_local_curricula(self.entries, [path])

        self.assertEqual(result.success_count, 0)
        self.assertEqual(len(result.issues), 1)

    def test_duplicate_expected_identifiers(self):

        with self.assertRaises(ValueError):

            import_local_curricula(
                [self.entries[0], self.entries[0]],
                [],
            )

    def test_missing_file(self):

        result = import_local_curricula(
            self.entries,
            [self.root / "missing.html"],
        )

        self.assertEqual(result.success_count, 0)
        self.assertEqual(len(result.issues), 1)


if __name__ == "__main__":
    unittest.main()

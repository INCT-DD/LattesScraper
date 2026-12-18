import json
import unittest

from lattes_pdf.json_parser import CurriculumParseError
from lattes_pdf.json_parser import parse_curriculum_html


IDENTIFIER = "0000000000000001"

HTML = """
<html>
<body>

<h1 class="nome">
    <span>Professor Teste</span>
</h1>

<a class="id-lattes-link"
   href="https://busca-cv-lattes.cnpq.br/curriculo/0000000000000001">
    LattesID 0000000000000001
</a>

<main id="conteudo-principal">

    <app-resumo>
        Professor de Sistemas de Informacao.
    </app-resumo>

    <h2 class="accordion-heading">
        <button aria-expanded="true"
                aria-controls="formacao-panel">
            Academic Training
        </button>
    </h2>

    <div id="formacao-panel" class="accordion-body">
        <h3>2020 - 2024</h3>
        <p>Graduacao em Sistemas de Informacao</p>
        <p>Universidade Teste</p>
        <script>unwanted_script_content()</script>
    </div>

    <h2 class="accordion-heading">
        <button aria-expanded="true"
                aria-controls="producoes-panel">
            Publications
        </button>
    </h2>

    <div id="producoes-panel" class="accordion-body">
        <p>Publicacao cientifica de exemplo.</p>
    </div>

</main>
</body>
</html>
"""


class JsonParserTests(unittest.TestCase):

    def test_parse_complete_curriculum(self):

        result = parse_curriculum_html(
            HTML,
            expected_lattes_id=IDENTIFIER,
        )

        self.assertEqual(result.name, "Professor Teste")
        self.assertEqual(result.lattes_id, IDENTIFIER)
        self.assertEqual(len(result.sections), 3)

    def test_preserve_section_order(self):

        result = parse_curriculum_html(HTML)

        self.assertEqual(
            [section.id for section in result.sections],
            ["biografia", "formacao", "producoes"],
        )

    def test_preserve_content_order(self):

        result = parse_curriculum_html(HTML)

        self.assertEqual(
            result.sections[1].content,
            (
                "2020 - 2024",
                "Graduacao em Sistemas de Informacao",
                "Universidade Teste",
            ),
        )

    def test_json_serialization(self):

        result = parse_curriculum_html(HTML)

        data = json.loads(
            json.dumps(
                result.to_dict(),
                ensure_ascii=False,
            )
        )

        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["lattes_id"], IDENTIFIER)
        self.assertEqual(len(data["sections"]), 3)

    def test_collapsed_section_rejected(self):

        html = HTML.replace(
            'aria-expanded="true"',
            'aria-expanded="false"',
            1,
        )

        with self.assertRaises(CurriculumParseError):
            parse_curriculum_html(html)

    def test_missing_panel_rejected(self):

        html = HTML.replace(
            'id="formacao-panel"',
            'id="missing-panel"',
        )

        with self.assertRaises(CurriculumParseError):
            parse_curriculum_html(html)

    def test_wrong_curriculum_rejected(self):

        with self.assertRaises(CurriculumParseError):

            parse_curriculum_html(
                HTML,
                expected_lattes_id="0000000000000002",
            )

    def test_invalid_html_rejected(self):

        with self.assertRaises(CurriculumParseError):
            parse_curriculum_html("<html></html>")

    def test_ambiguous_panel_rejected(self):

        html = HTML.replace(
            '</main>',
            '<div id="formacao-panel"></div></main>',
        )

        with self.assertRaises(CurriculumParseError):
            parse_curriculum_html(html)

    def test_unicode_preserved(self):

        html = HTML.replace(
            "Academic Training",
            "Forma\u00e7\u00e3o acad\u00eamica",
        )

        result = parse_curriculum_html(html)

        self.assertEqual(
            result.sections[1].title,
            "Forma\u00e7\u00e3o acad\u00eamica",
        )


if __name__ == "__main__":
    unittest.main()

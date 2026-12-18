import unittest

from lattes_pdf.urls import extract_lattes_id
from lattes_pdf.urls import normalize_lattes_url


class LattesUrlTests(unittest.TestCase):

    def test_extract_original_url(self):
        self.assertEqual(
            extract_lattes_id(
                "http://lattes.cnpq.br/0870173066876276"
            ),
            "0870173066876276"
        )

    def test_normalize_original_url(self):
        self.assertEqual(
            normalize_lattes_url(
                "http://lattes.cnpq.br/0870173066876276"
            ),
            "https://busca-cv-lattes.cnpq.br/curriculo/0870173066876276"
        )

    def test_normalize_canonical_url(self):
        url = (
            "https://busca-cv-lattes.cnpq.br/"
            "curriculo/0870173066876276"
        )

        self.assertEqual(normalize_lattes_url(url), url)

    def test_preserve_leading_zero(self):
        self.assertTrue(
            extract_lattes_id(
                "http://lattes.cnpq.br/0870173066876276"
            ).startswith("0")
        )

    def test_trailing_slash(self):
        self.assertEqual(
            extract_lattes_id(
                "https://lattes.cnpq.br/0870173066876276/"
            ),
            "0870173066876276"
        )

    def test_invalid_urls(self):
        invalid_urls = [
            "",
            "https://example.com/0870173066876276",
            "https://lattes.cnpq.br/123",
            "https://lattes.cnpq.br/abcdefghijklmnop",
            "ftp://lattes.cnpq.br/0870173066876276",
            "https://lattes.cnpq.br.example.com/0870173066876276",
            "https://usuario@lattes.cnpq.br/0870173066876276",
        ]

        for url in invalid_urls:
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    normalize_lattes_url(url)


if __name__ == "__main__":
    unittest.main()

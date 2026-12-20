import unittest
from mm_la_aip_source_audit import Index, check_url
class AuditTests(unittest.TestCase):
    def test_count_pdf_links_by_year(self):
        p = Index()
        p.feed("<h3>AIP AMDT's 2025</h3><a href='/wp-content/a.pdf'>A</a><a href='/wp-content/a.pdf'>A</a><h3>AIP AMDT's 2026</h3><a href='/wp-content/b.pdf'>B</a><a href='https://outside.example/c.pdf'>C</a>")
        self.assertEqual({k:len(v) for k,v in p.links.items()}, {"2025":1,"2026":1})
    def test_external_and_non_https_blocked(self):
        for url in ["https://outside.example/a","http://ais.gov.mm/a","https://user@ais.gov.mm/a"]:
            with self.assertRaises(ValueError):
                check_url(url)

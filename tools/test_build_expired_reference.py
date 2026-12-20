import json
import tempfile
import unittest
from pathlib import Path
import fitz
from build_expired_reference import stamped, chart_kind
from build_geographic_pack import historical_parts

class TestExpired(unittest.TestCase):
    def test_stamp_preserves_page_and_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"test-EXPIRED.pdf"
            source=fitz.open()
            source.new_page().insert_text((30,50),"Example source")
            stamped(source,[0],path,"Synthetic")
            with fitz.open(path) as doc:
                page=doc[0]
                self.assertGreater(page.rect.height,source[0].rect.height)
                self.assertIn("EXPIRED ISSUE",page.get_text())
                self.assertIn("NOT FOR NAVIGATION",page.get_text())
                self.assertIn("Example source",page.get_text())
            source.close()
            self.assertEqual(chart_kind("LOWER ATS EN-ROUTE CHART ICAO"),"lower")
            self.assertIsNone(chart_kind("LOWER EN-ROUTE CHART UPPER EN-ROUTE CHART"))
            index={"code":"LA","expired":True,"notForNavigation":True,"documents":[
                {"file":path.name.upper().replace(".PDF",".pdf"),"kind":"enroute-chart","expired":True,"notForNavigation":True,
                 "source":"https://example.org","sourceSha256":"0"*64,"sourcePages":[1]}]}
            renamed=path.with_name(index["documents"][0]["file"])
            path.rename(renamed)
            (Path(tmp)/"historical-index.json").write_text(json.dumps(index))
            self.assertEqual(historical_parts("LA",Path(tmp))[0][0]["documentKind"],"enroute-chart")

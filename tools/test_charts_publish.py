"""Regression tests for publishing mixed chart collections without exposing protected pages."""
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pymupdf

from charts_crypt import load_meta, lock, opn, publish, reviewed_aip_pages, unlock
from charts_index import main as chart_index


class ChartsPublishTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'charts'
        self.root.mkdir()
        self.plain = Path(temp.name) / 'plain'
        self.out = Path(temp.name) / 'site'
        env = patch.dict(os.environ, CHART_KEY='chart fixture password')
        env.start()
        self.addCleanup(env.stop)

    def pdf(self, name, *texts):
        with pymupdf.open() as doc:
            for text in texts:
                doc.new_page().insert_text((72, 72), text)
            doc.save(self.root / name)

    def catalogue(self):
        lock(self.root)
        unlock(self.root, self.plain)
        chart_index(self.plain)
        publish(self.plain, self.root, self.out)
        return json.loads((self.out / 'index.json').read_text(encoding='utf-8'))

    def test_mixed_pdf_keeps_only_verified_public_pages_in_plain_output(self):
        self.pdf('VTAA.pdf', 'JEPPESEN\nILS RWY 21L', 'AIP THAILAND\nVOR RWY 03R',
                 'Unidentified plate', 'THAILAND\nAIP\nRNAV RWY 17')
        self.pdf('VTBB_jeppesen.pdf', 'Scanned Jeppesen plate')
        self.pdf('VTCC.pdf', 'Unidentified publisher')
        manifest = self.catalogue()
        public, private, named, unknown = sorted(
            manifest['charts'], key=lambda e: (e.get('sourcePages') is None, 'u' in e, e['f']))
        self.assertEqual(public['f'], 'VTAA.pdf')
        self.assertEqual(public['sourcePages'], [2, 4])
        self.assertEqual(public['labels'], ['VOR RWY 03R', 'RNAV RWY 17'])
        self.assertNotIn('u', public)
        with pymupdf.open(self.out / public['f']) as doc:
            self.assertEqual(len(doc), 2)
            text = ''.join(page.get_text() for page in doc)
            self.assertNotIn('JEPPESEN', text)
            self.assertNotIn('Unidentified plate', text)
        self.assertEqual(private['f'], 'VTAA JEPP.pdf')
        self.assertEqual(private['sourcePages'], [1, 3])
        self.assertFalse((self.out / private['f']).exists())
        _, aes = load_meta(self.root)
        with pymupdf.open(stream=opn(aes, (self.out / private['u']).read_bytes()), filetype='pdf') as doc:
            self.assertIn('JEPPESEN', doc[0].get_text())
            self.assertIn('Unidentified plate', doc[1].get_text())
        self.assertEqual(named['f'], 'VTBB JEPP.pdf')
        self.assertEqual(named['k'], 'VTBB_jeppesen.pdf')
        self.assertEqual((self.out / named['u']).read_bytes(), (self.root / named['u']).read_bytes())
        self.assertEqual(unknown['f'], 'VTCC.pdf')
        self.assertIn('u', unknown)
        self.assertIn('enc', manifest)

    def test_reviewed_pages_apply_only_to_the_checked_file_revision(self):
        self.pdf('VTAA.pdf', 'JEPPESEN', 'Scanned AIP page')
        lock(self.root)
        file = self.root / 'VTAA.pdf.enc'
        encrypted = file.read_bytes()
        blob = ('blob %d\0' % len(encrypted)).encode('ascii') + encrypted
        reviewed = {'VTAA.pdf': {'blob': hashlib.sha1(blob).hexdigest(), 'pages': [2]}}
        self.assertEqual(reviewed_aip_pages(self.root, Path('VTAA.pdf'), reviewed), [2])
        self.pdf('VTAA.pdf', 'JEPPESEN', 'Updated plate with unverified publisher')
        lock(self.root)
        self.assertEqual(reviewed_aip_pages(self.root, Path('VTAA.pdf'), reviewed), ())

    def test_public_only_catalogue_does_not_require_login(self):
        self.pdf('VTDD.pdf', 'AIP THAILAND\nVFR')
        self.pdf('VTEE AIP.pdf', 'Scanned VFR chart')
        manifest = self.catalogue()
        self.assertNotIn('enc', manifest)
        self.assertEqual(len(manifest['charts']), 2)
        for chart in manifest['charts']:
            self.assertNotIn('u', chart)
            self.assertEqual(chart['bytes'], (self.out / chart['f']).stat().st_size)


from concurrent.futures import ThreadPoolExecutor

from charts_aip import _extract_grid_labels, aip_page_geo, publish_airport, write_chart_bundle


class AipGeorefTest(unittest.TestCase):
    def _grid_pdf(self, lat_labels, lon_labels, extra_text='', draw_ticks=True):
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        shape = page.new_shape()
        for y, lines in lat_labels:
            for idx, txt in enumerate(lines):
                page.insert_text((42, y - 6 + idx * 9), txt, fontsize=8)
            if draw_ticks:
                shape.draw_line((62, y), (74, y))
        for x, txt in lon_labels:
            page.insert_text((x - 16, 795), txt, fontsize=8)
            if draw_ticks:
                shape.draw_line((x, 770), (x, 782))
        if draw_ticks:
            shape.finish(color=(0, 0, 0), width=0.5)
            shape.commit()
        if extra_text:
            page.insert_text((150, 120), extra_text, fontsize=9)
        data = doc.tobytes()
        doc.close()
        return data

    def test_aip_grid_handles_vertical_lat_ticks_and_not_to_scale_inset(self):
        # 10' = 100 pt, both vertical lat labels and horizontal lon labels
        data = self._grid_pdf(
            [(200, ['14°', "10'", 'N']), (300, ['14°', "00'", 'N']), (400, ['13°', "50'", 'N'])],
            [(150, "100° 20' E"), (250, "100° 30' E"), (350, "100° 40' E")],
            extra_text='MSA NOT TO SCALE',
        )
        with pymupdf.open(stream=data, filetype='pdf') as doc:
            geo, nts = aip_page_geo(doc[0], 'Instrument Approach Chart (AD 2-VTBD-8-9)')
        self.assertIsNotNone(geo)
        self.assertIsNone(nts)
        self.assertEqual(len(geo), 4)
        # Verify interpolated lat/lon at 14°00'N (y=300) and 100°30'E (x=250)
        sc = 2600 / 842
        lat_slope = (geo[2][2] - geo[0][2]) / (geo[2][1] - geo[0][1])
        lat_300 = geo[0][2] + lat_slope * (300 * sc - geo[0][1])
        lon_slope = (geo[1][3] - geo[0][3]) / (geo[1][0] - geo[0][0])
        lon_250 = geo[0][3] + lon_slope * (250 * sc - geo[0][0])
        self.assertAlmostEqual(lat_300, 14.0, places=3)
        self.assertAlmostEqual(lon_250, 100.5, places=3)

        # Verify curly-quote U+2019 (e.g. VTUU) and split degree token (e.g. VTBD ILS)
        words = [
            (40, 200, 52, 208, '15', 0, 0, 0), (52, 200, 56, 208, '°', 0, 0, 1), (42, 210, 54, 218, '20’', 0, 0, 2),
            (100, 785, 118, 793, '104°', 0, 0, 3), (120, 785, 134, 793, '40’', 0, 0, 4), (136, 785, 142, 793, 'E', 0, 0, 5),
        ]
        lats, lons = _extract_grid_labels(words)
        self.assertEqual(len(lats), 1)
        self.assertAlmostEqual(lats[0][1], 15 + 20 / 60, places=5)
        self.assertEqual(len(lons), 1)
        self.assertAlmostEqual(lons[0][1], 104 + 40 / 60, places=5)

    def test_aip_grid_rejects_dms_waypoint_tables_and_tabular_pages(self):
        with pymupdf.open() as doc:
            page = doc.new_page(width=595, height=842)
            page.insert_text((100, 200), '13° 55\' 28.40" N   100° 36\' 06.10" E', fontsize=9)
            page.insert_text((100, 240), '13° 45\' 12.00" N   100° 40\' 15.00" E', fontsize=9)
            geo, nts = aip_page_geo(page, 'Aerodrome Chart (AD 2-VTBD-2-1)')
            self.assertIsNone(geo)
            self.assertIsNone(nts)

        tab_data = self._grid_pdf(
            [(200, ['14°', "10'"]), (300, ['14°', "00'"])],
            [(150, "100° 20' E"), (250, "100° 30' E")],
            extra_text='TABULAR DESCRIPTION',
        )
        with pymupdf.open(stream=tab_data, filetype='pdf') as doc:
            geo, nts = aip_page_geo(doc[0], 'SID Tabular description')
        self.assertIsNone(geo)
        self.assertIsNone(nts)

    def test_subsetting_keeps_rendered_chart_and_shrinks_embedded_font(self):
        with pymupdf.open() as original, TemporaryDirectory() as tmp:
            page = original.new_page()
            page.insert_font(fontname='chartfont', fontbuffer=pymupdf.Font('helv').buffer)
            page.insert_text((72, 72), 'RWY 01 / 19   2400 FT', fontname='chartfont')
            path = Path(tmp) / 'chart.pdf'
            original_size = len(original.tobytes(
                garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, use_objstms=1
            ))
            write_chart_bundle(original, path)
            self.assertLess(path.stat().st_size, original_size)
            with pymupdf.open(path) as optimized:
                self.assertEqual(optimized[0].get_text(), original[0].get_text())
                self.assertEqual(
                    optimized[0].get_pixmap(dpi=150).samples,
                    original[0].get_pixmap(dpi=150).samples,
                )

    def test_publish_airport_writes_geo_nts_and_stable_key(self):
        grid_pdf = self._grid_pdf(
            [(200, ['15°', "00'", 'N']), (350, ['14°', "50'", 'N'])],
            [(150, "100° 30' E"), (300, "100° 40' E"), (450, "100° 50' E")],
        )
        single_pdf = self._grid_pdf(
            [(300, ['14°', "50'", 'N'])],
            [(250, "100° 40' E")],
        )
        files = {'https://aip.caat.or.th/graphics/a.pdf': grid_pdf, 'https://aip.caat.or.th/graphics/b.pdf': single_pdf}
        group = [
            ('VTBL', 'AD 2-VTBL-8-1', 'IAC RWY 01', 'https://aip.caat.or.th/graphics/a.pdf'),
            ('VTBL', 'AD 2-VTBL-8-2', 'IAC RWY 19', 'https://aip.caat.or.th/graphics/b.pdf'),
        ]
        with TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=2) as pool:
            entry = publish_airport(group, Path(tmp), '2026-11-26', pool, lambda u: files[u])
            self.assertEqual(entry['k'], 'eAIP/VTBL.pdf')
            self.assertEqual(entry['pages'], 2)
            self.assertEqual(len(entry['geo']), 2)
            self.assertIsNotNone(entry['geo'][0])
            self.assertIsNone(entry['geo'][1])
            self.assertEqual(len(entry['nts']), 2)
            self.assertIsNone(entry['nts'][0])
            self.assertIsNotNone(entry['nts'][1])


if __name__ == '__main__':
    unittest.main()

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


if __name__ == '__main__':
    unittest.main()

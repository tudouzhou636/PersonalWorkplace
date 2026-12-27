"""Check desktop version and entry points without running the desktop launcher."""
import re
import unittest
from pathlib import Path


class Release(unittest.TestCase):
    def test_candidate_version(self):
        root = Path(__file__).resolve().parents[1]
        index = (root/'frontend/index.html').read_text('utf8')
        self.assertIn('<span>v2.7-rc1</span>', index)
        from version import VERSION, FILE_VERSION
        self.assertEqual(VERSION, 'v2.7-rc1')
        self.assertEqual(FILE_VERSION, (2, 7, 0, 1))
        scripts = re.findall(r'<script src="/ui/([^"]+)"', index)
        self.assertEqual(scripts[-2:], ['search.js','start.js'])
        for name in scripts:
            self.assertTrue((root/'frontend'/name).is_file(), name)
        self.assertIn('--version-file', (root/'build.py').read_text('utf8'))
        self.assertIn('OK {VERSION}', (root/'main.py').read_text('utf8'))

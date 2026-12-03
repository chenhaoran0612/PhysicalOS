"""Issue #102 (关闭按钮): the cross of a dialog is not ringed when the dialog opens, and it is smaller.

How it looks and where the keyboard is are checked in a browser by tests/dialog_close_browser.cjs; here: the
console serves the two files and loads them after the files whose rules they change.
"""
import re
import tempfile
import unittest
import urllib.request
from pathlib import Path

from brainos.server import Application, make_handler
from test_product import Server

ROOT = Path(__file__).resolve().parents[1]
LINE = '<link rel="stylesheet" href="/dialog_close.css"><script src="/dialog_close.js" defer></script>'


class ServedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = Application(self.tmp.name)
        self.server = Server(make_handler(self.app))

    def tearDown(self):
        self.server.close()
        self.app.close()
        self.tmp.cleanup()

    def get(self, path):
        with urllib.request.urlopen(self.server.url + path, timeout=10) as response:
            return response.status, response.headers.get('Content-Type', ''), response.read()

    def test_the_files_are_served_as_they_are_on_disk(self):
        for name, kind in (('dialog_close.js', 'text/javascript'), ('dialog_close.css', 'text/css')):
            with self.subTest(name=name):
                status, content_type, body = self.get('/' + name)

                self.assertEqual(status, 200)
                self.assertTrue(content_type.startswith(kind), content_type)
                self.assertEqual(body, (ROOT / 'web' / name).read_bytes())

    def test_the_console_loads_them_once_after_the_rules_they_change(self):
        _, _, body = self.get('/')
        page = body.decode('utf-8')

        self.assertEqual(page.count(LINE), 1)
        before = page.split(LINE)[0]
        for earlier in ('href="/style.css"', 'href="/hover.css"', 'href="/icons.css"'):
            self.assertIn(earlier, before)


class EveryDialogTests(unittest.TestCase):
    def test_every_cross_in_the_pages_is_the_one_the_rules_are_for(self):
        """A dialog head written somewhere else must use the same class, or it keeps the old size."""
        crosses = []
        for source in sorted((ROOT / 'web').glob('*.js')):
            for button in re.findall(r'<button[^>]*aria-label="关闭"[^>]*>', source.read_text(encoding='utf-8')):
                crosses.append((source.name, button))

        self.assertGreaterEqual(len(crosses), 2)                                # the dialog and the one above it
        for name, button in crosses:
            with self.subTest(source=name):
                self.assertIn('class="close-dialog"', button)


if __name__ == '__main__':
    unittest.main()

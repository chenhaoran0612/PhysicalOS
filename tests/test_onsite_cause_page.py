"""Issue #105: a failed on-site test says why at the top of its report and in the delivery checklist.

How the report looks is checked in a browser by tests/onsite_cause_browser.cjs and its wording by
tests/onsite_cause_logic.cjs (run here too); here: the console serves the script and the stylesheet and
loads each of them once, the stylesheet after the rules it changes.
"""
import shutil
import subprocess
import tempfile
import unittest
import urllib.request
from pathlib import Path

from brainos.server import Application, make_handler
from test_product import Server

ROOT = Path(__file__).resolve().parents[1]
CSS = '<link rel="stylesheet" href="/onsite_cause.css">'
JS = '<script src="/onsite_cause.js" defer></script>'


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

    def test_the_script_and_the_stylesheet_are_served_as_they_are_on_disk(self):
        for name, kind in (('onsite_cause.js', 'text/javascript'), ('onsite_cause.css', 'text/css')):
            with self.subTest(name):
                status, content_type, body = self.get('/' + name)
                self.assertEqual(status, 200)
                self.assertTrue(content_type.startswith(kind), content_type)
                self.assertEqual(body, (ROOT / 'web' / name).read_bytes())

    def test_the_console_loads_them_once_after_the_rules_they_change(self):
        _, _, body = self.get('/')
        page = body.decode('utf-8')

        self.assertEqual(page.count(CSS), 1)
        self.assertEqual(page.count(JS), 1)
        before = page.split(CSS)[0]
        for earlier in ('href="/style.css"', 'src="/delivery.js"'):
            self.assertIn(earlier, before)


class WordingTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'node is needed for the page-logic checks')
    def test_the_page_logic_checks_pass(self):
        done = subprocess.run(['node', 'tests/onsite_cause_logic.cjs'], cwd=ROOT, capture_output=True, text=True, timeout=120)

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn('checks passed', done.stdout)


if __name__ == '__main__':
    unittest.main()

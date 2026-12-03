"""Issue #103 (能力页面优化): the robot's 能力与技能 dialog has a stylesheet of its own.

How the dialog looks is checked in a browser by tests/robot_detail_browser.cjs and its wording by
tests/robot_detail_logic.cjs (run here too); here: the console serves the stylesheet and loads it after
the files whose rules it changes.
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
LINE = '<link rel="stylesheet" href="/robot_detail.css">'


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

    def test_the_stylesheet_is_served_as_it_is_on_disk(self):
        status, content_type, body = self.get('/robot_detail.css')

        self.assertEqual(status, 200)
        self.assertTrue(content_type.startswith('text/css'), content_type)
        self.assertEqual(body, (ROOT / 'web' / 'robot_detail.css').read_bytes())

    def test_the_console_loads_it_once_after_the_rules_it_changes(self):
        _, _, body = self.get('/')
        page = body.decode('utf-8')

        self.assertEqual(page.count(LINE), 1)
        before = page.split(LINE)[0]
        for earlier in ('href="/style.css"', 'href="/safety_limits.css"', 'href="/remote_calls.css"', 'href="/body_types.css"'):
            self.assertIn(earlier, before)


class WordingTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'node is needed for the page-logic checks')
    def test_the_page_logic_checks_pass(self):
        done = subprocess.run(['node', 'tests/robot_detail_logic.cjs'], cwd=ROOT, capture_output=True, text=True, timeout=120)

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn('checks passed', done.stdout)


if __name__ == '__main__':
    unittest.main()

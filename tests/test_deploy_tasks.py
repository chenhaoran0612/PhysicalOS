"""Issue #87 — 部署与运行 by task: the page files are served and loaded, and the pure functions hold.

The page itself is checked in ``tests/deploy_tasks_logic.cjs`` and ``tests/deploy_tasks_browser.cjs``.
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
BOARDS = '<script src="/run_boards.js" defer></script>'
LINE = '<link rel="stylesheet" href="/deploy_tasks.css"><script src="/deploy_tasks.js" defer></script>'


class ServedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.application = Application(self.tmp.name)
        self.addCleanup(self.application.close)
        self.server = Server(make_handler(self.application))
        self.addCleanup(self.server.close)

    def test_the_page_files_are_served_and_loaded_once_after_the_boards(self):
        for path, mime in (('/deploy_tasks.js', 'text/javascript'), ('/deploy_tasks.css', 'text/css')):
            with urllib.request.urlopen(self.server.url + path, timeout=10) as response:
                self.assertTrue(response.headers.get('Content-Type', '').startswith(mime), path)
                self.assertEqual(response.read(), (ROOT / 'web' / path[1:]).read_bytes())
        with urllib.request.urlopen(self.server.url + '/', timeout=10) as response:
            index = response.read().decode('utf-8')
        self.assertEqual(index.count(LINE), 1)
        # The page takes 部署与运行 over from web/run_boards.js and uses its functions: it is loaded after it.
        self.assertLess(index.index(BOARDS), index.index(LINE))


class PageTests(unittest.TestCase):
    def test_the_page_script_parses_and_its_pure_functions_hold(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node 不可用')
        result = subprocess.run([node, 'tests/deploy_tasks_logic.cjs'], capture_output=True, text=True, timeout=120, cwd=str(ROOT))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r'deploy tasks logic: \d+ checks passed')


if __name__ == '__main__':
    unittest.main()

"""Task display assets and task-local presentation contracts."""
import shutil
import subprocess
import tempfile
import unittest
import urllib.request
from pathlib import Path

from brainos.server import Application, make_handler
from test_product import Server

ROOT = Path(__file__).resolve().parents[1]


class ServedTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        application = Application(temporary.name)
        self.addCleanup(application.close)
        self.server = Server(make_handler(application))
        self.addCleanup(self.server.close)

    def test_display_assets_are_served(self):
        for name, mime in [('task_display.js', 'text/javascript'), ('task_display_clip.js', 'text/javascript'),
                           ('task_display_page.js', 'text/javascript'), ('task_display.css', 'text/css')]:
            with self.subTest(name=name):
                with urllib.request.urlopen(self.server.url + '/' + name, timeout=10) as response:
                    self.assertTrue(response.headers.get('Content-Type', '').startswith(mime))
                    self.assertEqual(response.read(), (ROOT / 'web' / name).read_bytes())

    def test_display_loads_once_after_its_data_helpers(self):
        with urllib.request.urlopen(self.server.url + '/', timeout=10) as response:
            index = response.read().decode('utf-8')
        script = '<script src="/task_display.js" defer></script>'
        self.assertEqual(index.count(script), 1)
        self.assertEqual(index.count('href="/task_display.css"'), 1)
        for helper in ['task_apps.js', 'run_boards.js']:
            self.assertLess(index.index('src="/' + helper + '"'), index.index(script))
        player, lifecycle = (index.index(f'<script src="/{name}" defer></script>') for name in ('task_display_clip.js', 'task_display_page.js'))
        self.assertLess(index.index(script), player)            # issue #107: markup, then the player, then the page that uses both
        self.assertLess(player, lifecycle)

    def test_a_picture_of_a_clip_needs_a_sign_in_and_a_clip_that_exists(self):
        import urllib.error
        for query in ('clip=0123456789abcdef0123&n=0', 'clip=../../etc&n=0', ''):
            with self.subTest(query=query), self.assertRaises(urllib.error.HTTPError) as refused:
                urllib.request.urlopen(self.server.url + '/api/task-display/frame?' + query, timeout=10)
            self.assertEqual(refused.exception.code, 401)


class LogicTests(unittest.TestCase):
    def test_task_local_display_contracts(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node unavailable')
        result = subprocess.run(
            [node, 'tests/task_display_logic.cjs'], cwd=ROOT,
            capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r'task display logic: \d+ checks passed')


if __name__ == '__main__':
    unittest.main()

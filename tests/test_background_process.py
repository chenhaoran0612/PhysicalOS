"""The processes that draw simulation pictures stay out of the Dock (docs/SIM_REALISM.md, "No Dock icon").

On macOS the physically based renderer makes its process an application the moment it draws: without a word
from us every simulated robot put one more Python rocket into the Dock, for a process that has no window.
"""
import importlib.util
import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MAC = sys.platform == 'darwin'
FOREGROUND = 'Foreground'
REPORT = textwrap.dedent('''
    import os, subprocess
    def kind():
        out = subprocess.run(['lsappinfo', 'info', '-only', 'ApplicationType', str(os.getpid())],
                             capture_output=True, text=True).stdout
        return out.strip() or 'unknown'
''')


def _child(code):
    env = {**os.environ, 'PYTHONPATH': os.pathsep.join([str(ROOT), os.environ.get('PYTHONPATH', '')])}
    done = subprocess.run([sys.executable, '-c', REPORT + textwrap.dedent(code)], capture_output=True, text=True,
                          env=env, cwd=ROOT, timeout=300)
    lines = [line[4:] for line in done.stdout.splitlines() if line.startswith('@nx ')]
    return done, lines


def _has_filament():
    try:
        return importlib.util.find_spec('mujoco') is not None and importlib.util.find_spec('mujoco.studio') is not None
    except (ImportError, ValueError):
        return False


class StayOutOfTheDock(unittest.TestCase):
    @unittest.skipUnless(MAC, 'the Dock is a macOS thing')
    def test_a_process_that_asked_is_not_a_foreground_application(self):
        done, lines = _child('''
            from brainos import background_process
            print('@nx', background_process.stay_out_of_the_dock())
            print('@nx', kind())
        ''')

        self.assertEqual(done.returncode, 0, done.stderr[-400:])
        self.assertEqual(lines[0], 'True')
        self.assertNotIn(FOREGROUND, lines[1])

    @unittest.skipUnless(MAC, 'the Dock is a macOS thing')
    def test_asking_twice_is_fine(self):
        done, lines = _child('''
            from brainos import background_process
            print('@nx', background_process.stay_out_of_the_dock(), background_process.stay_out_of_the_dock())
        ''')

        self.assertEqual(done.returncode, 0, done.stderr[-400:])
        self.assertEqual(lines, ['True True'])

    def test_other_systems_are_left_alone(self):
        from brainos import background_process

        with mock.patch.object(background_process.sys, 'platform', 'linux'), \
                mock.patch.object(background_process.ctypes, 'CDLL', side_effect=AssertionError('no library is loaded')):
            self.assertFalse(background_process.stay_out_of_the_dock())

    def test_a_mac_without_the_libraries_only_says_no(self):
        from brainos import background_process

        with mock.patch.object(background_process.sys, 'platform', 'darwin'), \
                mock.patch.object(background_process.ctypes, 'CDLL', side_effect=OSError('not here')):
            self.assertFalse(background_process.stay_out_of_the_dock())


class TheMujocoTool(unittest.TestCase):
    """Both of its jobs draw: the live picture (``view``) and the preview of a check (``check``)."""

    def _run(self, argv, target):
        from brainos import mujoco_tool
        order = []
        with mock.patch('brainos.background_process.stay_out_of_the_dock', side_effect=lambda: order.append('dock') or True), \
                mock.patch(target, side_effect=lambda *a: order.append('work') or {'ok': True}), \
                mock.patch('builtins.print'):
            mujoco_tool.main(argv)
        return order

    def test_the_live_picture_asks_before_it_draws(self):
        self.assertEqual(self._run(['view', 'config.json'], 'brainos.mujoco_view.serve'), ['dock', 'work'])

    def test_a_check_asks_before_it_draws(self):
        self.assertEqual(self._run(['check', 'config.json', 'out'], 'brainos.mujoco_tool.check'), ['dock', 'work'])

    def test_wrong_arguments_draw_nothing_and_ask_nothing(self):
        self.assertEqual(self._run(['nonsense'], 'brainos.mujoco_tool.check'), [])


@unittest.skipUnless(MAC and _has_filament(), 'needs macOS and the mujoco-studio package')
class TheRealRenderer(unittest.TestCase):
    MODEL = ('<mujoco><worldbody><light name="sun" pos="0 0 3"/><geom type="plane" size="2 2 .1" rgba=".6 .7 .6 1"/>'
             '<body pos="0 0 .3"><freejoint/><geom size=".2" rgba=".9 .3 .2 1"/></body></worldbody></mujoco>')
    DRAW = '''
        import mujoco
        from brainos import mujoco_render
        model = mujoco.MjModel.from_xml_string(%r)
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        picture = mujoco_render.Picture(model, 180, 320)
        camera = mujoco.MjvCamera()
        camera.distance = 3
        rgb = picture.render(data, camera)
        print('@nx', picture.kind, int(rgb.max()) - int(rgb.min()))
        print('@nx', kind())
    ''' % MODEL

    def test_drawing_alone_makes_the_process_an_application(self):
        """What this module is for: if this stops being true, the call is no longer needed."""
        done, lines = _child(self.DRAW)

        self.assertEqual(done.returncode, 0, done.stderr[-400:])
        self.assertEqual(lines[0].split()[0], 'filament')
        self.assertIn(FOREGROUND, lines[1])

    def test_a_process_that_asked_still_draws_and_stays_out(self):
        ask = 'from brainos import background_process\nbackground_process.stay_out_of_the_dock()\n'
        done, lines = _child(ask + textwrap.dedent(self.DRAW))

        self.assertEqual(done.returncode, 0, done.stderr[-400:])
        kind, contrast = lines[0].split()
        self.assertEqual(kind, 'filament')
        self.assertGreater(int(contrast), 40)           # a picture, not one flat colour
        self.assertNotIn(FOREGROUND, lines[1])


if __name__ == '__main__':
    unittest.main()

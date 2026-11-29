"""Issue #96: where a simulation's picture is looked at from once somebody turned it (brainos/sim_camera.py)."""
import os
import tempfile
import time
import unittest
from pathlib import Path

from brainos import sim_camera

START = {'azimuth': 110.0, 'elevation': -20.0, 'zoom': 1.0}


class Camera(unittest.TestCase):
    def test_a_movement_turns_tilts_and_zooms_from_where_the_camera_stands(self):
        self.assertEqual(sim_camera.turned(START, {'turn': -35, 'tilt': -10, 'zoom': 1.5}), {'azimuth': 75.0, 'elevation': -30.0, 'zoom': 1.5})
        self.assertEqual(sim_camera.turned(START, {}), START)
        self.assertEqual(sim_camera.turned(START, {'turn': 100})['azimuth'], -150.0)           # all the way round, as often as wanted

    def test_it_never_goes_under_the_floor_overhead_or_out_of_sight(self):
        self.assertEqual(sim_camera.turned(START, {'tilt': 90})['elevation'], -3.0)
        self.assertEqual(sim_camera.turned(START, {'tilt': -90})['elevation'], -88.0)
        far = START
        for _ in range(20):
            far = sim_camera.turned(far, {'zoom': 4})
        self.assertEqual(far['zoom'], 6.0)
        near = START
        for _ in range(20):
            near = sim_camera.turned(near, {'zoom': 0.25})
        self.assertEqual(near['zoom'], 0.03)

    def test_what_is_not_a_movement_is_refused(self):
        for change in ({'turn': 'x'}, {'turn': float('nan')}, {'tilt': True}, {'zoom': 0}, {'zoom': -1}, {'zoom': 50}, {'turn': 1e9}, {'tilt': float('inf')}):
            with self.assertRaises(ValueError, msg=change):
                sim_camera.turned(START, change)
        with self.assertRaises(ValueError):
            sim_camera.turned({'azimuth': 1}, {'turn': 1})
        for value in (None, 3, [], {'azimuth': 1, 'elevation': 'x', 'zoom': 1}, {'azimuth': float('inf'), 'elevation': -1, 'zoom': 1}):
            self.assertIsNone(sim_camera.clean(value))

    def test_it_is_kept_beside_the_picture_until_given_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            view = Path(tmp) / 'view'
            self.assertIsNone(sim_camera.load(view))
            self.assertFalse(sim_camera.fresh(view, time.time()))
            sim_camera.save(view, {'azimuth': 400, 'elevation': 30, 'zoom': 99})
            self.assertEqual(sim_camera.load(view), {'azimuth': 40.0, 'elevation': -3.0, 'zoom': 6.0})
            self.assertTrue(sim_camera.fresh(view, time.time()))
            self.assertFalse(sim_camera.fresh(view, time.time() + 10))
            self.assertEqual([p.name for p in view.iterdir()], ['camera.json'])
            with self.assertRaises(ValueError):
                sim_camera.save(view, {'azimuth': 'east'})
            sim_camera.save(view, None)
            self.assertIsNone(sim_camera.load(view))
            sim_camera.save(view, None)                                     # twice is fine

    def test_a_file_that_is_not_a_camera_is_nobodys_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            view = Path(tmp)
            for text in ('', 'not json', '[1]', '{"azimuth": 1}', '{"azimuth": 1, "elevation": -5, "zoom": 1}' + ' ' * 500):
                (view / 'camera.json').write_text(text)
                self.assertIsNone(sim_camera.load(view), text[:20])
            (view / 'camera.json').unlink()
            (view / 'real.json').write_text('{"azimuth": 1, "elevation": -5, "zoom": 1}')
            os.symlink(view / 'real.json', view / 'camera.json')
            self.assertIsNone(sim_camera.load(view))                        # a link is not followed


    def test_the_ducks_own_engine_draws_from_where_it_was_turned_to(self):
        """The duck is drawn by its own process, on its own version of the engine (brainos/duck_engine.py)."""
        import importlib.util
        import json
        from types import SimpleNamespace
        if importlib.util.find_spec('numpy') is None:
            self.skipTest('needs numpy')
        import numpy as np
        from brainos import duck_engine
        with tempfile.TemporaryDirectory() as tmp:
            view = Path(tmp)

            def no_joint(_name):
                raise KeyError('no such joint')
            frames = duck_engine.Frames(SimpleNamespace(model=SimpleNamespace(joint=no_joint), data=None), view)
            frames.renderer = SimpleNamespace(update_scene=lambda _data, _camera: None, render=lambda: np.zeros((2, 2, 3), dtype=np.uint8))
            frames.camera = SimpleNamespace(lookat=[0.0, 0.0, 0.0], azimuth=0.0, elevation=0.0, distance=0.0)
            frames.maybe(0.0, False, 0.0)
            self.assertEqual((frames.camera.azimuth, frames.camera.elevation, frames.camera.distance), (150.0, -12.0, 0.62))      # as before #96
            self.assertEqual(json.loads((view / 'state.json').read_text())['camera'], duck_engine.DUCK_CAMERA)
            sim_camera.save(view, sim_camera.turned(duck_engine.DUCK_CAMERA, {'turn': 30, 'tilt': -8, 'zoom': 2}))
            (view / 'watch').touch()
            frames.maybe(10.0, False, 0.0)
            self.assertEqual((frames.camera.azimuth, frames.camera.elevation, frames.camera.distance), (180.0 - 360.0, -20.0, 1.24))
            self.assertTrue((view / 'frame.png').read_bytes().startswith(b'\x89PNG'))
            self.assertLess(frames.next - 10.0, 0.1)                        # while it is being turned the pictures come faster


if __name__ == '__main__':
    unittest.main()

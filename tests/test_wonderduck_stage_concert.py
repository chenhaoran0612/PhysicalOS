import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from wonderduck_stage.concert import shot, frame_index, HIGHLIGHTS


class ConcertTests(unittest.TestCase):
    def test_camera_picks_up_ground_work_and_the_whole_line(self):
        for at in (43, 85, 121, 155, 193):
            self.assertLess(shot(at, [.2, .1])[2], 1.9)
        self.assertGreater(shot(240, [.2, .1])[2], 4.)
        self.assertTrue(all(np.isfinite(shot(t, [.2, .1])[0]).all() for t in range(320)))

    def test_edit_is_on_bars_and_not_retimed(self):
        for a, b in HIGHLIGHTS:
            self.assertEqual(a % 2, 0)
            self.assertEqual(b % 2, 0)
            self.assertEqual(frame_index(b) - frame_index(a), 50 * (b-a))
        for beat in (43, 85, 121, 155, 193, 241):
            self.assertTrue(any(a <= beat < b for a, b in HIGHLIGHTS))

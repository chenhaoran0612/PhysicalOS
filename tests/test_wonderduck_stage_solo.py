import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from wonderduck_stage.solo import build_music_score, measured_hits, SKILLS, read_trace, clearance


class SoloTests(unittest.TestCase):
    def test_meter_and_finale(self):
        hits = {key: [i * 40 - 8 + 3.26, i * 40 - 8 + 8.02]
                for i, key in enumerate(SKILLS, 1)}
        score = build_music_score(hits)
        sections = score['sections']
        self.assertEqual([s['id'] for s in sections[1:6]], list(SKILLS))
        self.assertEqual(score['duration_s'], 320)
        self.assertEqual(sections[-1]['start_s'], 232)
        self.assertEqual(sections[-1]['accents_s'][1:5], [240, 256, 272, 288])
        for left, right in zip(sections, sections[1:]):
            self.assertEqual(left['end_s'], right['start_s'])
            self.assertEqual(left['start_s'] % 2, 0)
        np.testing.assert_allclose(sections[1]["accents_s"], [35.26, 40.02])
        self.assertTrue(sections[3]['breaks_s'])
        with self.assertRaises(ValueError):
            build_music_score(dict(hits, water=[72.]))

    def test_real_motion_attack_is_not_quantized(self):
        times = np.arange(0, 40, .02)
        poses = np.zeros((len(times), 21))
        poses[times >= 6.24, 7] = 1.
        self.assertEqual(measured_hits(times, poses, [6.1]), [6.24])
        with self.assertRaises(ValueError):
            measured_hits(times, poses, [48.])

    def test_gap_accounts_for_moving_solo(self):
        poses = np.zeros((9, 3, 21))
        positions = [[i, 0] for i in range(9)]
        poses[0, 1, 0] = .95
        result = clearance(poses, positions)
        self.assertEqual(result['pair'], [0, 1])
        self.assertLess(result['minimum_gap_m'], 0)
        self.assertFalse(result['passed'])

    def test_reject_short_trace(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'short.npz'
            np.savez(path, times=[0, .02], qpos=np.zeros((2, 21)))
            with self.assertRaises(ValueError):
                read_trace(path, 320)

    def test_reject_stale_or_failed_observers(self):
        import json
        from tempfile import TemporaryDirectory
        from wonderduck_stage.solo import validate_sources
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / 'ensemble'
            folder.mkdir()
            path = folder / 'robot_01.report.json'
            path.write_text(json.dumps({'passed': False}))
            with self.assertRaisesRegex(ValueError, 'robot_01'):
                validate_sources(root)
            path.write_text(json.dumps({'passed': True, 'trajectory_sha256': 'stale', 'observation_s': 84}))
            (folder / 'robot_01.npz').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'robot_01'):
                validate_sources(root)

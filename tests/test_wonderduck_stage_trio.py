"""The short cut keeps the three requested solos at native tempo."""
from pathlib import Path
import sys
import tempfile
import unittest
import wave

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from wonderduck_stage import trio
from wonderduck_stage.concert import section
from wonderduck_stage.solo import TITLES


class TrioTests(unittest.TestCase):
    def test_edit_keeps_only_the_requested_solos_and_finale(self):
        titles = [TITLES[section(trio.source_time(t))] for t in range(160)]
        self.assertEqual(list(dict.fromkeys(titles)), [
            '九只开场', '没电了，又满了', '地板舞定格', '鞠躬鞠过头', '九只同拍'])
        for start, end, source in trio.CUTS:
            self.assertEqual(start % 2, 0)
            self.assertEqual(source % 2, 0)
            self.assertEqual(trio.source_time(end - .04), source + (end - .04 - start))
        with self.assertRaises(ValueError):
            trio.source_time(160)

    def test_pcm_preserves_beats_and_sit_down_chord(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dst = Path(folder) / 'music.wav', Path(folder) / 'short.wav'
            with wave.open(str(src), 'wb') as f:
                f.setparams((2, 2, 1000, 0, 'NONE', 'not compressed'))
                f.writeframes(np.repeat(np.arange(320, dtype='<i2'), 2000).tobytes())
            trio.cut_music(src, dst)
            with wave.open(str(dst)) as f:
                self.assertEqual(f.getnframes(), 160000)
                samples = np.frombuffer(f.readframes(f.getnframes()), dtype='<i2').reshape(-1, 2)
                self.assertEqual(samples[500::1000, 0].tolist(), [trio.source_time(t) for t in range(160)])
                self.assertEqual(samples[144500, 0], 304)

    def test_short_music_rejected_before_writing_output(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dst = Path(folder) / 'music.wav', Path(folder) / 'short.wav'
            with wave.open(str(src), 'wb') as f:
                f.setparams((2, 2, 1000, 0, 'NONE', 'not compressed'))
            with self.assertRaises(ValueError):
                trio.cut_music(src, dst)
            self.assertFalse(dst.exists())

    def test_standing_cut_rejects_dips_except_during_the_three_lead_skills(self):
        poses = np.zeros((9, 8001, 21))
        poses[:, :, 2] = .11
        poses[:, :, 3] = 1
        skills = [{'start_s': start, 'end_s': start+20} for start in trio.STARTS]
        for row in skills:
            poses[0, (row['start_s']+1)*50, 2] = .06
        check = trio.check_standing(poses, skills)
        self.assertEqual(check['standing_at_start'], 9)
        self.assertEqual(check['standing_at_end'], 9)
        for robot, frame in ((1, 1250), (0, 0), (0, 7999), (8, 8000)):
            with self.subTest(robot=robot, frame=frame), self.assertRaises(ValueError):
                failed = poses.copy()
                failed[robot, frame, 2] = .06
                trio.check_standing(failed, skills)
        poses[2, 500, 3:7] = [0, 1, 0, 0]
        with self.assertRaises(ValueError):
            trio.check_standing(poses, skills)

"""Exercise musical timing at the exported PCM boundary."""
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from wonderduck_stage.beat_audio import write_music


def section(name, start, end, accents=()):
    return {'id': name, 'start_s': start, 'end_s': end, 'accents_s': list(accents)}


def render(*sections):
    score = {'duration_s': sections[-1]['end_s'], 'bpm': 120, 'sections': sections}
    with tempfile.TemporaryDirectory() as folder:
        path = write_music(score, Path(folder) / 'song.wav')
        with wave.open(str(path), 'rb') as track:
            assert (track.getframerate(), track.getsampwidth(), track.getnchannels()) == (48000, 2, 2)
            samples = np.frombuffer(track.readframes(track.getnframes()), dtype='<i2')
    return samples.reshape(-1, 2).astype(float) / 32768


class MusicTests(unittest.TestCase):
    def test_final_ensemble_reprises_then_sits_and_fades(self):
        # Relative to the 232 s ensemble entrance, four identical refrain
        # attacks at +8, +24, +40 and +56, then the sit cue at +72 s.
        song = render(section('ensemble', 0, 88, [8, 24, 40, 56, 72]))
        for t in (24, 40, 56):
            np.testing.assert_array_equal(song[round(8.5*48000):9*48000],
                                          song[round((t+.5)*48000):(t+1)*48000])
        self.assertGreater(np.std(song[72*48000:round(72.1*48000)]), .1)
        self.assertLess(np.std(song[74*48000:80*48000]), .65*np.std(song[64*48000:70*48000]))
        self.assertGreater(np.std(song[80*48000:82*48000]), .005)
        self.assertLess(np.std(song[-48000:]), .2*np.std(song[80*48000:82*48000]))
        self.assertEqual(song[-1].tolist(), [0., 0.])

    def test_full_arrangement_and_reproducible_runtime(self):
        ids = ('opening', 'flash_step', 'penalty', 'water', 'drunk_circle', 'recharge',
               'floor_spin', 'bow_roll', 'ensemble', 'false_ending', 'last_beat')
        song = render(*(section(name, 6*i, 6*i+6, [6*i+1]) for i, name in enumerate(ids)))
        self.assertEqual(len(song), 66 * 48000)
        self.assertLess(np.max(abs(song)), .995)
        self.assertGreater(np.std(song[:, 0] - song[:, 1]), .005)
        self.assertGreater(np.std(song), .04)
        self.assertTrue(np.all(song[56*48000:60*48000] == 0))
        self.assertGreater(np.std(song[60*48000:]), .02)
        self.assertEqual(song[-1].tolist(), [0., 0.])

    def test_real_time_hit_does_not_move_underlying_beat(self):
        start = 1.037
        before = render(section('flash_step', 0, 4.01))
        after = render(section('flash_step', 0, 4.01, [start]))
        self.assertEqual(len(after), round(4.01*48000))
        delta = abs(after - before).max(axis=1)
        self.assertLess(abs(np.argmax(delta > .005)/48000 - start), .003)
        self.assertGreater(np.max(delta), .1)
        np.testing.assert_array_equal(before[3*48000:], after[3*48000:])

    def test_invalid_schedules_do_not_replace_existing_audio(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'track.wav'
            path.write_bytes(b'prior')
            for bad in (section('opening', 0, 4, [float('nan')]), section('opening', 0, 4, [-1]),
                        section('opening', 1, 4), section('unknown', 0, 4), section('opening', 0, 5)):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    write_music({'bpm': 120, 'duration_s': 4, 'sections': [bad]}, path)
            self.assertEqual(path.read_bytes(), b'prior')

    def test_breaks_mute_only_the_requested_window_in_absolute_time(self):
        entry = section('opening', 0, 2)
        solo = section('recharge', 2, 8, [4.5, 5.5])
        song = render(entry, {**solo, 'breaks_s': [[4., 5.5]]})
        self.assertEqual(abs(song[4*48000:round(5.5*48000)]).max(), 0)
        self.assertGreater(song[round(5.5*48000):round(5.6*48000)].std(), .05)
        with self.assertRaises(ValueError):
            render(entry, {**solo, 'breaks_s': [[1., 3.]]})

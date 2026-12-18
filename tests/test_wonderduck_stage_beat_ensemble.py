"""Timing and evidence for the long and short lead solos and nine-way unison."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

from wonderduck_stage import beat_ensemble as ensemble
from wonderduck_stage.physics import DURATIONS, validate_cues

PROJECT = Path(__file__).resolve().parents[1] / '.build/wonderduck-stage/private/project'


class BeatEnsembleTests(unittest.TestCase):
    def test_standing_trio_has_no_rise_or_sit_commands(self):
        score = ensemble.build_ensemble(trio=True, standing=True)
        self.assertTrue(score['standing_bookends'])
        for robot in range(9):
            track = [cue for cue in score['cues'] if cue['robot'] == robot]
            validate_cues(track, 160, initially_standing=True)
            self.assertEqual({c['action'] for c in track}, {'look_around', 'heading_adjust'})
            self.assertEqual([c['at_s'] for c in track if c.get('variation') == 'observe'],
                             [16, 32, 48, 64, 80, 96] if robot else [])
            self.assertEqual([c['at_s'] for c in track if c['at_s'] >= 112], [112.5, 120, 128.5, 136])
        with self.assertRaises(ValueError):
            validate_cues([{'at_s': 0, 'action': 'rise'}], 160, initially_standing=True)
        with self.assertRaises(ValueError):
            validate_cues([], 160, initially_standing='yes')
        with self.assertRaises(ValueError):
            ensemble.build_ensemble(standing=True)

    def test_single_low_sample_fails_the_continuous_standing_check(self):
        trace = {'trunk_xyz': np.array([[0., 0., z] for z in (.11, .094, .11)]),
                 'tilt_deg': np.zeros(3)}
        check = ensemble.standing_check(trace)
        self.assertEqual(check['nonstanding_frames'], 1)
        self.assertFalse(check['passed'])

    @unittest.skipUnless((PROJECT / 'app_kit/actions.py').is_file(), 'Private action package unavailable')
    def test_standing_preview_begins_and_ends_up_without_a_rise(self):
        cues = [{'action': 'heading_adjust', 'at_s': 8.5},
                {'action': 'look_around', 'at_s': 16, 'variation': 'observe'}]
        _, track, report = ensemble._simulate((1, cues, PROJECT, ensemble.SEED + 1, 26, True))
        self.assertTrue(report['standing_bookends'])
        self.assertTrue(report['passed'])
        self.assertTrue(report['initialization']['still'])
        self.assertTrue(report['final_endpoint']['still'])
        self.assertFalse(report['final_seated'])
        self.assertEqual(report['standing_check']['frames_checked'], 1301)
        self.assertGreater(track['trunk_xyz'][:, 2].min(), .095)

    def test_trio_keeps_six_quiet_gestures_then_everyone_joins_on_beat(self):
        score = ensemble.build_ensemble(trio=True)
        self.assertEqual(score['duration_s'], 160)
        self.assertEqual([ensemble.section_at(t, trio=True) for t in (0, 16, 48, 80, 112)],
                         ['opening', 'recharge', 'floor_spin', 'bow_roll', 'ensemble'])
        for robot in range(9):
            track = [c for c in score['cues'] if c['robot'] == robot]
            validate_cues(track, 160)
            self.assertEqual((track[0]['at_s'], track[0]['action']), (0, 'rise'))
            self.assertEqual([c['at_s'] for c in track if c.get('variation') == 'observe'],
                             [16, 32, 48, 64, 80, 96] if robot else [])
            self.assertEqual([(c['at_s'], c['action']) for c in track if c['at_s'] >= 112],
                             [(112.5, 'heading_adjust'), (120, 'look_around'), (128.5, 'heading_adjust'),
                              (136, 'look_around'), (144, 'stage_seated_hold')])
            if robot == 0:
                self.assertFalse([c for c in track if 0 < c['at_s'] < 112])

    def test_trio_does_not_replace_the_unison_with_observation(self):
        run = SimpleNamespace(data=SimpleNamespace(time=0.), _control=Mock())
        watch = ensemble._Observer(run, 1, (16, 32, 48, 64, 80, 96))
        for seconds in (97, 113, 129, 145):
            run.data.time = seconds
            watch._control('standing', [.4] * 13)
        self.assertEqual(watch.observed_ticks, 1)
        run._control.assert_called_with('standing', [.4] * 13)

    def test_nine_complete_tracks_on_beat_with_preparation_and_recovery(self):
        score = ensemble.build_ensemble()
        self.assertEqual((score['robot_count'], score['bpm'], score['duration_s']), (9, 120, 320))
        for robot in range(9):
            track = [cue for cue in score['cues'] if cue['robot'] == robot]
            self.assertEqual(track, sorted(track, key=lambda c: c['at_s']))
            validate_cues(track, 320)
            self.assertEqual(track[-1]['action'], 'stage_seated_hold')
            for i, cue in enumerate(track):
                self.assertEqual(cue['at_s'] % .5, 0)
                if i:
                    prev = track[i - 1]
                    self.assertGreaterEqual(cue['at_s'] - prev['at_s'] - DURATIONS[prev['action']], .6)
                    if cue['action'] == 'look_around':
                        self.assertEqual(prev['action'], 'heading_adjust')
            self.assertEqual((track[0]['at_s'], track[0]['action']), (0, 'rise'))
            self.assertEqual([c['at_s'] for c in track if c['action']=='stage_seated_hold'], [304])
            self.assertEqual([c['at_s'] for c in track if c['at_s'] >= 232],
                             [232.5, 240, 248.5, 256, 264.5, 272, 280.5, 288, 304])
            during = [c for c in track if 32 <= c['at_s'] < 232]
            if robot == 0:
                self.assertFalse(during)
            else:
                observations = [c for c in during if c['action'] == 'look_around']
                self.assertTrue(observations)
                self.assertTrue(all(c.get('variation') == 'observe' for c in observations))
                self.assertTrue(all(c['action'] in ('heading_adjust', 'look_around') for c in during))

    def test_observers_look_inwards_and_sway_gently_until_unison(self):
        self.assertEqual([ensemble.section_at(t) for t in (32, 72, 112, 152, 192)],
                         ['water', 'drunk_circle', 'recharge', 'floor_spin', 'bow_roll'])
        for side in range(1, 5):
            for t in (16.5, 32.5, 67, 82, 114, 179, 193.5, 228):
                left = ensemble.observation(side, t)
                right = ensemble.observation(9-side, t)
                self.assertTrue(0 < left[5] <= .4)
                self.assertAlmostEqual(left[5], -right[5])
                self.assertLessEqual(abs(left[10]), .04)
                self.assertLessEqual(abs(left[11]), .04)
                self.assertTrue(all(v == 0 for i, v in enumerate(left) if i not in (5, 10, 11)))
        self.assertNotEqual(ensemble.observation(1, 34.5)[10], ensemble.observation(1, 35.5)[10])
        for t in (0, 6.5, 16, 22, 29, 232, 240, 304):
            self.assertEqual(ensemble.observation(2, t), [0.] * 13)

    def test_only_solo_observation_replaces_a_standing_command(self):
        run = SimpleNamespace(data=SimpleNamespace(time=4.), _control=Mock())
        watch = ensemble._Observer(run, 1)
        run.data.time = 21.
        command = [.3] * 13
        watch._control('velocity', command)
        run._control.assert_called_with('velocity', command)
        watch._control('standing', command)
        run._control.assert_called_with('standing', ensemble.observation(1, 17.))
        run.data.time = 245.
        watch._control('standing', command)
        run._control.assert_called_with('standing', command)
        self.assertEqual(watch.observed_ticks, 1)

    @unittest.skipUnless((PROJECT / 'app_kit/actions.py').is_file(), 'Private action package unavailable')
    def test_first_gesture_in_real_physics_ramps_in_and_settles(self):
        cues = [{'action': 'rise', 'at_s': 0}, {'action': 'heading_adjust', 'at_s': 8.5},
                {'action': 'look_around', 'at_s': 16, 'variation': 'observe'},
                {'action': 'stage_seated_hold', 'at_s': 25}]
        _, track, report = ensemble._simulate((1, cues, PROJECT, ensemble.SEED + 1, 32, False))
        self.assertEqual(report['observation_s'], 6.)
        self.assertTrue(report['passed'])
        self.assertTrue(report['final_seated'])
        self.assertEqual(track['qpos'].shape, (1601, 21))

    def test_pass_requires_nine_validated_tracks_and_cannot_overwrite(self):
        with TemporaryDirectory() as directory:
            out = Path(directory) / 'result'
            def fake(job):
                robot, cues, project, seed, duration, standing = job
                sample = {'times': np.array([0., duration]), 'tilt_deg': np.zeros(2)}
                arrays = {k: np.zeros((2, n)) for k, n in [('qpos', 21), ('qvel', 20), ('trunk_xyz', 3)]}
                return robot, {**sample, **arrays}, {'passed': cues[0]['robot'] != 4, 'seed': seed}
            with patch.object(ensemble, '_simulate', side_effect=fake):
                self.assertFalse(ensemble.rehearse(out, Path(directory), workers=1))
            metrics = json.loads((out / 'metrics.json').read_text())
            self.assertEqual(metrics['failed_robots'], [4])
            self.assertEqual(len(list(out.glob('robot_*.npz'))), 9)
            self.assertFalse(metrics['lead_skills_simulated_in_base'])
            with self.assertRaises(FileExistsError):
                ensemble.rehearse(out, Path(directory), workers=1)

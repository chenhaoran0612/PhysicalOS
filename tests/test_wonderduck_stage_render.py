"""Replay inputs must be real, aligned nine- or ten-robot traces; no pose synthesis."""
import tempfile
import unittest
import sys
import json
import io
from types import SimpleNamespace
from unittest.mock import patch, Mock
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from wonderduck_stage.render import load_trajectories, sample_index, stage_offset, load_score, snapshot_time, render_show, StageRenderer


class ReplayInputs(unittest.TestCase):
    def test_signature_snapshot_follows_actual_prepared_cues(self):
        from wonderduck_stage.scores import build_score
        for gap in (0., .6, 1.2):
            with self.subTest(gap=gap):
                scores = {show: build_score(show, gap=gap) for show in 'ABC'}
                # Locate the narrative events in the final score, after heading
                # preparation has shifted cues; original draft times are obsolete.
                last_solo = next(c for c in scores['A']['cues']
                                 if c['section'] == 'last_beat' and c['action'] == 'look_around'
                                 and c['robot'] == scores['A']['roles']['silent_protagonist'])
                first_ensemble = next(c for c in scores['B']['cues']
                                      if c['section'] == 'reconcile' and c['action'] == 'look_around')
                clock_wave = [c for c in scores['C']['cues']
                              if c['section'] == 'clockwork' and c['action'] == 'look_around'
                              and c['robot'] == 9]
                self.assertEqual(len(clock_wave), 2)
                reverse_wave = clock_wave[1]
                for show, cue, offset in (('A', last_solo, 6.5), ('B', first_ensemble, 3.),
                                          ('C', reverse_wave, 3.)):
                    actual = snapshot_time(scores[show])
                    self.assertAlmostEqual(actual, cue['at_s'] + offset)
                    self.assertGreaterEqual(actual, cue['at_s'])
                    self.assertLess(actual, cue['at_s'] + scores[show]['action_durations_s']['look_around'])

    def test_snapshot_uses_full_trace_even_outside_video_crop(self):
        score = {'id': 'A', 'duration_s': 30., 'positions': [[0., 0.]] * 10,
                 'cues': [{'at_s': 12., 'robot': 1, 'action': 'look_around', 'section': 'last_beat'}]}
        times = np.array([0., 1., 18.5, 30.])
        trajectory = {'times': times, 'qpos': np.repeat(times[:, None], 21, axis=1)}
        observed = []
        def draw(poses, view):
            observed.append((float(poses[0][0]), view))
            return np.zeros((2, 2, 3), dtype=np.uint8)
        compositor = SimpleNamespace(draw=draw, close=lambda: None)
        writer = SimpleNamespace(stdin=io.BytesIO(), stderr=io.BytesIO(), wait=lambda: 0,
                                 poll=lambda: 0)
        with tempfile.TemporaryDirectory() as path:
            with patch('wonderduck_stage.render.load_score', return_value=score), \
                 patch('wonderduck_stage.render.load_trajectories', return_value=[trajectory] * 10), \
                 patch('wonderduck_stage.render.StageRenderer', return_value=compositor), \
                 patch('wonderduck_stage.render._writer', return_value=writer):
                render_show('score.json', 'traces', path, fps=1., start_s=1., end_s=2., width=2, height=2)
            metadata = json.loads((Path(path) / 'A_render.json').read_text())
            self.assertEqual((metadata['start_s'], metadata['end_s']), (1., 2.))
            self.assertEqual(metadata['snapshot_s'], 18.5)
            self.assertEqual(observed, [(1., 'front'), (1., 'far'), (18.5, 'front'), (18.5, 'far')])
            self.assertTrue((Path(path) / 'A_front.png').is_file())
            self.assertTrue((Path(path) / 'A_far.png').is_file())

    def test_nine_robot_score_is_supported_only_for_a(self):
        with tempfile.TemporaryDirectory() as path:
            target = Path(path) / 'score.json'
            for show, count, declared, valid in (
                ('A', 9, 9, True), ('A', 9, None, True), ('A', 10, None, True),
                ('B', 10, 10, True), ('C', 10, None, True), ('B', 9, 9, False),
                ('C', 9, 9, False), ('A', 9, 10, False), ('A', 10, 9, False),
                ('A', 8, 8, False), ('A', 10, True, False), ('A', 10, 10., False)):
                with self.subTest(show=show, count=count, declared=declared):
                    score = {'id': show, 'duration_s': 30., 'positions': [[0, 0]] * count}
                    if declared is not None:
                        score['robot_count'] = declared
                    target.write_text(json.dumps(score))
                    if valid:
                        self.assertEqual(len(load_score(target)['positions']), count)
                    else:
                        with self.assertRaises(ValueError):
                            load_score(target)

    def test_nine_traces_do_not_need_or_synthesize_tenth_robot(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            for robot in range(9):
                np.savez(root / f'robot_{robot:02}.npz', times=[0., 1.],
                         qpos=np.full((2, 21), robot))
            rows = load_trajectories(root, 1., robot_count=9)
            self.assertEqual(len(rows), 9)
            np.testing.assert_array_equal(rows[-1]['qpos'], np.full((2, 21), 8))
            with self.assertRaises(FileNotFoundError):
                load_trajectories(root, 1.)
            with self.assertRaises(ValueError):
                load_trajectories(root, 1., robot_count=8)

    def test_compositor_draws_exactly_the_number_of_stage_positions(self):
        compositor = StageRenderer.__new__(StageRenderer)
        compositor.offsets = [np.zeros(3) for _ in range(9)]
        compositor.span, compositor.centre = 2., np.zeros(3)
        compositor.camera = SimpleNamespace(lookat=np.zeros(3))
        compositor.model = compositor.data = compositor.option = compositor.perturb = None
        compositor._pose = Mock()
        add_geoms = Mock()
        compositor.mj = SimpleNamespace(mjv_addGeoms=add_geoms,
                                       mjtCatBit=SimpleNamespace(mjCAT_DYNAMIC=2))
        compositor.renderer = SimpleNamespace(update_scene=Mock(), scene=None,
                                              render=lambda: np.zeros((2, 2, 3)))
        compositor.draw([np.zeros(21) for _ in range(9)])
        self.assertEqual(compositor._pose.call_count, 9)
        self.assertEqual(add_geoms.call_count, 8)
        for count in (8, 10):
            with self.assertRaises(ValueError):
                compositor.draw([np.zeros(21) for _ in range(count)])

    def test_nine_robot_render_records_count_and_requests_nine_sources(self):
        score = {'id': 'A', 'title': '最后一拍（九只版）', 'robot_count': 9,
                 'duration_s': 30., 'positions': [[0., 0.]] * 9}
        trajectory = {'times': np.array([0., 30.]), 'qpos': np.zeros((2, 21))}
        counts = []
        def draw(poses, view):
            counts.append(len(poses))
            return np.zeros((2, 2, 3), dtype=np.uint8)
        compositor = SimpleNamespace(draw=draw, close=lambda: None)
        writer = SimpleNamespace(stdin=io.BytesIO(), stderr=io.BytesIO(), wait=lambda: 0,
                                 poll=lambda: 0)
        with tempfile.TemporaryDirectory() as path:
            with patch('wonderduck_stage.render.load_score', return_value=score), \
                 patch('wonderduck_stage.render.load_trajectories', return_value=[trajectory] * 9) as loader, \
                 patch('wonderduck_stage.render.StageRenderer', return_value=compositor), \
                 patch('wonderduck_stage.render._writer', return_value=writer):
                render_show('score.json', 'traces', path, fps=1., start_s=1., end_s=2., width=2, height=2)
            loader.assert_called_once_with('traces', 30., robot_count=9)
            metadata = json.loads((Path(path) / 'A_render.json').read_text())
            self.assertEqual(metadata['robot_count'], 9)
            self.assertEqual(metadata['title'], score['title'])
            self.assertEqual(counts, [9, 9, 9, 9])

    def test_minimal_render_fixture_uses_midpoint(self):
        self.assertEqual(snapshot_time({'id': 'A', 'duration_s': 20}), 10.)

    def test_stage_axes_preserve_depth_and_lateral(self):
        self.assertEqual(stage_offset([2, 3]), [3.0, -2.0, 0.0])

    def test_sample_never_interpolates_or_looks_ahead(self):
        self.assertEqual(sample_index(np.array([0., .1, .2]), .15), 1)
        self.assertEqual(sample_index(np.array([0., .1, .2]), .2), 2)

    def test_show_id_cannot_escape_output_directory(self):
        with tempfile.TemporaryDirectory() as path:
            score = Path(path) / 'score.json'
            score.write_text(json.dumps({'id': '../../escape', 'duration_s': 1, 'positions': [[0, 0]] * 10}))
            with self.assertRaisesRegex(ValueError, 'Show id'):
                load_score(score)

    def test_missing_robot_is_an_error(self):
        with tempfile.TemporaryDirectory() as path:
            with self.assertRaises(FileNotFoundError):
                load_trajectories(Path(path), 1.)

    def test_truncated_trace_cannot_be_extended_to_full_show(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            for robot in range(10):
                np.savez(root / f'robot_{robot:02}.npz', t=[0., .1], qpos=np.zeros((2, 21)))
            with self.assertRaisesRegex(ValueError, 'cover'):
                load_trajectories(root, 30.)

    def test_nonfinite_pose_is_rejected(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            for robot in range(10):
                np.savez(root / f'robot_{robot:02}.npz', t=[0., 1.], qpos=np.full((2, 21), np.nan))
            with self.assertRaisesRegex(ValueError, 'finite'):
                load_trajectories(root, 1.)

    def test_complete_trace_is_read_without_changing_pose(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            pose = np.arange(42).reshape(2, 21)
            for robot in range(10):
                np.savez(root / f'robot_{robot:02}.npz', t=[0., 1.], qpos=pose)
            rows = load_trajectories(root, 1.)
            np.testing.assert_array_equal(rows[9]['qpos'], pose)


if __name__ == '__main__':
    unittest.main()

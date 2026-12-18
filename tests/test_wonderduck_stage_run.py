"""Evidence aggregation must never turn missing/failed physics into a pass."""
import tempfile
import unittest
import contextlib
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from wonderduck_stage.run import aggregate, search_spacing, save_robot, load_robot, validate_trajectory, run_show, source_manifest, main, _simulate, runtime_manifest, arguments


class StageRunTests(unittest.TestCase):
    def test_cli_nine_robots_requires_only_a_and_defaults_to_ten(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'app_kit').mkdir()
            (root / 'app_kit/actions.py').write_text('# source')
            base = ['--project-root', str(root), '--out', str(root / 'run')]
            self.assertEqual(arguments(base).robot_count, 10)
            self.assertEqual(arguments(base + ['--robot-count', '9', '--shows', 'A']).robot_count, 9)
            for extra in (['--robot-count', '9'], ['--robot-count', '9', '--shows', 'B'],
                          ['--robot-count', '9', '--shows', 'A', 'C'], ['--robot-count', '8']):
                with self.subTest(extra=extra), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    arguments(base + extra)

    def test_nine_robot_manifest_records_explicit_count(self):
        with tempfile.TemporaryDirectory() as folder:
            root, out = Path(folder) / 'project', Path(folder) / 'run'
            (root / 'app_kit').mkdir(parents=True)
            (root / 'app_kit/actions.py').write_text('# source')
            with patch('wonderduck_stage.scores.build_score', return_value={'cues': []}) as builder, \
                    patch('wonderduck_stage.run.run_show', return_value=({'passed': True}, {})):
                code = main(['--project-root', str(root), '--out', str(out), '--shows', 'A', '--robot-count', '9'])
            self.assertEqual(code, 0)
            self.assertEqual(builder.call_args.kwargs['robot_count'], 9)
            for file in ('manifest.json', 'invocation.json', 'progress.json'):
                self.assertEqual(json.loads((out / file).read_text())['robot_count'], 9)
            with patch('wonderduck_stage.scores.build_score', return_value={'cues': []}), \
                    self.assertRaisesRegex(ValueError, 'new output directory'):
                main(['--project-root', str(root), '--out', str(out), '--shows', 'A',
                      '--robot-count', '10', '--resume'])

    def test_nine_robot_aggregation_requires_exact_count(self):
        reports = [{'passed': True} for _ in range(9)]
        self.assertTrue(aggregate(reports, robot_count=9)['passed'])
        self.assertEqual(aggregate(reports, robot_count=9)['robots_expected'], 9)
        self.assertFalse(aggregate(reports[:8], robot_count=9)['passed'])
        self.assertFalse(aggregate(reports + [{'passed': True}], robot_count=9)['passed'])
        self.assertFalse(aggregate(reports)['passed'])

    def test_nine_robot_search_checks_ninth_robot_and_rejects_missing_trace(self):
        def builder(show, spacing, gap, robot_count=10):
            self.assertEqual(robot_count, 9)
            return {'positions': [[i * spacing, 0] for i in range(8)] + [[0., 0.]]}
        trajectories = [{'trunk_xyz': np.zeros((2, 3))} for _ in range(9)]
        self.assertFalse(search_spacing('A', trajectories, builder, robot_count=9)['passed'])
        with self.assertRaises(ValueError):
            search_spacing('A', trajectories[:8], builder, robot_count=9)

    def test_nine_robot_search_can_select_larger_spacing_without_changing_ten(self):
        def builder(show, spacing, gap, robot_count=10):
            return {'positions': [[i * spacing, 0] for i in range(robot_count)]}
        trajectories = [{'trunk_xyz': np.array([[0., 0., .1], [.26, 0., .1]])} for _ in range(10)]
        nine = search_spacing('A', trajectories[:9], builder, robot_count=9)
        self.assertEqual([candidate['spacing_m'] for candidate in nine['candidates']],
                         [.6, .8, 1.0, 1.2, 1.4, 1.6])
        self.assertEqual(nine['selected_spacing_m'], 1.2)
        self.assertTrue(nine['passed'])
        self.assertFalse(nine['candidates'][2]['feasible'])
        for show in 'ABC':
            ten = search_spacing(show, trajectories, builder)
            self.assertEqual([candidate['spacing_m'] for candidate in ten['candidates']], [.6, .8, 1.0])
            self.assertIsNone(ten['selected_spacing_m'])

    def test_nine_robot_runner_saves_exactly_nine_reports(self):
        def simulator(cues, duration, seed, project, initialization_action):
            trajectory = {'times': np.array([0., duration]), 'qpos': np.zeros((2, 21)),
                          'qvel': np.zeros((2, 20)), 'trunk_xyz': np.zeros((2, 3)),
                          'tilt_deg': np.zeros(2)}
            return trajectory, {'passed': True, 'seed': seed}
        def builder(show, spacing=.8, gap=.6, robot_count=10):
            self.assertEqual(robot_count, 9)
            return {'cues': [], 'duration_s': 300, 'robot_count': robot_count,
                    'positions': [[i * spacing, 0] for i in range(robot_count)]}
        with tempfile.TemporaryDirectory() as folder:
            args = SimpleNamespace(out=Path(folder), gap=.6, seed=0, project_root=Path(folder),
                                   resume=False, workers=1, body_radius=.25, robot_count=9)
            progress = {}
            with patch('wonderduck_stage.run._simulate', side_effect=simulator) as simulate, \
                    patch('wonderduck_stage.scores.build_score', side_effect=builder):
                metrics, search = run_show('A', args, {'source': 'test'}, progress)
            self.assertEqual(simulate.call_count, 9)
            self.assertTrue(metrics['passed'])
            self.assertEqual(metrics['robots_expected'], 9)
            self.assertEqual(progress['expected_in_show'], 9)
            self.assertEqual(len(list((args.out / 'runs/A').glob('robot_*.npz'))), 9)
            self.assertFalse((args.out / 'runs/A/robot_09.npz').exists())
            args.resume = True
            resumed_progress = {}
            with patch('wonderduck_stage.run._simulate') as simulate, \
                    patch('wonderduck_stage.scores.build_score', side_effect=builder):
                resumed, _ = run_show('A', args, {'source': 'test'}, resumed_progress)
                simulate.assert_not_called()
            self.assertTrue(resumed['passed'])
            self.assertEqual(resumed_progress['completed_in_show'], 9)
            self.assertEqual(resumed_progress['expected_in_show'], 9)

    def test_runtime_manifest_records_dependency_and_platform_versions(self):
        versions = {'mujoco': '3.10.0', 'onnxruntime': '1.20.1', 'numpy': '2.1.0'}
        with patch('wonderduck_stage.run.metadata.version', side_effect=versions.__getitem__), \
                patch('wonderduck_stage.run.platform.machine', return_value='arm64'), \
                patch('wonderduck_stage.run.platform.python_version', return_value='3.12.8'):
            before = runtime_manifest()
            self.assertEqual(before['dependencies'], versions)
            self.assertEqual(before['machine'], 'arm64')
            self.assertEqual(before['python_version'], '3.12.8')
            versions['mujoco'] = '3.11.0'
            self.assertNotEqual(before, runtime_manifest())

    def test_simulator_forwards_explicit_initialization_action(self):
        with patch('wonderduck_stage.physics.simulate_robot', return_value=({}, {})) as simulator:
            _simulate([], 30., 10, Path('/project'), 'rest')
            self.assertEqual(simulator.call_args.kwargs['initialization_action'], 'rest')
            _simulate([], 30., 10, Path('/project'))
            self.assertEqual(simulator.call_args.kwargs['initialization_action'], 'stage_seated_hold')

    def test_asset_manifest_covers_calibration_mesh_and_nested_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            files = ['app_kit/actions.py', 'wd_sim/drive.py', 'bam/feetech/servo.py',
                     'vendor/wonderduck/mujoco/calibration.json', 'vendor/policies/standing.onnx',
                     'scene/scene.xml', 'scene/meshes/body.stl', 'colorama/__init__.py']
            for name in files:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'original')
            cached = root / 'bam/__pycache__/servo.pyc'
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_bytes(b'generated')
            first = source_manifest(root)
            self.assertEqual(set(first), set(files))
            (root / 'vendor/wonderduck/mujoco/calibration.json').write_bytes(b'changed')
            self.assertNotEqual(first, source_manifest(root))
            cached.write_bytes(b'new generated bytes')
            second = source_manifest(root)
            cached.unlink()
            self.assertEqual(second, source_manifest(root))
            (root / 'scene/meshes/body.stl').write_bytes(b'changed mesh')
            self.assertNotEqual(second, source_manifest(root))

    def test_legacy_manifest_cannot_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            root, out = Path(folder) / 'project', Path(folder) / 'run'
            (root / 'app_kit').mkdir(parents=True)
            (root / 'app_kit/actions.py').write_text('# source')
            out.mkdir()
            (out / 'manifest.json').write_text('{"schema":"wonderduck.stage.run.v1"}')
            with self.assertRaisesRegex(ValueError, 'new output directory'):
                main(['--project-root', str(root), '--out', str(out), '--resume'])

    def test_full_runner_records_failed_robot_and_resumes_without_resimulation(self):
        def simulator(cues, duration, seed, project, initialization_action):
            self.assertEqual(initialization_action, 'stage_seated_hold')
            trajectory = {'times': np.array([0., duration]), 'qpos': np.zeros((2, 21)),
                          'qvel': np.zeros((2, 20)), 'trunk_xyz': np.zeros((2, 3)),
                          'tilt_deg': np.zeros(2)}
            return trajectory, {'passed': seed != 3, 'seed': seed}
        with tempfile.TemporaryDirectory() as folder:
            args = SimpleNamespace(out=Path(folder), gap=.6, seed=0, project_root=Path(folder),
                                   resume=False, workers=1, body_radius=.25)
            with patch('wonderduck_stage.run._simulate', side_effect=simulator) as simulate:
                metrics, search = run_show('A', args, {'source': 'test'}, {})
                self.assertEqual(simulate.call_count, 10)
            self.assertFalse(metrics['passed'])
            self.assertEqual(metrics['initialization_action'], 'stage_seated_hold')
            self.assertTrue(metrics['active_seated_hold_used'])
            self.assertFalse(metrics['thermal_model_included'])
            self.assertFalse(metrics['electrical_model_included'])
            self.assertEqual(metrics['failed_robots'], [3])
            self.assertTrue((args.out / 'runs/A/robot_09.npz').is_file())
            args.resume = True
            with patch('wonderduck_stage.run._simulate') as simulate:
                repeated, _ = run_show('A', args, {'source': 'test'}, {})
                simulate.assert_not_called()
            self.assertFalse(repeated['passed'])

    def test_complete_finite_trajectory_is_required(self):
        trajectory = {'times': np.array([0., 1.]), 'qpos': np.zeros((2, 21)),
                      'qvel': np.zeros((2, 20)), 'trunk_xyz': np.zeros((2, 3)),
                      'tilt_deg': np.zeros(2)}
        validate_trajectory(trajectory, 1.)
        with self.assertRaises(ValueError):
            validate_trajectory(trajectory, 2.)
        with self.assertRaises(ValueError):
            validate_trajectory({**trajectory, 'qpos': np.full((2, 21), np.nan)}, 1.)

    def test_aggregate_requires_all_ten_successful_robots(self):
        reports = [{'passed': True} for _ in range(10)]
        self.assertTrue(aggregate(reports)['passed'])
        self.assertFalse(aggregate(reports[:9])['passed'])
        self.assertFalse(aggregate(reports[:9] + [{'passed': False}])['passed'])
        self.assertFalse(aggregate(reports[:9] + [{}])['passed'])

    def test_spacing_search_uses_actual_drift_and_rejects_overlap(self):
        def score_builder(show, spacing, gap, robot_count=10):
            return {'positions': [[i * spacing, 0] for i in range(10)]}
        trajectories = [{'trunk_xyz': np.array([[0., 0., .1], [.08, 0., .1]])} for _ in range(10)]
        result = search_spacing('A', trajectories, score_builder, body_radius=.25)
        self.assertEqual(result['selected_spacing_m'], .8)
        self.assertFalse(result['candidates'][0]['feasible'])
        self.assertFalse(result['inter_robot_collision_simulated'])

    def test_spacing_search_nonfinite_is_failure(self):
        def score_builder(show, spacing, gap, robot_count=10):
            return {'positions': [[i * spacing, 0] for i in range(10)]}
        trajectories = [{'trunk_xyz': np.array([[np.nan, 0., .1]])} for _ in range(10)]
        with self.assertRaises(ValueError):
            search_spacing('A', trajectories, score_builder)

    def test_resume_requires_matching_fingerprint_and_complete_files(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            trajectory = {'t': np.array([0., 1.]), 'trunk_xyz': np.zeros((2, 3))}
            save_robot(path, 0, trajectory, {'passed': True}, 'one')
            self.assertIsNotNone(load_robot(path, 0, 'one'))
            self.assertIsNone(load_robot(path, 0, 'two'))
            (path / 'robot_00.npz').unlink()
            self.assertIsNone(load_robot(path, 0, 'one'))


if __name__ == '__main__':
    unittest.main()

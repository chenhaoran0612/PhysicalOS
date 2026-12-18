"""A solo preserves the judge's complete episode and the physical handover."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from wonderduck_stage import solo_physics as solo
from wonderduck_stage.solo_physics import capture


class ExampleShow:
    max_steps = 3
    phases = ('start', 'lift')

    def __init__(self, success=True):
        self.success = success
        self.resets = 0
        self.data = SimpleNamespace(qpos=np.zeros(28), qvel=np.zeros(26))
        self.data.qpos[3] = 1

    def reset(self, seed):
        self.resets += 1
        self.data.qpos[0] = 0

    def step(self):
        self.data.qpos[0] += 1
        self.data.qpos[21] += 2
        tick = int(self.data.qpos[0])
        return dict(tick=tick, done=tick == 3, success=self.success, judge_steps=2,
                    judge_success=True, reason='nominal', checks={}, phase='start' if tick < 2 else 'lift')

    def stand_step(self):
        self.data.qpos[0] += 1


class CaptureTests(unittest.TestCase):
    def test_distinguishes_judge_end_episode_end_and_handover_with_ball(self):
        run = ExampleShow()
        arrays, report = capture(run, 42)
        self.assertEqual(run.resets, 1)
        self.assertEqual(arrays['qpos'].shape, (104, 21))
        self.assertEqual(arrays['qvel'].shape, (104, 20))
        self.assertEqual(arrays['full_qpos'].shape, (104, 28))
        np.testing.assert_array_equal(arrays['qpos'][:, 0], np.arange(104))
        np.testing.assert_array_equal(arrays['ball_xyz'][:4, 0], [0, 2, 4, 6])
        self.assertEqual(report['phases'], [{'name': 'start', 'at_s': 0.}, {'name': 'lift', 'at_s': .04}])
        self.assertEqual(report['judge_s'], .04)
        self.assertEqual(report['episode_end_s'], .06)
        self.assertEqual(report['duration_s'], 2.06)
        self.assertEqual(arrays['times'][-1], report['duration_s'])

    def test_failed_harness_is_not_relabelled_as_success_when_held(self):
        _, report = capture(ExampleShow(False), 1)
        self.assertFalse(report['success'])

    def test_nonfinite_measurements_rejected(self):
        run = ExampleShow()
        run.data.qvel[10] = np.nan
        with self.assertRaisesRegex(ValueError, 'nonfinite'):
            capture(run, 21)

    def test_no_ball_in_unmodified_scene(self):
        run = ExampleShow()
        run.data = SimpleNamespace(qpos=run.data.qpos[:21], qvel=run.data.qvel[:20])
        run.step = lambda: dict(done=True, success=True, judge_success=True, phase='start',
                                reason='complete', checks={}, judge_steps=1)
        arrays, _ = capture(run, 10)
        self.assertNotIn('ball_xyz', arrays)
        self.assertNotIn('full_qpos', arrays)

    def test_timeout_has_no_fictitious_continuation(self):
        run = ExampleShow()
        run.step = lambda: dict(done=False, phase='start')
        with self.assertRaisesRegex(RuntimeError, 'did not finish'):
            capture(run, 10)


class DeliveryTests(unittest.TestCase):
    def test_modified_package_rejected_before_import_or_extraction(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / solo.SKILLS['penalty']['package']).write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'package differs'):
                solo.record('penalty', root, root / 'build', root / 'out', 3)
            self.assertFalse((root / 'build').exists())

    def test_capture_stores_exact_judge_verdict_and_trace_digest(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            run = ExampleShow(False)
            run.close = lambda: None
            runner = SimpleNamespace(__file__=root / 'runner.py', ShowRun=lambda *a, **kw: run)
            kit = SimpleNamespace(runner=runner)
            prepared = root, root / 'policy.onnx', {'title': 'example'}
            with patch.object(solo, '_prepare', return_value=prepared), \
                    patch.dict(sys.modules, {'app_kit': kit}), patch.object(sys, 'path', sys.path.copy()), \
                    patch('sys.stdout', new_callable=io.StringIO):
                self.assertFalse(solo.record('penalty', root, root, root, 4))
            metadata = json.loads((root / 'penalty.json').read_text())
            self.assertFalse(metadata['success'])
            self.assertEqual(metadata['trajectory_sha256'], hashlib.sha256((root / 'penalty.npz').read_bytes()).hexdigest())
            self.assertTrue(metadata['independent_reset'])
            with np.load(root / 'penalty.npz', allow_pickle=False) as trace:
                self.assertEqual(len(trace['qpos']), 104)

    def test_separate_interpreters_run_all_skills_and_propagate_failure(self):
        with patch.object(solo.subprocess, 'run') as launch, patch('sys.stderr', new_callable=io.StringIO) as log:
            launch.side_effect = lambda cmd, **kw: SimpleNamespace(returncode=int('water' in cmd))
            self.assertEqual(solo.main(['--out', 'out', '--seed', '300']), 1)
            self.assertIn('water', log.getvalue())
        self.assertEqual(len(launch.call_args_list), 7)
        commands = [call.args[0] for call in launch.call_args_list]
        self.assertEqual({cmd[cmd.index('--skill') + 1] for cmd in commands}, set(solo.SKILLS))
        self.assertTrue(all(cmd[cmd.index('--seed') + 1] == '300' for cmd in commands))

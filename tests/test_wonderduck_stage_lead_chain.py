"""The soloist must retain one world and let each graph hand over to standing."""
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from wonderduck_stage import lead_chain as chain


class LeadChainTests(unittest.TestCase):
    def test_standing_variant_warms_up_upright_and_never_commands_sitting(self):
        cues, duration = chain.programme(trio=True, standing=True)
        self.assertEqual(duration, 160)
        self.assertEqual(cues[0], (0, 'look_around'))
        self.assertFalse(any(action in ('rise', 'stage_seated_hold', 'rest') for _, action in cues))
        self.assertEqual([(s, a) for s, a in cues if a in chain.SKILLS],
                         [(16, 'recharge'), (48, 'floor_spin'), (80, 'bow_roll')])
        self.assertEqual([s for s, a in cues if a == 'look_around'], [0, 120, 136])
        self.assertEqual(chain.programme(trio=True, standing=False), (chain.TRIO_CUES, 160))
        with self.assertRaisesRegex(ValueError, 'trio'):
            chain.programme(trio=False, standing=True)

    def test_short_show_uses_three_uninterrupted_solos_then_two_responses(self):
        self.assertEqual(chain.TRIO_DURATION, 160)
        solos = [(at, name) for at, name in chain.TRIO_CUES if name in chain.SKILLS]
        self.assertEqual(solos, [(16, 'recharge'), (48, 'floor_spin'), (80, 'bow_roll')])
        self.assertEqual([at for at, name in chain.TRIO_CUES if name == 'look_around'], [120, 136])
        self.assertEqual(chain.TRIO_CUES[-1], (144, 'stage_seated_hold'))

    def test_recovery_reserves_standing_before_and_after_turn(self):
        run = Mock()
        heading = Mock()
        heading.error.return_value = .7
        for since, remaining in [(1.99, 8.), (6., .99)]:
            self.assertEqual(chain._recover(run, heading, 0., since, remaining), 0.)
        self.assertEqual(run.stand_step.call_count, 2)
        run._control.assert_not_called()
        self.assertAlmostEqual(chain._recover(run, heading, 0., 3., 5.), .004)

    def test_cue_grid_is_one_routine(self):
        self.assertEqual(chain.SKILLS, ('water', 'drunk_circle', 'recharge', 'floor_spin', 'bow_roll'))
        self.assertEqual([name for _, name in chain.CUES if name in chain.SKILLS], list(chain.SKILLS))
        self.assertEqual([t for t, name in chain.CUES if name in chain.SKILLS], list(range(32, 232, 40)))
        self.assertEqual(chain.CUES[-1], (304, 'stage_seated_hold'))
        self.assertEqual([t for t, name in chain.CUES if name == 'look_around'],
                         [24, 64, 104, 144, 184, 224, 240, 256, 272, 288])

    def test_skill_retains_real_position_and_servo_state(self):
        actor = Mock(complete=True)
        actor.step.return_value = np.arange(14)
        run = SimpleNamespace(_actor=None, _drive=Mock(), stand_step=Mock(), _gyro=0, _trunk=0,
                              data=SimpleNamespace(sensordata=np.zeros(3), xmat=np.zeros((1, 9))),
                              _limits=np.array([[-2., 2.]] * 14), _target=np.zeros(14))
        self.assertTrue(chain.skill_step(run, actor))
        self.assertEqual(run._drive.step.call_count, 4)
        np.testing.assert_array_equal(run._target, np.clip(np.arange(14), -2., 2.))
        run.stand_step.assert_not_called()

    def test_nonfinite_trace_is_not_reported_as_stable(self):
        signals = {'times': np.arange(11) * .02, 'qvel': np.zeros((11, 20)),
                   'qpos': np.zeros((11, 21)), 'yaw_deg': np.zeros(11), 'tilt_deg': np.zeros(11)}
        signals['qpos'][:, 2] = .11
        self.assertTrue(chain.pose(signals, .2)['standing_still'])
        signals['qvel'][5, 2] = np.nan
        self.assertFalse(chain.pose(signals, .2)['standing_still'])

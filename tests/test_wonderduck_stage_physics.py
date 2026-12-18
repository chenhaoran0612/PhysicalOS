"""Continuous stage adapter tests; no private models needed for scheduling checks."""
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from wonderduck_stage.physics import validate_cues, action_command, EndMonitor, simulate_robot, HeadingController, _adjust_step, _adjust_endpoint
from unittest.mock import patch


class HeadingFeedback(unittest.TestCase):
    def test_wrap_and_corrective_direction(self):
        import math
        controller = HeadingController(math.radians(179))
        self.assertAlmostEqual(controller.error(math.radians(-179)), math.radians(-2))
        controller = HeadingController(0)
        self.assertLess(controller.command(math.radians(10), True), 0)
        self.assertGreater(controller.command(math.radians(-10), True), 0)

    def test_hysteresis_and_ineligible_actions(self):
        import math
        controller = HeadingController(0)
        self.assertIsNone(controller.command(math.radians(1.5), True))
        self.assertIsNotNone(controller.command(math.radians(3), True))
        self.assertIsNotNone(controller.command(math.radians(1.5), True))
        self.assertIsNone(controller.command(math.radians(.5), True))
        self.assertIsNone(controller.command(math.radians(10), False))
        self.assertIsNone(controller.command(math.radians(1.5), True))

    def test_disabled_controller_observes_without_commanding(self):
        import math
        controller = HeadingController(0, enabled=False)
        self.assertIsNone(controller.command(math.radians(40), True))
        controller.observe(math.radians(40))
        self.assertAlmostEqual(controller.max_deviation_deg, 40)


class HeadingPreparation(unittest.TestCase):
    @staticmethod
    def state(**changes):
        return {'wz': 0., 'max_linear_speed_m_s': .3, 'max_angular_speed_rad_s': 2.,
                'max_command_wz_rad_s': .3, 'max_command_slew_rad_s2': .2,
                'standing_settle_ticks': 100, **changes}

    def test_five_degrees_is_diagnostic_and_original_endpoint_is_required(self):
        import math
        result = _adjust_endpoint({'success': True}, HeadingController(0), math.radians(8), self.state())
        self.assertTrue(result['success'])
        self.assertFalse(result['heading_adjust_checks']['target_5deg_met'])
        result = _adjust_endpoint({'success': False}, HeadingController(0), 0, self.state())
        self.assertFalse(result['success'])

    def test_active_motion_guards_and_command_limits_remain_hard_failures(self):
        for changes in ({'max_linear_speed_m_s': .401}, {'max_angular_speed_rad_s': 5.001},
                        {'max_command_wz_rad_s': .301}, {'max_command_slew_rad_s2': .201}):
            with self.subTest(changes=changes):
                result = _adjust_endpoint({'success': True}, HeadingController(0), 0, self.state(**changes))
                self.assertFalse(result['success'])

    def test_prep_has_zero_start_bounded_slew_and_two_second_settle(self):
        import math
        class Robot:
            def __init__(self):
                self.commands = []
            def _yaw(self):
                return math.radians(15)
            def _control(self, policy, command=None):
                self.commands.append((policy, 0 if command is None else command[2]))
        run = Robot()
        state = self.state(max_command_wz_rad_s=0., max_command_slew_rad_s2=0., standing_settle_ticks=0)
        for tick in range(325):
            _adjust_step(run, HeadingController(0), state, tick*.02)
        self.assertEqual(run.commands[0][1], 0)
        self.assertTrue(all(abs(v) <= .3+1e-9 for _, v in run.commands))
        self.assertTrue(all(abs(b[1]-a[1]) <= .004+1e-9 for a,b in zip(run.commands,run.commands[1:])))
        self.assertTrue(all(policy == 'standing' for policy,_ in run.commands[225:]))

    def test_prep_inherits_positive_and_negative_entry_and_limits_exit(self):
        import math
        class Robot:
            def __init__(self):
                self.commands = []
            def _yaw(self):
                return math.radians(15)
            def _control(self, policy, command=None):
                self.commands.append((policy, 0 if command is None else command[2]))
        for previous in (-.15, .15):
            with self.subTest(previous=previous):
                run = Robot()
                state = self.state(wz=previous, max_command_wz_rad_s=0.,
                                   max_command_slew_rad_s2=0., standing_settle_ticks=0)
                for tick in range(325):
                    _adjust_step(run, HeadingController(0), state, tick*.02)
                issued = [previous] + [v for _,v in run.commands]
                self.assertTrue(all(abs(b-a) <= .004+1e-9 for a,b in zip(issued,issued[1:])))
                self.assertNotEqual(run.commands[0][1], 0)
                self.assertEqual(run.commands[225], ('standing', 0))
                self.assertEqual(state['standing_settle_ticks'], 100)
                self.assertAlmostEqual(state['max_command_slew_rad_s2'], .2)

    def test_heading_prep_requires_standing(self):
        with self.assertRaises(ValueError):
            validate_cues([{'at_s': 0, 'action': 'heading_adjust'}], 7)
        cues = validate_cues([{'at_s': 0, 'action': 'rise'}, {'at_s': 7, 'action': 'heading_adjust'}], 14)
        self.assertEqual(cues[-1]['action'], 'heading_adjust')


class CueValidation(unittest.TestCase):
    def test_preserves_input_and_orders_cues(self):
        cues = [{'at_s': 8, 'action': 'rest'}, {'at_s': 0, 'action': 'rise'}]
        original = [dict(cue) for cue in cues]
        result = validate_cues(cues, 15)
        self.assertEqual([cue['action'] for cue in result], ['rise', 'rest'])
        self.assertEqual(cues, original)

    def test_fractional_cues_are_never_started_early(self):
        cues = validate_cues([{'at_s': .005, 'action': 'rise'}], 6.515)
        self.assertEqual(cues[0]['at_s'], .02)
        self.assertEqual(cues[0]['requested_at_s'], .005)

    def test_rejects_overlap_or_outside_show(self):
        for cues, duration in [([{'at_s': 0, 'action': 'rise'}, {'at_s': 6, 'action': 'rest'}], 20),
                               ([{'at_s': 9, 'action': 'rest'}], 10),
                               ([{'at_s': float('nan'), 'action': 'rise'}], 10),
                               ([{'at_s': 0, 'action': 'teleport'}], 10)]:
            with self.subTest(cues=cues), self.assertRaises(ValueError):
                validate_cues(cues, duration)

    def test_rejects_invalid_durations_and_times(self):
        for duration in (0, -1, float('nan'), float('inf'), '10'):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                validate_cues([], duration)
        for at in (-1, float('inf'), '0'):
            with self.subTest(at=at), self.assertRaises(ValueError):
                validate_cues([{'at_s': at, 'action': 'rise'}], 10)

    def test_invalid_command_and_sample_parameters(self):
        for action, at in [('unknown', 0), ('rise', -1), ('rest', 6.5)]:
            with self.assertRaises(ValueError):
                action_command(action, at)
        for options in ({'seed': -1}, {'seed': 2**32}, {'sample_hz': 3}, {'sample_hz': 0}):
            with self.assertRaises(ValueError):
                simulate_robot([], 10, **options)

    def test_rejects_invalid_posture_transitions(self):
        with self.assertRaises(ValueError):
            validate_cues([{'at_s': 0, 'action': 'look_around'}], 10)

    def test_rise_uses_sitstand_before_standing(self):
        self.assertEqual(action_command('rise', 0)[0], 'sitstand')
        self.assertEqual(action_command('rise', 4.5)[0], 'standing')
        self.assertEqual(action_command('rest', 4.5, rest_support_s=4.5)[0], None)

    def test_rest_support_time_is_configurable_without_changing_length(self):
        self.assertEqual(action_command('rest', 4.8, rest_support_s=5.0)[0], 'sitstand')
        self.assertEqual(action_command('rest', 5.0, rest_support_s=5.0)[0], None)
        self.assertEqual(action_command('rest', 6.49, rest_support_s=6.0)[0], None)
        for value in (3.0, 6.5, float('nan'), True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                action_command('rest', 0, rest_support_s=value)

    def test_powered_seated_action_never_releases_motors(self):
        self.assertEqual(action_command('stage_seated_hold', 0)[0], 'sitstand')
        for elapsed in (.5, 4.5, 5.5, 6.49):
            policy, command = action_command('stage_seated_hold', elapsed)
            self.assertEqual(policy, 'sitstand')
            self.assertEqual(command[0], 1)
        cues = validate_cues([{'at_s': 0, 'action': 'rise'},
                              {'at_s': 7, 'action': 'stage_seated_hold'}], 14)
        self.assertEqual(cues[-1]['action'], 'stage_seated_hold')

    def test_fall_monitor_counts_consecutive_ticks_and_idle(self):
        monitor = EndMonitor()
        for index in range(9):
            monitor.observe(index * .02, .4, .1, 0, 0)
        self.assertIsNone(monitor.fell_at_s)
        monitor.observe(.18, .4, .1, 0, 0)
        self.assertEqual(monitor.fell_at_s, 0)
        monitor.observe(.20, 1, .11, 0, 0)
        self.assertEqual(monitor.fell_at_s, 0)

    def test_endpoint_uses_trailing_stability_window(self):
        monitor = EndMonitor()
        for index in range(10):
            monitor.observe(index * .02, 1, .11, .01, .1)
        self.assertTrue(monitor.endpoint('rise')['success'])
        monitor.observe(.2, 1, .11, .2, .1)
        self.assertFalse(monitor.endpoint('rise')['success'])


PRIVATE_PROJECT = Path(__file__).resolve().parents[1] / '.build/wonderduck-stage/private/project'


@unittest.skipUnless(PRIVATE_PROJECT.is_dir(), 'Private WonderDuck action package not extracted')
class RealContinuousPhysics(unittest.TestCase):
    def test_rise_display_rest_never_calls_episode_reset(self):
        import numpy as np
        sys.path.insert(0, str(PRIVATE_PROJECT))
        from app_kit.actions import ActionRun
        cues = [{'at_s': .005, 'action': 'rise'}, {'at_s': 7, 'action': 'look_around'},
                {'at_s': 15, 'action': 'rest'}]
        with patch.object(ActionRun, 'reset', side_effect=AssertionError('No per-cue reset allowed')):
            trajectory, report = simulate_robot(cues, 23.005, seed=42, project_root=PRIVATE_PROJECT, initialization_action='rest', heading_control=False)
        self.assertTrue(report['physical_checks_passed'], report)
        self.assertFalse(report['heading_passed'])
        self.assertFalse(report['passed'])
        self.assertEqual(report['control_steps'], 1151)
        self.assertEqual(report['action_results'][0]['at_s'], .02)
        self.assertEqual(report['action_results'][0]['requested_at_s'], .005)
        self.assertEqual(trajectory['times'][-1], 23.02)
        self.assertTrue(np.isfinite(trajectory['qpos']).all())
        self.assertEqual(trajectory['qpos'].shape[1], 21)
        self.assertLess(np.max(np.abs(np.diff(trajectory['qpos'][:, :3], axis=0))), .04)
        self.assertTrue(report['final_endpoint']['success'])
        self.assertTrue(report['all_cues_completed'])

    def test_show_not_seated_at_end_is_not_accepted(self):
        _, report = simulate_robot([{'at_s': 0, 'action': 'rise'}], 8, seed=43,
                                   project_root=PRIVATE_PROJECT)
        self.assertFalse(report['passed'])
        self.assertTrue(report['action_results'][0]['success'])
        self.assertFalse(report['final_endpoint']['posture_ok'])

    def test_real_heading_feedback_reduces_idle_drift_without_pose_reset(self):
        sys.path.insert(0, str(PRIVATE_PROJECT))
        from app_kit.actions import ActionRun
        cues = [{'at_s': 0, 'action': 'rise'}, {'at_s': 100, 'action': 'stage_seated_hold'}]
        with patch.object(ActionRun, 'reset', side_effect=AssertionError('Cannot reset')):
            _, baseline = simulate_robot(cues, 108, seed=106205, project_root=PRIVATE_PROJECT,
                                         heading_control=False)
            _, controlled = simulate_robot(cues, 108, seed=106205, project_root=PRIVATE_PROJECT)
        self.assertTrue(baseline['physical_checks_passed'], baseline)
        self.assertTrue(controlled['physical_checks_passed'], controlled)
        self.assertTrue(controlled['heading_passed'], controlled)
        self.assertTrue(controlled['passed'], controlled)
        self.assertGreater(controlled['correction_seconds'], 0)
        self.assertLess(controlled['max_yaw_deviation_deg'], baseline['max_yaw_deviation_deg'])
        self.assertIn('vendor/policies/velocity.onnx', controlled['source_sha256'])

    def test_real_heading_prep_reports_versioned_acceptance_and_diagnostics(self):
        cues = [{'at_s': 0, 'action': 'rise'}, {'at_s': 7, 'action': 'heading_adjust'},
                {'at_s': 14, 'action': 'look_around'}, {'at_s': 22, 'action': 'stage_seated_hold'}]
        _, report = simulate_robot(cues, 30, seed=106004, project_root=PRIVATE_PROJECT)
        self.assertTrue(report['passed'], report)
        self.assertEqual(report['acceptance_version'], 'stage-sim-v2')
        self.assertIn('prior failed records are unchanged', report['criteria_revision_reason'])
        self.assertEqual(report['heading_adjust_parameters']['gain'], 4)
        prep = report['action_results'][1]['heading_adjust_checks']
        self.assertEqual(report['target_5deg_unmet_count'], int(not prep['target_5deg_met']))
        self.assertTrue(prep['linear_speed_passed'])
        self.assertTrue(prep['angular_speed_passed'])
        self.assertEqual(report['active_turn_guards']['applies_only_to'], 'heading_adjust')
        self.assertIn('three root angular', prep['angular_speed_definition'])

    def test_powered_show_changes_pose_without_reset_or_motor_release(self):
        sys.path.insert(0, str(PRIVATE_PROJECT))
        from app_kit.actions import ActionRun
        cues = [{'at_s': 0, 'action': 'rise'}, {'at_s': 8, 'action': 'stage_seated_hold'},
                {'at_s': 18, 'action': 'rise'}, {'at_s': 26, 'action': 'stage_seated_hold'}]
        with patch.object(ActionRun, 'reset', side_effect=AssertionError('Cannot reset')), \
                patch.object(ActionRun, '_relax', side_effect=AssertionError('Cannot release motors')):
            _, report = simulate_robot(cues, 34, seed=42, project_root=PRIVATE_PROJECT)
        self.assertTrue(report['passed'], report)
        self.assertFalse(report['motors_off'])
        self.assertEqual(report['initialization_action'], 'stage_seated_hold')
        self.assertEqual(report['seated_hold_mode'], 'powered')
        self.assertIsNone(report['rest_relax_s'])
        self.assertFalse(report['legacy_rest_parameters']['used'])
        self.assertAlmostEqual(report['show_powered_seated_s'], 17)
        self.assertAlmostEqual(report['powered_seated_s'], 23)

    def test_powered_idle_accumulates_time_and_preserves_controller(self):
        trajectory, report = simulate_robot([], 3, seed=44, project_root=PRIVATE_PROJECT,
                                            initialization_action='stage_seated_hold')
        self.assertTrue(report['passed'], report)
        self.assertFalse(report['motors_off'])
        self.assertEqual(report['seated_hold_mode'], 'powered')
        self.assertIsNone(report['rest_relax_s'])
        self.assertFalse(report['legacy_rest_parameters']['used'])
        self.assertAlmostEqual(report['powered_seated_s'], 9)
        self.assertAlmostEqual(report['show_powered_seated_s'], 3)

    def test_idle_seated_robot_remains_continuous(self):
        trajectory, report = simulate_robot([], 3, seed=44, project_root=PRIVATE_PROJECT, initialization_action='rest', heading_control=False)
        self.assertTrue(report['passed'], report)
        self.assertEqual(report['action_results'], [])
        self.assertEqual(report['idle_failures'], [])
        self.assertEqual(len(trajectory['times']), 31)


if __name__ == '__main__':
    unittest.main()

"""Continuous single-robot physics used by the ten-robot stage rehearsal.

Each robot has its own MuJoCo world. This is not a shared collision simulation.
Only the initial state is reset. Cue changes retain joint/base state, servo delay,
controller memory and motor target continuity. Existing vendor policies are reused;
no new neural policy is trained by this module.
"""
from __future__ import annotations

from collections import deque
import hashlib
import math
from pathlib import Path
import os
import sys
import time

DT = 0.02
PREP_GAIN = 4.0
ACCEPTANCE_VERSION = 'stage-sim-v2'
ACTIVE_LINEAR_GUARD_M_S = .4
ACTIVE_ANGULAR_NORM_GUARD_RAD_S = 5.
CRITERIA_REVISION_REASON = (
    'Independent factory-turn reference (six successful original-policy simulations) exceeded the former '
    'experimental active-turn speed limits. Stage-sim-v2 distinguishes planned turning from still idle; '
    '5 degrees is a diagnostic preparation target, while the whole-show 20-degree requirement is unchanged. '
    'These are simulation anomaly guards, not hardware safety limits; prior failed records are unchanged.'
)
DURATIONS = {'rise': 6.5, 'rest': 6.5, 'stage_seated_hold': 6.5, 'heading_adjust': 6.5, 'look_around': 7.5}
SEATED_ACTIONS = ('rest', 'stage_seated_hold')
# Full-score same-seed grid search: 5.0 s passed, then passed three held-out seeds.
# Total rest remains 6.5 s; the remaining 1.5 s is motors-off settling.
DEFAULT_REST_SUPPORT_S = 5.0
DEFAULT_PROJECT = Path(os.environ.get('WONDERDUCK_RL_ROOT', Path.home() / 'code/wonderduck-rl'))


def _ceil_tick(seconds):
    return math.ceil(seconds / DT - 1e-9)


def validate_cues(cues, duration_s, *, initially_standing=False):
    """Copy and validate a single robot's complete, non-overlapping score."""
    if not isinstance(initially_standing, bool):
        raise ValueError('initially_standing must be boolean')
    if not isinstance(duration_s, (float, int)) or not math.isfinite(duration_s) or duration_s <= 0:
        raise ValueError('duration_s must be positive and finite')
    duration_s = _ceil_tick(duration_s) * DT
    result = []
    for cue in cues:
        action, at = cue.get('action'), cue.get('at_s')
        if action not in DURATIONS:
            raise ValueError(f'Unsupported action: {action!r}')
        if not isinstance(at, (int, float)) or not math.isfinite(at) or at < 0:
            raise ValueError('Cue time must be nonnegative and finite')
        actual_at = _ceil_tick(at) * DT
        if actual_at + DURATIONS[action] > duration_s + 1e-7:
            raise ValueError('Cue extends beyond the show')
        result.append({**cue, 'requested_at_s': at, 'at_s': round(actual_at, 6)})
    result.sort(key=lambda cue: cue['at_s'])
    previous_end, seated = 0.0, not initially_standing
    for cue in result:
        if cue['at_s'] < previous_end - 1e-7:
            raise ValueError('Overlapping actions on one robot')
        action = cue['action']
        if (seated and action != 'rise') or (not seated and action == 'rise'):
            raise ValueError(f'Action {action} does not match the preceding posture')
        seated = action in SEATED_ACTIONS
        previous_end = cue['at_s'] + DURATIONS[action]
    return result


def _rest_support(value):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or not 4.5 <= value <= 6.0):
        raise ValueError('rest_support_s must be finite and between 4.5 and 6.0 seconds')
    if abs(value / DT - round(value / DT)) > 1e-7:
        raise ValueError('rest_support_s must align to the 20 ms control clock')
    return float(value)


def action_command(action, elapsed, rest_support_s=DEFAULT_REST_SUPPORT_S):
    """Return vendor policy name and 13-value command, without touching physics."""
    rest_support_s = _rest_support(rest_support_s)
    if action not in DURATIONS or not 0 <= elapsed < DURATIONS[action]:
        raise ValueError('Invalid action or elapsed time')
    command = [0.0] * 13
    if action == 'heading_adjust':
        raise ValueError('heading_adjust requires live yaw feedback')
    if action == 'rise':
        return ('sitstand' if elapsed < 4.5 else 'standing'), command
    if action in SEATED_ACTIONS:
        if action == 'rest' and elapsed >= rest_support_s:
            return None, command
        command[0] = 1.0 if elapsed >= 0.5 else 0.0
        return 'sitstand', command
    if elapsed < 2:
        command[5] = 0.5 * math.sin(math.tau * elapsed / 2)
    elif elapsed < 4:
        command[11] = 0.15 * math.sin(math.tau * (elapsed - 2) / 2)
    elif elapsed < 6:
        command[10] = 0.12 * math.sin(math.tau * (elapsed - 4) / 2)
    return 'standing', command


class HeadingController:
    """Measured-yaw feedback only during standing idle; no state teleportation."""
    MAX_WZ, GAIN, START_DEG, STOP_DEG, LIMIT_DEG = .15, .5, 2., 1., 20.

    def __init__(self, target_yaw, enabled=True):
        self.target_yaw = target_yaw
        self.enabled = enabled
        self.correcting = False
        self.correction_ticks = 0
        self.max_deviation_deg = 0.

    def error(self, yaw):
        return (self.target_yaw - yaw + math.pi) % math.tau - math.pi

    def observe(self, yaw):
        self.max_deviation_deg = max(self.max_deviation_deg, abs(math.degrees(self.error(yaw))))

    def command(self, yaw, eligible):
        if not self.enabled or not eligible:
            self.correcting = False
            return None
        error = self.error(yaw)
        if self.correcting and abs(error) <= math.radians(self.STOP_DEG):
            self.correcting = False
        elif not self.correcting and abs(error) >= math.radians(self.START_DEG):
            self.correcting = True
        if not self.correcting:
            return None
        self.correction_ticks += 1
        return max(-self.MAX_WZ, min(self.MAX_WZ, self.GAIN * error))

    def report(self):
        return {'heading_control_enabled': self.enabled,
                'heading_parameters': {'max_wz_rad_s': self.MAX_WZ, 'gain': self.GAIN,
                                       'start_deg': self.START_DEG, 'stop_deg': self.STOP_DEG,
                                       'acceptance_limit_deg': self.LIMIT_DEG,
                                       'window': 'standing idle only', 'vx': 0., 'vy': 0.},
                'heading_target_yaw_deg': math.degrees(self.target_yaw),
                'heading_target_definition': 'measured yaw after seated initialization at show time zero',
                'max_yaw_deviation_deg': self.max_deviation_deg,
                'heading_passed': self.max_deviation_deg <= self.LIMIT_DEG,
                'correction_seconds': round(self.correction_ticks * DT, 6)}


class EndMonitor:
    """Continuous fall detection and trailing 200 ms endpoint stability."""

    def __init__(self):
        self.fell_at_s = None
        self.tilted_ticks = 0
        self.max_tilt_deg = 0.0
        self.recent = deque(maxlen=10)
        self.up_z, self.height = 1.0, 0.11

    def observe(self, at_s, up_z, height, linear_speed, angular_speed):
        self.up_z, self.height = up_z, height
        self.max_tilt_deg = max(self.max_tilt_deg, math.degrees(math.acos(max(-1., min(1., up_z)))))
        self.tilted_ticks = self.tilted_ticks + 1 if up_z < 0.5 else 0
        if self.fell_at_s is None and self.tilted_ticks >= 10:
            self.fell_at_s = round(at_s - 9 * DT, 6)
        self.recent.append((linear_speed, angular_speed))

    def endpoint(self, action):
        still = (len(self.recent) == 10 and max(v[0] for v in self.recent) <= .05
                 and max(v[1] for v in self.recent) <= .5)
        posture = (self.height < .085 and self.up_z >= .5) if action in SEATED_ACTIONS else (self.height > .095 and self.up_z > .95)
        return {'success': bool(still and posture and self.fell_at_s is None),
                'still': bool(still), 'posture_ok': bool(posture), 'trunk_z_m': self.height,
                'tilt_deg': math.degrees(math.acos(max(-1., min(1., self.up_z)))),
                'fell_at_s': self.fell_at_s}


def _open_robot(project_root, seed):
    import numpy as np
    root = Path(project_root).resolve(strict=True)
    sys.path.insert(0, str(root))
    from app_kit.actions import ActionRun
    from app_kit import actions
    if not Path(actions.__file__).resolve().is_relative_to(root):
        raise RuntimeError('Vendor actions already imported from a different project')
    run = ActionRun('rest', root=root)
    run.stand_reset()
    rng = np.random.default_rng(seed)
    delay = int(rng.integers(3, 7))
    run.data.qpos[run._free:run._free + 2] += rng.uniform(-.0015, .0015, 2)
    run.data.qpos[run._qpos] += rng.uniform(-.008, .008, 14)
    run._mujoco.mj_forward(run.model, run.data)
    run._new_drive(delay)
    return run, delay


def _step(run, action, elapsed, rest_support_s, idle_posture='rest'):
    """Advance once; return whether sitstand command=1 was powered this tick."""
    if action is None:
        if idle_posture == 'stage_seated_hold':
            run._control('sitstand', [1.0] + [0.0] * 12)
            run._relaxed = False
            return True
        run.stand_step()
        return False
    policy, command = action_command(action, elapsed, rest_support_s)
    if policy is None:
        run._relax()
    else:
        run._control(policy, command)
        run._relaxed = False
    return policy == 'sitstand' and command[0] == 1.0


def _observe(run, monitor, at_s):
    import numpy as np
    for name in ('qpos', 'qvel', 'qacc', 'ctrl'):
        if not np.isfinite(getattr(run.data, name)).all():
            raise FloatingPointError(f'Nonfinite {name} at show time {at_s}')
    velocity = run.data.qvel[run._free_dof:run._free_dof + 6]
    monitor.observe(at_s, run._up_z(), float(run.data.xpos[run._trunk, 2]),
                    float(np.linalg.norm(velocity[:3])), float(np.linalg.norm(velocity[3:])))


def _fingerprints(root):
    paths = [root / 'app_kit/actions.py', root / 'wd_sim/drive.py', root / 'scene/scene.xml']
    paths += [root / 'vendor/policies' / f'{name}.onnx' for name in ('standing', 'sitstand', 'velocity')]
    return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


def simulate_robot(cues, duration_s, seed=0, project_root=DEFAULT_PROJECT, sample_hz=10,
                   rest_support_s=DEFAULT_REST_SUPPORT_S, initialization_action='stage_seated_hold',
                   heading_control=True):
    """Return ``(numpy trajectory, JSON report)`` for a continuously stepped robot.

    Run each robot in an isolated worker process (the vendor drive uses a module
    setting when it constructs delay queues). Initial seating takes 6.5 s and is
    checked separately; its state then continues directly into show time zero.
    """
    if not isinstance(seed, int) or not 0 <= seed < 2 ** 32:
        raise ValueError('seed must be a uint32 integer')
    if not isinstance(sample_hz, int) or sample_hz <= 0 or 50 % sample_hz:
        raise ValueError('sample_hz must divide 50')
    if not isinstance(heading_control, bool):
        raise ValueError('heading_control must be boolean')
    rest_support_s = _rest_support(rest_support_s)
    if initialization_action not in SEATED_ACTIONS:
        raise ValueError('initialization_action must be rest or stage_seated_hold')
    score = validate_cues(cues, duration_s)
    requested_duration_s = duration_s
    duration_s = round(_ceil_tick(duration_s) * DT, 6)
    wall_start = time.monotonic()
    run, delay = _open_robot(project_root, seed)
    initial = EndMonitor()
    initial_powered_ticks = 0
    for tick in range(round(DURATIONS[initialization_action] / DT)):
        initial_powered_ticks += _step(run, initialization_action, tick * DT, rest_support_s)
        _observe(run, initial, (tick + 1) * DT)
    initialization = initial.endpoint(initialization_action)
    trajectory, report = _perform(run, score, duration_s, sample_hz, rest_support_s, initialization_action, heading_control)
    modes = {initialization_action} | {cue['action'] for cue in score if cue['action'] in SEATED_ACTIONS}
    seated_mode = 'mixed' if len(modes) > 1 else ('powered' if 'stage_seated_hold' in modes else 'motors_off')
    report.update(**_acceptance_metadata(), seed=seed, delay_steps=delay, initialization=initialization,
                  initialization_action=initialization_action, seated_hold_mode=seated_mode,
                  motors_off=bool(run._relaxed),
                  powered_seated_s=round(initial_powered_ticks * DT + report['show_powered_seated_s'], 6),
                  thermal_electrical_modeled=False,
                  rest_support_s=rest_support_s if 'rest' in modes else None,
                  rest_relax_s=6.5-rest_support_s if 'rest' in modes else None,
                  legacy_rest_parameters={'used': 'rest' in modes, 'support_s': rest_support_s,
                                          'relax_s': 6.5-rest_support_s},
                  powered_seated_time_definition='sitstand command=1 time, including descent and initialization',
                  requested_duration_s=requested_duration_s,
                  physical_checks_passed=bool(initialization['success'] and report['physical_checks_passed']),
                  passed=bool(initialization['success'] and report['passed']),
                  wall_seconds=round(time.monotonic() - wall_start, 3),
                  project_root=str(Path(project_root).resolve()),
                  source_sha256=_fingerprints(Path(project_root).resolve()),
                  simulation_kind='independent_continuous_physics',
                  policy_training=False, collision_world='one robot only')
    run.close()
    return trajectory, report


def _perform(run, score, duration_s, sample_hz, rest_support_s, initialization_action, heading_control,
             *, final_standing=False):
    import numpy as np
    monitor = EndMonitor()
    samples = {name: [] for name in ('times', 'qpos', 'qvel', 'trunk_xyz', 'tilt_deg')}
    action_results = []
    idle_failures = []
    expected_posture = 'rise' if initialization_action == 'standing' else initialization_action
    heading = HeadingController(run._yaw(), enabled=heading_control)
    powered_ticks = 0
    sample_stride, ticks = 50 // sample_hz, round(duration_s / DT)
    cursor, active, action_tick = 0, None, 0
    adjust = None
    last_issued_wz = 0.
    origin = run.data.xpos[run._trunk, :2].copy()
    max_displacement = 0.
    _observe(run, monitor, 0.)
    _sample(run, samples, 0.)
    for tick in range(ticks):
        if cursor < len(score) and tick == round(score[cursor]['at_s'] / DT):
            active, action_tick = score[cursor], 0
            cursor += 1
            if active['action'] == 'heading_adjust':
                adjust = {'wz': last_issued_wz, 'entry_previous_wz_rad_s': last_issued_wz,
                          'max_linear_speed_m_s': 0., 'max_angular_speed_rad_s': 0.,
                          'max_command_wz_rad_s': 0., 'max_command_slew_rad_s2': 0.,
                          'standing_settle_ticks': 0}
        wz = heading.command(run._yaw(), active is None and expected_posture == 'rise')
        if active is not None and active['action'] == 'heading_adjust':
            _adjust_step(run, heading, adjust, action_tick * DT)
            last_issued_wz = adjust['wz']
        elif wz is not None:
            run._control('velocity', [0., 0., wz] + [0.] * 10)
            run._relaxed = False
            last_issued_wz = wz
        else:
            powered_ticks += _step(run, None if active is None else active['action'],
                                   action_tick * DT, rest_support_s, expected_posture)
            last_issued_wz = 0.
        heading.observe(run._yaw())
        at_s = (tick + 1) * DT
        _observe(run, monitor, at_s)
        if active is not None and active['action'] == 'heading_adjust':
            velocity = run.data.qvel[run._free_dof:run._free_dof+6]
            adjust['max_linear_speed_m_s'] = max(adjust['max_linear_speed_m_s'], float(np.linalg.norm(velocity[:3])))
            adjust['max_angular_speed_rad_s'] = max(adjust['max_angular_speed_rad_s'], float(np.linalg.norm(velocity[3:])))
        if active is None and len(monitor.recent) == 10:
            idle_check = monitor.endpoint(expected_posture)
            if not idle_check['success'] and not idle_failures:
                idle_failures.append({'at_s': round(at_s, 6), **idle_check})
        max_displacement = max(max_displacement, float(np.linalg.norm(run.data.xpos[run._trunk, :2] - origin)))
        if active is not None:
            action_tick += 1
            if action_tick == round(DURATIONS[active['action']] / DT):
                endpoint = monitor.endpoint(active['action'])
                if active['action'] == 'heading_adjust':
                    endpoint = _adjust_endpoint(endpoint, heading, run._yaw(), adjust)
                action_results.append({**active, 'ended_at_s': round(at_s, 6), **endpoint})
                expected_posture = active['action'] if active['action'] in SEATED_ACTIONS else 'rise'
                active = None
        if (tick + 1) % sample_stride == 0 or tick + 1 == ticks:
            _sample(run, samples, at_s)
    final_endpoint = monitor.endpoint('standing' if final_standing else 'rest')
    all_cues_completed = len(action_results) == len(score) and active is None
    physical_passed = bool(monitor.fell_at_s is None and not idle_failures and final_endpoint['success']
                           and all_cues_completed and all(item['success'] for item in action_results))
    heading_report = heading.report()
    return ({name: np.asarray(values) for name, values in samples.items()},
            {**heading_report, 'physical_checks_passed': physical_passed,
             'passed': physical_passed and heading_report['heading_passed'],
             'target_5deg_unmet_count': sum(not item['heading_adjust_checks']['target_5deg_met']
                 for item in action_results if 'heading_adjust_checks' in item),
             'final_endpoint': final_endpoint, 'all_cues_completed': all_cues_completed,
             'show_powered_seated_s': round(powered_ticks * DT, 6),
             'idle_failures': idle_failures,
             'duration_s': duration_s, 'control_steps': ticks, 'physics_steps': ticks * 4,
             'fell_at_s': monitor.fell_at_s, 'max_tilt_deg': monitor.max_tilt_deg,
             'max_displacement_m': max_displacement, 'action_results': action_results,
             'final_seated': bool(run.data.xpos[run._trunk, 2] < .085 and run._up_z() >= .5),
             'sample_hz': sample_hz})


def _adjust_step(run, heading, state, elapsed):
    # Include the actual prior command at entry and the standing-command zero at exit.
    if elapsed < 4.5:
        envelope = min(.3, .2 * elapsed, .2 * max(0., 4.5-elapsed))
        desired = max(-envelope, min(envelope, PREP_GAIN * heading.error(run._yaw())))
    else:
        desired = 0.
    wz = state['wz'] + max(-.2*DT, min(.2*DT, desired-state['wz']))
    if elapsed >= 4.5 and abs(wz) <= 1e-12:
        wz = 0.
    state['max_command_slew_rad_s2'] = max(state['max_command_slew_rad_s2'], abs(wz-state['wz'])/DT)
    state['wz'] = wz
    state['max_command_wz_rad_s'] = max(state['max_command_wz_rad_s'], abs(wz))
    if elapsed == 0:
        state['first_command_wz_rad_s'] = wz
    if elapsed < 4.5 or abs(wz) > 1e-12:
        run._control('velocity', [0., 0., wz]+[0.]*10)
    else:
        run._control('standing')
        state['standing_settle_ticks'] = state.get('standing_settle_ticks', 0) + 1
    run._relaxed = False


def _adjust_endpoint(endpoint, heading, yaw, state):
    yaw_error = abs(math.degrees(heading.error(yaw)))
    checks = {**state, 'final_yaw_error_deg': yaw_error,
              'target_5deg_met': yaw_error <= 5.,
              'standing_settle_s': state['standing_settle_ticks'] * DT,
              'settle_duration_passed': state['standing_settle_ticks'] >= 100,
              'linear_speed_passed': state['max_linear_speed_m_s'] <= ACTIVE_LINEAR_GUARD_M_S,
              'angular_speed_passed': state['max_angular_speed_rad_s'] <= ACTIVE_ANGULAR_NORM_GUARD_RAD_S,
              'angular_speed_definition': 'Euclidean norm of all three root angular qvel components',
              'command_slew_passed': state['max_command_slew_rad_s2'] <= .2+1e-9,
              'command_cap_passed': state['max_command_wz_rad_s'] <= .3+1e-9}
    passed = all(checks[k] for k in ('linear_speed_passed','angular_speed_passed','settle_duration_passed',
                                    'command_slew_passed','command_cap_passed'))
    return {**endpoint, 'success': bool(endpoint['success'] and passed), 'heading_adjust_checks': checks}


def _acceptance_metadata():
    return {'acceptance_version': ACCEPTANCE_VERSION,
            'criteria_revision_reason': CRITERIA_REVISION_REASON,
            'heading_adjust_parameters': {'gain': PREP_GAIN, 'duration_s': 6.5, 'velocity_s': 4.5,
                'standing_settle_s': 2., 'command_max_wz_rad_s': .3, 'command_max_slew_rad_s2': .2,
                'target_yaw_deg': 5., 'target_is_diagnostic': True,
                'entry_command': 'continue from previous actually issued wz',
                'slew_scope': 'entire heading_adjust including entry from prior command and exit to standing'},
            'active_turn_guards': {'applies_only_to': 'heading_adjust',
                'linear_speed_m_s': ACTIVE_LINEAR_GUARD_M_S,
                'angular_norm_speed_rad_s': ACTIVE_ANGULAR_NORM_GUARD_RAD_S,
                'angular_measurement': 'Euclidean norm of all three root angular qvel components',
                'meaning': 'experimental simulation anomaly detection, not hardware safety limits',
                'source': 'artifacts/wonderduck-stage/vendor-turn-reference/reference.json',
                'source_sha256': '442c3262524c71f2651e7ebb0b0b344c60c7fdb33f8fb4a84b2aad4ed9c5ec38', 'reference_successes': 6, 'reference_runs': 6},
            'heading_control_scope': 'optional standing-idle feedback; explicit heading_adjust always executes',
            'whole_show_heading_limit_deg': 20., 'heading_limit_applies_when_idle_control_disabled': True}


def _sample(run, samples, at_s):
    samples['times'].append(round(at_s, 6))
    samples['qpos'].append(run.data.qpos.copy())
    samples['qvel'].append(run.data.qvel.copy())
    samples['trunk_xyz'].append(run.data.xpos[run._trunk].copy())
    samples['tilt_deg'].append(math.degrees(math.acos(max(-1., min(1., run._up_z())))))

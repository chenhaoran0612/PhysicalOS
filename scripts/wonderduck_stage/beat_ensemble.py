"""Continuous 120 BPM ensemble bed. Solo skills are evaluated separately."""
import argparse
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import physics
from .physics import simulate_robot, validate_cues
from .run import aggregate, digest, save_robot, validate_trajectory, write_json

BPM = 120
DURATION = 320
SEED = 3106000
SOLOS = ('water', 'drunk_circle', 'recharge', 'floor_spin', 'bow_roll')
OBSERVE_AT = range(16, 232, 16)


def section_at(at_s, trio=False):
    start, length, solos = (16, 32, SOLOS[-3:]) if trio else (32, 40, SOLOS)
    if at_s < start:
        return 'opening'
    if at_s < start + length * len(solos):
        return solos[int((at_s - start) // length)]
    return 'ensemble'


def observation(robot, seconds):
    """A 6 s inward gaze and sway, then the usual 1.5 s standing recovery."""
    elapsed = seconds % 16
    if not 16 <= seconds < 232 or elapsed >= 6:
        return [0.] * 13
    side = 1 if robot <= 4 else -1
    amplitude = min(1., elapsed, 6-elapsed)
    weight = .5 - .5 * math.cos(math.pi * amplitude)
    yaw = side * weight * (.24 + .055 * math.sin(math.tau * seconds / 8))
    roll = .024 * weight * math.sin(math.tau * seconds / 2)
    pitch = .012 * weight * math.sin(math.tau * seconds / 4)
    return [0.] * 5 + [yaw] + [0.] * 4 + [roll, pitch, 0.]


def build_ensemble(trio=False, standing=False):
    if standing and not trio:
        raise ValueError('--standing requires --trio')
    cues = []
    duration, finale = (160, 112) if trio else (DURATION, 232)

    def cue(at_s, robots, action, **options):
        cues.extend({'robot': robot, 'at_s': at_s, 'action': action, 'section': section_at(at_s, trio), **options}
                    for robot in robots)

    def look(at_s, robots):
        cue(at_s - 7.5, robots, 'heading_adjust')
        cue(at_s, robots, 'look_around')

    if not standing:
        cue(0, range(9), 'rise')
    if not trio:
        look(24, (0,))
    for at_s in range(16, finale, 16):
        cue(at_s - 7.5, range(1, 9), 'heading_adjust')
        cue(at_s, range(1, 9), 'look_around', variation='observe')
    for at_s in ((120, 136) if trio else (240, 256, 272, 288)):
        look(at_s, range(9))
    if not standing:
        cue(duration - 16, range(9), 'stage_seated_hold')
    ordered = sorted(cues, key=lambda c: (c['at_s'], c['robot']))
    for robot in range(9):
        validate_cues([c for c in ordered if c['robot'] == robot], duration, initially_standing=standing)
    return {'duration_s': duration, 'robot_count': 9, 'bpm': BPM, 'cues': ordered,
            **({'standing_bookends': True} if standing else {}),
            'observers': {'robots': list(range(1, 9)), 'start_s': 16, 'end_s': finale,
                          'observe': 'inward gaze with subtle two-second sway, then settle',
                          'yaw_positive': [1, 2, 3, 4], 'yaw_negative': [5, 6, 7, 8]}}


class _Observer:
    """Use gentle gestures in the clocked look intervals, preserving all other commands."""

    def __init__(self, run, robot, windows=OBSERVE_AT):
        self.run, self.robot = run, robot
        self.windows = frozenset(windows)
        self.start = run.data.time
        self.observed_ticks = 0

    def __getattr__(self, name):
        return getattr(self.run, name)

    def _control(self, policy, command=None):
        seconds = round(self.run.data.time - self.start, 6)
        if policy == 'standing' and (seconds // 16) * 16 in self.windows and seconds % 16 < 6:
            command = observation(self.robot, seconds)
            self.observed_ticks += 1
        self.run._control(policy, command)


def standing_check(track):
    """Check the vendor standing height and upright criteria at every 50 Hz sample."""
    heights = track['trunk_xyz'][:, 2]
    tilts = track['tilt_deg']
    upright = (heights > .095) & (tilts < math.degrees(math.acos(.95)))
    return {'frames_checked': len(heights), 'nonstanding_frames': int((~upright).sum()),
            'min_trunk_height_m': float(heights.min()), 'max_tilt_deg': float(tilts.max()),
            'passed': bool(upright.all())}


def _observer_track(robot, cues, project, seed, duration, standing):
    """Run the standard stage checks on a continuous observation track."""
    run, delay = physics._open_robot(project, seed)
    initial = physics.EndMonitor()
    posture = 'standing' if standing else 'stage_seated_hold'
    try:
        for tick in range(round(physics.DURATIONS['stage_seated_hold'] / physics.DT)):
            if standing:
                run.stand_step()
            else:
                physics._step(run, posture, tick * physics.DT, physics.DEFAULT_REST_SUPPORT_S)
            physics._observe(run, initial, (tick + 1) * physics.DT)
        startup = initial.endpoint(posture)
        windows = [cue['at_s'] for cue in cues if cue.get('variation') == 'observe']
        observer = _Observer(run, robot, windows)
        score = validate_cues(cues, duration, initially_standing=standing)
        track, report = physics._perform(observer, score, duration, 50,
                                         physics.DEFAULT_REST_SUPPORT_S, posture, True, final_standing=standing)
        return track, {**report, **physics._acceptance_metadata(),
                       'seed': seed, 'delay_steps': delay, 'initialization': startup,
                       'initialization_action': posture, 'seated_hold_mode': 'unused' if standing else 'powered',
                       'source_sha256': physics._fingerprints(project), 'thermal_electrical_modeled': False,
                       'observation_s': observer.observed_ticks * physics.DT,
                       'passed': bool(startup['success'] and report['passed']
                                      and observer.observed_ticks == len(windows) * 300),
                       'physical_checks_passed': bool(startup['success'] and report['physical_checks_passed'])}
    finally:
        run.close()


def _simulate(job):
    robot, cues, project, seed, duration, standing = job
    if robot == 0 and not standing:
        track, report = simulate_robot(cues, duration, seed=seed, project_root=project, sample_hz=50)
    else:
        track, report = _observer_track(robot, cues, project, seed, duration, standing)
    validate_trajectory(track, duration)
    if standing:
        check = standing_check(track)
        report = {**report, 'standing_bookends': True, 'standing_check': check,
                  'passed': report['passed'] and check['passed']}
    return robot, track, report


def rehearse(out, project, workers=2, trio=False, standing=False):
    score = build_ensemble(trio, standing)
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / 'cues.json', score)
    jobs = [(r, [cue for cue in score['cues'] if cue['robot'] == r], project, SEED+r, score['duration_s'], standing)
            for r in range(9)]
    reports = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results = pool.map(_simulate, jobs) if workers > 1 else map(_simulate, jobs)
        for robot, track, report in results:
            fingerprint = digest({'score': score, 'seed': SEED+robot, 'robot': robot})
            save_robot(out, robot, track, report, fingerprint)
            reports.append(report)
            print(f'Ensemble {robot}: passed={report["passed"]}', flush=True)
    summary = {**aggregate(reports, robot_count=9), 'sample_hz': 50, 'duration_s': score['duration_s'],
               **({'standing_bookends': True} if standing else {}),
               'lead_skills_simulated_in_base': False, 'seed_base': SEED}
    write_json(out / 'metrics.json', summary)
    return summary['passed']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--project-root', required=True, type=Path)
    parser.add_argument('--workers', type=int, choices=(1, 2), default=2)
    parser.add_argument('--trio', action='store_true', help='160 s score with recharge, floor spin and bow roll')
    parser.add_argument('--standing', action='store_true', help='Start and finish the trio standing')
    args = parser.parse_args()
    if args.standing and not args.trio:
        parser.error('--standing requires --trio')
    return 0 if rehearse(args.out, args.project_root, args.workers, args.trio, args.standing) else 1


if __name__ == '__main__':
    raise SystemExit(main())

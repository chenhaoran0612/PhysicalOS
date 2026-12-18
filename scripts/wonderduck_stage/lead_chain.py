"""Run the five-skill or short three-skill solo in one continuous MuJoCo world.

Each graph starts with its own empty recurrent state. The duck, motor targets,
delay queues and physical time never reset between cues.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np

from .physics import DT, DURATIONS, HeadingController, _adjust_step, _step
from .run import write_json

SKILLS = ('water', 'drunk_circle', 'recharge', 'floor_spin', 'bow_roll')
CUES = ((0, 'rise'), (16.5, 'heading_adjust'), (24, 'look_around'),
        *((32 + 40 * i + offset, name) for i, skill in enumerate(SKILLS)
          for offset, name in ((0, skill), (32, 'look_around'))),
        *((232.5 + 16 * i + offset, name) for i in range(4)
          for offset, name in ((0, 'heading_adjust'), (7.5, 'look_around'))),
        (304, 'stage_seated_hold'))
DURATION = 320
TRIO_DURATION = 160
TRIO_CUES = ((0, 'rise'), (8.5, 'heading_adjust'),
             (16, 'recharge'), (48, 'floor_spin'), (80, 'bow_roll'),
             (112.5, 'heading_adjust'), (120, 'look_around'),
             (128.5, 'heading_adjust'), (136, 'look_around'), (144, 'stage_seated_hold'))
STANDING_TRIO_CUES = ((0, 'look_around'), *TRIO_CUES[1:-1])


def programme(*, trio, standing):
    if standing and not trio:
        raise ValueError('--standing requires --trio')
    if standing:
        return STANDING_TRIO_CUES, TRIO_DURATION
    return (TRIO_CUES, TRIO_DURATION) if trio else (CUES, DURATION)


def _policy_bytes(packages, record):
    path = packages / record['package']
    if path.parent != packages or hashlib.sha256(path.read_bytes()).hexdigest() != record['sha256']:
        raise ValueError('Unexpected skill package path or digest')
    with ZipFile(path) as archive:
        for name in archive.namelist():
            if name.endswith('.onnx'):
                graph = archive.read(name)
                if hashlib.sha256(graph).hexdigest() == record['skill_sha256']:
                    return graph
    raise ValueError(f"No graph matching delivery manifest in {path.name}")


class Skill:
    """The recurrent robotd skill contract, as used by the packaged judges."""
    def __init__(self, graph, joints, home):
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(graph, options, providers=['CPUExecutionProvider'])
        metadata = self.session.get_modelmeta().custom_metadata_map
        self.reference = np.asarray(metadata['policy_joint_reference'].split(','), dtype=float)
        if tuple(metadata['joint_names'].split(',')) != joints or not np.allclose(self.reference, home, atol=1e-6):
            raise ValueError('Joint order or HOME differs from the action model')
        inputs = [(node.name, node.shape) for node in self.session.get_inputs()]
        if inputs != [('obs', [1, 61]), ('h_in', [1, 1, 5]), ('c_in', [1, 1, 5])]:
            raise ValueError('Expected recurrent skill with 61 observation values')
        if float(metadata.get('output_lowpass_alpha', 1.)) != 1.:
            raise ValueError('These deployed skills require unfiltered HOME offsets')
        self.h = np.zeros((1, 1, 5), np.float32)
        self.c = np.zeros_like(self.h)
        self.last = np.zeros(14, np.float32)
        self.complete = False

    def step(self, gyro, gravity, angles, rates):
        obs = np.concatenate((gyro, gravity, angles - self.reference, rates, self.last, np.zeros(13)))
        feed = {'obs': obs[None].astype(np.float32), 'h_in': self.h, 'c_in': self.c}
        values = self.session.run(['actions', 'h_out', 'c_out'], feed)
        if not all(np.isfinite(value).all() for value in values):
            raise FloatingPointError('Nonfinite learned skill output')
        action, self.h, self.c = values
        self.complete = bool(self.h[0, 0, 4] > .5)
        self.last = action[0]
        return self.reference + self.last


def skill_step(run, actor):
    data, drive = run.data, run._drive
    run._actor = None  # standing starts from the actual last commanded joint targets
    target = actor.step(data.sensordata[run._gyro:run._gyro + 3], -data.xmat[run._trunk, 6:9],
                        drive.output_angles(), drive.output_velocities())
    run._target = np.clip(target, *run._limits.T)
    for _ in range(4):
        drive.step(run._target)
    return actor.complete


def _open(project, seed, standing):
    root = project.resolve(strict=True)
    sys.path.insert(0, str(root))
    from app_kit import actions
    if not Path(actions.__file__).resolve().is_relative_to(root):
        raise RuntimeError('Actions were already imported from another project')
    run = actions.ActionRun('rest', root=root)
    run.stand_reset()
    rng = np.random.default_rng(seed)
    delay = int(rng.integers(3, 7))
    run.data.qpos[:2] += rng.uniform(-.0015, .0015, 2)
    run.data.qpos[run._qpos] += rng.uniform(-.008, .008, 14)
    run._mujoco.mj_forward(run.model, run.data)
    run._new_drive(delay)
    entry_velocities = []
    for tick in range(325):
        if standing:
            run.stand_step()
        else:
            _step(run, 'stage_seated_hold', tick * DT, 5.)
        if tick >= 315:
            entry_velocities.append(run.data.qvel[:6].copy())
    return run, actions.JOINTS, delay, np.asarray(entry_velocities)


def _record(run, samples, site_ids):
    data = run.data
    samples['qpos'].append(data.qpos[:21].copy())
    samples['qvel'].append(data.qvel[:20].copy())
    samples['yaw_deg'].append(math.degrees(run._yaw()))
    samples['tilt_deg'].append(math.degrees(math.acos(max(-1., min(1., run._up_z())))))
    for name, site in site_ids.items():
        samples[name].append(data.site_xpos[site].copy())


def _trace(run, policies, schedule=CUES, duration=DURATION):
    sites = {name + '_xyz': run.model.site(site).id for name, site in
             (('mouth', 'mouth_tip'), ('left_foot', 'left_foot'), ('right_foot', 'right_foot'))}
    samples = {k: [] for k in ('qpos', 'qvel', 'yaw_deg', 'tilt_deg', *sites)}
    heading = HeadingController(run._yaw())
    events, step, last_wz = [], None, 0.
    cues = {round(at / DT): name for at, name in schedule}
    for tick in range(round(duration / DT)):
        if tick in cues:
            if step is not None:
                raise RuntimeError(f'Unfinished {step} at {tick * DT}s')
            step, start = cues[tick], tick
            if step == 'heading_adjust':
                adjust = {'wz': last_wz, 'max_command_slew_rad_s2': 0., 'max_command_wz_rad_s': 0.}
            events.append({'id': step, 'start_s': tick * DT})
        _record(run, samples, sites)
        elapsed = (tick - start) * DT
        if step in policies:
            done = skill_step(run, policies[step])
            last_wz = 0.
        elif step is not None:
            if step == 'heading_adjust':
                _adjust_step(run, heading, adjust, elapsed)
                last_wz = adjust['wz']
            else:
                _step(run, step, elapsed, 5.)
                last_wz = 0.
            done = tick - start + 1 == round(DURATIONS[step] / DT)
        else:
            seated = events[-1]['id'] == 'stage_seated_hold'
            since_end = tick * DT - events[-1]['end_s']
            if events[-1]['id'] in policies:
                last_wz = _recover(run, heading, last_wz, since_end, 32. - elapsed)
            else:
                last_wz = _idle(run, heading, seated)
            continue
        if done:
            events[-1]['end_s'] = round((tick + 1) * DT, 4)
            step = None
    _record(run, samples, sites)
    trace = {key: np.asarray(value) for key, value in samples.items()}
    if not all(np.isfinite(value).all() for value in trace.values()):
        raise FloatingPointError('Nonfinite trajectory')
    return {**trace, 'times': np.arange(len(trace['qpos'])) * DT}, events


def _recover(run, heading, last_wz, since_end, remaining):
    # Keep two full seconds of standing after release before allowing corrective steps.
    limit = max(0., min(.3, .2 * (since_end - 2.), .2 * (remaining - 1.)))
    desired = max(-limit, min(limit, 4. * heading.error(run._yaw())))
    wz = last_wz + max(-.2 * DT, min(.2 * DT, desired - last_wz))
    if limit > 0. or abs(wz) > 1e-10:
        run._control('velocity', [0., 0., wz] + [0.] * 10)
        return wz
    run.stand_step()
    return 0.


def _idle(run, heading, seated):
    if seated:
        _step(run, None, 0., 5., 'stage_seated_hold')
        return 0.
    wz = heading.command(run._yaw(), True)
    if wz is None:
        run.stand_step()
        return 0.
    run._control('velocity', [0., 0., wz] + [0.] * 10)
    return wz


def pose(trace, at, *, prior_velocities=None):
    idx = round(at / DT)
    vel = (trace['qvel'][max(idx - 9, 0):idx + 1] if prior_velocities is None else prior_velocities)
    moving = np.linalg.norm(vel[:, :3], axis=1).max()
    turning = np.linalg.norm(vel[:, 3:6], axis=1).max()
    xyz = trace['qpos'][idx, :3]
    tilt = float(trace['tilt_deg'][idx])
    still = moving <= .05 and turning <= .5
    return {'at_s': at, 'xyz_m': xyz.tolist(), 'yaw_deg': float(trace['yaw_deg'][idx]),
            'tilt_deg': tilt, 'standing_still': bool(still and xyz[2] > .095 and tilt < 18.19),
            'seated_still': bool(still and xyz[2] < .085 and tilt < 60.),
            'max_linear_m_s': float(moving), 'max_angular_rad_s': float(turning)}


def _describe(trace, event):
    start, end = event['start_s'], event['end_s']
    sl = slice(round(start / DT), round(end / DT) + 1)
    xy = trace['qpos'][sl, :2]
    yaw = np.unwrap(np.radians(trace['yaw_deg'][sl]))
    return {**event, 'entry': pose(trace, start), 'handover': pose(trace, end),
            'after_2s': pose(trace, end + 2.), 'max_tilt_deg': float(trace['tilt_deg'][sl].max()),
            'yaw_travel_deg': math.degrees(yaw[-1] - yaw[0]),
            'max_radial_from_entry_m': float(np.linalg.norm(xy - xy[0], axis=1).max())}


def rehearse(project, packages, out, seed, *, trio=False, standing=False):
    schedule, duration = programme(trio=trio, standing=standing)
    skills = tuple(name for _, name in schedule if name in SKILLS)
    manifest = json.loads((packages / 'delivery.json').read_text())
    records = {row['id']: row for row in manifest}
    run, joints, delay, entry_velocities = _open(project, seed, standing)
    try:
        policies = {name: Skill(_policy_bytes(packages, records[name]), joints, run._home_qpos[7:])
                    for name in skills}
        start_time = run.data.time
        trace, events = _trace(run, policies, schedule, duration)
        if abs(run.data.time - start_time - duration) > 1e-6:
            raise RuntimeError('Physical clock mismatch')
    finally:
        run.close()
    selected = [_describe(trace, event) for event in events if event['id'] in skills]
    initial = pose(trace, 0., prior_velocities=entry_velocities)
    final = pose(trace, duration)
    summary = {'duration_s': duration, 'sample_hz': 50, 'seed': seed, 'delay_steps': delay,
               'robot_resets_during_show': 0, 'standing_bookends': standing,
               'skills': selected, 'events': events, 'initial': initial, 'final': final,
               'max_radial_m': float(np.linalg.norm(trace['qpos'][:, :2], axis=1).max()),
               'skill_sha256': {name: records[name]['skill_sha256'] for name in skills},
               'independent_world': True, 'per_skill_judges_applied': False,
               'note': 'Continuous physical replay; separate skill acceptance and ensemble collision checks required.'}
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / 'lead.npz', **trace)
    summary = {**summary, 'trajectory_sha256': hashlib.sha256((out / 'lead.npz').read_bytes()).hexdigest()}
    write_json(out / 'report.json', summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', required=True, type=Path)
    parser.add_argument('--packages', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--seed', type=int, default=3106000)
    parser.add_argument('--trio', action='store_true', help='Use the 160-second three-skill version')
    parser.add_argument('--standing', action='store_true', help='Start and finish the trio standing')
    args = parser.parse_args()
    if args.standing and not args.trio:
        parser.error('--standing requires --trio')
    result = rehearse(args.project, args.packages, args.out, args.seed, trio=args.trio, standing=args.standing)
    for event in result['skills']:
        print(event['id'], event['start_s'], event['end_s'], event['after_2s'])
    print('final', result['final'])


if __name__ == '__main__':
    main()

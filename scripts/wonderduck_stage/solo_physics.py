"""Record each trained WonderDuck skill in its own packaged acceptance scene.

Run from the repository root with the simulation interpreter:
    python scripts/wonderduck_stage/solo_physics.py --out artifacts/wonderduck-stage/solo-001/skills

Each call to ShowRun.reset starts a separate episode. Neither the physical
handover between episodes nor contact with the other dancers is tested here.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from brainos import duck_kit, wonderduck_kit

HZ = 50
DEFAULT_PACKAGES = Path.home() / 'code/wonderduck-rl/app_kit/_out/packages'
DEFAULT_BUILD = Path('.build/wonderduck-stage/skills')
# The local training project's December 4 delivery supersedes the app's r28.
BOW_ROLL = {
    'package': 'WonderDuck-bow_roll-r49-i29750.zip',
    'sha256': '1132ef98b724a652545f7a9dcce290a94596fb317999cb962f40adb809002bf6',
    'skill_sha256': 'de1657c2c27248402a3f57add036aa1e79651a860ebdca1f45575df884d9bec5',
}
SKILLS = {**wonderduck_kit.BY_ID, 'bow_roll': BOW_ROLL}


def _pose(qpos, qvel):
    w, x, y, z = qpos[3:7]
    return {'xyz_m': qpos[:3].tolist(),
            'yaw_deg': float(np.degrees(np.arctan2(2*(w*z+x*y), 1-2*(y*y+z*z)))),
            'tilt_deg': float(np.degrees(np.arccos(np.clip(1-2*(x*x+y*y), -1., 1.)))),
            'speed_m_s': float(np.linalg.norm(qvel[:3])),
            'angular_speed_rad_s': float(np.linalg.norm(qvel[3:6]))}


def _arrays(states):
    positions, velocities = (np.stack(values) for values in zip(*states))
    if not np.isfinite(positions).all() or not np.isfinite(velocities).all():
        raise ValueError('nonfinite skill trajectory')
    if (positions.shape[1], velocities.shape[1]) not in ((21, 20), (28, 26)):
        raise ValueError('Unexpected WonderDuck scene state dimensions')
    robot = {'times': np.arange(len(states)) / HZ, 'qpos': positions[:, :21], 'qvel': velocities[:, :20]}
    if positions.shape[1] == 28:
        return {**robot, 'full_qpos': positions, 'full_qvel': velocities, 'ball_xyz': positions[:, 21:24]}
    return robot


def capture(run, seed):
    """Preserve all 50 Hz control ticks, including the continuation after judging."""
    run.reset(seed)
    states = [(run.data.qpos.copy(), run.data.qvel.copy())]
    phases = [{'name': run.phases[0], 'at_s': 0.}]
    for tick in range(1, run.max_steps + 501):
        result = run.step()
        states.append((run.data.qpos.copy(), run.data.qvel.copy()))
        if result['phase'] and result['phase'] != phases[-1]['name']:
            phases.append({'name': result['phase'], 'at_s': tick / HZ})
        if result['done']:
            break
    else:
        raise RuntimeError('Acceptance harness did not finish within its continuation allowance')
    for _ in range(2 * HZ):
        run.stand_step()
        states.append((run.data.qpos.copy(), run.data.qvel.copy()))
    arrays = _arrays(states)
    judge = result['judge_steps']
    report = {'seed': seed, 'independent_reset': True, 'sample_hz': HZ,
              'phases': phases, 'judge_s': None if judge is None else judge / HZ,
              'episode_end_s': tick / HZ, 'duration_s': (len(states) - 1) / HZ,
              'continuation_s': 2., 'start_pose': _pose(*states[0]), 'end_pose': _pose(*states[-1]),
              'max_radius_m': float(np.linalg.norm(arrays['qpos'][:, :2], axis=1).max()),
              'success': bool(result['success']), 'judge_success': bool(result['judge_success']),
              'reason': result['reason'], 'checks': result['checks']}
    return arrays, report


def _digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _prepare(name, packages, build):
    spec = SKILLS[name]
    archive = packages / spec['package']
    if _digest(archive) != spec['sha256']:
        raise ValueError(f'{name}: package differs from the verified training delivery')
    root = duck_kit.unpack(archive, build / name)
    info = json.loads((root / 'show.json').read_text())
    project, policy = (root / 'project').resolve(), (root / info['skill']).resolve()
    if info['id'] != name or not policy.is_relative_to(project) or _digest(policy) != spec['skill_sha256']:
        raise ValueError(f'{name}: skill model differs from the verified training delivery')
    return project, policy, info


def record(name, packages, build, out, seed):
    """Load trusted code from one verified archive in this dedicated process."""
    project, policy, info = _prepare(name, packages, build)
    sys.path.insert(0, str(project))
    from app_kit import runner

    if not Path(runner.__file__).resolve().is_relative_to(project):
        raise RuntimeError('Each packaged runner must execute in a separate interpreter')
    run = runner.ShowRun(name, policy, root=project)
    try:
        arrays, report = capture(run, seed)
    finally:
        run.close()
    out.mkdir(parents=True, exist_ok=True)
    trace = out / f'{name}.npz'
    with trace.open('xb') as stream:
        np.savez_compressed(stream, **arrays)
    metadata = {'id': name, 'title': info['title'], 'package': SKILLS[name]['package'],
                'package_sha256': SKILLS[name]['sha256'], 'skill_sha256': SKILLS[name]['skill_sha256'],
                'trajectory_sha256': _digest(trace), **report}
    with (out / f'{name}.json').open('x', encoding='utf-8') as stream:
        json.dump(metadata, stream, indent=2, ensure_ascii=False, allow_nan=False, default=float)
    print(name, report['duration_s'], report['success'], flush=True)
    return report['success']


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packages', type=Path, default=DEFAULT_PACKAGES)
    parser.add_argument('--build', type=Path, default=DEFAULT_BUILD)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--seed', type=int, default=1_700_003_000)
    parser.add_argument('--skill', choices=tuple(SKILLS))
    args = parser.parse_args(argv)
    if not 0 <= args.seed < 2**32:
        parser.error('Seed must be an unsigned 32-bit integer')
    if args.skill:
        return 0 if record(args.skill, args.packages, args.build, args.out, args.seed) else 1
    failures = []
    for name in SKILLS:
        command = [sys.executable, '-B', str(Path(__file__).resolve()), '--skill', name,
                   '--packages', str(args.packages), '--build', str(args.build),
                   '--out', str(args.out), '--seed', str(args.seed)]
        if subprocess.run(command, check=False).returncode:
            failures.append(name)
    if failures:
        print('Failed skills:', ', '.join(failures), file=sys.stderr)
    return int(bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())

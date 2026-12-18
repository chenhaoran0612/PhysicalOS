"""Run continuous CPU physics and search stage spacing; this is not RL training.

PYTHONPATH=scripts /path/to/wonderduck-rl/.venv/bin/python -m wonderduck_stage.run \
    --project-root /path/to/extracted/actions/project --out artifacts/wonderduck-stage/local
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
from importlib import metadata
import json
import math
import os
from pathlib import Path
import platform
import sys
import time

import numpy as np


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + '.part')
    part.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    part.replace(path)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def file_digest(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def source_manifest(project):
    """Fingerprint every runtime source and asset, excluding generated caches.

    BAM calibration, nested Python helpers, and mesh geometry affect physics just
    as ONNX/XML files do. Never resume from a manifest that omits those inputs.
    ``app_kit/_out`` contains generated deliveries rather than runtime inputs.
    """
    project = Path(project)
    roots = ('app_kit', 'wd_sim', 'bam', 'colorama', 'scene', 'vendor')
    files = sorted(path for name in roots for path in (project / name).rglob('*')
                   if path.is_file() and '__pycache__' not in path.parts
                   and path.suffix not in ('.pyc', '.pyo')
                   and not path.is_relative_to(project / 'app_kit' / '_out'))
    if not files:
        raise ValueError('No physics source, policy, or scene files found in project root')
    return {str(path.relative_to(project)): file_digest(path) for path in files}


def runtime_manifest():
    """Environment changes invalidate cached physical trajectories on resume."""
    return {'dependencies': {name: metadata.version(name) for name in ('mujoco', 'onnxruntime', 'numpy')},
            'machine': platform.machine(), 'python_version': platform.python_version()}


def save_robot(folder, robot, trajectory, report, fingerprint):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'robot_{robot:02d}.npz'
    part = path.with_suffix('.npz.part')
    with part.open('wb') as stream:
        np.savez_compressed(stream, **trajectory)
    part.replace(path)
    write_json(folder / f'robot_{robot:02d}.report.json',
               {**report, 'fingerprint': fingerprint, 'trajectory_sha256': file_digest(path)})


def load_robot(folder, robot, fingerprint):
    path = folder / f'robot_{robot:02d}.npz'
    report_path = folder / f'robot_{robot:02d}.report.json'
    if not path.is_file() or not report_path.is_file():
        return None
    try:
        report = json.loads(report_path.read_text())
        if report.get('fingerprint') != fingerprint or report.get('trajectory_sha256') != file_digest(path):
            return None
        with np.load(path, allow_pickle=False) as values:
            trajectory = {key: values[key] for key in values.files}
        return trajectory, report
    except (OSError, ValueError, KeyError):
        return None


def validate_robot_count(robot_count, show=None):
    if type(robot_count) is not int or robot_count not in (9, 10):
        raise ValueError('robot_count must be 9 or 10')
    if robot_count == 9 and show is not None and show != 'A':
        raise ValueError('Nine robots are supported only for show A')


def aggregate(reports, robot_count=10):
    validate_robot_count(robot_count)
    failures = [i for i, report in enumerate(reports) if report.get('passed') is not True]
    count_name = 'ten' if robot_count == 10 else 'nine'
    return {'passed': len(reports) == robot_count and not failures,
            'robots_completed': len(reports), 'robots_expected': robot_count, 'failed_robots': failures,
            'simulation_kind': f'{count_name}_independent_continuous_physics_worlds',
            'inter_robot_collision_simulated': False, 'new_policy_training': False,
            'reports': reports}


def validate_trajectory(trajectory, duration):
    times = np.asarray(trajectory.get('times'))
    if (times.ndim != 1 or len(times) < 2 or not np.isfinite(times).all()
            or abs(times[0]) > 1e-6 or abs(times[-1] - duration) > .021
            or not np.all(np.diff(times) > 0)):
        raise ValueError('Trajectory must cover the full show with increasing finite timestamps')
    for key, width in (('qpos', 21), ('qvel', 20), ('trunk_xyz', 3), ('tilt_deg', None)):
        values = np.asarray(trajectory.get(key))
        expected = (len(times), width) if width is not None else (len(times),)
        if values.shape != expected or not np.isfinite(values).all():
            raise ValueError(f'Trajectory {key} has missing, nonfinite, or inconsistent samples')


def search_spacing(show, trajectories, score_builder, gap=.6, body_radius=.25, clearance=.10, robot_count=10):
    """Choose the narrowest feasible spacing using conservative swept XY disks.

    Body radius is an explicit assumption, not mesh-exact collision detection.
    Local drift is measured from scene origin, including the initial jitter.
    """
    validate_robot_count(robot_count, show)
    if len(trajectories) != robot_count:
        raise ValueError(f'Spacing search requires all {robot_count} complete trajectories')
    radii = []
    for trajectory in trajectories:
        xyz = np.asarray(trajectory['trunk_xyz'])
        if xyz.ndim != 2 or xyz.shape[0] < 1 or xyz.shape[1] != 3 or not np.isfinite(xyz).all():
            raise ValueError('Missing or nonfinite trunk trajectory')
        radii.append(float(np.linalg.norm(xyz[:, :2], axis=1).max()) + body_radius)
    candidates = []
    spacings = (.6, .8, 1.0, 1.2, 1.4, 1.6) if show == 'A' and robot_count == 9 else (.6, .8, 1.0)
    for spacing in spacings:
        positions = np.asarray(score_builder(show, spacing=spacing, gap=gap,
                                             robot_count=robot_count)['positions'], dtype=float)
        if positions.shape != (robot_count, 2) or not np.isfinite(positions).all():
            raise ValueError('Score positions must match robot_count and contain finite XY coordinates')
        minimum = min(float(np.linalg.norm(positions[i] - positions[j])) - radii[i] - radii[j]
                      for i in range(robot_count) for j in range(i + 1, robot_count))
        extent = float(max(positions[:, 0] + radii) - min(positions[:, 0] - radii))
        candidates.append({'spacing_m': spacing, 'minimum_envelope_gap_m': minimum,
                           'stage_width_m': extent, 'feasible': minimum >= clearance})
    feasible = [candidate for candidate in candidates if candidate['feasible']]
    selected = min(feasible, key=lambda candidate: candidate['stage_width_m']) if feasible else None
    return {'method': 'finite_search_on_measured_swept_xy_disks',
            'robot_count': robot_count,
            'objective': 'minimize stage width subject to conservative envelope clearance',
            'body_radius_assumption_m': body_radius, 'required_clearance_m': clearance,
            'measured_envelope_radii_m': radii, 'candidates': candidates,
            'selected_spacing_m': selected['spacing_m'] if selected else None,
            'passed': selected is not None, 'new_policy_training': False,
            'inter_robot_collision_simulated': False,
            'limitation': 'Independent worlds; disk envelopes do not replace shared-world collision validation.'}


def model_limits(score):
    initialization = score.get('initialization_action', 'stage_seated_hold')
    active_hold = initialization == 'stage_seated_hold' or any(
        cue['action'] == 'stage_seated_hold' for cue in score['cues'])
    return {'initialization_action': initialization, 'active_seated_hold_used': active_hold,
            'thermal_model_included': False, 'electrical_model_included': False,
            'seated_hold_limitation': 'Active sitstand holding keeps motors powered; '
                                     'temperature, current draw and battery endurance are not simulated.'}


def _simulate(cues, duration, seed, project, initialization_action='stage_seated_hold'):
    from .physics import simulate_robot
    return simulate_robot(cues, duration, seed=seed, project_root=project, sample_hz=10,
                          initialization_action=initialization_action)


def run_show(show, args, manifest, progress):
    from .scores import build_score
    robot_count = getattr(args, 'robot_count', 10)
    validate_robot_count(robot_count, show)
    score = build_score(show, spacing=.8, gap=args.gap, robot_count=robot_count)
    limits = model_limits(score)
    write_json(args.out / 'scores' / f'{show}.json', score)
    folder = args.out / 'runs' / show
    reports, trajectories, jobs = {}, {}, []
    for robot in range(robot_count):
        cues = [cue for cue in score['cues'] if cue['robot'] == robot]
        seed = args.seed + robot + 100 * 'ABC'.index(show)
        fingerprint = digest({'score': score, 'robot': robot, 'seed': seed, 'manifest': manifest})
        cached = load_robot(folder, robot, fingerprint) if args.resume else None
        if cached is not None:
            try:
                validate_trajectory(cached[0], score['duration_s'])
            except ValueError:
                jobs.append((robot, cues, seed, fingerprint))
            else:
                trajectories[robot], reports[robot] = cached
        else:
            jobs.append((robot, cues, seed, fingerprint))

    progress.update({'show': show, 'completed_in_show': len(reports), 'expected_in_show': robot_count,
                     'updated_at_unix': time.time()})
    write_json(args.out / 'progress.json', progress)

    def record(job, result=None, error=None):
        robot, _, seed, fingerprint = job
        if error is not None:
            reports[robot] = {'passed': False, 'seed': seed, 'error': f'{type(error).__name__}: {error}'}
            write_json(folder / f'robot_{robot:02d}.error.json', reports[robot])
        else:
            trajectory, report = result
            try:
                validate_trajectory(trajectory, score['duration_s'])
            except ValueError as invalid:
                report = {**report, 'passed': False, 'trajectory_error': str(invalid)}
            save_robot(folder, robot, trajectory, report, fingerprint)
            trajectories[robot], reports[robot] = trajectory, report
        progress.update({'show': show, 'completed_in_show': len(reports), 'expected_in_show': robot_count,
                         'last_robot': robot, 'last_passed': reports[robot].get('passed') is True,
                         'updated_at_unix': time.time()})
        write_json(args.out / 'progress.json', progress)
        print(f'{show} robot {robot:02d}: passed={reports[robot].get("passed") is True} '
              f'({len(reports)}/{robot_count})', flush=True)

    if args.workers == 1:
        for job in jobs:
            try:
                result = _simulate(job[1], score['duration_s'], job[2], args.project_root,
                                   limits['initialization_action'])
            except Exception as error:
                record(job, error=error)
            else:
                record(job, result=result)
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(_simulate, job[1], score['duration_s'], job[2], args.project_root,
                                   limits['initialization_action']): job
                       for job in jobs}
            for future in as_completed(futures):
                try:
                    result = future.result()
                except Exception as error:
                    record(futures[future], error=error)
                else:
                    record(futures[future], result=result)

    metrics = aggregate([reports[i] for i in range(robot_count)], robot_count=robot_count)
    metrics.update({'show': show, 'robot_count': robot_count, 'duration_s': score['duration_s'],
                    'gap_s': args.gap, **limits})
    if len(trajectories) == robot_count:
        try:
            search = search_spacing(show, [trajectories[i] for i in range(robot_count)], build_score,
                                    gap=args.gap, body_radius=args.body_radius, robot_count=robot_count)
        except (ValueError, KeyError) as error:
            search = {'passed': False, 'error': str(error)}
    else:
        search = {'passed': False, 'error': 'Incomplete physical trajectories; no spacing selected'}
    if search.get('selected_spacing_m') is not None:
        selected = build_score(show, spacing=search['selected_spacing_m'], gap=args.gap,
                               robot_count=robot_count)
        write_json(args.out / 'scores' / f'{show}.json', selected)
    metrics['physics_passed'] = metrics['passed']
    metrics['spacing_search_passed'] = search['passed']
    metrics['passed'] = metrics['passed'] and search['passed']
    write_json(folder / 'metrics.json', metrics)
    write_json(folder / 'search.json', search)
    return metrics, search


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--shows', nargs='+', choices=list('ABC'), default=list('ABC'))
    parser.add_argument('--robot-count', type=int, choices=(9, 10), default=10,
                        help='Nine robots require --shows A; default is ten')
    parser.add_argument('--workers', type=int, choices=(1, 2), default=1)
    parser.add_argument('--seed', type=int, default=106000)
    parser.add_argument('--gap', type=float, default=.6)
    parser.add_argument('--body-radius', type=float, default=.25)
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args(argv)
    if args.robot_count == 9 and args.shows != ['A']:
        parser.error('--robot-count 9 requires --shows A')
    args.project_root = args.project_root.expanduser().resolve()
    args.out = args.out.expanduser().resolve()
    if not (args.project_root / 'app_kit/actions.py').is_file():
        parser.error('--project-root must contain app_kit/actions.py')
    if args.seed < 0 or args.seed > 2**32 - 210:
        parser.error('--seed must be between 0 and 2**32 - 210')
    if not math.isfinite(args.gap) or not 0 <= args.gap <= 2:
        parser.error('--gap must be finite and between 0 and 2 seconds')
    if not math.isfinite(args.body_radius) or not .1 <= args.body_radius <= 1:
        parser.error('--body-radius must be finite and between .1 and 1 meter')
    if args.out.exists() and any(args.out.iterdir()) and not args.resume:
        parser.error('--out is nonempty; use a new run folder or --resume')
    if len(set(args.shows)) != len(args.shows):
        parser.error('--shows must not contain duplicates')
    return args


def main(argv=None):
    from .scores import build_score
    args = arguments(argv)
    for variable in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
        os.environ[variable] = '1'
    sources = source_manifest(args.project_root)
    manifest = {'schema': 'wonderduck.stage.run.v2', 'project_root': str(args.project_root),
                'asset_scope': 'recursive_runtime_sources_policies_calibration_and_meshes',
                'source_sha256': sources, 'runner_sha256': file_digest(__file__),
                'physics_sha256': file_digest(Path(__file__).with_name('physics.py')),
                'scores_sha256': file_digest(Path(__file__).with_name('scores.py')),
                'python': sys.executable, 'seed': args.seed, 'gap_s': args.gap,
                'robot_count': args.robot_count,
                'runtime': runtime_manifest(),
                'body_radius_m': args.body_radius, 'new_policy_training': False,
                'show_model_limits': {show: model_limits(build_score(show, gap=args.gap, robot_count=args.robot_count))
                                      for show in args.shows},
                'optimization': 'stage_spacing_only'}
    manifest_path = args.out / 'manifest.json'
    if args.resume and manifest_path.exists() and json.loads(manifest_path.read_text()) != manifest:
        raise ValueError('Resume manifest differs: use a new output directory')
    write_json(manifest_path, manifest)
    write_json(args.out / 'invocation.json', {'argv': sys.argv, 'started_at_unix': time.time(),
                                           'shows': args.shows, 'workers': args.workers,
                                           'robot_count': args.robot_count})
    progress = {'status': 'running', 'shows': args.shows, 'completed_shows': [],
                'robot_count': args.robot_count, 'robots_expected_total': len(args.shows) * args.robot_count}
    write_json(args.out / 'progress.json', progress)
    metrics, searches = {}, {}
    try:
        for show in args.shows:
            metrics[show], searches[show] = run_show(show, args, manifest, progress)
            progress['completed_shows'] = [*progress['completed_shows'], show]
            write_json(args.out / 'search.json', searches)
            write_json(args.out / 'metrics.json', metrics)
    except BaseException as error:
        progress.update({'status': 'interrupted' if isinstance(error, KeyboardInterrupt) else 'failed',
                         'passed': False, 'error': f'{type(error).__name__}: {error}'})
        write_json(args.out / 'progress.json', progress)
        raise
    passed = all(value['passed'] for value in metrics.values())
    progress.update({'status': 'completed' if passed else 'failed', 'passed': passed,
                     'updated_at_unix': time.time()})
    write_json(args.out / 'progress.json', progress)
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())

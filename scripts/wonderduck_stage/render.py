"""Render measured independent MuJoCo trajectories in one visual stage.

This is a replay compositor, NOT a shared-world collision simulation. Every pose
comes from a recorded trace. World geometry is shared only while drawing it.
"""
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess

import numpy as np

DEFAULT_PROJECT = Path.home() / 'code/wonderduck-rl/app_kit/_out/stage_actions/project'
NOTICE = 'INDEPENDENT PHYSICS / VISUAL COMPOSITE / NO INTER-ROBOT COLLISIONS'


def stage_offset(position):
    """Stage horizontal/depth become world -y/+x; robots face audience (-x)."""
    if len(position) != 2 or not np.isfinite(position).all():
        raise ValueError('Expected a finite [lateral, depth] stage position')
    return [float(position[1]), -float(position[0]), 0.0]


def sample_index(times, time_s):
    """Use the last measured pose, never invent intermediate joint motion."""
    return max(0, min(len(times) - 1, int(np.searchsorted(times, time_s, side='right') - 1)))


def _robot_count(value):
    if isinstance(value, bool) or not isinstance(value, int) or value not in (9, 10):
        raise ValueError('robot_count must be 9 or 10')
    return value


def load_trajectories(root, duration_s, robot_count=10):
    rows = []
    for robot in range(_robot_count(robot_count)):
        path = Path(root) / f'robot_{robot:02}.npz'
        with np.load(path, allow_pickle=False) as archive:
            times = np.array(archive['times'] if 'times' in archive else archive['t'])
            poses = np.array(archive['qpos'])
        if times.ndim != 1 or len(times) < 2 or poses.ndim != 2 or len(poses) != len(times):
            raise ValueError(f'{path}: invalid trajectory shapes')
        if not np.isfinite(times).all() or not np.isfinite(poses).all():
            raise ValueError(f'{path}: all samples must be finite')
        if not np.all(np.diff(times) > 0):
            raise ValueError(f'{path}: timestamps must increase strictly')
        if abs(times[0]) > .021 or times[-1] < duration_s - .021:
            raise ValueError(f'{path}: trace does not cover the whole show')
        rows.append({'times': times, 'qpos': poses})
    return rows


def load_score(path):
    score = json.loads(Path(path).read_text())
    if score.get('id') not in ('A', 'B', 'C'):
        raise ValueError('Show id must be A, B or C')
    duration = float(score['duration_s'])
    positions = score['positions']
    count = _robot_count(score.get('robot_count', len(positions)))
    if not math.isfinite(duration) or duration <= 0 or len(positions) != count:
        raise ValueError('Expected positive finite duration and positions matching robot_count')
    if count == 9 and score['id'] != 'A':
        raise ValueError('Only show A supports nine robots')
    for position in positions:
        stage_offset(position)
    return score


def snapshot_time(score):
    """Choose a signature action from the measured score, including its pacing."""
    show = score['id']
    section = {'A': 'last_beat', 'B': 'reconcile', 'C': 'clockwork'}[show]
    robot = {'A': score.get('roles', {}).get('silent_protagonist', 1), 'B': None, 'C': 9}[show]
    cues = [cue for cue in score.get('cues', [])
            if cue.get('section') == section and cue.get('action') == 'look_around'
            and (robot is None or cue.get('robot') == robot)]
    if not cues:
        return float(score['duration_s']) / 2
    start = (max if show == 'C' else min)(float(cue['at_s']) for cue in cues)
    return min(float(score['duration_s']), start + (6.5 if show == 'A' else 3.))


class StageRenderer:
    """Add one set of visual geoms per robot using a shared mesh model."""
    def __init__(self, project, positions, width=960, height=540):
        _robot_count(len(positions))
        import mujoco
        self.mj = mujoco
        self.model = mujoco.MjModel.from_xml_path(str(Path(project) / 'scene/scene.xml'))
        stage_span = max(2., float(np.ptp(np.asarray(positions)[:, 0])) + .8)
        for geom in range(self.model.ngeom):
            if self.model.geom_type[geom] == mujoco.mjtGeom.mjGEOM_PLANE:
                self.model.geom_size[geom, :2] = stage_span
        self.model.vis.global_.offwidth = width
        self.model.vis.global_.offheight = height
        self.data = mujoco.MjData(self.model)
        self.renderer = mujoco.Renderer(self.model, height, width, max_geom=20000)
        self.option = mujoco.MjvOption()
        self.option.geomgroup[3:] = 0
        self.perturb = mujoco.MjvPerturb()
        self.offsets = [np.asarray(stage_offset(position)) for position in positions]
        self.free = int(self.model.jnt_qposadr[self.model.joint('trunk_base_freejoint').id])
        self.width, self.height = width, height
        self.span = stage_span
        self.centre = np.mean(self.offsets, axis=0)
        self.camera = mujoco.MjvCamera()
        self.camera.type = mujoco.mjtCamera.mjCAMERA_FREE

    def _pose(self, qpos, offset):
        if len(qpos) != self.model.nq:
            raise ValueError(f'Trace nq={len(qpos)} differs from scene nq={self.model.nq}')
        self.data.qpos[:] = qpos
        self.data.qpos[self.free:self.free + 3] += offset
        self.mj.mj_forward(self.model, self.data)

    def draw(self, poses, view='front'):
        if view not in ('front', 'far') or len(poses) != len(self.offsets):
            raise ValueError('Expected one pose per stage position and front/far view')
        self.camera.azimuth = 180.
        self.camera.elevation = -10. if view == 'front' else -6.
        self.camera.distance = self.span * (.75 if view == 'front' else 1.5)
        self.camera.lookat[:] = self.centre + np.array([0., 0., .12])
        self._pose(poses[0], self.offsets[0])
        self.renderer.update_scene(self.data, self.camera, self.option)
        for pose, offset in zip(poses[1:], self.offsets[1:]):
            self._pose(pose, offset)
            self.mj.mjv_addGeoms(self.model, self.data, self.option, self.perturb,
                                self.mj.mjtCatBit.mjCAT_DYNAMIC, self.renderer.scene)
        return self.renderer.render().copy()

    def close(self):
        self.renderer.close()


def annotated(frame, title, time_s, view, section=''):
    from PIL import Image, ImageDraw
    image = Image.fromarray(frame)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, image.width, 48), fill=(16, 20, 25))
    draw.text((12, 8), f'{title} | {view.upper()} | {time_s:06.1f}s', fill='white')
    draw.text((12, 27), NOTICE, fill=(230, 190, 105))
    return np.asarray(image)


def _writer(path, width, height, fps):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        raise RuntimeError('ffmpeg is required to encode a replay; no video was created')
    return subprocess.Popen([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                             '-f', 'rawvideo', '-pixel_format', 'rgb24', '-video_size',
                             f'{width}x{height}', '-framerate', str(fps), '-i', '-',
                             '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23',
                             '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(path)],
                            stdin=subprocess.PIPE, stderr=subprocess.PIPE)


def render_show(score_path, traces, out, project=DEFAULT_PROJECT, fps=5,
                start_s=0., end_s=None, width=960, height=540):
    """Render both viewpoints side by side at real-time playback speed."""
    from PIL import Image
    score = load_score(score_path)
    duration = float(score['duration_s'])
    end = duration if end_s is None else min(float(end_s), duration)
    if not all(math.isfinite(x) for x in (fps, start_s, end)) or fps <= 0 or not 0 <= start_s < end:
        raise ValueError('Invalid replay frame rate or time interval')
    if width <= 0 or height <= 0 or width % 2 or height % 2:
        raise ValueError('Video dimensions must be positive even integers')
    robot_count = _robot_count(score.get('robot_count', len(score['positions'])))
    trajectories = load_trajectories(traces, duration, robot_count=robot_count)
    label = f'{score["id"]} | {robot_count} ROBOTS'
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    compositor = StageRenderer(project, score['positions'], width, height)
    video = out / f'{score["id"]}_front_far.mp4'
    selected_snapshot_s = snapshot_time(score)
    process = None
    count = 0
    try:
        process = _writer(video, width * 2, height, fps)
        for time_s in np.arange(start_s, end, 1. / fps):
            poses = [row['qpos'][sample_index(row['times'], time_s)] for row in trajectories]
            frames = [annotated(compositor.draw(poses, view), label, time_s, view)
                      for view in ('front', 'far')]
            process.stdin.write(np.concatenate(frames, axis=1).tobytes())
            count += 1
            if count % int(max(1, fps * 30)) == 0:
                print(f'render {score["id"]} {time_s:.1f}/{end:.1f}s', flush=True)
        process.stdin.close()
        error = process.stderr.read().decode(errors='replace')
        if process.wait() != 0:
            raise RuntimeError(f'ffmpeg failed: {error[-1500:]}')
        poses = [row['qpos'][sample_index(row['times'], selected_snapshot_s)] for row in trajectories]
        for view in ('front', 'far'):
            frame = annotated(compositor.draw(poses, view), label, selected_snapshot_s, view)
            Image.fromarray(frame).save(out / f'{score["id"]}_{view}.png')
    except BaseException:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait()
        raise
    finally:
        compositor.close()
    metadata = {'show': score['id'], 'title': score.get('title', score['id']),
                'robot_count': robot_count, 'source_score': str(Path(score_path).resolve()),
                'source_traces': str(Path(traces).resolve()), 'scene_project': str(Path(project).resolve()),
                'type': 'independent_physics_visual_composite', 'inter_robot_collisions': False,
                'start_s': start_s, 'end_s': end, 'fps': fps, 'frames': count,
                'snapshot_s': selected_snapshot_s, 'snapshot_scope': 'signature moment from full trace, independent of video crop',
                'speed': 1, 'views': ['front', 'far'], 'lighting': 'neutral inspection light; no show cues',
                'note': 'Camera distances are illustrative; actual venue dimensions are not measured.'}
    (out / f'{score["id"]}_render.json').write_text(json.dumps(metadata, indent=2) + '\n')
    return video


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--score', type=Path, required=True)
    parser.add_argument('--traces', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--project', type=Path, default=DEFAULT_PROJECT)
    parser.add_argument('--fps', type=float, default=5.)
    parser.add_argument('--start', type=float, default=0.)
    parser.add_argument('--end', type=float)
    parser.add_argument('--width', type=int, default=960)
    parser.add_argument('--height', type=int, default=540)
    args = parser.parse_args()
    print(render_show(args.score, args.traces, args.out, args.project, args.fps,
                      args.start, args.end, args.width, args.height))


if __name__ == '__main__':
    main()

"""A recorded run drawn again as a looping clip, in a process of its own (issue #107, docs/TASK_DISPLAY.md).

    python -m brainos.mujoco_tool replay CONFIG.json OUT_DIR      (packaged: <backend> --nx-mujoco-tool replay …)

``CONFIG.json``: ``model_dir``, ``scene``, ``family``, ``pose``, ``assets_dir`` as a saved environment has them
(``mujoco_body`` reads the same), and ``samples`` (a run record's), ``size`` ``[height, width]``, ``seconds``,
``fps``, ``quality``.

The child builds the environment, puts the robot where each sample says it was — standing as the simulated
body holds it, which moves its base and nothing else — and draws every picture with a camera planned by
``replay_path``. It writes

* ``OUT_DIR/frames.bin``: the pictures as JPEG, one after the other;
* ``OUT_DIR/clip.json``: where each picture is in that file, where the camera stood for it (so that a page can
  put a label on a place in the picture), the route, the places, the renderer. Written last: a folder with a
  ``clip.json`` is a finished clip.

and prints ``@nx {"done": n, "total": N}`` as it goes, then ``@nx {"ok": true}`` or ``@nx {"ok": false,
"error": …}``. Like the live picture (``mujoco_view``), this must be a process: the renderer only starts on a
main thread.
"""
import io
import json
import math
import os
from pathlib import Path

from . import replay_path
from .mujoco_view import _die_with_parent, _say

SIZE = (1080, 1920)             # height, width
QUALITY = 76
REPORT_EVERY = 12
VERSION = 1                     # of clip.json; a page asks for a new clip when it meets another


def _place(world, data, qpos, pose, height):
    data.qpos[:] = qpos
    data.qpos[world._qpos['base_x']], data.qpos[world._qpos['base_y']] = pose[0], pose[1]
    data.qpos[world._qpos['base_yaw']], data.qpos[world._qpos['base_z']] = pose[2], height


def _extent(world, route, floor):
    """The middle of everything worth seeing and the distance from which all of it is in a picture. ``floor`` is
    the scene's floor (half its length and width): what stands on it does not move and is not in ``object_poses``."""
    points = list(route) + [(pose[0], pose[1]) for pose in world.object_poses().values()] \
        + [(p['x'], p['y']) for p in world.places] + [(sx * floor[0], sy * floor[1]) for sx in (-1, 1) for sy in (-1, 1)]
    cx = (min(p[0] for p in points) + max(p[0] for p in points)) / 2.0
    cy = (min(p[1] for p in points) + max(p[1] for p in points)) / 2.0
    spread = max(max(abs(p[0] - cx), abs(p[1] - cy)) for p in points)
    return (cx, cy), max(6.0, 1.25 * spread + 2.0)


def render(config, out_dir, say=_say):
    from . import runtime_bridge            # noqa: F401  (puts runtime + spec on sys.path)
    import mujoco
    import numpy as np
    from PIL import Image
    from . import mujoco_build, mujoco_render
    height_px, width_px = (int(v) for v in (config.get('size') or SIZE))
    planned = replay_path.plan(config.get('samples'), float(config.get('seconds') or replay_path.SECONDS),
                               int(config.get('fps') or replay_path.FPS))
    if planned is None:
        raise ValueError('这条运行记录没有足够的位置采样，回放不出路线')
    world = mujoco_build.build(config['model_dir'], config['scene'], config['family'], config.get('pose'), config.get('assets_dir'))
    if world.fixed_base:
        raise ValueError('固定底座的机器人没有路线可以回放')
    mujoco_build.settle(world)
    standing, stand_height = world.data.qpos.copy(), world.base_pose()[3]
    data = mujoco.MjData(world.model)
    size = ((config['scene'].get('floor') or {}).get('size') or [0.0, 0.0])[:2]
    centre, whole = _extent(world, planned['route'], [min(60.0, abs(float(v))) for v in size])
    camera = mujoco.MjvCamera()
    camera.type = mujoco.mjtCamera.mjCAMERA_FREE

    def aim(wish, distance):
        camera.lookat[:] = wish['lookat']
        camera.azimuth, camera.elevation, camera.distance = wish['azimuth'], wish['elevation'], distance

    def open_view(wish):
        """The shortest free line from the camera to the robot's middle, its top and both its sides."""
        shortest = wish['distance']
        side = math.radians(wish['azimuth'] + 90.0)
        for dx, dy, dz in ((0, 0, 0), (0, 0, 0.35), (0, 0, -0.3), (0.45 * math.cos(side), 0.45 * math.sin(side), 0.0),
                           (-0.45 * math.cos(side), -0.45 * math.sin(side), 0.0)):
            aim({**wish, 'lookat': [wish['lookat'][0] + dx, wish['lookat'][1] + dy, wish['lookat'][2] + dz]}, wish['distance'])
            shortest = min(shortest, mujoco_render.clear_distance(world.model, data, camera, wish['distance'], nearest=0.5))
        return shortest

    _place(world, data, standing, planned['poses'][0], stand_height)
    mujoco.mj_forward(world.model, data)
    # The clip begins and ends on the side of the robot from which it is seen best (a cabinet next to a charger).
    start_turn, best = None, -1.0
    for turn in replay_path.START_TURNS:
        first = replay_path.cameras(planned['poses'][:1], centre, whole, stand_height, planned['fps'], turn)[0]
        free_here = open_view(first)
        if free_here > best + 0.05:
            start_turn, best = turn, free_here
        if free_here >= first['distance']:
            break
    cameras = replay_path.cameras(planned['poses'], centre, whole, stand_height, planned['fps'], start_turn)
    # Then every camera's free view, so that a shelf passing between camera and robot moves it smoothly.
    free = []
    for wish in cameras:
        aim(wish, wish['distance'])
        free.append(mujoco_render.clear_distance(world.model, data, camera, wish['distance'], nearest=2.0))
    distances = replay_path.settle_distances([wish['distance'] for wish in cameras], free, [wish['wide'] for wish in cameras],
                                              planned['fps'])

    picture = mujoco_render.Picture(world.model, height_px, width_px)
    eye = mujoco.MjvScene(world.model, 1)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    index, views, offset = [], [], 0
    quality = int(config.get('quality') or QUALITY)
    with open(out_dir / 'frames.bin.part', 'wb') as frames:
        for number, (pose, wish) in enumerate(zip(planned['poses'], cameras)):
            _place(world, data, standing, pose, stand_height)
            mujoco.mj_forward(world.model, data)
            aim(wish, distances[number])
            rgb = picture.render(data, camera)
            mujoco.mjv_updateCamera(world.model, data, camera, eye)
            left, right = eye.camera[0], eye.camera[1]
            views.append([round(float(v), 4) for v in (
                *((np.array(left.pos) + np.array(right.pos)) / 2.0), *left.forward, *left.up)])
            buffer = io.BytesIO()
            Image.fromarray(rgb).save(buffer, 'JPEG', quality=quality)
            block = buffer.getvalue()
            frames.write(block)
            index.append([offset, len(block)])
            offset += len(block)
            if number % REPORT_EVERY == 0:
                say({'done': number, 'total': planned['frames']})
    os.replace(out_dir / 'frames.bin.part', out_dir / 'frames.bin')
    clip = {'version': VERSION, 'frames': index, 'fps': planned['fps'], 'size': [height_px, width_px],
            'speed': planned['speed'], 'run_seconds': planned['run_seconds'], 'renderer': picture.kind,
            'fovy': float(world.model.vis.global_.fovy), 'views': views,
            'robot': [[round(p[0], 3), round(p[1], 3), round(p[3], 2)] for p in planned['poses']],
            'robot_height': round(float(stand_height), 3), 'route': planned['route'],
            'places': [{'name': str(p['name']), 'x': float(p['x']), 'y': float(p['y'])} for p in world.places]}
    part = out_dir / 'clip.json.part'
    part.write_text(json.dumps(clip, ensure_ascii=False), encoding='utf-8')
    os.replace(part, out_dir / 'clip.json')
    return clip


def serve(config_path, out_dir):
    """The child's whole life. Returns the exit code."""
    _die_with_parent()
    try:
        config = json.loads(Path(config_path).read_text(encoding='utf-8'))
        clip = render(config, out_dir)
    except Exception as exc:
        _say({'ok': False, 'error': f'{type(exc).__name__}: {str(exc)[:300]}'})
        return 1
    _say({'ok': True, 'frames': len(clip['frames']), 'renderer': clip['renderer']})
    return 0


def project(view, fovy, aspect, point):
    """Where ``point`` (x, y, z) is in a picture drawn from ``view`` (a row of ``clip.json``'s ``views``):
    ``(u, v)`` with 0…1 across and down, or ``None`` behind the camera. The page's script does the same sum."""
    px, py, pz, fx, fy, fz, ux, uy, uz = view
    rx, ry, rz = fy * uz - fz * uy, fz * ux - fx * uz, fx * uy - fy * ux
    dx, dy, dz = point[0] - px, point[1] - py, point[2] - pz
    depth = dx * fx + dy * fy + dz * fz
    if depth <= 0.05:
        return None
    half = math.tan(math.radians(fovy) / 2.0)
    return (0.5 + (dx * rx + dy * ry + dz * rz) / (depth * half * aspect) / 2.0,
            0.5 - (dx * ux + dy * uy + dz * uz) / (depth * half) / 2.0)

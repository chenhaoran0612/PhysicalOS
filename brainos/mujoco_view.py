"""The live picture of a simulated robot, drawn in a process of its own (issue #96, docs/SIM_REALISM.md).

Why a process: the physically based renderer (``mujoco_render``, Filament) only starts on a process's
main thread on macOS — created on any other thread it never returns (tried 2026-11-29, MuJoCo 4.0.1).
The simulated robot's main thread belongs to the runtime, and before #96 its pictures came from a
background thread with the classic renderer. So the body now keeps a small child:

    python -m brainos.mujoco_tool view CONFIG.json          (packaged: <backend> --nx-mujoco-tool view …)

The child builds the same model from the same configuration (``mujoco.json``), and then, for every
picture: reads the joint positions from its standard input, draws, replaces ``<view_dir>/frame.png`` and
answers one line. It ends when its input closes, so it never outlives the robot.

Protocol (binary in, text out):

* in:  ``<count: uint32 LE>`` then ``count`` float64 LE — the model's ``qpos`` followed by the base's
  ``x, y, yaw, height``;
* out: ``@nx {"ok": true, "renderer": "filament", "note": "", "camera": {…}}`` or
  ``@nx {"ok": false, "error": "…"}``; any other line is the graphics library talking and is ignored.

Turning the picture with the mouse (issue #96, ``sim_camera``): before each picture the child reads
``<view_dir>/camera.json``; with one, the camera stands where it says, and ``camera`` in the answer is where
it stood. The same child also draws an environment nobody is running in (``"still": true`` in the
configuration, a count of 0 on the input): the whole place, as its preview shows it, from wherever it is
turned to (``mujoco_sim.Orbit``).

:class:`Painter` is the body's side of it. When the child cannot be had, the body goes back to drawing in
its own thread with the classic renderer, as before.
"""
import json
import os
import queue
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

MARK = '@nx '
START_TIMEOUT_S = 240          # the child builds the model again and loads every texture
FRAME_TIMEOUT_S = 20
FIRST_FRAME_TIMEOUT_S = 90     # shaders are compiled and every texture uploaded with the first picture
PARENT_CHECK_S = 2.0
VIEW_AZIMUTH = 110.0           # the camera stands to the south, a little east: scenes are built open to the south
VIEW_ELEVATIONS = (-20.0, -34.0, -50.0)        # a lower look than before #96 (-28); steeper when something is in the way


def camera_for(world):
    """The camera that follows the robot, and how far back it would like to be."""
    import mujoco
    camera = mujoco.MjvCamera()
    camera.type = mujoco.mjtCamera.mjCAMERA_FREE
    camera.azimuth, camera.elevation = VIEW_AZIMUTH, VIEW_ELEVATIONS[0]
    reach = 1.2 if world.fixed_base else max(world.stand_height * 2.0, 0.6)
    return camera, max(2.2, 4.0 * reach)


def look_at(world, data, camera, far, base, wish=None):
    """Point the camera at the robot, in front of whatever wall stands between them; or, turned by somebody
    (``wish``, a ``sim_camera`` camera), from where they put it. Returns where it stands, as such a camera."""
    from . import mujoco_render
    camera.lookat[:] = [base[0], base[1], 0.4 if world.fixed_base else base[3]]
    if wish:
        camera.azimuth, camera.elevation, camera.distance = wish['azimuth'], wish['elevation'], far * wish['zoom']
        return dict(wish)
    camera.azimuth = VIEW_AZIMUTH
    best = None
    for elevation in VIEW_ELEVATIONS:           # over the shelf or wall that would hide the robot
        camera.elevation = elevation
        free = mujoco_render.clear_distance(world.model, data, camera, far)
        if best is None or free > best[1]:
            best = (elevation, free)
        if free >= 0.7 * far:
            break
    camera.elevation, camera.distance = best
    return {'azimuth': VIEW_AZIMUTH, 'elevation': best[0], 'zoom': round(best[1] / far, 4)}


def look_at_place(world, data, camera, wish=None):
    """The camera of an environment's preview: the whole place — the robot, the objects, the places — from the
    south and not from behind a wall; or, turned by somebody, from where they put it. Returns where it stands."""
    from . import mujoco_render
    x, y, _yaw, height = world.base_pose()
    points = [(x, y)] + [(pose[0], pose[1]) for pose in world.object_poses().values()] \
        + [(p['x'], p['y']) for p in world.places]
    cx = (min(p[0] for p in points) + max(p[0] for p in points)) / 2.0
    cy = (min(p[1] for p in points) + max(p[1] for p in points)) / 2.0
    spread = max(max(abs(p[0] - cx), abs(p[1] - cy)) for p in points)
    wanted = max(2.5, 1.7 * spread + 1.8)
    camera.lookat[:] = [cx, cy, max(0.3, height)]
    if wish:
        camera.azimuth, camera.elevation, camera.distance = wish['azimuth'], wish['elevation'], wanted * wish['zoom']
        return dict(wish)
    mujoco_render.aim(world.model, data, camera, wanted)
    return {'azimuth': float(camera.azimuth), 'elevation': float(camera.elevation), 'zoom': round(float(camera.distance) / wanted, 4)}


# ------------------------------------------------------------ the child
def _say(message):
    sys.stdout.write(MARK + json.dumps(message, ensure_ascii=False) + '\n')
    sys.stdout.flush()


def _read(stream, size):
    data = b''
    while len(data) < size:
        block = stream.read(size - len(data))
        if not block:
            return None
        data += block
    return data


def _die_with_parent():
    """End this process when the robot's process is gone, even while the main thread is stuck inside the graphics library
    and never gets to read the closed input."""
    parent = os.getppid()

    def watch():
        while os.getppid() == parent:
            time.sleep(PARENT_CHECK_S)
        os._exit(3)
    threading.Thread(target=watch, name='nx-view-parent', daemon=True).start()


def serve(config_path):
    """The child's whole life. Returns the exit code."""
    _die_with_parent()
    from . import runtime_bridge            # noqa: F401  (puts runtime + spec on sys.path)
    import mujoco
    import numpy as np
    from . import mujoco_build, mujoco_render, sim_camera
    from .mujoco_body import FRAME_SIZE, png
    config = json.loads(Path(config_path).read_text(encoding='utf-8'))
    view_dir = Path(config['view_dir'])
    still = config.get('still') is True
    try:
        world = mujoco_build.build(config['model_dir'], config['scene'], config['family'], config.get('pose'), config.get('assets_dir'))
        picture = mujoco_render.Picture(world.model, FRAME_SIZE[0], FRAME_SIZE[1])
        data = mujoco.MjData(world.model)
        camera, far = camera_for(world)
    except Exception as exc:                # the body draws its own pictures then
        _say({'ok': False, 'error': f'{type(exc).__name__}: {str(exc)[:200]}'})
        return 1
    _say({'ok': True, 'ready': True, 'renderer': picture.kind, 'note': picture.note})
    stream, expected = sys.stdin.buffer, world.model.nq + 4
    while True:
        head = _read(stream, 4)
        if head is None:
            return 0                        # the robot is gone
        count = struct.unpack('<I', head)[0]
        body = b'' if still and count == 0 else _read(stream, count * 8) if count == expected else None
        if body is None:
            return 2                        # not the model this child drew: it cannot go on
        values = np.frombuffer(body, dtype='<f8')
        try:
            wish = sim_camera.load(view_dir)
            if still:                       # the environment as it was built, nobody running in it
                used = look_at_place(world, world.data, camera, wish)
                rgb = picture.render(world.data, camera)
            else:
                data.qpos[:] = values[:world.model.nq]
                mujoco.mj_forward(world.model, data)
                used = look_at(world, data, camera, far, values[world.model.nq:], wish)
                rgb = picture.render(data, camera)
            part = view_dir / 'frame.png.part'
            part.write_bytes(png(rgb))
            os.replace(part, view_dir / 'frame.png')
            _say({'ok': True, 'renderer': picture.kind, 'note': picture.note, 'camera': used})
        except Exception as exc:
            _say({'ok': False, 'error': f'{type(exc).__name__}: {str(exc)[:200]}'})


# ------------------------------------------------------------ the body's side
def command(config_path):
    if getattr(sys, 'frozen', False):
        return [sys.executable, '--nx-mujoco-tool', 'view', str(config_path)]
    return [sys.executable, '-m', 'brainos.mujoco_tool', 'view', str(config_path)]


class PainterError(RuntimeError):
    """The child did not draw; the message says why."""


class Painter:
    """Asks the child for pictures. Not thread-safe: the viewer thread owns it."""

    def __init__(self, config_path, env=None, cwd=None):
        self.renderer, self.note = '', ''
        self.camera = None          # where the camera stood for the last picture (a ``sim_camera`` camera)
        self._lines = queue.Queue()
        self._frames = 0
        try:
            self._child = subprocess.Popen(command(config_path), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                           env=env, cwd=cwd)
        except OSError as exc:
            raise PainterError(f'画面进程没有启动：{exc}') from None
        threading.Thread(target=self._pump, name='nx-mujoco-view-out', daemon=True).start()
        self._answer(START_TIMEOUT_S)

    def _pump(self):
        try:
            for raw in self._child.stdout:
                line = raw.decode('utf-8', 'replace')
                if line.startswith(MARK):
                    self._lines.put(line[len(MARK):])
        finally:
            self._lines.put(None)

    def _answer(self, timeout):
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty:
            self.close()
            raise PainterError(f'画面进程 {timeout} 秒没有应答') from None
        if line is None:
            self.close()
            raise PainterError('画面进程退出了')
        try:
            answer = json.loads(line)
        except ValueError:
            answer = None
        if not isinstance(answer, dict) or answer.get('ok') is not True:
            self.close()                    # a child that cannot draw is not kept: the body draws its own pictures from here on
            said = answer.get('error') if isinstance(answer, dict) else ''
            raise PainterError(str(said or '画面进程没有画出来')[:240])
        self.renderer, self.note = str(answer.get('renderer') or ''), str(answer.get('note') or '')
        self.camera = answer.get('camera') if isinstance(answer.get('camera'), dict) else self.camera
        return answer

    def paint_still(self):
        """Have ``frame.png`` drawn of the environment as it was built (a child started with ``still``)."""
        self.paint((), ())

    def paint(self, qpos, base):
        """Have ``frame.png`` drawn for these joint positions and this base pose (x, y, yaw, height)."""
        values = [float(v) for v in qpos] + [float(v) for v in base]
        if self._child is None:
            raise PainterError('画面进程已经关闭')
        try:
            self._child.stdin.write(struct.pack('<I', len(values)) + struct.pack(f'<{len(values)}d', *values))
            self._child.stdin.flush()
        except (OSError, ValueError):
            self.close()
            raise PainterError('画面进程退出了') from None
        self._answer(FRAME_TIMEOUT_S if self._frames else FIRST_FRAME_TIMEOUT_S)
        self._frames += 1

    def close(self):
        child, self._child = getattr(self, '_child', None), None
        if child is None:
            return
        try:
            child.stdin.close()
        except OSError:
            pass
        try:
            child.wait(3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        try:
            child.stdout.close()
        except OSError:
            pass

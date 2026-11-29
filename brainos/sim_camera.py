"""Where a simulation's picture is looked at from, when somebody turned it with the mouse (issue #96).

Every simulation picture is drawn off-screen by a process that follows the robot (or frames the whole
environment) with a camera of its own choosing. The page can turn that camera: the console writes
``<view>/camera.json`` next to the picture, and whoever draws reads it before each picture. No file: the
drawer's own choice, as before.

``{"azimuth": degrees, "elevation": degrees (negative: from above), "zoom": distance as a share of the
drawer's own}``. Only the standard library: the console's backend, the simulated bodies and the drawing
child all use it.
"""
import json
import math
import os
from pathlib import Path

NAME = 'camera.json'
ELEVATION = (-88.0, -3.0)      # from straight above to almost level; never from under the floor
ZOOM = (0.03, 6.0)             # the drawer's own camera may stand this close, in front of a wall: turning goes on from there
MAX_BYTES = 400
FRESH_S = 2.0                  # a camera changed this recently is being turned: pictures come faster


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def clean(value):
    """``{'azimuth', 'elevation', 'zoom'}`` inside the limits, or ``None`` for anything that is not a camera."""
    if not isinstance(value, dict) or not all(_number(value.get(key)) for key in ('azimuth', 'elevation', 'zoom')):
        return None
    return {'azimuth': round((float(value['azimuth']) + 180.0) % 360.0 - 180.0, 2),
            'elevation': round(min(max(float(value['elevation']), ELEVATION[0]), ELEVATION[1]), 2),
            'zoom': round(min(max(float(value['zoom']), ZOOM[0]), ZOOM[1]), 4)}


def turned(now, change):
    """The camera ``now`` after one movement of the mouse: ``change`` = ``{'turn': degrees, 'tilt': degrees,
    'zoom': factor}``, each optional. Raises ``ValueError`` for a change that is not one."""
    now = clean(now)
    if now is None:
        raise ValueError('没有可以转动的视角')
    turn, tilt, zoom = (change.get(key, default) for key, default in (('turn', 0), ('tilt', 0), ('zoom', 1)))
    if not (_number(turn) and _number(tilt) and _number(zoom)) or abs(turn) > 720 or abs(tilt) > 180 or not 0.1 <= zoom <= 10:
        raise ValueError('视角的变化量不对')
    return clean({'azimuth': now['azimuth'] + turn, 'elevation': now['elevation'] + tilt, 'zoom': now['zoom'] * zoom})


def load(view_dir):
    """The camera somebody chose for the pictures in ``view_dir``, or ``None``."""
    path = Path(view_dir) / NAME
    try:
        if path.is_symlink() or path.stat().st_size > MAX_BYTES:
            return None
        return clean(json.loads(path.read_text(encoding='utf-8')))
    except (OSError, ValueError):
        return None


def fresh(view_dir, now):
    """Whether the camera of ``view_dir`` was changed within the last FRESH_S seconds (``now``: ``time.time()``)."""
    try:
        return now - (Path(view_dir) / NAME).stat().st_mtime < FRESH_S
    except OSError:
        return False


def save(view_dir, camera):
    """Keep ``camera`` for the pictures in ``view_dir``; ``None`` gives the choice back to whoever draws."""
    view_dir = Path(view_dir)
    path = view_dir / NAME
    if camera is None:
        try:
            path.unlink()
        except OSError:
            pass
        return
    camera = clean(camera)
    if camera is None:
        raise ValueError('视角不对')
    view_dir.mkdir(parents=True, exist_ok=True)
    part = view_dir / (NAME + '.part')
    part.write_text(json.dumps(camera), encoding='utf-8')
    os.replace(part, path)

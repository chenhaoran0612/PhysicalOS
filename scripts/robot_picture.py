"""Issue #82: a robot's picture from its MuJoCo model, with nothing behind the robot.

    python scripts/robot_picture.py MODEL.xml OUT.png [--root BODY] [--key NAME] [--azimuth DEG] [--elevation DEG]

The pictures in ``web/robot_images/`` show the robot alone: no floor, no sky, no shadow on a floor. A
drawing of a simulation scene has all three, so this tool does not try to paint them out. It asks
MuJoCo which object every sample of the drawing belongs to and keeps the samples of the robot; the
rest becomes transparent. It draws several samples per pixel and averages only the robot's, so an
edge is smooth and carries the robot's colour, never the background's.

What counts as the robot: every geom that is not a plane or a height field and is not fixed to the
world itself; with ``--root BODY`` only the geoms of that body and the bodies below it (for a scene
that also holds props).

Needs ``mujoco`` and ``numpy`` (requirements-build.txt). It writes a PNG; ``web/robot_images/SOURCES.md``
says how that becomes the WebP the console shows.
"""
import argparse
import math
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

SIZE = 360                    # the side of a picture in web/robot_images/
MARGIN = 0.06                 # free space on each side of the robot, as a share of the picture
DRAWING = 2880                # the side of the drawing the picture is cut from
FRAMING = 1.15                # how much farther than "just fits" the camera stands (bounds of meshes are rough)
HIDDEN_GROUP = 5              # a geom group MuJoCo does not draw by default


class PictureError(Exception):
    pass


def cut(rgb, keep, size=SIZE, margin=MARGIN):
    """The picture (``size``×``size``×4, uint8) of a drawing ``rgb`` (H×W×3) whose robot samples are ``keep`` (H×W)."""
    rows, columns = np.nonzero(keep)
    if not len(rows):
        raise PictureError('画面里没有机器人：没有可以留下的部分')
    top, left = int(rows.min()), int(columns.min())
    height, width = int(rows.max()) - top + 1, int(columns.max()) - left + 1
    samples = max(1, math.ceil(max(height, width) / (1.0 - 2.0 * margin) / size))    # per pixel, along one side
    side = samples * size
    colour = np.zeros((side, side, 3), dtype=np.float64)
    cover = np.zeros((side, side), dtype=np.float64)
    y, x = (side - height) // 2, (side - width) // 2
    box = keep[top:top + height, left:left + width]
    cover[y:y + height, x:x + width] = box
    colour[y:y + height, x:x + width] = rgb[top:top + height, left:left + width] * box[:, :, None]
    cover = cover.reshape(size, samples, size, samples).sum(axis=(1, 3))
    colour = colour.reshape(size, samples, size, samples, 3).sum(axis=(1, 3)) / np.maximum(cover, 1.0)[:, :, None]
    alpha = np.rint(255.0 * cover / (samples * samples))
    return np.dstack([np.rint(colour), alpha]).astype(np.uint8)


def png(rgba):
    """An H×W×4 uint8 array as PNG bytes."""
    height, width = rgba.shape[:2]

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    rows = b''.join(b'\x00' + row.tobytes() for row in np.ascontiguousarray(rgba))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows, 9)) + chunk(b'IEND', b''))


def robot_geoms(mujoco, model, root=None):
    """The ids of the geoms that are the robot."""
    if root is None:
        bodies = set(range(1, model.nbody))
    else:
        top = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, root)
        if top < 0:
            raise PictureError(f'模型里没有叫 {root} 的 body')
        bodies = {top}
        for body in range(top + 1, model.nbody):          # a body's parent always has a smaller id
            if int(model.body_parentid[body]) in bodies:
                bodies.add(body)
    ground = (int(mujoco.mjtGeom.mjGEOM_PLANE), int(mujoco.mjtGeom.mjGEOM_HFIELD))
    geoms = [g for g in range(model.ngeom) if int(model.geom_bodyid[g]) in bodies and int(model.geom_type[g]) not in ground]
    if not geoms:
        raise PictureError('模型里没有属于机器人的几何体')
    return geoms


def draw(model_path, root=None, key=None, azimuth=135.0, elevation=-20.0, side=DRAWING):
    """``(rgb, keep)``: the robot of a model drawn alone, and which samples are the robot's."""
    import mujoco
    model = mujoco.MjModel.from_xml_path(str(model_path))
    data = mujoco.MjData(model)
    if key is not None:
        key_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_KEY, key)
        if key_id < 0:
            raise PictureError(f'模型里没有叫 {key} 的姿态（keyframe）')
        mujoco.mj_resetDataKeyframe(model, data, key_id)
    mujoco.mj_forward(model, data)
    geoms = robot_geoms(mujoco, model, root)
    others = np.setdiff1d(np.arange(model.ngeom), geoms)
    model.geom_group[others] = HIDDEN_GROUP               # not drawn: no floor to throw a shadow on or to mirror the robot
    model.vis.global_.offwidth = model.vis.global_.offheight = side
    model.vis.quality.offsamples = 0                      # no blending by the engine: a sample is the robot's or it is not
    low = np.min(data.geom_xpos[geoms] - model.geom_rbound[geoms, None], axis=0)
    high = np.max(data.geom_xpos[geoms] + model.geom_rbound[geoms, None], axis=0)
    camera = mujoco.MjvCamera()
    camera.type = mujoco.mjtCamera.mjCAMERA_FREE
    camera.lookat[:] = (low + high) / 2.0
    camera.azimuth, camera.elevation = azimuth, elevation
    camera.distance = FRAMING * float(np.linalg.norm(high - low)) / 2.0 / math.sin(math.radians(model.vis.global_.fovy) / 2.0)
    model.vis.map.znear = min(float(model.vis.map.znear), 0.01)
    renderer = mujoco.Renderer(model, side, side)
    try:
        renderer.update_scene(data, camera)
        rgb = renderer.render().copy()
        renderer.enable_segmentation_rendering()
        renderer.update_scene(data, camera)
        objects = renderer.render()
    finally:
        renderer.close()
    keep = (objects[:, :, 1] == int(mujoco.mjtObj.mjOBJ_GEOM)) & np.isin(objects[:, :, 0], geoms)
    return rgb, keep


def main(argv=None):
    parser = argparse.ArgumentParser(description='A robot picture without a background, from a MuJoCo model.')
    parser.add_argument('model')
    parser.add_argument('out')
    parser.add_argument('--root', help='only this body and the bodies below it are the robot')
    parser.add_argument('--key', help='the keyframe the robot stands in')
    parser.add_argument('--azimuth', type=float, default=135.0)
    parser.add_argument('--elevation', type=float, default=-20.0)
    parser.add_argument('--size', type=int, default=SIZE)
    args = parser.parse_args(argv)
    try:
        rgb, keep = draw(args.model, args.root, args.key, args.azimuth, args.elevation)
        picture = cut(rgb, keep, args.size)
    except PictureError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    Path(args.out).write_bytes(png(picture))
    return 0


if __name__ == '__main__':
    sys.exit(main())

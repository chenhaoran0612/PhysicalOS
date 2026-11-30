"""Robot models as people publish them, made loadable (issue #98, docs/LIBRARY_PARSE_COMPAT.md).

``mujoco_model.prepare`` turned a URDF and its meshes into files MuJoCo reads, and 8 of the 115 model
archives of the public library still did not build. Each reason is a habit of published models, not a
broken model, and is repaired here while the model is prepared, with a line in its warnings:

* a mesh with more triangles than MuJoCo takes (200 000) is thinned (:func:`thin_stl`);
* an OBJ whose normals MuJoCo refuses is written with its points and faces only (:func:`plain_obj`);
* a joint that names a link the file does not have, or no link, is left out;
* ``<axis/>`` without a direction, or a direction of zero, is left out (the default applies);
* a floating or planar joint becomes a fixed one (the simulation moves the base itself);
* a box, cylinder or sphere with a size of zero is left out;
* a link whose mesh files are all missing gets simple shapes drawn from where its joints are, so the robot
  can be seen at all (:func:`stand_in`, the same shapes ``scripts/robot_models.py`` draws for the CS1).

Standard library only, like ``mujoco_model``: the input is untrusted and nothing here loads MuJoCo.
"""
import io
import math
import struct
import sys
import time
from array import array
from xml.etree import ElementTree as ET

MUJOCO_STL_FACES = 200_000          # MuJoCo's own limit for one STL
THIN_TARGET = 150_000
THIN_ROUNDS = 6
THIN_SECONDS = 30.0                 # one mesh; a model whose meshes cannot be thinned in time goes without them
MAX_THINNED = 6                     # meshes of one model that are thinned; more than that many oversized ones are left out
MAX_OBJ_BYTES = 256 * 1024 * 1024
MAX_OBJ_LINE = 4096
STAND_IN_RADIUS = 0.022
STAND_IN_PAD = 0.045


# ---------------------------------------------------------------- meshes
def _corner_floats(data, faces):
    """The nine corner coordinates of every triangle of a binary STL, as one compact array of floats."""
    floats = array('f')
    floats.frombytes(b''.join(data[start + 12:start + 48] for start in range(84, 84 + 50 * faces, 50)))
    if sys.byteorder != 'little':
        floats.byteswap()
    return floats


def thin_stl(data, limit=MUJOCO_STL_FACES, target=THIN_TARGET, seconds=THIN_SECONDS):
    """A binary STL with at most ``limit`` triangles: ``(data, triangles before)`` (``before`` is ``0`` when
    nothing was changed), or ``(None, 0)`` when it cannot be thinned within ``seconds``.

    Points that fall into one cell of a grid become one point and triangles that collapse are dropped; the grid
    is made coarser until few enough are left. The shape stays, small detail goes. The work is bounded: the
    file is untrusted, and a cloud of unrelated triangles (no surface to keep) is given up."""
    faces = struct.unpack_from('<I', data, 80)[0]
    if faces <= limit:
        return data, 0
    deadline = time.monotonic() + seconds
    points = _corner_floats(data, faces)
    low = [min(points[axis::3]) for axis in range(3)]
    high = [max(points[axis::3]) for axis in range(3)]
    if not all(math.isfinite(v) for v in (*low, *high)) or any(v != v for v in points):
        return None, 0
    spans = [max(high[axis] - low[axis], 1e-9) for axis in range(3)]
    area = 2 * (spans[0] * spans[1] + spans[1] * spans[2] + spans[0] * spans[2])
    cell = math.sqrt(area / target) / 1.5                      # about `target` cells on the surface of the box around it
    x0, y0, z0 = low
    for _round in range(THIN_ROUNDS):
        cells, kept = {}, set()
        number = cells.setdefault
        for index in range(0, len(points), 9):
            if not index % 900_000 and time.monotonic() > deadline:
                return None, 0
            a = number((int((points[index] - x0) / cell), int((points[index + 1] - y0) / cell), int((points[index + 2] - z0) / cell)), index)
            b = number((int((points[index + 3] - x0) / cell), int((points[index + 4] - y0) / cell), int((points[index + 5] - z0) / cell)), index + 3)
            c = number((int((points[index + 6] - x0) / cell), int((points[index + 7] - y0) / cell), int((points[index + 8] - z0) / cell)), index + 6)
            if a != b and b != c and a != c:
                kept.add((a, b, c) if a < b and a < c else (b, c, a) if b < c else (c, a, b))     # the same turn of the same three points: once
        if len(kept) <= limit:
            if not kept:
                return None, 0
            out = [b'thinned for simulation'.ljust(80, b' '), struct.pack('<I', len(kept))]
            out.extend(struct.pack('<12fH', 0.0, 0.0, 0.0, *points[a:a + 3], *points[b:b + 3], *points[c:c + 3], 0) for a, b, c in sorted(kept))
            return b''.join(out), faces
        cell *= max(1.35, math.sqrt(len(kept) / target))       # as much coarser as it was too many
    return None, 0


def plain_obj(data):
    """An OBJ with its points and faces only (no normals, texture coordinates, materials or groups), or
    ``None`` when it has none or is not written as one. MuJoCo computes normals itself and refuses a file
    whose own do not add up. Read a line at a time: the file is untrusted."""
    if len(data) > MAX_OBJ_BYTES:
        return None
    out, points, faces = [], 0, 0
    for line in io.BytesIO(data):
        if len(line) > MAX_OBJ_LINE:
            return None
        parts = line.split()
        if not parts:
            continue
        if parts[0] == b'v':
            if len(parts) < 4:
                return None                                     # leaving a point out would move every later face onto other points
            out.append(b'v ' + b' '.join(parts[1:4]))
            points += 1
        elif parts[0] == b'f' and len(parts) >= 4:
            corners = [part.split(b'/', 1)[0] for part in parts[1:]]
            if all(corner.lstrip(b'-').isdigit() for corner in corners):
                out.append(b'f ' + b' '.join(corners))
                faces += 1
    return b'\n'.join(out) + b'\n' if points >= 3 and faces else None


# ---------------------------------------------------------------- URDF
def _numbers(text, count=None):
    try:
        values = [float(v) for v in (text or '').split()]
    except ValueError:
        return None
    if not all(math.isfinite(v) for v in values) or (count is not None and len(values) != count):
        return None
    return values


def _no_size(geometry):
    """Whether a URDF ``<geometry>`` holds a box, cylinder or sphere MuJoCo refuses for its size."""
    box, cylinder, sphere = geometry.find('box'), geometry.find('cylinder'), geometry.find('sphere')
    if box is not None:
        size = _numbers(box.get('size'), 3)
        return size is None or min(size) <= 0
    if cylinder is not None:
        radius, length = _numbers(cylinder.get('radius'), 1), _numbers(cylinder.get('length'), 1)
        return radius is None or length is None or radius[0] <= 0 or length[0] <= 0
    if sphere is not None:
        radius = _numbers(sphere.get('radius'), 1)
        return radius is None or radius[0] <= 0
    return False


def repair_urdf(root, warnings):
    """Take out of the URDF ``root`` what MuJoCo's reader refuses the whole file for (see the module's
    docstring); every kind of repair adds one line to ``warnings``."""
    links = {link.get('name') for link in root.findall('link') if link.get('name')}
    loose, axes, floating, sizes = [], 0, [], 0
    for joint in list(root.findall('joint')):
        ends = [joint.find(tag).get('link') if joint.find(tag) is not None else None for tag in ('parent', 'child')]
        if any(end not in links for end in ends):
            root.remove(joint)
            loose.append(joint.get('name') or '')
            continue
        for axis in joint.findall('axis'):
            direction = _numbers(axis.get('xyz'), 3)
            if direction is None or not any(direction):
                joint.remove(axis)
                axes += joint.get('type') in ('revolute', 'continuous', 'prismatic')
        if joint.get('type') in ('floating', 'planar'):
            floating.append(joint.get('name') or '')
            joint.set('type', 'fixed')
    for link in root.findall('link'):
        for shape in list(link):
            geometry = shape.find('geometry') if shape.tag in ('visual', 'collision') else None
            if geometry is not None and _no_size(geometry):
                link.remove(shape)
                sizes += 1
    if loose:
        warnings.append(f'有 {len(loose)} 个关节连到模型里没有的连杆（例如 {"、".join(n[:60] for n in loose[:3])}），已去掉')
    if axes:
        warnings.append(f'有 {axes} 个活动关节没有写转轴方向，按默认方向（x 轴）仿真')
    if floating:
        warnings.append(f'自由或平面关节（{"、".join(n[:60] for n in floating[:3])}）改成了固定：机身由仿真自己移动')
    if sizes:
        warnings.append(f'有 {sizes} 个大小为 0 的基本形状，已去掉')


def _shape(parent, tag, geometry, attrs, xyz=(0, 0, 0), rpy=(0, 0, 0)):
    holder = ET.SubElement(parent, tag)
    ET.SubElement(holder, 'origin', {'xyz': ' '.join(f'{v:.5f}' for v in xyz), 'rpy': ' '.join(f'{v:.5f}' for v in rpy)})
    ET.SubElement(ET.SubElement(holder, 'geometry'), geometry, attrs)


def stand_in(root, lost):
    """Give each link of ``lost`` (``{link name: the kinds of shape it lost, 'visual' / 'collision'}``) that has
    no shape left simple ones, drawn from where its joints are. A link only gets the kinds it lost: one that
    never had a collision shape does not start to collide. Returns how many links got them."""
    offsets = {}
    for joint in root.findall('joint'):
        parent, origin = joint.find('parent'), joint.find('origin')
        if parent is not None:
            offsets.setdefault(parent.get('link'), []).append((_numbers(origin.get('xyz'), 3) if origin is not None else None)
                                                              or [0.0, 0.0, 0.0])
    drawn = 0
    for link in root.findall('link'):
        if link.get('name') not in lost or link.find('visual') is not None or link.find('collision') is not None:
            continue
        ends = [o for o in offsets.get(link.get('name'), []) if math.sqrt(sum(v * v for v in o)) > 0.02]
        drawn += 1
        for tag in sorted(lost[link.get('name')], reverse=True):
            if len(ends) >= 3:
                low = [min(o[i] for o in ends) - STAND_IN_PAD for i in range(3)]
                high = [max(o[i] for o in ends) + STAND_IN_PAD for i in range(3)]
                size = [max(high[i] - low[i], 2 * STAND_IN_PAD) for i in range(3)]
                _shape(link, tag, 'box', {'size': ' '.join(f'{v:.5f}' for v in size)}, [(low[i] + high[i]) / 2 for i in range(3)])
            elif ends:
                for end in ends:
                    length = math.sqrt(sum(v * v for v in end))
                    pitch, yaw = math.acos(max(-1.0, min(1.0, end[2] / length))), math.atan2(end[1], end[0])
                    _shape(link, tag, 'cylinder', {'radius': f'{STAND_IN_RADIUS:.5f}', 'length': f'{length:.5f}'},
                           [v / 2 for v in end], (0.0, pitch, yaw))
            else:
                _shape(link, tag, 'sphere', {'radius': f'{STAND_IN_RADIUS * 1.2:.5f}'})
    return drawn

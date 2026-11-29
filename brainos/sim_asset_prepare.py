"""Turn fetched assets into what MuJoCo reads (issue #96, docs/SIM_REALISM.md).

``sim_assets`` downloads Poly Haven's own files: a glTF model with JPEG maps, three JPEG maps of a surface,
a Radiance ``.hdr`` panorama. MuJoCo reads OBJ meshes and PNG textures. This module converts, once per
asset, from ``<root>/src/<kind>/<id>/`` into ``<root>/ready/<kind>/<id>/``:

* a prop: one OBJ per material (``part<N>.obj``, z up, standing on z = 0, centred on its footprint), its
  maps as PNG, ``hull.f32`` (points for one collision shape around the whole thing) and ``asset.json``;
* a surface: ``diff.png``, ``nor.png``, ``arm.png`` and ``asset.json`` with the size of one tile;
* a sky: the six faces of a cube (``right.png`` …) tone-mapped for the background and the ambient light,
  and ``asset.json`` with where the brightest point (the sun, or the strongest lamp) is and how much it
  stands out.

It parses files that came from the network, so it runs only in the simulation's own processes (the
checking tool, the simulated robot), never in the console's backend. It needs numpy and Pillow.

The glTF reader handles what the catalogue lets through: one ``.gltf`` with external ``.bin`` buffers,
triangle lists, node transforms, the metallic-roughness material. No Draco, no sparse accessors, no
skins or animations (a file with those is refused and the prop falls back to a plain box).
"""
import json
import math
import os
import shutil
import struct
from pathlib import Path

import numpy as np

from . import sim_assets

MAX_MAP = 1024                      # pixels on the longer side of a map as MuJoCo gets it
SKY_FACE = 1024
HULL_POINTS = 3000
MAX_VERTICES = 400000
MAX_NODE_VISITS = 20000            # a file whose nodes share children could otherwise be walked for hours
MAX_SKY = (4096, 2048)             # width, height of a panorama that is read (the catalogue's are 2048 × 1024)
MAX_PIXELS = 4096 * 4096           # of one map (the catalogue's are 1024 × 1024)
FACES = ('right', 'left', 'up', 'down', 'front', 'back')
COMPONENT = {5120: 'i1', 5121: 'u1', 5122: '<i2', 5123: '<u2', 5125: '<u4', 5126: '<f4'}
WIDTH = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


class PrepareError(ValueError):
    """The asset's files cannot be turned into a MuJoCo asset."""


# ------------------------------------------------------------ pictures
def _image():
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    return Image


def _to_png(source, target, limit=MAX_MAP):
    Image = _image()
    kinds = ('PNG',) if str(source).lower().endswith('.png') else ('JPEG',)      # by its name, never whatever the bytes claim to be
    with Image.open(source, formats=kinds) as picture:
        if picture.width * picture.height > MAX_PIXELS:
            raise PrepareError('贴图太大')
        picture = picture.convert('RGB')
        if max(picture.size) > limit:
            scale = limit / max(picture.size)
            picture = picture.resize((max(1, round(picture.width * scale)), max(1, round(picture.height * scale))))
        picture.save(target, format='PNG', compress_level=3)


# ------------------------------------------------------------ glTF
def _inside(folder, uri):
    if not isinstance(uri, str) or uri.startswith('data:') or '://' in uri:
        raise PrepareError('这个模型引用了文件以外的数据')
    path = (folder / uri).resolve()
    if folder.resolve() not in path.parents or not path.is_file() or path.is_symlink():
        raise PrepareError('这个模型引用的文件不在它自己的文件夹里')
    return path


def _accessor(gltf, buffers, index):
    accessor = gltf['accessors'][index]
    if 'sparse' in accessor:
        raise PrepareError('不支持稀疏存储的模型数据')
    kind, width, count = COMPONENT[accessor['componentType']], WIDTH[accessor['type']], int(accessor['count'])
    if not 0 < count <= MAX_VERTICES * 6:
        raise PrepareError('模型数据的数量不合理')
    view = gltf['bufferViews'][accessor['bufferView']]
    data = buffers[view['buffer']]
    start = int(view.get('byteOffset', 0)) + int(accessor.get('byteOffset', 0))
    item = np.dtype(kind).itemsize * width
    stride = int(view.get('byteStride') or item)
    if stride < item or start < 0 or start + stride * (count - 1) + item > len(data):
        raise PrepareError('模型数据超出了它的文件')
    if stride == item:
        out = np.frombuffer(data, dtype=kind, count=count * width, offset=start).reshape(count, width)
    else:
        raw = np.lib.stride_tricks.as_strided(np.frombuffer(data, dtype='u1', offset=start), shape=(count, item), strides=(stride, 1))
        out = np.ascontiguousarray(raw).view(kind).reshape(count, width)
    if accessor.get('normalized') and kind != '<f4':
        out = out.astype(np.float32) / float(np.iinfo(np.dtype(kind)).max)
    return out


def _node_matrix(node):
    if 'matrix' in node:
        return np.array(node['matrix'], dtype=np.float64).reshape(4, 4).T
    matrix = np.eye(4)
    if 'scale' in node:
        matrix = np.diag(list(node['scale']) + [1.0]) @ matrix
    if 'rotation' in node:
        x, y, z, w = node['rotation']
        turn = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w), 0],
                         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w), 0],
                         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y), 0], [0, 0, 0, 1]])
        matrix = turn @ matrix
    if 'translation' in node:
        move = np.eye(4)
        move[:3, 3] = node['translation']
        matrix = move @ matrix
    return matrix


def read_gltf(path):
    """``[{'material': index or None, 'v', 'n', 'uv', 'f'}]`` of a glTF file, in the file's own frame (y up),
    one entry per material, node transforms applied."""
    path = Path(path)
    folder = path.parent
    try:
        gltf = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise PrepareError('模型文件不是合法的 glTF') from None
    if gltf.get('extensionsRequired'):
        raise PrepareError('这个模型需要这里不支持的扩展：' + '、'.join(str(e)[:40] for e in gltf['extensionsRequired'][:3]))
    try:
        buffers = [_inside(folder, b.get('uri')).read_bytes() for b in gltf.get('buffers', [])]
        nodes = gltf.get('nodes', [])
        scene = gltf.get('scenes', [{}])[gltf.get('scene', 0)]
        merged, total = {}, 0
        stack = [(index, np.eye(4), 0) for index in scene.get('nodes', range(len(nodes)))]
        visits = 0
        while stack:
            index, parent, depth = stack.pop()
            visits += 1
            if depth > 64 or visits > MAX_NODE_VISITS:
                raise PrepareError('模型的层次太深或节点太多')
            node = nodes[index]
            matrix = parent @ _node_matrix(node)
            stack.extend((child, matrix, depth + 1) for child in node.get('children', []))
            if 'mesh' not in node:
                continue
            for primitive in gltf['meshes'][node['mesh']].get('primitives', []):
                if primitive.get('mode', 4) != 4 or 'POSITION' not in primitive.get('attributes', {}):
                    continue
                attributes = primitive['attributes']
                v = _accessor(gltf, buffers, attributes['POSITION']).astype(np.float64)
                f = (_accessor(gltf, buffers, primitive['indices']).astype(np.int64).reshape(-1, 3) if 'indices' in primitive
                     else np.arange(len(v) - len(v) % 3, dtype=np.int64).reshape(-1, 3))
                if len(f) == 0 or f.max() >= len(v) or f.min() < 0:
                    continue
                n = _accessor(gltf, buffers, attributes['NORMAL']).astype(np.float64) if 'NORMAL' in attributes else None
                uv = _accessor(gltf, buffers, attributes['TEXCOORD_0']).astype(np.float64) if 'TEXCOORD_0' in attributes else np.zeros((len(v), 2))
                v = v @ matrix[:3, :3].T + matrix[:3, 3]
                if n is None or len(n) != len(v):
                    n = np.zeros_like(v)
                    face_n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
                    for corner in range(3):
                        np.add.at(n, f[:, corner], face_n)
                else:
                    n = n @ np.linalg.inv(matrix[:3, :3])
                n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
                if np.linalg.det(matrix[:3, :3]) < 0:
                    f = f[:, ::-1]
                total += len(v)
                if total > MAX_VERTICES:
                    raise PrepareError('这个模型的顶点太多')
                merged.setdefault(primitive.get('material'), []).append((v, n, uv[:, :2], f))
    except PrepareError:
        raise
    except (KeyError, IndexError, TypeError, ValueError, OSError) as exc:
        raise PrepareError(f'模型文件读不出来（{type(exc).__name__}）') from None
    parts = []
    for material, pieces in merged.items():
        offset, vs, ns, uvs, fs = 0, [], [], [], []
        for v, n, uv, f in pieces:
            vs.append(v), ns.append(n), uvs.append(uv), fs.append(f + offset)
            offset += len(v)
        parts.append({'material': material, 'v': np.concatenate(vs), 'n': np.concatenate(ns), 'uv': np.concatenate(uvs), 'f': np.concatenate(fs)})
    if not parts:
        raise PrepareError('这个模型里没有三角形')
    return gltf, parts


def _write_obj(path, v, n, uv, f):
    lines = ['v %.6f %.6f %.6f' % tuple(row) for row in v]
    lines += ['vt %.6f %.6f' % tuple(row) for row in uv]
    lines += ['vn %.5f %.5f %.5f' % tuple(row) for row in n]
    lines += ['f %d/%d/%d %d/%d/%d %d/%d/%d' % (a, a, a, b, b, b, c, c, c) for a, b, c in (f + 1)]
    Path(path).write_text('\n'.join(lines) + '\n', encoding='ascii')


def _z_up(points):
    return np.stack([points[:, 0], -points[:, 2], points[:, 1]], axis=1)


def prepare_prop(source, target, entry=None):
    gltf_path = next((p for p in sorted(Path(source).iterdir()) if p.suffix == '.gltf'), None)
    if gltf_path is None:
        raise PrepareError('没有找到模型文件')
    gltf, parts = read_gltf(gltf_path)
    for part in parts:
        part['v'], part['n'] = _z_up(part['v']), _z_up(part['n'])
    everything = np.concatenate([p['v'] for p in parts])
    size = everything.max(axis=0) - everything.min(axis=0)
    if not np.isfinite(size).all() or size.max() <= 0:
        raise PrepareError('这个模型的大小不合理')
    # The catalogue's size is what an environment was planned with. A few files are in other units (one was ten times
    # too large) or lie a quarter turn from it (length and width swapped): the model is brought to the catalogue's size
    # and footing, so a shelf planned as 1.1 × 0.5 m along a wall is that.
    listed = np.array((entry or {}).get('size') or size, dtype=float)
    scale = float(np.sort(listed)[-1] / np.sort(size)[-1])
    if abs(scale - 1.0) > 0.12:
        for part in parts:
            part['v'] = part['v'] * scale
        everything, size = everything * scale, size * scale
    else:
        scale = 1.0
    turned = (abs(listed[0] - listed[1]) > 0.15 * max(listed[0], listed[1])
              and abs(size[0] - listed[1]) + abs(size[1] - listed[0]) < 0.5 * (abs(size[0] - listed[0]) + abs(size[1] - listed[1])))
    if turned:
        quarter = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
        for part in parts:
            part['v'], part['n'] = part['v'] @ quarter.T, part['n'] @ quarter.T
        everything = everything @ quarter.T
    low, high = everything.min(axis=0), everything.max(axis=0)
    shift = np.array([(low[0] + high[0]) / 2.0, (low[1] + high[1]) / 2.0, low[2]])
    size = high - low
    if size.max() > 100 or size.max() < 0.005:
        raise PrepareError('这个模型的大小不合理')
    images, textures, materials = gltf.get('images', []), gltf.get('textures', []), gltf.get('materials', [])
    written = {}

    def picture(reference):
        try:
            uri = images[textures[reference['index']]['source']]['uri']
        except (KeyError, IndexError, TypeError):
            return None
        if uri not in written:
            name = f'map{len(written)}.png'
            _to_png(_inside(gltf_path.parent, uri), Path(target) / name)
            written[uri] = name
        return written[uri]

    made = []
    for index, part in enumerate(parts):
        material = materials[part['material']] if isinstance(part['material'], int) and part['material'] < len(materials) else {}
        pbr = material.get('pbrMetallicRoughness', {})
        uv = part['uv'].copy()
        uv[:, 1] = 1.0 - uv[:, 1]                   # glTF counts v from the top of the picture, OBJ from the bottom
        _write_obj(Path(target) / f'part{index}.obj', part['v'] - shift, part['n'], uv, part['f'])
        colour = [float(c) for c in (pbr.get('baseColorFactor') or [0.8, 0.8, 0.8, 1.0])][:4]
        row = {'obj': f'part{index}.obj', 'faces': int(len(part['f'])), 'rgba': colour[:3] + [1.0],
                 'metallic': float(pbr.get('metallicFactor', 1.0)), 'roughness': float(pbr.get('roughnessFactor', 1.0))}
        for role, reference in (('diff', pbr.get('baseColorTexture')), ('arm', pbr.get('metallicRoughnessTexture')),
                                ('nor', material.get('normalTexture'))):
            name = picture(reference) if reference else None
            if name:
                row[role] = name
        made.append(row)
    points = everything - shift
    if len(points) > HULL_POINTS:                   # the extremes along many directions, then an even sample: the hull barely changes
        rng = np.random.default_rng(7)
        directions = rng.normal(size=(600, 3))
        keep = set(np.argmax(points @ directions.T, axis=0).tolist())
        keep.update(range(0, len(points), max(1, len(points) // (HULL_POINTS - len(keep)))))
        points = points[sorted(keep)]
    (Path(target) / 'hull.f32').write_bytes(points.astype('<f4').tobytes())
    return {'parts': made, 'size': [round(float(v), 4) for v in size], 'hull_points': int(len(points)),
            'rescaled': round(scale, 4), 'turned': bool(turned)}


def prepare_surface(source, target, entry=None):
    for role in ('diff', 'nor', 'arm'):
        _to_png(Path(source) / f'{role}.jpg', Path(target) / f'{role}.png')
    return {}


# ------------------------------------------------------------ skies
def read_hdr(path):
    """A Radiance ``.hdr`` picture (RGBE, run-length encoded or flat) as float32 ``H × W × 3``."""
    data = Path(path).read_bytes()
    if not data.startswith(b'#?'):
        raise PrepareError('天空文件不是 Radiance HDR')
    try:
        end = data.index(b'\n\n')
        line_end = data.index(b'\n', end + 2)
        parts = data[end + 2:line_end].split()
        if len(parts) != 4 or parts[0] != b'-Y' or parts[2] != b'+X':
            raise PrepareError('这种朝向的 HDR 不支持')
        height, width = int(parts[1]), int(parts[3])
        if not (0 < width <= MAX_SKY[0] and 0 < height <= MAX_SKY[1]):
            raise PrepareError('天空图片的大小不合理')
        pos = line_end + 1
        if not (8 <= width < 32768 and data[pos] == 2 and data[pos + 1] == 2):
            flat = np.frombuffer(data, dtype=np.uint8, count=height * width * 4, offset=pos).reshape(height, width, 4)
        else:
            flat = np.zeros((height, width, 4), dtype=np.uint8)
            for y in range(height):
                if data[pos] != 2 or data[pos + 1] != 2 or (data[pos + 2] << 8 | data[pos + 3]) != width:
                    raise PrepareError('天空文件的一行读不出来')
                pos += 4
                for channel in range(4):
                    x = 0
                    while x < width:
                        count = data[pos]
                        pos += 1
                        if count > 128:
                            count -= 128
                            if x + count > width:
                                raise PrepareError('天空文件的一行读不出来')
                            flat[y, x:x + count, channel] = data[pos]
                            pos += 1
                        else:
                            if count == 0 or x + count > width:
                                raise PrepareError('天空文件的一行读不出来')
                            flat[y, x:x + count, channel] = np.frombuffer(data, np.uint8, count, pos)
                            pos += count
                        x += count
    except (ValueError, IndexError, struct.error):
        raise PrepareError('天空文件读不出来') from None
    scale = np.ldexp(np.float32(1.0), flat[..., 3].astype(np.int32) - 136).astype(np.float32)
    scale[flat[..., 3] == 0] = 0.0
    return flat[..., :3].astype(np.float32) * scale[..., None]


def _sample(equi, directions):
    """Bilinear lookup of world directions (z up, x forward) in an equirectangular picture."""
    height, width, _ = equi.shape
    lon = np.arctan2(directions[..., 1], directions[..., 0])
    lat = np.arcsin(np.clip(directions[..., 2], -1.0, 1.0))
    u = (0.5 - lon / (2 * math.pi)) % 1.0 * width - 0.5
    v = np.clip((0.5 - lat / math.pi) * height - 0.5, 0, height - 1)
    u0, v0 = np.floor(u).astype(int), np.floor(v).astype(int)
    fu, fv = (u - u0)[..., None], (v - v0)[..., None]
    u1, v1 = (u0 + 1) % width, np.minimum(v0 + 1, height - 1)
    u0 %= width
    return (equi[v0, u0] * (1 - fu) + equi[v0, u1] * fu) * (1 - fv) + (equi[v1, u0] * (1 - fu) + equi[v1, u1] * fu) * fv


def _tonemap(linear, exposure):
    x = linear * exposure
    x = x * (2.51 * x + 0.03) / (x * (2.43 * x + 0.59) + 0.14)
    return (np.clip(x, 0.0, 1.0) ** (1 / 2.2) * 255.0 + 0.5).astype(np.uint8)


def prepare_sky(source, target, entry=None):
    Image = _image()
    hdr = read_hdr(Path(source) / 'sky.hdr')
    height, width, _ = hdr.shape
    luminance = hdr @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    upper = luminance[: max(1, height // 2)]
    y, x = np.unravel_index(int(np.argmax(upper)), upper.shape)
    lon, lat = (0.5 - (x + 0.5) / width) * 2 * math.pi, (0.5 - (y + 0.5) / height) * math.pi
    lat = max(lat, math.radians(12))                # a light on the horizon would throw shadows across the whole floor
    sun = [math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)]
    median = max(1e-6, float(np.median(upper)))
    peak = float(upper.max())
    patch = hdr[max(0, y - 2):y + 3, max(0, x - 2):x + 3].reshape(-1, 3).mean(axis=0)
    tint = (patch / max(1e-6, float(patch.max()))).tolist()
    exposure = 0.18 / median
    a = (np.arange(SKY_FACE) + 0.5) / SKY_FACE * 2 - 1
    s, t = np.meshgrid(a, a)                        # s to the right, t downwards on the face's picture
    one = np.ones_like(s)
    # MuJoCo's cube faces are OpenGL's (y up); this world is z up: gl(x, y, z) = world(x, z, -y).
    faces = {'right': (one, -t, -s), 'left': (-one, -t, s), 'up': (s, one, t), 'down': (s, -one, -t),
             'front': (s, -t, one), 'back': (-s, -t, -one)}
    for face in FACES:
        gx, gy, gz = faces[face]
        directions = np.stack([gx, -gz, gy], axis=-1)
        directions /= np.linalg.norm(directions, axis=-1, keepdims=True)
        Image.fromarray(_tonemap(_sample(hdr, directions), exposure)).save(Path(target) / f'{face}.png', format='PNG', compress_level=3)
    # How much the brightest point stands out: a clear sun is thousands of times the sky around it, an overcast sky
    # or a room with windows a few times.
    contrast = peak / median
    return {'sun': [round(v, 4) for v in sun], 'sun_tint': [round(max(0.3, float(v)), 3) for v in tint],
            'sun_strength': round(min(1.0, max(0.0, (math.log10(max(contrast, 1.0)) - 0.7) / 2.3)), 3)}


# ------------------------------------------------------------ one asset, once
MAKERS = {'props': prepare_prop, 'surfaces': prepare_surface, 'skies': prepare_sky}


def prepare(root, kind, asset_id):
    """The prepared asset's folder and its ``asset.json``; made now when it is not there. Raises
    :class:`PrepareError` (also when the files were never fetched)."""
    entry = sim_assets.get(kind, asset_id)
    if entry is None:
        raise PrepareError('素材目录里没有这个素材')
    target = sim_assets.ready_dir(root, kind, asset_id)
    try:
        meta = json.loads((target / sim_assets.READY_FILE).read_text(encoding='utf-8'))
        if meta.get('prepared') == sim_assets.PREPARED:
            return target, meta
    except (OSError, ValueError, AttributeError):
        pass
    if not sim_assets.is_fetched(root, kind, asset_id):
        raise PrepareError('这个素材还没有下载到这台电脑')
    making = target.with_name(target.name + f'.making-{os.getpid()}')
    shutil.rmtree(making, ignore_errors=True)
    making.mkdir(parents=True)
    try:
        try:
            meta = MAKERS[kind](sim_assets.source_dir(root, kind, asset_id), making, entry)
        except PrepareError:
            raise
        except Exception as exc:                    # a picture Pillow cannot read, a file cut short
            raise PrepareError(f'素材文件读不出来（{type(exc).__name__}）') from None
        meta = {'prepared': sim_assets.PREPARED, 'kind': kind, 'id': asset_id, **meta}
        if kind == 'surfaces':
            meta['tile'] = entry['tile']
        (making / sim_assets.READY_FILE).write_text(json.dumps(meta), encoding='utf-8')
        if sim_assets.is_ready(root, kind, asset_id):   # another process finished the same asset meanwhile: its folder may be
            return target, json.loads((target / sim_assets.READY_FILE).read_text(encoding='utf-8'))      # in use, it stays
        shutil.rmtree(target, ignore_errors=True)       # an older version or a broken one: nobody is reading that
        try:
            os.replace(making, target)
        except OSError:
            if not sim_assets.is_ready(root, kind, asset_id):
                raise PrepareError('素材没有保存下来') from None
    finally:
        shutil.rmtree(making, ignore_errors=True)
    return target, meta

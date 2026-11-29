"""Made-up simulation assets and a catalogue for them (issue #96).

Nothing here comes from Poly Haven and nothing reaches the network: :func:`make` writes, into a folder,

* ``files/…`` — what a download host would serve: a small glTF crate with its buffer and three JPEG maps, a
  flat glTF sheet (a part with no volume), three JPEG maps of a surface and a Radiance ``.hdr`` sky whose
  brightest point is in a known direction;
* ``catalog.json`` — a catalogue in the app's format that lists them with their real sizes and MD5s.

:func:`serve` serves ``files/`` over HTTP on the loopback interface (``NEUXMIND_SIM_ASSETS_URL``), and
:func:`place` copies them to where a finished download would have put them, for tests that only build.

Needs numpy and Pillow (the tests that use it skip without them).
"""
import contextlib
import functools
import hashlib
import http.server
import json
import math
import shutil
import struct
import threading
from pathlib import Path

CRATE, SHEET, TILES, SKY = 'test_crate', 'test_sheet', 'test_tiles', 'test_sky'
CRATE_SIZE = [0.6, 0.4, 0.5]            # along x, y, z once it stands in the simulation
SUN = (0.5, -0.5, 0.7071)               # where the sky's brightest point is (z up)
HOST = 'https://assets.invalid/files/'


def _jpeg(path, colour, size=32):
    from PIL import Image
    Image.new('RGB', (size, size), colour).save(path, format='JPEG', quality=90)


def _gltf(folder, name, half, maps):
    """A box in glTF's own frame (y up) with normals, texture coordinates and 16-bit indices."""
    hx, hy, hz = half
    positions, normals, coords, indices = [], [], [], []
    for normal, u, v in (((1, 0, 0), (0, 0, -1), (0, 1, 0)), ((-1, 0, 0), (0, 0, 1), (0, 1, 0)), ((0, 1, 0), (1, 0, 0), (0, 0, -1)),
                         ((0, -1, 0), (1, 0, 0), (0, 0, 1)), ((0, 0, 1), (1, 0, 0), (0, 1, 0)), ((0, 0, -1), (-1, 0, 0), (0, 1, 0))):
        start = len(positions)
        for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            positions.append([(normal[i] + a * u[i] + b * v[i]) * (hx, hy, hz)[i] for i in range(3)])
            normals.append(list(normal))
            coords.append([(a + 1) / 2, (1 - b) / 2])
        indices += [start, start + 1, start + 2, start, start + 2, start + 3]
    data = b''.join(struct.pack('<3f', *p) for p in positions) + b''.join(struct.pack('<3f', *n) for n in normals) \
        + b''.join(struct.pack('<2f', *c) for c in coords) + struct.pack(f'<{len(indices)}H', *indices)
    (folder / f'{name}.bin').write_bytes(data)
    count = len(positions)
    gltf = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}],
            'nodes': [{'mesh': 0, 'translation': [0.3, 0.0, 0.1]}],       # off its origin: the simulation centres it
            'meshes': [{'primitives': [{'attributes': {'POSITION': 0, 'NORMAL': 1, 'TEXCOORD_0': 2}, 'indices': 3, 'material': 0}]}],
            'materials': [{'name': 'paint', 'pbrMetallicRoughness': {'baseColorTexture': {'index': 0}, 'metallicRoughnessTexture': {'index': 1}},
                           'normalTexture': {'index': 2}}],
            'textures': [{'source': 0}, {'source': 1}, {'source': 2}],
            'images': [{'uri': m} for m in maps],
            'buffers': [{'uri': f'{name}.bin', 'byteLength': len(data)}],
            'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': count * 12}, {'buffer': 0, 'byteOffset': count * 12, 'byteLength': count * 12},
                            {'buffer': 0, 'byteOffset': count * 24, 'byteLength': count * 8},
                            {'buffer': 0, 'byteOffset': count * 32, 'byteLength': len(indices) * 2}],
            'accessors': [{'bufferView': 0, 'componentType': 5126, 'count': count, 'type': 'VEC3'},
                          {'bufferView': 1, 'componentType': 5126, 'count': count, 'type': 'VEC3'},
                          {'bufferView': 2, 'componentType': 5126, 'count': count, 'type': 'VEC2'},
                          {'bufferView': 3, 'componentType': 5123, 'count': len(indices), 'type': 'SCALAR'}]}
    (folder / f'{name}.gltf').write_text(json.dumps(gltf), encoding='utf-8')


def _hdr(path, width=64, height=32):
    """A flat (not run-length encoded) Radiance picture: a dim blue sky, a grey ground, one very bright pixel at SUN."""
    import numpy as np
    pixels = np.zeros((height, width, 3), dtype=np.float32)
    pixels[: height // 2] = [0.3, 0.5, 0.9]
    pixels[height // 2:] = [0.2, 0.2, 0.2]
    lon, lat = math.atan2(SUN[1], SUN[0]), math.asin(SUN[2])
    x, y = int((0.5 - lon / (2 * math.pi)) % 1.0 * width), int((0.5 - lat / math.pi) * height)
    pixels[y, x] = [9000.0, 8000.0, 7000.0]
    peak = pixels.max(axis=2)
    exponent = np.ceil(np.log2(np.maximum(peak, 1e-30))).astype(int)
    mantissa = np.clip(pixels / np.ldexp(1.0, exponent)[..., None] * 256.0, 0, 255).astype(np.uint8)
    rgbe = np.concatenate([mantissa, (exponent + 128).astype(np.uint8)[..., None]], axis=2)
    Path(path).write_bytes(b'#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n' + f'-Y {height} +X {width}\n'.encode() + rgbe.tobytes())


def _entry(files, relative):
    data = (files / relative).read_bytes()
    return {'src': relative, 'md5': hashlib.md5(data).hexdigest(), 'size': len(data)}       # noqa: S324  the catalogue's format


def make(folder):
    """Write the files and the catalogue into ``folder``; returns the catalogue's path."""
    folder = Path(folder)
    files = folder / 'files'
    for name, half, colour in ((CRATE, [CRATE_SIZE[0] / 2, CRATE_SIZE[2] / 2, CRATE_SIZE[1] / 2], (180, 120, 60)), (SHEET, [0.5, 0.0, 0.4], (200, 200, 40))):
        model = files / 'models' / name
        (model / 'textures').mkdir(parents=True)
        for role, shade in (('diff', colour), ('arm', (255, 200, 0)), ('nor', (128, 128, 255))):
            _jpeg(model / 'textures' / f'{role}.jpg', shade)
        _gltf(model, name, half, ['textures/diff.jpg', 'textures/arm.jpg', 'textures/nor.jpg'])
    (files / 'textures' / TILES).mkdir(parents=True)
    for role, shade in (('diff', (150, 150, 150)), ('nor', (128, 128, 255)), ('arm', (255, 220, 0))):
        _jpeg(files / 'textures' / TILES / f'{role}.jpg', shade, 64)
    (files / 'skies').mkdir(parents=True)
    _hdr(files / 'skies' / f'{SKY}.hdr')

    def prop(name, size):
        base = f'models/{name}/'
        listed = [{'path': f'{name}.gltf', **_entry(files, base + f'{name}.gltf')}, {'path': f'{name}.bin', **_entry(files, base + f'{name}.bin')}]
        listed += [{'path': f'textures/{role}.jpg', **_entry(files, base + f'textures/{role}.jpg')} for role in ('diff', 'arm', 'nor')]
        return {'name': name.replace('_', ' ').title(), 'category': 'Containers & Storage/Crates', 'words': ['test', 'crate'], 'size': size,
                'faces': 12, 'bytes': sum(f['size'] for f in listed), 'files': listed}
    catalog = {'schema': 'neuxmind.sim-assets.v1', 'source': 'made up for the tests', 'host': HOST, 'generated': '2026-11-29',
               'props': {CRATE: prop(CRATE, CRATE_SIZE), SHEET: prop(SHEET, [1.0, 0.8, 0.01])},
               'surfaces': {TILES: {'name': 'Test Tiles', 'words': ['floor', 'tiles'], 'tile': [0.5, 0.5], 'bytes': 0,
                                    'files': {role: _entry(files, f'textures/{TILES}/{role}.jpg') for role in ('diff', 'nor', 'arm')}}},
               'skies': {SKY: {'name': 'Test Sky', 'words': ['outdoor', 'clear'], 'bytes': 0, 'file': _entry(files, f'skies/{SKY}.hdr')}}}
    path = folder / 'catalog.json'
    path.write_text(json.dumps(catalog), encoding='utf-8')
    return path


def place(folder, root, only=None):
    """Put the fixture's files under ``root`` as finished downloads (no network involved)."""
    from brainos import sim_assets
    files = Path(folder) / 'files'
    for kind in sim_assets.KINDS:
        for asset_id, entry in sim_assets.catalog()[kind].items():
            if only is not None and asset_id not in only:
                continue
            for item in entry['files']:
                target = sim_assets.source_dir(root, kind, asset_id) / item['path']
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(files / item['src'], target)


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextlib.contextmanager
def serve(folder):
    """Serve ``folder/files`` on 127.0.0.1; yields the base URL to put in ``NEUXMIND_SIM_ASSETS_URL``."""
    handler = functools.partial(_Quiet, directory=str(Path(folder)))
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
    server.requests_seen = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_address[1]}/files/'
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


SCENE = {'schema': 'neuxmind.mujoco-scene.v2', 'summary': '测试：一面墙、一个箱子、一块薄板。', 'sky': SKY,
         'floor': {'size': [4, 4], 'surface': TILES}, 'robot': {'x': 0, 'y': 0, 'yaw': 0},
         'objects': [{'name': '墙', 'shape': 'box', 'size': [4, 0.2, 2.0], 'pos': [0, 3.0, 1.0], 'surface': TILES},
                     {'name': '标线', 'shape': 'box', 'size': [3, 0.1, 0.01], 'pos': [0, -1.5, 0.005], 'color': '#ffd400'}],
         'props': [{'name': '箱子', 'asset': CRATE, 'pos': [1.2, 0.0], 'yaw': 0.0, 'movable': True, 'mass': 3.0},
                   {'name': '薄板', 'asset': SHEET, 'pos': [-1.5, 1.5]}],
         'places': [{'name': '门口', 'x': 2.0, 'y': 1.0}]}

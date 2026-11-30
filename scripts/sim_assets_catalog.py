#!/usr/bin/env python3
"""Write brainos/sim_asset_data/catalog.json: what the simulation may fetch from Poly Haven (issue #96).

    python scripts/sim_assets_catalog.py [--out brainos/sim_asset_data/catalog.json] [--workers 8]

Poly Haven (https://polyhaven.com) publishes 3D models, surface materials and skies under CC0. The app does
not carry the files: when an environment is built, the ones it names are fetched from Poly Haven's own
download host and kept on the computer (docs/SIM_REALISM.md). This script asks Poly Haven's public API what
there is and writes down, for each thing the simulation can use, its files with size and MD5, so the app
never has to ask the API and never takes a file name from a server's answer.

What is left out, and why:
* models over MAX_FACES triangles (whole trees, cliffs: too heavy for a picture drawn several times a second);
* models whose materials are see-through or cut-out (leaves, fences, glass): MuJoCo materials have no such maps;
* models with files the reader in brainos/sim_asset_prepare.py does not handle (anything but one .gltf, its
  .bin buffers and .jpg/.png maps).

Run it again to pick up new assets; review the diff before committing (sizes and counts are printed).
"""
import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

API = 'https://api.polyhaven.com'
HOST = 'https://dl.polyhaven.org/file/ph-assets/'
AGENT = {'User-Agent': 'agentos-for-physical-agent-catalog/1 (asset catalogue for a robot simulator)'}
MAX_FACES = 60000
MAX_PROP_BYTES = 40 * 1024 * 1024
MAP_SUFFIXES = ('.jpg', '.jpeg', '.png')
RESOLUTION = '1k'
SKY_RESOLUTION = '2k'
SKIES = 220                 # the most downloaded ones


def get(path, tries=4):
    for attempt in range(tries):
        try:
            request = urllib.request.Request(path if path.startswith('http') else API + path, headers=AGENT)
            return urllib.request.urlopen(request, timeout=60).read()
        except Exception:                               # noqa: BLE001  a flaky connection: try again, then give up loudly
            if attempt == tries - 1:
                raise
            time.sleep(1.5 * (attempt + 1))


def rel(url):
    """The part of a download URL after the fixed host; ``None`` when it is somewhere else."""
    url = urllib.parse.unquote(url)
    return url[len(HOST):] if url.startswith(HOST) else None


def entry(item):
    path = rel(item['url'])
    if path is None or not item.get('md5') or not item.get('size'):
        raise ValueError('a file without host, size or md5')
    return {'src': path, 'md5': item['md5'], 'size': int(item['size'])}


def words(info):
    seen, out = set(), []
    for word in list(info.get('categories') or []) + list(info.get('tags') or []):
        word = str(word).strip().lower()
        if word and word not in seen and len(word) <= 24:
            seen.add(word)
            out.append(word)
    return out[:14]


def prop(asset_id, info):
    if not 0 < int(info.get('polycount') or 0) <= MAX_FACES:
        return None, 'too many triangles'
    files = json.loads(get('/files/' + urllib.parse.quote(asset_id)))
    main = files['gltf'][RESOLUTION]['gltf']
    listed = [{'path': asset_id + '.gltf', **entry(main)}]
    for name, item in sorted((main.get('include') or {}).items()):
        path = PurePosixPath(name)
        if path.is_absolute() or '..' in path.parts or not (name.endswith('.bin') or name.lower().endswith(MAP_SUFFIXES)):
            return None, 'unexpected file ' + name
        listed.append({'path': name, **entry(item)})
    total = sum(f['size'] for f in listed)
    if total > MAX_PROP_BYTES:
        return None, 'too large'
    gltf = json.loads(get(HOST + urllib.parse.quote(listed[0]['src'])))
    if any(m.get('alphaMode', 'OPAQUE') != 'OPAQUE' for m in gltf.get('materials') or []):
        return None, 'see-through material'
    if gltf.get('extensionsRequired'):
        return None, 'needs ' + ','.join(gltf['extensionsRequired'])
    size = [round(float(v) / 1000.0, 3) for v in (info.get('dimensions') or [0, 0, 0])]
    if len(size) != 3 or min(size) <= 0:
        return None, 'no dimensions'
    return {'name': info.get('name') or asset_id, 'category': info.get('category') or '', 'words': words(info),
            'size': size, 'faces': int(info['polycount']), 'bytes': total, 'files': listed}, ''


def surface(asset_id, info):
    files = json.loads(get('/files/' + urllib.parse.quote(asset_id)))
    maps = {}
    for role, key in (('diff', 'Diffuse'), ('nor', 'nor_gl'), ('arm', 'arm')):
        item = ((files.get(key) or {}).get(RESOLUTION) or {}).get('jpg')
        if not item:
            return None, 'no ' + key
        maps[role] = entry(item)
    tile = [round(float(v) / 1000.0, 3) for v in (info.get('dimensions') or [])[:2]]
    if len(tile) != 2 or min(tile) <= 0:
        return None, 'no dimensions'
    return {'name': info.get('name') or asset_id, 'words': words(info), 'tile': tile,
            'bytes': sum(m['size'] for m in maps.values()), 'files': maps}, ''


def sky(asset_id, info):
    files = json.loads(get('/files/' + urllib.parse.quote(asset_id)))
    item = ((files.get('hdri') or {}).get(SKY_RESOLUTION) or {}).get('hdr')
    if not item:
        return None, 'no hdr'
    file = entry(item)
    return {'name': info.get('name') or asset_id, 'words': words(info), 'bytes': file['size'], 'file': file}, ''


def collect(kind, make, workers, keep=None):
    listed = json.loads(get(f'/assets?t={kind}'))
    ids = sorted(listed)
    if keep:
        ids = sorted(sorted(ids, key=lambda i: -int(listed[i].get('download_count') or 0))[:keep])
    out, skipped = {}, {}

    def one(asset_id):
        try:
            return asset_id, make(asset_id, listed[asset_id])
        except Exception as exc:                        # noqa: BLE001  one asset the API describes oddly does not stop the rest
            return asset_id, (None, f'{type(exc).__name__}: {exc}')
    with ThreadPoolExecutor(workers) as pool:
        for asset_id, (made, why) in pool.map(one, ids):
            if made is None:
                skipped[why.split(' ')[0] + ' ' + ' '.join(why.split(' ')[1:3])] = skipped.get(why.split(' ')[0] + ' ' + ' '.join(why.split(' ')[1:3]), 0) + 1
            else:
                out[asset_id] = made
    print(f'{kind}: {len(out)} of {len(ids)} kept, {sum(v["bytes"] for v in out.values()) // 2 ** 20} MiB if all were fetched; left out: {skipped}')
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=str(Path(__file__).resolve().parents[1] / 'brainos' / 'sim_asset_data' / 'catalog.json'))
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args()
    catalog = {'schema': 'neuxmind.sim-assets.v1', 'source': 'Poly Haven (https://polyhaven.com), CC0 1.0', 'host': HOST,
               'generated': time.strftime('%Y-%m-%d'),
               'props': collect('models', prop, args.workers), 'surfaces': collect('textures', surface, args.workers),
               'skies': collect('hdris', sky, args.workers, SKIES)}
    Path(args.out).write_text(json.dumps(catalog, ensure_ascii=False, separators=(',', ':'), sort_keys=True) + '\n', encoding='utf-8')
    print('wrote', args.out, Path(args.out).stat().st_size // 1024, 'KB')
    return 0


if __name__ == '__main__':
    sys.exit(main())

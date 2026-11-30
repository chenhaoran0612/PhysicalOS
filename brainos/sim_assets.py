"""Real-world assets for simulation environments: the catalogue and the files on this computer
(issue #96, docs/SIM_REALISM.md).

An environment can name three kinds of asset from the catalogue (``sim_asset_data/catalog.json``, written by
``scripts/sim_assets_catalog.py`` from Poly Haven's public listing; everything in it is CC0):

* ``props``    — 3D models with their colour, normal and occlusion/roughness/metal maps (a barrel, a desk);
* ``surfaces`` — tiling materials with the same three maps (asphalt, brick, a wooden floor);
* ``skies``    — panoramic photographs of a sky or a room, used as the background and as the light.

The app does not carry the files. The user chose (issue #96, 2026-11-29) that they are **fetched when an
environment is built** and kept: ``<workspace>/sim-assets/src/<kind>/<id>/`` holds what was downloaded,
``…/ready/<kind>/<id>/`` what MuJoCo reads (``sim_asset_prepare`` makes it, in a child process).

What this module takes from the network, and how:

* only from the catalogue's one host, only the paths the catalogue lists — never a name from a server's
  answer;
* every file has the catalogue's size and MD5 (Poly Haven publishes MD5; it guards against a damaged or
  swapped download over HTTPS, it is not a signature);
* written under names the catalogue was checked for when it was loaded (relative, no ``..``, known suffixes);
* only when :data:`ONLINE` is on. ``brainos.server.main()`` turns it on; a test or a fixture that builds the
  application itself never reaches the network (``NEUXMIND_SIM_ASSETS=0`` turns it off for the real app too).

Nothing here imports MuJoCo, numpy or an image library: the console's own process only moves bytes.
"""
import hashlib
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath

KINDS = ('props', 'surfaces', 'skies')
KIND_NAMES = {'props': '模型', 'surfaces': '材质', 'skies': '天空'}
CATALOG_FILE = Path(__file__).with_name('sim_asset_data') / 'catalog.json'
URL_ENV = 'NEUXMIND_SIM_ASSETS_URL'            # another host with the same paths (a mirror; the tests' local server)
OFF_ENV = 'NEUXMIND_SIM_ASSETS'                # "0": never fetch
CATALOG_ENV = 'NEUXMIND_SIM_ASSET_CATALOG'     # another catalogue file (the tests'; the simulation's child processes inherit it)
ONLINE = False                                  # brainos.server.main() turns it on
AGENT = 'agentos-for-physical-agent/1 (robot simulator; fetches CC0 assets it lists by name)'
TIMEOUT_S = 60
CHUNK = 256 * 1024
MAX_FILE_BYTES = 64 * 1024 * 1024
SUFFIXES = ('.gltf', '.bin', '.jpg', '.jpeg', '.png', '.hdr')
READY_FILE = 'asset.json'
PREPARED = 3                                    # the version of what sim_asset_prepare writes; older results are made again

_lock = threading.Lock()
_catalog = None
_asset_locks = {}


class AssetError(ValueError):
    """An asset could not be fetched; the message is for the page."""


def _safe(path):
    pure = PurePosixPath(path)
    return (isinstance(path, str) and 0 < len(path) <= 200 and not pure.is_absolute() and '..' not in pure.parts
            and '\\' not in path and '\x00' not in path and path.lower().endswith(SUFFIXES))


def _file(raw):
    if not (isinstance(raw, dict) and isinstance(raw.get('src'), str) and _safe(raw['src'])
            and isinstance(raw.get('md5'), str) and len(raw['md5']) == 32 and all(c in '0123456789abcdef' for c in raw['md5'])
            and isinstance(raw.get('size'), int) and 0 < raw['size'] <= MAX_FILE_BYTES):
        raise ValueError('a catalogue file entry is not usable')
    return {'src': raw['src'], 'md5': raw['md5'], 'size': raw['size']}


def _load(path):
    """The catalogue with every entry checked; an entry that is not as expected is dropped, not trusted."""
    raw = json.loads(Path(path).read_text(encoding='utf-8'))
    host = raw.get('host') if isinstance(raw, dict) else None
    if not isinstance(host, str) or not host.startswith('https://') or not host.endswith('/'):
        raise ValueError('the asset catalogue names no https host')
    out = {'host': host, 'source': str(raw.get('source') or ''), 'generated': str(raw.get('generated') or ''),
           'props': {}, 'surfaces': {}, 'skies': {}}
    for kind in KINDS:
        for asset_id, item in (raw.get(kind) or {}).items():
            try:
                if not (isinstance(asset_id, str) and 0 < len(asset_id) <= 80 and all(c.isalnum() or c in '_-' for c in asset_id)):
                    raise ValueError('id')
                entry = {'name': str(item.get('name') or asset_id)[:80], 'words': [str(w)[:24] for w in (item.get('words') or [])][:14]}
                if kind == 'props':
                    files = [{'path': f['path'], **_file(f)} for f in item['files']]
                    if not files or not all(_safe(f['path']) for f in files) or not files[0]['path'].endswith('.gltf'):
                        raise ValueError('files')
                    size = [float(v) for v in item['size']]
                    if len(size) != 3 or not all(0.001 < v < 200 for v in size):
                        raise ValueError('size')
                    entry.update(files=files, size=size, faces=int(item.get('faces') or 0), category=str(item.get('category') or '')[:120])
                elif kind == 'surfaces':
                    tile = [float(v) for v in item['tile']]
                    if len(tile) != 2 or not all(0.01 < v < 200 for v in tile):
                        raise ValueError('tile')
                    entry.update(files=[{'path': role + '.jpg', **_file(item['files'][role])} for role in ('diff', 'nor', 'arm')], tile=tile)
                else:
                    entry.update(files=[{'path': 'sky.hdr', **_file(item['file'])}])
                entry['bytes'] = sum(f['size'] for f in entry['files'])
                out[kind][asset_id] = entry
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
    return out


def catalog():
    global _catalog
    with _lock:
        if _catalog is None:
            _catalog = _load(os.environ.get(CATALOG_ENV) or CATALOG_FILE)
        return _catalog


def use_catalog(path_or_none):
    """Tests: read another catalogue file (``None`` goes back to the app's own)."""
    global _catalog
    with _lock:
        _catalog = _load(path_or_none) if path_or_none else None


def known(kind, asset_id):
    return isinstance(asset_id, str) and asset_id in catalog()[kind]


def get(kind, asset_id):
    return catalog()[kind].get(asset_id)


def enabled():
    return ONLINE and os.environ.get(OFF_ENV, '1') != '0'


def root_of(store_root):
    return Path(store_root) / 'sim-assets'


def source_dir(root, kind, asset_id):
    return Path(root) / 'src' / kind / asset_id


def ready_dir(root, kind, asset_id):
    return Path(root) / 'ready' / kind / asset_id


def is_ready(root, kind, asset_id):
    try:
        return json.loads((ready_dir(root, kind, asset_id) / READY_FILE).read_text(encoding='utf-8')).get('prepared') == PREPARED
    except (OSError, ValueError, AttributeError):
        return False


def is_fetched(root, kind, asset_id):
    """Every file of the asset is there with the catalogue's size (the MD5 was checked when it was written)."""
    entry = get(kind, asset_id)
    if entry is None:
        return False
    folder = source_dir(root, kind, asset_id)
    try:
        return all((folder / f['path']).is_file() and not (folder / f['path']).is_symlink()
                   and (folder / f['path']).stat().st_size == f['size'] for f in entry['files'])
    except OSError:
        return False


def needed(scene):
    """``[(kind, id)]`` a validated scene names, each once, in the order they appear."""
    found = []

    def add(kind, asset_id):
        if asset_id and (kind, asset_id) not in found:
            found.append((kind, asset_id))
    add('skies', scene.get('sky'))
    add('surfaces', (scene.get('floor') or {}).get('surface'))
    for item in scene.get('objects') or []:
        add('surfaces', item.get('surface'))
    for item in scene.get('props') or []:
        add('props', item.get('asset'))
    return found


class _SameHost(urllib.request.HTTPRedirectHandler):
    """A redirect is followed only to the same host over the same scheme: the catalogue names one host, and an answer
    from it does not get to name another."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        if (old.scheme, old.netloc) != (new.scheme, new.netloc):
            raise urllib.error.HTTPError(newurl, code, '素材服务器把请求转到了别的地址', headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _base():
    """Where files are fetched from: the catalogue's host, or the override when it is https or a loopback address."""
    base = os.environ.get(URL_ENV) or catalog()['host']
    parts = urllib.parse.urlsplit(base)
    if not (parts.scheme == 'https' or (parts.scheme == 'http' and parts.hostname in ('127.0.0.1', 'localhost', '::1'))):
        raise AssetError('素材服务器的地址须为 https（或本机地址）')
    return base if base.endswith('/') else base + '/'


def _download(url, target, entry, stop):
    part = target.with_name(f'{target.name}.{os.getpid()}.{secrets.token_hex(4)}.part')      # two apps on one folder do not share it
    digest, got = hashlib.md5(), 0                 # noqa: S324  Poly Haven publishes MD5; see the module's note
    request = urllib.request.Request(url, headers={'User-Agent': AGENT})
    try:
        with urllib.request.build_opener(_SameHost).open(request, timeout=TIMEOUT_S) as response, open(part, 'wb') as out:
            while True:
                if stop is not None and stop():
                    raise AssetError('已取消')
                block = response.read(CHUNK)
                if not block:
                    break
                got += len(block)
                if got > entry['size']:
                    raise AssetError('下载到的文件比素材目录里登记的大')
                digest.update(block)
                out.write(block)
        if got != entry['size'] or digest.hexdigest() != entry['md5']:
            raise AssetError('下载到的文件和素材目录里登记的大小或校验值不一致')
        os.replace(part, target)
    finally:
        try:
            part.unlink()
        except OSError:
            pass
    return got


def fetch(root, kind, asset_id, stop=None):
    """Download the asset's files unless they are there. Returns the bytes fetched. Raises :class:`AssetError`."""
    entry = get(kind, asset_id)
    if entry is None:
        raise AssetError(f'素材目录里没有这个{KIND_NAMES.get(kind, "素材")}：{str(asset_id)[:60]}')
    with _lock:
        one = _asset_locks.setdefault((str(root), kind, asset_id), threading.Lock())
    with one:                                       # two builds that want the same asset: the second finds it there
        if is_fetched(root, kind, asset_id):
            return 0
        if not enabled():
            raise AssetError('这次运行没有打开素材下载')
        base = _base()
        folder = source_dir(root, kind, asset_id)
        total = 0
        for item in entry['files']:
            target = folder / item['path']
            try:
                if target.is_file() and not target.is_symlink() and target.stat().st_size == item['size']:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                total += _download(base + urllib.parse.quote(item['src']), target, item, stop)
            except AssetError:
                raise
            except urllib.error.HTTPError as exc:
                raise AssetError(f'素材服务器返回 {exc.code}') from None
            except (urllib.error.URLError, OSError, ValueError) as exc:
                reason = getattr(exc, 'reason', exc)
                raise AssetError(f'连不上素材服务器（{str(reason)[:120]}）') from None
        return total


def fetch_all(root, wanted, progress=None, stop=None):
    """Fetch every ``(kind, id)`` of ``wanted``. Returns ``{'fetched': n, 'bytes': n, 'missing': [{kind, id, name, error}],
    'seconds': s}``: one asset that cannot be had does not stop the others, and after three failures to connect in a
    row the rest is not tried (the computer is offline; each try would wait for its timeout)."""
    started, done, size, missing, refused = time.monotonic(), 0, 0, [], 0
    todo = [(kind, asset_id) for kind, asset_id in wanted if not is_ready(root, kind, asset_id)]
    for index, (kind, asset_id) in enumerate(todo):
        name = (get(kind, asset_id) or {}).get('name') or asset_id
        if progress is not None:
            progress(index, len(todo), kind, name)
        if stop is not None and stop():
            break
        if refused >= 3:
            missing.append({'kind': kind, 'id': asset_id, 'name': name, 'error': '前面几个素材都连不上服务器，没有再试'})
            continue
        try:
            got = fetch(root, kind, asset_id, stop)
            size, done, refused = size + got, done + (1 if got else 0), 0
        except AssetError as exc:
            refused = refused + 1 if '连不上' in str(exc) or '没有打开' in str(exc) else 0
            missing.append({'kind': kind, 'id': asset_id, 'name': name, 'error': str(exc)})
    return {'fetched': done, 'bytes': size, 'missing': missing, 'seconds': round(time.monotonic() - started, 1)}


def listing(kind):
    """The catalogue of one kind as text lines for the engineering agent: one asset a line, tab-separated."""
    rows = []
    for asset_id, item in sorted(catalog()[kind].items()):
        if kind == 'props':
            w, d, h = item['size']
            rows.append(f'{asset_id}\t{w:g}x{d:g}x{h:g}\t{item["category"]}\t{" ".join(item["words"])}')
        elif kind == 'surfaces':
            rows.append(f'{asset_id}\t{item["tile"][0]:g}x{item["tile"][1]:g}\t{" ".join(item["words"])}')
        else:
            rows.append(f'{asset_id}\t{" ".join(item["words"])}')
    return rows

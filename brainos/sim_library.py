"""Simulated robots from the library's robot models (issue #98, docs/LIBRARY_PARSE_COMPAT.md).

「添加仿真机器人」 offered the nine brands and models the app is packaged with (``sim_profiles``). The
library keeps a robot model for more than a hundred. The issue: whatever the library has a model for can
be simulated. So the catalogue of the dialog is the built-in profiles plus one entry per brand and model
the library has a usable robot model for (kind ``model``, URDF or MJCF; the cloud reads those and marks
them 「可用」 at once since this issue). Adding one fetches that model (SHA-256 checked), prepares it like
any uploaded model (``mujoco_model``, untrusted), builds it once in a child process and starts the same
MuJoCo robot a built-in profile starts, on the empty field.

A brand and model a built-in profile covers is offered once, as the built-in one: it works without the
cloud and knows the pose the robot stands in. A library model starts in the pose its file calls zero.

The list comes from the cloud, and the state the page polls must not wait for the cloud: it carries what
was fetched last (:meth:`SimLibrary.cached`), and the dialog asks for a fresh list when it opens
(route ``sims/library``, :meth:`SimLibrary.refresh`).
"""
import base64
import secrets
import shutil
import threading
import time

from . import mujoco_model, robot_model, sim_profiles
from .cloud_account import CloudError
from .errors import CodedError

PREFIX = 'library:'
MAX_AGE_S = 600.0
MAX_ROWS = 500
SIGNED_OUT, READY, FAILED = 'signed_out', 'ready', 'failed'
TYPE_OF = {'humanoid': 'biped', 'mobile': 'other', 'wheeled': 'other', 'custom': 'other'}
# A type whose own family cannot be built (其他 is `custom`) is simulated with a free base, like a biped.
FAMILY_OF = {'other': 'humanoid'}


def profile_id(vendor, model):
    return PREFIX + base64.urlsafe_b64encode(f'{vendor}\n{model}'.encode()).decode().rstrip('=')


def product_of(identifier):
    """``{'vendor', 'model'}`` named by a library profile id, or ``None``."""
    if not isinstance(identifier, str) or not identifier.startswith(PREFIX) or len(identifier) > 1200:
        return None
    text = identifier[len(PREFIX):]
    try:
        vendor, _, model = base64.urlsafe_b64decode(text + '=' * (-len(text) % 4)).decode().partition('\n')
    except (ValueError, UnicodeDecodeError):
        return None
    return robot_model.typed({'vendor': vendor, 'model': model}) if vendor.strip() and model.strip() else None


def type_of(body_type):
    """The type of 「添加仿真机器人」 a library row is listed under."""
    return body_type if body_type in sim_profiles.TYPE_BY_ID else TYPE_OF.get(body_type, 'other')


def family_of(type_id):
    return FAMILY_OF.get(type_id) or sim_profiles.TYPE_BY_ID[type_id]['family']


def _listed(row):
    """Where a brand and model stands in the list of brands and models (``product_names``): the dialog lists
    them in that order, and what is not listed after them, by name."""
    names = sim_profiles._names()
    brands = [brand for brand, _aliases, _models in names.BRANDS]
    if row['vendor'] not in brands:
        return (len(brands), row['vendor'], 0, row['model'])
    models = [model for model, _aliases in names.BRANDS[brands.index(row['vendor'])][2]]
    return (brands.index(row['vendor']), '', models.index(row['model']) if row['model'] in models else len(models), row['model'])


class SimLibrary:
    def __init__(self, platform):
        self.platform = platform
        self.lock = threading.Lock()
        self.kept = {'account': None, 'at': 0.0, 'rows': [], 'state': SIGNED_OUT, 'problem': ''}
        self.refreshing = False

    # ------------------------------------------------------------ the list
    def _account(self):
        summary = self.platform.cloud.summary()
        if not summary.get('logged_in'):
            return None
        return f"{summary.get('base_url') or ''}\n{summary.get('email') or summary.get('user_id') or ''}"

    def _covered(self):
        """The brands and models the built-in profiles offer (the examples aside: they are not offered)."""
        return {robot_model.key(p) for p in self.platform.sim_profiles.profiles if not p.get('builtin')}

    def _rows(self):
        """Brands and models the cloud has a usable robot model for, as rows of the dialog (no built-in ones)."""
        covered, rows, seen = self._covered(), [], set()
        for row in self.platform.model_library.kept():
            if not row.get('usable_models'):
                continue
            vendor, model = sim_profiles.canonical(row['vendor'], row['model'])
            key = robot_model.key({'vendor': vendor, 'model': model})
            if key in covered or key in seen:
                continue
            seen.add(key)
            rows.append({'vendor': vendor, 'model': model, 'type': type_of(row.get('body_type'))})
        return sorted(rows, key=_listed)[:MAX_ROWS]

    def refresh(self, _p=None):
        """Ask the cloud now (route ``sims/library``); returns the catalogue of the dialog."""
        account = self._account()
        if account is None:
            kept = {'account': None, 'at': time.monotonic(), 'rows': [], 'state': SIGNED_OUT, 'problem': ''}
        else:
            try:
                kept = {'account': account, 'at': time.monotonic(), 'rows': self._rows(), 'state': READY, 'problem': ''}
            except Exception as exc:        # whatever the cloud or the connection did: the list is as it was, and says so
                with self.lock:
                    rows = self.kept['rows'] if self.kept['account'] == account else []
                kept = {'account': account, 'at': time.monotonic(), 'rows': rows, 'state': FAILED, 'problem': str(exc)[:200]}
        with self.lock:
            self.kept = kept
        return self.merged(self.platform.sim_profiles.catalog())

    def _refresh_quietly(self):
        try:
            self.refresh()
        except Exception:               # a list that could not be fetched is asked for again later
            pass
        finally:
            self.refreshing = False

    def cached(self):
        """What was fetched last for the signed-in account; never waits for the cloud. A list that is old or
        missing is fetched in the background for the next time."""
        account = self._account()
        with self.lock:
            kept = self.kept
            mine = kept['account'] == account
            stale = not mine or time.monotonic() - kept['at'] > MAX_AGE_S
            if account is not None and stale and not self.refreshing:
                self.refreshing = True
                threading.Thread(target=self._refresh_quietly, name='nx-sim-library', daemon=True).start()
        if account is None:
            return {'rows': [], 'state': SIGNED_OUT, 'problem': ''}
        if not mine:
            return {'rows': [], 'state': 'loading', 'problem': ''}
        return {'rows': kept['rows'], 'state': kept['state'], 'problem': kept['problem']}

    def merged(self, catalog):
        """``catalog`` (``SimProfiles.catalog``) with the library's brands and models after the built-in ones,
        and ``library``: where that part of the list stands."""
        kept = self.cached()
        engine = self.platform.sim_profiles._engine()
        problem = '' if engine else '这个安装里没有 MuJoCo 仿真引擎'
        rows = [{'id': profile_id(r['vendor'], r['model']), 'vendor': r['vendor'], 'model': r['model'], 'type': r['type'],
                 'image': '', 'builtin': False, 'kit': False, 'model_format': '', 'licence': '', 'library': True,
                 'available': not problem, 'problem': problem} for r in kept['rows']]
        return {**catalog, 'profiles': [*catalog.get('profiles', []), *rows],
                'library': {'state': kept['state'], 'problem': kept['problem'], 'count': len(rows)}}

    # ------------------------------------------------------------ adding one
    def add(self, p):
        """Add and start a simulated robot from the library's model of the brand and model the id names."""
        product = product_of(p.get('profile_id'))
        if product is None:
            raise CodedError('请选择要添加的类型、品牌和型号', 'sim_profile_unknown')
        label = robot_model.label(product)
        profiles, mujoco = self.platform.sim_profiles, self.platform.mujoco
        if not profiles._engine():
            raise CodedError(f'「{label}」现在不能添加：这个安装里没有 MuJoCo 仿真引擎', 'sim_profile_unavailable')
        material = mujoco._require_model(product)
        type_id = type_of(material.get('body_type'))
        family = family_of(type_id)
        model_dir = mujoco.prepared(material)
        meta = mujoco_model.load(model_dir)
        if meta is None:
            raise CodedError(f'「{label}」的机器人模型没有准备好，请再试一次', 'sim_model_invalid')
        # Built once in a child process before a robot is made of it: a model that does not build is said now, in words.
        check_id = f"library-{str(material.get('sha256'))[:16]}-{secrets.token_hex(4)}"      # its own folder: two people may add the same model at once
        try:
            mujoco.check(check_id, model_dir, mujoco.empty_scene(at_once=True), family)
        except CodedError as exc:
            raise CodedError(f'「{label}」在资料库里的机器人模型（{material.get("filename")}）建不出仿真：{exc}', 'sim_model_invalid') from None
        finally:
            shutil.rmtree(mujoco.scenes_dir / check_id, ignore_errors=True)
        profile = {'id': p['profile_id'], 'vendor': product['vendor'], 'model': product['model'], 'type': type_id, 'family': family,
                   'library': {'material_id': material.get('id'), 'sha256': material.get('sha256'), 'filename': material.get('filename')}}
        return profiles.start(profile, model_dir, meta, p)

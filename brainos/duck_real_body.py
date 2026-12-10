"""Making a real WonderDuck ready for the app (issue #104, docs/WONDERDUCK_REAL.md).

A real WonderDuck whose management layer was installed with its own body (``wonderduck``: the layer drives
the robot through the robot's own control program, ``runtime/neuxmind_runtime/adapters/wonderduck.py``)
declares the same skill models as a simulated one. Two things still have to reach it before the app can run
them there, and :meth:`RealBody.prepare` (route ``duck/real/prepare``) sends both:

* the **show files**: each trained show is one ONNX file inside its package of the kit. The file is taken
  out of the package (the package must be the pinned one, the file the one its ``show.json`` and this
  version name), sent over the robot's SSH connection with the checked transfer of issue #18 to
  ``~/neuxmind/wonderduck/shows/<show>.onnx``, and listed in ``index.json`` with its checksum. The robot
  refuses to run a show whose file is not the listed one;
* the **skills**: the skill packages of the shows and of the robot's ready-made actions
  (``brainos/duck_skills.py``), the same packages a simulated WonderDuck gets, installed through the
  management layer and registered for the brand and model, so an application made on the simulated robot
  runs on the real one.

and the **voice** (issue #104 follow-up): the line each skill says as it starts, one file (``voice.zip``,
``brainos/duck_voice.py``) sent to ``~/neuxmind/wonderduck/voice/`` with its checksum in ``index.json``;
the robot plays a line only out of the listed file.

It is called after the management layer was installed and linked (``runtime_install``) and when the duck's
set is made (``duck_real.DuckReal.setup``); asking again sends again, which changes nothing on the robot.
Nothing here moves the robot.
"""
import hashlib
import json
import tempfile
import zipfile
from pathlib import Path

from . import device_transfer, duck_skills, duck_voice, robot_caps, robot_model
from .errors import CodedError
from .service import now

FIELD = 'real_body'                                 # on the robot record: what the last ``prepare`` did
REMOTE_ROOT = '~/neuxmind/wonderduck'
REMOTE_SHOWS = REMOTE_ROOT + '/shows'
REMOTE_VOICE = REMOTE_ROOT + '/voice'               # issue #104: voice.zip and its index.json
INDEX = 'index.json'
SHOW_MANIFEST = 'show.json'
MAX_SKILL_BYTES = 64 * 1024 * 1024
CAPABILITY = 'policy.run'
NOT_LINKED = '这台真机还没有接入管理层。先在「我的机器人」里给它安装管理层（品牌和型号要填 {vendor} {model}），装好后再来一次'
WRONG_BODY = ('这台真机上的管理层装的是仿真本体，不会让机器人动。请在「我的机器人」里重新安装管理层'
              '（选「删除后重新安装」），它会按 {vendor} {model} 自己的控制程序安装')
NO_SSH = '这台机器人没有 SSH 连接，表演文件送不过去'


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def skill_bytes(package, show):
    """The ONNX file of ``show`` out of its package of the kit. Raises ValueError (with what a person reads)
    unless the package is the pinned one and the file the one its ``show.json`` (and this version) names."""
    if package is None:
        raise ValueError('这个安装里没有它的技能模型包')
    if _sha256(package) != show.get('sha256'):
        raise ValueError('技能模型包和这个版本登记的不是同一份')
    try:
        with zipfile.ZipFile(package) as archive:
            manifest = json.loads(archive.read(SHOW_MANIFEST))
            name = str(manifest['skill'])
            info = archive.getinfo(name)
            if info.file_size > MAX_SKILL_BYTES:
                raise ValueError('技能文件太大')
            data = archive.read(name)
    except (OSError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        raise ValueError('技能模型包里读不出技能文件') from exc
    digest = hashlib.sha256(data).hexdigest()
    if digest != manifest.get('skill_sha256') or show.get('skill_sha256', digest) != digest:
        raise ValueError('技能文件和登记的不是同一份')
    return data, digest


def kit_of(platform, robot):
    """The duck kit whose brand and model ``robot`` is, or None."""
    mine = robot_model.key(robot_model.of(robot))
    return next((kit for kit in platform.ducks
                 if mine is not None and robot_model.key({'vendor': kit.p.VENDOR, 'model': kit.p.MODEL}) == mine), None)


def after_install(platform, robot):
    """Called when a management layer with the duck's own body was installed and linked: make the robot
    ready at once. Never raises (the install went through either way); returns what ``prepare`` did or None."""
    try:
        kit = kit_of(platform, robot)
        return kit.real_body().prepare({'robot_id': robot['id']}) if kit is not None else None
    except Exception as exc:                     # the page of the duck says what is missing and sends again
        platform.audit('duck.real_prepare_failed', {'robot_id': robot['id'], 'error': str(exc)[:200]}, robot.get('project_id'))
        return None


class RealBody:
    def __init__(self, platform, kit):
        self.platform, self.store, self.kit = platform, platform.store, kit

    def _robot(self, p):
        robots = self.kit.set()._robots(False)
        wanted = p.get('robot_id')
        robot = next((r for r in robots if r['id'] == wanted), None) if wanted else (robots[0] if robots else None)
        if robot is None:
            raise CodedError(f'账号里没有真机「{self.kit.p.VENDOR} {self.kit.p.MODEL}」，请先在「我的机器人」里接入它', 'duck_real_robot_missing')
        return robot

    def _policies(self, robot):
        """The skill models the body on the robot declares. Raises CodedError when it is not linked or not the real body."""
        words = {'vendor': self.kit.p.VENDOR, 'model': self.kit.p.MODEL}
        if robot.get('status') != 'connected' or not robot.get('endpoint'):
            raise CodedError(NOT_LINKED.format(**words), 'duck_real_not_linked')
        try:
            manifest = robot_caps.fetch_manifest_v2(robot)
        except ValueError as exc:
            raise CodedError(f'没有读到这台真机的管理层：{str(exc)[:200]}', 'duck_real_not_linked') from None
        run = next((cap for cap in manifest.get('capabilities', []) if cap.get('id') == CAPABILITY), None)
        names = (run.get('params') or {}).get('policies') if run else None
        if manifest.get('simulated') is not False or not isinstance(names, list):
            raise CodedError(WRONG_BODY.format(**words), 'duck_real_wrong_body')
        return [name for name in names if isinstance(name, str)]

    def _send(self, robot, local, name, folder=REMOTE_SHOWS):
        return device_transfer.send_to_robot(self.platform, robot['connection_id'], str(local), f'{folder}/{name}',
                                             mode=0o644, roots=(REMOTE_ROOT,))

    def _deliver_voice(self, robot):
        """Send the kit's voice lines, then their index. ``{'sent', 'lines', 'sha256', 'error'}`` or None when the
        kit has none (the robot then runs its skills without speaking). Never raises."""
        path = self.kit._dir() / duck_voice.FILE
        if not path.is_file():
            return None
        row = {'sent': False, 'lines': 0, 'sha256': '', 'error': ''}
        if not robot.get('connection_id'):
            row['error'] = NO_SSH
            return row
        try:
            row['lines'] = sum(len(lines) for lines in duck_voice.read(path).values())
            row['sha256'] = _sha256(path)
            sent = self._send(robot, path, duck_voice.FILE, REMOTE_VOICE)
            if sent.get('sha256') != row['sha256']:
                raise ValueError('送到机器人上的声音文件和本机的不一样')
            with tempfile.TemporaryDirectory(prefix='nx-duck-voice-') as scratch:
                local = Path(scratch) / INDEX
                local.write_text(json.dumps({'file': duck_voice.FILE, 'sha256': row['sha256']}), encoding='utf-8')
                self._send(robot, local, INDEX, REMOTE_VOICE)
            row['sent'] = True
        except (ValueError, OSError, device_transfer.TransferError) as exc:
            row['error'] = str(exc)[:200] or type(exc).__name__
        return row

    def _deliver(self, robot, shows):
        """Send the files of ``shows`` and then their list. ``{show id: {'sha256', 'sent', 'error'}}``; never raises."""
        files = {show['id']: {'sha256': '', 'sent': False, 'error': ''} for show in shows}
        if not robot.get('connection_id'):
            for row in files.values():
                row['error'] = NO_SSH
            return files
        with tempfile.TemporaryDirectory(prefix='nx-duck-shows-') as scratch:
            for show in shows:
                row = files[show['id']]
                try:
                    data, row['sha256'] = skill_bytes(self.kit._zip(show), show)
                    local = Path(scratch) / f"{show['id']}.onnx"
                    local.write_bytes(data)
                    sent = self._send(robot, local, local.name)
                    if sent.get('sha256') != row['sha256']:
                        raise ValueError('送到机器人上的文件和本机的不一样')
                    row['sent'] = True
                except (ValueError, OSError, device_transfer.TransferError) as exc:
                    row['error'] = str(exc)[:200] or type(exc).__name__
            index = {name: {'sha256': row['sha256'], 'version': duck_skills.version(show)}
                     for show in shows for name, row in ((show['id'], files[show['id']]),) if row['sent']}
            try:                                    # last: the robot runs only what this list names
                local = Path(scratch) / INDEX
                local.write_text(json.dumps(index, ensure_ascii=False, sort_keys=True), encoding='utf-8')
                self._send(robot, local, INDEX)
            except (ValueError, OSError, device_transfer.TransferError) as exc:
                for row in files.values():
                    if row['sent']:
                        row['sent'], row['error'] = False, f'文件清单没有送到：{str(exc)[:160]}'
        return files

    def prepare(self, p=None):
        """Route ``duck/real/prepare``: ``{robot_id?}``. Sends the show files and installs the skills on the
        account's real duck. Returns what was done per show and per skill; ``ready`` when nothing is missing."""
        p = p if isinstance(p, dict) else {}
        robot = self._robot(p)
        declared = self._policies(robot)
        runnable = [show for show in self.kit._runnable() if show['id'] in declared]
        files = self._deliver(robot, [show for show in runnable if not show.get('action')])
        voice = self._deliver_voice(robot)
        skills = duck_skills.bind(self.platform, robot, runnable)
        kept = {'files': files, 'skills': skills, 'voice': voice, 'prepared_at': now()}
        with self.store.atomic():
            robot = self.store.get('robots', robot['id'])
            robot[FIELD] = kept
            self.store.put('robots', robot)
        ready = (all(row['sent'] for row in files.values()) and all(row['installed'] and not row['error'] for row in skills.values())
                 and (voice is None or voice['sent']))
        self.platform.audit('duck.real_prepared', {'kit': self.kit.p.PROFILE_ID, 'robot_id': robot['id'], 'ready': ready,
                                                   'files': sum(1 for row in files.values() if row['sent']),
                                                   'skills': sum(1 for row in skills.values() if row['installed']),
                                                   'voice': bool(voice and voice['sent'])}, robot.get('project_id'))
        return {'robot_id': robot['id'], 'ready': ready, **kept}

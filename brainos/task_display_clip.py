"""The moving picture of the task display: a recorded run drawn again in the task's saved environment
(issue #107, docs/TASK_DISPLAY.md).

The display shows a task's place in three dimensions with its robot moving through it. Nothing is started for
that: the picture is a *replay* — the newest run of the task that kept where the robot was, second by second,
drawn again in the environment the task has saved, by ``mujoco_replay`` in a child process (about ten seconds
for a clip). The clip is kept under ``<workspace>/task-display/<task>/<clip>/`` and drawn again only when the
run, the environment or the clip's format changes.

Like the rest of the display this reads the account's own records and files only: no device is asked, no
simulation is started.

A run record does not say which environment it ran in. The clip therefore names both — the run and the
environment — and the page calls it a replay of the route, never a live picture.
"""
import hashlib
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

from . import replay_path, run_records, runtime_bridge
from .contracts import required_text

FOLDER = 'task-display'
FORMAT = 3                          # of a kept clip: the camera's script, the picture size, clip.json
SIZE = (1080, 1920)
RENDER_TIMEOUT_S = 600
CLIP_ID = re.compile(r'^[0-9a-f]{20}$')
MAX_FRAME_BYTES = 4 * 1024 * 1024
NO_ROUTE = '这个任务还没有留下位置采样的仿真运行记录：在「仿真试运行」里运行一次，这里就有画面'
NO_SCENE = '这个任务还没有保存仿真环境：在「仿真试运行」里生成一个，这里就有画面'
NO_ENGINE = '这台电脑上没有仿真引擎，画不出回放'
NO_MODEL = '这个环境用的机器人模型不在这台电脑上了：在「仿真试运行」里打开这个任务，它会重新准备'


def _key(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()[:20]


class DisplayClips:
    def __init__(self, platform):
        self.platform, self.store = platform, platform.store
        self.root = Path(self.store.root) / FOLDER
        self.lock = threading.Lock()
        self.jobs = {}              # clip id → {'state': 'rendering'|'failed', 'done', 'total', 'error'}
        self.indexes = {}           # clip id → (folder, [[offset, size]])
        self._tidy()

    def _tidy(self):
        """Once, when the app starts: what a render left half-drawn when the app was closed, and the clips of
        tasks that are no longer there. Only folders this module made (named by its own keys) are touched."""
        if not self.root.is_dir():
            return
        kept = {_key(task['id']) for task in self.store.list('projects') if task.get('id')}
        for folder in self.root.iterdir():
            if not folder.is_dir() or folder.is_symlink() or not CLIP_ID.match(folder.name):
                continue
            if folder.name not in kept:
                shutil.rmtree(folder, ignore_errors=True)
                continue
            for part in folder.glob('*.work'):
                shutil.rmtree(part, ignore_errors=True)

    # ------------------------------------------------------------ what to draw
    def _saved(self, task_id):
        record = next((item for item in self.store.list('task_sims') if item.get('project_id') == task_id), None)
        environments = (record or {}).get('envs') or {}
        ordered = [environments.get(record.get('active'))] + list(environments.values()) if record else []
        return next((env['saved'] for env in ordered if isinstance(env, dict) and isinstance(env.get('saved'), dict)
                     and env['saved'].get('scene')), None)

    def _run(self, summaries):
        """The newest simulated run with a route: its full record. A run on a real robot is not drawn: where it
        was is told in that robot's own map, which is not the saved environment's."""
        for summary in sorted(summaries, key=lambda item: str(item.get('followed_at') or ''), reverse=True):
            if (summary.get('samples') or 0) < replay_path.MIN_SAMPLES or summary.get('simulated') is False or not summary.get('id'):
                continue
            record = self.store.get(run_records.DATA, summary['id'])       # one record at a time: they carry every sample
            if record and record.get('simulated') is True and replay_path.usable(record.get('samples')):
                return record
        return None

    def _folder(self, task_id, clip_id):
        return self.root / _key(task_id) / clip_id

    # ------------------------------------------------------------ the page asks
    def view(self, snapshot, have=''):
        """What the display shows in its middle for the task of ``snapshot`` (``task_display.snapshot``):
        ``{'state': 'ready'|'rendering'|'failed'|'none', …}``. Starts drawing a clip that is not there yet.
        ``have``: the clip the page already plays — it is not sent a second time."""
        from . import mujoco_sim
        task_id = snapshot['task']['id']
        saved = self._saved(task_id)
        if saved is None:
            return {'state': 'none', 'reason': NO_SCENE}
        record = self._run(snapshot.get('summaries') or [])
        if record is None:
            return {'state': 'none', 'reason': NO_ROUTE}
        if not mujoco_sim.engine_available():
            return {'state': 'none', 'reason': NO_ENGINE}
        if not (Path(str(saved.get('model_dir') or '')) / 'model.json').is_file():
            return {'state': 'none', 'reason': NO_MODEL}
        clip_id = _key(FORMAT, SIZE, saved.get('scene_id'), saved.get('built_at'), record['id'],
                       len(record.get('samples') or []), record.get('ended_at'))
        folder = self._folder(task_id, clip_id)
        about = {'id': clip_id, 'run_id': record['id'], 'operation_id': record.get('operation_id'),
                 'scene_id': saved.get('scene_id'), 'simulated': record.get('simulated') is True}
        if (folder / 'clip.json').is_file():
            if have == clip_id:
                return {**about, 'state': 'ready', 'same': True}
            try:
                clip = json.loads((folder / 'clip.json').read_text(encoding='utf-8'))
                return {**about, 'state': 'ready', 'frames': len(clip['frames']),
                        **{key: clip[key] for key in ('fps', 'size', 'speed', 'run_seconds', 'renderer', 'fovy', 'views',
                                                      'robot', 'robot_height', 'route', 'places')}}
            except OSError:
                return {**about, 'state': 'failed', 'error': '回放画面这次没有读出来，请再试一次', 'done': 0, 'total': 0}
            except (ValueError, KeyError, TypeError):
                with self.lock:
                    self.indexes.pop(clip_id, None)
                shutil.rmtree(folder, ignore_errors=True)       # a clip that cannot be understood is drawn again
        with self.lock:
            job = self.jobs.get(clip_id)
            if job is None and (folder / 'clip.json').is_file():           # finished between the look above and here
                return {**about, 'state': 'rendering', 'done': 1, 'total': 1, 'error': ''}
            if job is None:
                job = self.jobs[clip_id] = {'state': 'rendering', 'done': 0, 'total': 0, 'error': ''}
                threading.Thread(target=self._render, args=(task_id, clip_id, saved, record, job),
                                 name='nx-display-clip', daemon=True).start()
            return {**about, **job}

    def frame(self, clip_id, number):
        """One picture of a finished clip (JPEG bytes), or ``None``."""
        if not isinstance(clip_id, str) or not CLIP_ID.match(clip_id) or not isinstance(number, int):
            return None
        with self.lock:
            known = self.indexes.get(clip_id)
        if known is None:
            folder = next((path for path in self.root.glob('*/' + clip_id) if (path / 'clip.json').is_file()), None)
            if folder is None:
                return None
            try:
                known = (folder, json.loads((folder / 'clip.json').read_text(encoding='utf-8'))['frames'])
            except (OSError, ValueError, KeyError, TypeError):
                return None
            if not isinstance(known[1], list):
                return None
            with self.lock:
                self.indexes = {**{k: v for k, v in list(self.indexes.items())[-3:]}, clip_id: known}
        folder, index = known
        if not 0 <= number < len(index):
            return None
        entry = index[number]
        if not (isinstance(entry, list) and len(entry) == 2 and all(type(value) is int for value in entry)):
            return None
        offset, size = entry
        if not (0 < size <= MAX_FRAME_BYTES and offset >= 0):
            return None
        try:
            with open(folder / 'frames.bin', 'rb') as frames:
                frames.seek(offset)
                data = frames.read(size)
        except OSError:
            return None
        return data if len(data) == size and data[:2] == b'\xff\xd8' else None

    # ------------------------------------------------------------ drawing
    def _render(self, task_id, clip_id, saved, record, job):
        from . import mujoco_sim
        folder = self._folder(task_id, clip_id)
        work = folder.with_name(clip_id + '.work')
        try:
            shutil.rmtree(work, ignore_errors=True)
            work.mkdir(parents=True, mode=0o700)
            config = work / 'replay.json'
            config.write_text(json.dumps({
                'model_dir': saved['model_dir'], 'scene': saved['scene'], 'family': saved.get('family'),
                **({'pose': saved['pose']} if saved.get('pose') else {}),
                'assets_dir': str(self.platform.mujoco.assets_dir), 'samples': record.get('samples') or [],
                'size': list(SIZE)}, ensure_ascii=False), encoding='utf-8')
            child = subprocess.Popen(mujoco_sim.tool_command(['replay', str(config), str(work)]), env=runtime_bridge.child_env(),
                                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=str(work))
            timer = threading.Timer(RENDER_TIMEOUT_S, child.kill)
            timer.start()
            answer = {}
            try:
                for raw in child.stdout:
                    line = raw.decode('utf-8', 'replace')
                    if not line.startswith('@nx '):
                        continue
                    try:
                        said = json.loads(line[4:])
                    except ValueError:
                        continue
                    if 'ok' in said:
                        answer = said
                    elif isinstance(said.get('done'), int) and isinstance(said.get('total'), int):
                        job['done'], job['total'] = said['done'], said['total']
                child.wait()
            finally:
                timer.cancel()
                if child.poll() is None:                    # reading its answers failed: it is not left running
                    child.kill()
                    child.wait()
                child.stdout.close()
            if answer.get('ok') is not True or not (work / 'clip.json').is_file():
                raise RuntimeError(str(answer.get('error') or f'画面进程退出了（{child.returncode}）')[:300])
            config.unlink()
            with self.lock:                                 # one clip a task: the one before is not shown again
                for old in folder.parent.iterdir():
                    if not old.name.endswith('.work'):      # another clip of this task may be being drawn right now
                        self.indexes.pop(old.name, None)
                        shutil.rmtree(old, ignore_errors=True)
                work.rename(folder)
                self.jobs.pop(clip_id, None)
        except Exception as exc:                            # the page says why and offers to try again
            shutil.rmtree(work, ignore_errors=True)
            job['state'], job['error'] = 'failed', f'回放画面没有画出来：{str(exc)[:240]}'

    def retry(self, clip_id):
        with self.lock:
            if (self.jobs.get(clip_id) or {}).get('state') == 'failed':
                self.jobs.pop(clip_id)


_ATTRIBUTE = '_display_clips'


def of(platform):
    """The platform's clips (made on first use; ``service.py`` does not know this module)."""
    clips = getattr(platform, _ATTRIBUTE, None)
    if clips is None:
        clips = DisplayClips(platform)
        setattr(platform, _ATTRIBUTE, clips)
    return clips


def view(platform, parameters):
    from . import task_display
    snapshot = task_display.snapshot(platform, parameters)
    clips = of(platform)
    if parameters.get('retry'):
        clips.retry(required_text(parameters.get('retry'), '片段', 40))
    return clips.view(snapshot, str(parameters.get('have') or '')[:40])

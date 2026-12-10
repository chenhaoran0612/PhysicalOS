"""A duck's records from the real robot and its show script (issue #101, docs/WONDERDUCK_SKILLS.md).

The kit of a duck may bring two more files next to its packages:

* ``real.json`` (``wonderduck.real.v1``): every run on the real robot the training project kept a log of: the
  check before the run, each skill's time and largest tilt, whether it fell. Nothing in it was measured here;
* ``script.json`` (``wonderduck.script.v1``): the fixed show the real robot performs: the acts in order, the
  skills of each act, what the robot says.

This module reads them (what cannot be read is left out, never guessed) and puts them into the workspace:

* :meth:`DuckReal.setup` makes the whole set for the duck once: a simulated robot with its skills, the show
  as a task with its application (the steps are the script's skills in the script's order), and, when the
  account has the real robot, its recorded runs;
* :meth:`DuckReal.import_runs` writes the recorded real runs as run records of the real robot. They are
  marked as imported; the app did not start them and cannot repeat them.
"""
import hashlib
import json
import math
from datetime import datetime, timezone

from . import robot_model, robot_scope, run_records
from .errors import CodedError

REAL_FILE, SCRIPT_FILE = 'real.json', 'script.json'
REAL_SCHEMA, SCRIPT_SCHEMA = 'wonderduck.real.v1', 'wonderduck.script.v1'
MAX_BYTES = 8 * 1024 * 1024
MAX_RUNS, MAX_STEPS, MAX_PARTS, MAX_SAMPLES, MAX_ACTS = 500, 60, 12, 600, 40
KINDS = ('show', 'skill', 'check', 'voice')
STATUSES = ('succeeded', 'failed', 'blocked', 'unknown')
STEP_STATUSES = ('succeeded', 'failed', 'called')
IMPORT_NOTE = '这条记录是从真机上留下的运行记录导入的，不是这个应用发起的运行。'
STEP_TIMEOUT_S = 120
AROUND = ('get_up', 'rest')
APP_VERSION = '1.0.0'


def _load(path, schema):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
            return None
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get('schema') == schema else None


def _text(value, limit=200):
    return value[:limit] if isinstance(value, str) else ''


def _number(value, low=None, high=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if (low is not None and value < low) or (high is not None and value > high):
        return None
    return value


def _when(value):
    """An ISO time as the store keeps times (UTC), or ''."""
    try:
        at = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return ''
    return at.astimezone(timezone.utc).isoformat() if at.tzinfo else ''


def _step(row):
    if not isinstance(row, dict) or not _text(row.get('skill'), 60):
        return None
    parts = []
    for part in (row.get('parts') if isinstance(row.get('parts'), list) else [])[:MAX_PARTS]:
        if isinstance(part, dict) and _text(part.get('name'), 60):
            parts.append({'name': _text(part['name'], 60), 'seconds': _number(part.get('seconds'), 0, 3600),
                          'max_tilt_deg': _number(part.get('max_tilt_deg'), 0, 180)})
    return {'skill': _text(row['skill'], 60), 'title': _text(row.get('title'), 60) or _text(row['skill'], 60),
            'status': row.get('status') if row.get('status') in STEP_STATUSES else 'succeeded',
            'seconds': _number(row.get('seconds'), 0, 3600), 'max_tilt_deg': _number(row.get('max_tilt_deg'), 0, 180),
            'moved_m': _number(row.get('moved_m'), 0, 1000), 'turned_deg': _number(row.get('turned_deg'), -1e5, 1e5),
            'fell_at_s': _number(row.get('fell_at_s'), 0, 3600), 'line': _text(row.get('line')), 'parts': parts}


def _sample(row):
    t = _number(row.get('t'), 0, 86400) if isinstance(row, dict) else None
    if t is None:
        return None
    out = {'t': round(t, 2)}
    for key, low, high in (('x', -1e4, 1e4), ('y', -1e4, 1e4), ('yaw', -1e3, 1e3), ('tilt_deg', 0, 180), ('volt', 0, 100), ('hottest_c', -50, 200)):
        value = _number(row.get(key), low, high)
        if value is not None:
            out[key] = value
    return out


def read_real(path):
    """The recorded real runs of a kit: ``{'robot', 'source', 'generated_at', 'runs': [...]}``, oldest first, or None."""
    data = _load(path, REAL_SCHEMA)
    if data is None or not isinstance(data.get('runs'), list):
        return None
    runs, seen = [], set()
    for row in data['runs'][:MAX_RUNS]:
        key = _text(row.get('id'), 120) if isinstance(row, dict) else ''
        started = _when(row.get('started_at')) if key else ''
        if not key or key in seen or not started or row.get('kind') not in KINDS:
            continue
        seen.add(key)
        steps = [s for s in (_step(r) for r in (row.get('steps') if isinstance(row.get('steps'), list) else [])[:MAX_STEPS]) if s]
        samples = [s for s in (_sample(r) for r in (row.get('samples') if isinstance(row.get('samples'), list) else [])[:MAX_SAMPLES]) if s]
        runs.append({'id': key, 'kind': row['kind'], 'started_at': started, 'title': _text(row.get('title'), 120) or key,
                     'status': row.get('status') if row.get('status') in STATUSES else 'unknown',
                     'fallen': row.get('fallen') is True, 'blocked': _text(row.get('blocked'), 200),
                     'battery_v': _number(row.get('battery_v'), 0, 100), 'hottest_servo_c': _number(row.get('hottest_servo_c'), -50, 200),
                     'duration_s': _number(row.get('duration_s'), 0, 86400), 'variant': _text(row.get('variant'), 40),
                     'steps': steps, 'samples': samples})
    if not runs:
        return None
    robot = data.get('robot') if isinstance(data.get('robot'), dict) else {}
    return {'robot': {'serial': _text(robot.get('serial'), 60)}, 'source': _text(data.get('source'), 300),
            'generated_at': data.get('generated_at') if isinstance(data.get('generated_at'), (int, float)) else None,
            'runs': sorted(runs, key=lambda r: r['started_at'])}


def read_script(path):
    """The fixed show of a kit: ``{'title', 'about', 'source', 'open', 'close', 'acts', 'skills'}`` or None."""
    data = _load(path, SCRIPT_SCHEMA)
    table = data.get('skills') if data else None
    if not isinstance(table, dict) or not isinstance(data.get('acts'), list):
        return None
    skills = {}
    for name, row in table.items():
        if isinstance(name, str) and isinstance(row, dict) and _text(row.get('title'), 60):
            skills[name] = {'title': _text(row['title'], 60), 'about': _text(row.get('about'), 300), 'seconds': _number(row.get('seconds'), 0, 3600),
                            'trained': row.get('trained') is True,
                            'lines': [_text(line) for line in (row.get('lines') if isinstance(row.get('lines'), list) else [])[:6] if _text(line)]}
    names = lambda value: [name for name in (value if isinstance(value, list) else []) if name in skills]   # noqa: E731
    acts = []
    for act in data['acts'][:MAX_ACTS]:
        if isinstance(act, dict) and names(act.get('skills')) and isinstance(act.get('number'), int) and not isinstance(act.get('number'), bool):
            acts.append({'number': act['number'], 'title': _text(act.get('title'), 60), 'skills': names(act['skills'])})
    if not acts:
        return None
    return {'title': _text(data.get('title'), 60) or '演出', 'about': _text(data.get('about'), 400), 'source': _text(data.get('source'), 300),
            'open': names(data.get('open')), 'close': names(data.get('close')), 'acts': acts, 'skills': skills}


def of_skill(real, skill):
    """How ``skill`` went on the real robot, newest first: one row per run that has it."""
    rows = []
    for run in (real or {}).get('runs', []):
        for step in run['steps']:
            if step['skill'] == skill and step['status'] != 'called':
                rows.append({'run': run['id'], 'kind': run['kind'], 'started_at': run['started_at'], 'title': run['title'],
                             'variant': run['variant'], 'status': step['status'], 'seconds': step['seconds'],
                             'max_tilt_deg': step['max_tilt_deg'], 'moved_m': step['moved_m'], 'turned_deg': step['turned_deg'],
                             'fell_at_s': step['fell_at_s'], 'battery_v': run['battery_v'], 'hottest_servo_c': run['hottest_servo_c']})
                break
    rows.reverse()
    return {'runs': rows, 'passed': sum(1 for r in rows if r['status'] == 'succeeded'), 'total': len(rows),
            'source': (real or {}).get('source', ''), 'serial': ((real or {}).get('robot') or {}).get('serial', '')} if rows else None


def script_steps(script):
    """The skills of the show in the order an application runs them: get up, every act, sit down and let go.
    (The real flow also sits down first; a simulated robot starts standing, so that step is not repeated.)"""
    opening = [name for name in script['open'] if name not in script['close']]
    names = opening + [name for act in script['acts'] for name in act['skills']] + script['close']
    return [name for index, name in enumerate(names) if index == 0 or names[index - 1] != name]


def _speeds(samples):
    """The samples with a ground speed from one position to the next (the trace has positions, not speeds)."""
    out, before = [], None
    for sample in samples:
        row = {key: sample[key] for key in ('t', 'x', 'y', 'yaw') if key in sample}
        if before is not None and 'x' in row and 'x' in before and row['t'] > before['t']:
            row['speed'] = round(math.hypot(row['x'] - before['x'], row['y'] - before['y']) / (row['t'] - before['t']), 3)
        if len(row) > 1:
            out.append(row)
            before = row
    return out


def _step_detail(step):
    words = []
    if step['seconds'] is not None:
        words.append(f"用时 {step['seconds']:g} 秒")
    if step['max_tilt_deg'] is not None:
        words.append(f"最大倾斜 {step['max_tilt_deg']:g}°")
    if step['fell_at_s'] is not None:
        words.append(f"第 {step['fell_at_s']:g} 秒摔倒")
    return '，'.join(words)


class DuckReal:
    def __init__(self, platform, kit):
        self.platform, self.store, self.kit = platform, platform.store, kit

    # ------------------------------------------------------------------ what the kit brings
    def real(self):
        return read_real(self.kit._dir() / REAL_FILE)

    def script(self):
        return read_script(self.kit._dir() / SCRIPT_FILE)

    def of_skill(self, skill):
        return of_skill(self.real(), skill)

    def _product(self):
        return {'vendor': self.kit.p.VENDOR, 'model': self.kit.p.MODEL}

    def _mine(self, record):
        return robot_model.key(robot_model.of(record)) == robot_model.key(self._product())

    def _robots(self, simulated):
        found = [r for r in self.store.list('robots') if robot_scope.is_home(r.get('project_id')) and bool(r.get('sim')) == simulated
                 and ((r.get('sim') or {}).get('profile_id') == self.kit.p.PROFILE_ID if simulated else self._mine(r))]
        return sorted(found, key=lambda r: (r.get('created_at', ''), r['id']))

    def _skills(self):
        """``{skill name in the script: skill record}`` of this brand and model (the newest record of each)."""
        prefix, out = self.kit.p.SKILL_PREFIX, {}
        for record in sorted(self.store.list('skills'), key=lambda s: (s.get('created_at', ''), s['id'])):
            entry = record.get('entrypoint') or ''
            if robot_scope.is_home(record.get('project_id')) and entry.startswith(prefix) and self._mine(record):
                out[entry[len(prefix):]] = record
        return out

    def overview(self, _p=None):
        """What the page says about the set (route ``duck/set``): what the kit brings and what the account has."""
        real, script = self.real(), self.script()
        task, application = self._task(script) if script else (None, None)
        runs = [r for r in (real or {}).get('runs', []) if r['kind'] != 'voice']
        return {'kit': self.kit.p.PROFILE_ID, 'vendor': self.kit.p.VENDOR, 'model': self.kit.p.MODEL,
                'script': script, 'real': {'runs': len(runs), 'serial': real['robot']['serial'], 'source': real['source'],
                                           'kinds': {kind: sum(1 for r in real['runs'] if r['kind'] == kind) for kind in KINDS}} if real else None,
                'sim_robot_id': next((r['id'] for r in self._robots(True)), ''), 'real_robot_id': next((r['id'] for r in self._robots(False)), ''),
                'task_id': task['id'] if task else '', 'application_id': application['id'] if application else '',
                'imported': sum(1 for op in self.store.list('operations') if op.get('imported') == self.kit.p.PROFILE_ID)}

    # ------------------------------------------------------------------ the whole set, once
    def _task(self, script):
        name = f"{self.kit.p.MODEL} {script['title']}"
        task = next((p for p in self.store.list('projects') if p.get('name') == name and not robot_scope.is_home(p['id'])), None)
        application = None
        if task:
            bound = {b['application_id'] for b in self.store.list('task_applications') if b.get('project_id') == task['id']}
            application = next((a for a in self.store.list('applications') if a['id'] in bound and a.get('name') == name), None)
        return task, application

    def setup(self, p=None):
        """Make the duck's whole set (route ``duck/setup``). What is there already is kept, so asking again adds
        only what is missing. Returns what there is now and what could not be done."""
        script = self.script()
        if script is None:
            raise CodedError(f'这个安装里没有「{self.kit.p.VENDOR} {self.kit.p.MODEL}」的演出流程，不能建立它的任务', 'duck_script_missing')
        notes = []
        robots = self._robots(True)
        robot = robots[0] if robots else self.platform.add_sim_robot({'profile_id': self.kit.p.PROFILE_ID, 'project_id': robot_scope.HOME})
        robot = self.store.get('robots', robot['id'])
        if robot.get('endpoint'):
            self.kit.bind_skills(robot['id'])               # a robot added before this version gets the skills it lacks
        skills, wanted = self._skills(), script_steps(script)
        missing = [script['skills'][name]['title'] for name in dict.fromkeys(wanted) if name not in skills]
        if missing:
            notes.append('这些技能还没有装到仿真机器人上，应用里没有它们：' + '、'.join(missing)
                         + ('。仿真机器人还没有启动好，启动后再建立一次。' if not robot.get('endpoint') else '。'))
        task, application = self._task(script)
        name = f"{self.kit.p.MODEL} {script['title']}"
        if task is None:
            task = self.platform.add_project({'name': name, 'objective': script['about'] or name, 'robot_id': robot['id']})
        steps = [{'skill_id': skills[n]['id'], 'parameters': {}, 'timeout_s': STEP_TIMEOUT_S} for n in wanted if n in skills]
        if application is None and steps:
            application = self.platform.model_skills.create({'task_id': task['id'], 'robot_id': robot['id'], 'name': name,
                                                             'version': APP_VERSION, 'steps': steps,
                                                             'intro': script['about'][:200]})     # issue #104
        elif application is not None and len(application.get('steps') or []) < len(steps):
            notes.append('演出应用是在这些技能加入之前建立的，步骤比现在的演出流程少；可以在应用页修订它。')
        imported = None
        if self._robots(False):
            imported = self.import_runs({'application_id': application['id'] if application else ''})
            try:                                    # issue #104: a real duck that is linked gets its show files and skills
                ready = self.kit.real_body().prepare({})
                if not ready['ready']:
                    notes.append('真机上还缺一些表演文件、声音或技能（「能力与技能」里会少这几个，缺声音时运行不说话）；再建立一次会重新送。')
            except CodedError as exc:
                if exc.code != 'duck_real_not_linked':
                    notes.append(str(exc))
        else:
            notes.append(f'账号里还没有真机「{self.kit.p.VENDOR} {self.kit.p.MODEL}」：接入真机后再建立一次，真机上的运行记录会挂到它名下。')
        self.platform.audit('duck.set_made', {'kit': self.kit.p.PROFILE_ID, 'task_id': task['id'], 'robot_id': robot['id']}, task['id'])
        return {**self.overview(), 'steps': len(steps), 'missing': missing, 'notes': notes, 'imported_now': imported}

    # ------------------------------------------------------------------ the recorded real runs
    def _key(self, robot, run):
        return 'real-' + hashlib.sha256(f"{robot['id']}\n{run['id']}".encode()).hexdigest()[:12]

    def _records(self, robot, run, application_id, around=AROUND):
        main = [s for s in run['steps'] if s['skill'] not in around]
        single = run['kind'] == 'skill' and len({s['skill'] for s in main}) == 1
        status = {'succeeded': 'succeeded', 'failed': 'failed', 'blocked': 'failed'}.get(run['status'], 'unknown')
        ended = datetime.fromisoformat(run['started_at']).timestamp() + (run['duration_s'] or 0)
        finished = datetime.fromtimestamp(ended, timezone.utc).isoformat()
        error = run['blocked'] or ('机器人摔倒了' if run['fallen'] else '')
        operation = {'id': self._key(robot, run), 'project_id': robot_scope.HOME, 'robot_id': robot['id'],
                     'kind': 'skill_run' if single else 'onsite', 'status': status, 'created_at': run['started_at'], 'finished_at': finished,
                     'simulated': False, 'imported': self.kit.p.PROFILE_ID, 'source_run': run['id'], 'title': run['title'],
                     **({'skill_id': self.kit.p.SKILL_PREFIX + main[0]['skill']} if single else {}),
                     **({'application_id': application_id} if application_id else {}), **({'error': error} if error else {})}
        words = [IMPORT_NOTE, run['title']]
        if run['battery_v'] is not None:
            words.append(f"开跑前电压 {run['battery_v']:g} V")
        if run['hottest_servo_c'] is not None:
            words.append(f"舵机最高 {run['hottest_servo_c']:g} °C")
        events = [{'type': 'step', 'ts': run['started_at'], 'message': f"{s['title']}：{_step_detail(s)}"[:300], 'status': s['status'], 'index': i}
                  for i, s in enumerate(run['steps'])]
        samples = _speeds(run['samples'])
        record = {'id': 'run-' + operation['id'], 'project_id': robot_scope.HOME, 'operation_id': operation['id'], 'robot_id': robot['id'],
                  'kind': operation['kind'], 'run_id': run['id'], 'simulated': False, 'state': 'final', 'samples': samples, 'events': events,
                  'steps': [{'name': s['title'], 'status': s['status'], 'detail': _step_detail(s)} for s in run['steps']],
                  'sample_interval_s': None, 'followed_at': finished, 'finished_at': finished, 'run_status': status,
                  'target': run['title'], 'run_kind': run['kind'], 'progress': 1.0 if status == 'succeeded' else None,
                  'stop_reason': '', 'error': error, 'started_at': run['started_at'], 'ended_at': finished, 'duration_s': run['duration_s'],
                  'distance_m': run_records.distance(samples), 'note': '。'.join(words) + '。', 'imported': True}
        return operation, record

    def import_runs(self, p=None):
        """Write the kit's recorded real runs as run records of the account's real robot (route ``duck/real/import``).
        A run already imported is left as it is. Voice sessions are not runs and are not imported."""
        p = p if isinstance(p, dict) else {}
        real = self.real()
        if real is None:
            raise CodedError(f'这个安装里没有「{self.kit.p.VENDOR} {self.kit.p.MODEL}」的真机运行记录', 'duck_real_missing')
        robots = self._robots(False)
        robot = next((r for r in robots if r['id'] == p.get('robot_id')), None) if p.get('robot_id') else (robots[0] if robots else None)
        if robot is None:
            raise CodedError(f'账号里没有真机「{self.kit.p.VENDOR} {self.kit.p.MODEL}」，请先在「我的机器人」里接入它', 'duck_real_robot_missing')
        application_id = p.get('application_id') if isinstance(p.get('application_id'), str) else ''
        if application_id and not any(a['id'] == application_id for a in self.store.list('applications')):
            application_id = ''
        if not application_id:
            script = self.script()
            application = self._task(script)[1] if script else None
            application_id = application['id'] if application else ''
        have = {op['id'] for op in self.store.list('operations')}
        script = self.script()
        around = tuple(script['open'] + script['close']) if script else AROUND      # getting up and sitting down are not what a run was for
        added = 0
        with self.store.atomic():
            for run in real['runs']:
                if run['kind'] == 'voice':
                    continue
                operation, record = self._records(robot, run, application_id, around)
                if operation['id'] in have:
                    continue
                self.store.put('operations', operation)
                self.store.put(run_records.DATA, record)
                self.store.put(run_records.KIND, {**run_records.summary(record), 'project_id': record['project_id']})
                added += 1
        if added:
            self.platform.audit('duck.real_imported', {'kit': self.kit.p.PROFILE_ID, 'robot_id': robot['id'], 'runs': added}, robot.get('project_id'))
        return {'robot_id': robot['id'], 'added': added, 'runs': sum(1 for r in real['runs'] if r['kind'] != 'voice')}

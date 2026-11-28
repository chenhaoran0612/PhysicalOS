"""What the account used of models and compute (issue #88, docs/COMPUTE_STATS.md).

平台模型与算力 used to count the platform's resource catalogue, which is empty until an operator
publishes resources: four zeros. It now shows what was recorded on this computer, for every task:

* **inference** — the Tokens the 工程助手 sessions report (``agent_sessions.usage``), in all and per model;
* **agent** — those sessions: how many, how they stand, what they were for;
* **simulation** — the simulated robots, the runs on them that were followed (``run_records``), the
  model evaluations run in the simulation (``hub_evaluations`` of mode ``run``) and the saved
  environments of the tasks (``task_sims``);
* **training** — the rounds of improvement and the model versions that say how they were trained
  (``hub_rounds``, ``hub_versions`` with an ``origin``). Training itself runs outside the app, so
  what it cost there is known only as far as a version says it (training steps, CPU/GPU).

Nothing is estimated: a figure is a count or a sum of what a record holds. The figures are asked
for by the page (route ``compute-stats/overview``) and are not part of ``/api/state``.
"""
import json
import sqlite3
from datetime import datetime, timezone

from . import robot_scope

SOURCES = ('sessions', 'runs', 'robots', 'evaluations', 'rounds', 'versions', 'models', 'task_sims', 'projects')
ROWS_MAX = 300                      # rows the list is given, newest first
ACTIVE = ('starting', 'running', 'waiting_input', 'cancelling')     # as brainos.engineering.ACTIVE
MODE_NAMES = {'discovery': '本体调查', 'engineering': '工程任务', 'repair': '硬件修复'}
OPEN_ROUNDS = ('baseline', 'diagnose', 'training', 'candidate', 'review')       # as brainos.model_hub.OPEN
USAGE = (('tokens', 'totalTokens'), ('input', 'inputTokens'), ('cached', 'cachedInputTokens'),
         ('output', 'outputTokens'), ('reasoning', 'reasoningOutputTokens'))
TEXT_MAX = 200
# What a row or a figure needs of a session. A session also keeps its events (up to 200, long ones) and its
# prompt: they are not read, so asking every few seconds does not parse them.
SESSION_FIELDS = ('id', 'project_id', 'mode', 'model', 'name', 'status', 'usage', 'usage_earlier', 'created_at')


def _count(value):
    """A count a record holds, or 0 when it is not one."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _seconds(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else 0.0


def _text(value):
    return str(value)[:TEXT_MAX] if isinstance(value, (str, int, float)) and not isinstance(value, bool) else ''


def _dicts(value):
    """The records of a list: what is not a record (a hand-edited or damaged row) is left out."""
    return [item for item in value if isinstance(item, dict)] if isinstance(value, (list, tuple)) else []


def _key(value):
    """An id as it can be looked up: text, or None."""
    return value if isinstance(value, str) else None


def _when(record):
    """When a run happened, as the other records say it (ISO text): when it was followed, else its start."""
    if isinstance(record.get('followed_at'), str) and record['followed_at']:
        return record['followed_at']
    started = record.get('started_at')
    if isinstance(started, str):
        return started
    if isinstance(started, (int, float)) and not isinstance(started, bool):
        try:
            return datetime.fromtimestamp(started, timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError):
            return ''
    return ''


def _usage(session):
    """What a session used: its current run (``usage``) and, once it was continued, its earlier runs.

    Continuing a session starts its ``usage`` again from nothing (brainos.engineering). Issue #93 keeps what the
    earlier runs used in ``usage_earlier`` (the same keys); a session without it has only its current run."""
    parts = [part for part in (session.get('usage'), session.get('usage_earlier')) if isinstance(part, dict)]
    return {name: sum(_count(part.get(key)) for part in parts) for name, key in USAGE}


def _inference(sessions):
    total, models, used = {name: 0 for name, _ in USAGE}, {}, 0
    for session in sessions:
        usage = _usage(session)
        if not usage['tokens']:
            continue
        used += 1
        for name in total:
            total[name] += usage[name]
        entry = models.setdefault(_text(session.get('model')), {'sessions': 0, 'tokens': 0})
        entry['sessions'] += 1
        entry['tokens'] += usage['tokens']
    ranked = sorted(models.items(), key=lambda item: (-item[1]['tokens'], item[0]))
    return {**total, 'sessions': used, 'models': [{'model': model, **entry} for model, entry in ranked]}


def _agent(sessions):
    modes = {}
    for session in sessions:
        mode = _text(session.get('mode')) or 'engineering'
        modes[mode] = modes.get(mode, 0) + 1
    standing = [session.get('status') for session in sessions]
    return {'sessions': len(sessions), 'active': sum(1 for s in standing if s in ACTIVE),
            **{key: standing.count(key) for key in ('completed', 'failed', 'interrupted')},
            'modes': [{'mode': mode, 'name': MODE_NAMES.get(mode, mode), 'sessions': n}
                      for mode, n in sorted(modes.items(), key=lambda item: (-item[1], item[0]))]}


def _simulation(runs, robots, evaluations, task_sims):
    simulated = [robot for robot in robots if isinstance(robot.get('sim'), dict)]
    cases = [case for evaluation in evaluations for case in _dicts(evaluation.get('cases'))]
    seconds = sum(_seconds(run.get('duration_s')) for run in runs) + sum(_seconds(case.get('duration_s')) for case in cases)
    environments = sum(1 for sim in task_sims if isinstance(sim.get('envs'), dict) for env in sim['envs'].values() if isinstance(env, dict) and env.get('saved'))
    return {'robots': len(simulated), 'running': sum(1 for robot in simulated if robot['sim'].get('state') == 'running'),
            'runs': len(runs), 'succeeded': sum(1 for run in runs if run.get('run_status') == 'succeeded'),
            'seconds': round(seconds, 1), 'evaluations': len(evaluations), 'cases': len(cases), 'environments': environments}


def _training(rounds, versions):
    return {'rounds': len(rounds), 'open': sum(1 for r in rounds if r.get('status') in OPEN_ROUNDS),
            'accepted': sum(1 for r in rounds if r.get('status') == 'accepted'), 'versions': len(versions),
            'steps': sum(_count(v['origin'].get('steps')) for v in versions),
            'models': len({_key(r.get('model_id')) for r in rounds} | {_key(v.get('model_id')) for v in versions})}


def _rows(sessions, runs, evaluations, rounds, versions, names):
    """One row per record, with only what the list shows."""
    rows = []
    for session in sessions:
        tokens, mode = _usage(session)['tokens'], _text(session.get('mode')) or 'engineering'
        rows.append({'type': 'session', 'id': session.get('id'), 'categories': ['agent', 'inference'] if tokens else ['agent'],
                     'at': _text(session.get('created_at')), 'name': _text(session.get('name')), 'mode': mode,
                     'mode_name': MODE_NAMES.get(mode, mode), 'model': _text(session.get('model')), 'tokens': tokens,
                     'status': _text(session.get('status')), 'task': names['projects'].get(_key(session.get('project_id')), '')})
    for run in runs:
        rows.append({'type': 'run', 'id': run.get('id'), 'categories': ['simulation'], 'at': _when(run), 'kind': _text(run.get('kind')),
                     'target': _text(run.get('target')), 'robot': names['robots'].get(_key(run.get('robot_id')), ''),
                     'duration_s': run.get('duration_s') if _seconds(run.get('duration_s')) else None,
                     'status': 'following' if run.get('state') == 'following' else _text(run.get('run_status')),
                     'operation_id': _text(run.get('operation_id'))})
    for evaluation in evaluations:
        cases = _dicts(evaluation.get('cases'))
        rows.append({'type': 'evaluation', 'id': evaluation.get('id'), 'categories': ['simulation'], 'at': _text(evaluation.get('created_at')),
                     'model_name': names['models'].get(_key(evaluation.get('model_id')), ''), 'status': _text(evaluation.get('status')),
                     'passed': _count(evaluation.get('passed')), 'total': _count(evaluation.get('total')), 'cases': len(cases),
                     'duration_s': round(sum(_seconds(case.get('duration_s')) for case in cases), 1) or None})
    for record in rounds:
        rows.append({'type': 'round', 'id': record.get('id'), 'categories': ['training'], 'at': _text(record.get('created_at')),
                     'model_name': names['models'].get(_key(record.get('model_id')), ''), 'number': _count(record.get('number')),
                     'status': _text(record.get('status'))})
    for version in versions:
        origin = version['origin']
        rows.append({'type': 'version', 'id': version.get('id'), 'categories': ['training'], 'at': _text(version.get('created_at')),
                     'model_name': names['models'].get(_key(version.get('model_id')), ''), 'label': _text(version.get('label')),
                     'steps': _count(origin.get('steps')), 'device': _text(origin.get('device'))})
    return sorted(rows, key=lambda row: row['at'], reverse=True)


def build(given):
    """The figures and the rows from the records (``SOURCES``: lists of records as the store keeps them)."""
    given = {kind: _dicts(given.get(kind)) for kind in SOURCES}
    sessions = given['sessions']
    runs = [run for run in given['runs'] if run.get('simulated') is True]
    evaluations = [e for e in given['evaluations'] if e.get('mode') == 'run']
    versions = [v for v in given['versions'] if isinstance(v.get('origin'), dict) and v['origin']]
    rounds = given['rounds']
    names = {kind: {_key(record.get('id')): _text(record.get('name')) for record in given[kind]} for kind in ('projects', 'robots', 'models')}
    rows = _rows(sessions, runs, evaluations, rounds, versions, names)
    return {'inference': _inference(sessions), 'agent': _agent(sessions),
            'simulation': _simulation(runs, given['robots'], evaluations, given['task_sims']),
            'training': _training(rounds, versions), 'records': rows[:ROWS_MAX], 'records_total': len(rows)}


class ComputeStats:
    def __init__(self, platform):
        self.platform, self.store = platform, platform.store

    def _models(self):
        """Names of the model library's models: the saved ones and the Microduck's skill models, which are not saved."""
        from . import duck_kit
        hub = self.platform.model_hub
        return self.store.list('hub_models') + [hub._duck_model(show) for show in duck_kit.SHOWS]

    def _sessions(self):
        """Every session with only ``SESSION_FIELDS`` (picked by SQLite, so the events are not parsed)."""
        picked = ', '.join(f"'{field}', json_extract(payload, '$.{field}')" for field in SESSION_FIELDS)
        try:
            with self.store.lock:
                rows = self.store.db.execute(f"SELECT json_object({picked}) FROM objects WHERE kind='agent_sessions' ORDER BY rowid DESC").fetchall()
            return [json.loads(row[0]) for row in rows]
        except (sqlite3.Error, ValueError):         # an SQLite without the JSON functions, or a row it cannot read
            return [{field: session.get(field) for field in SESSION_FIELDS} for session in self.store.list('agent_sessions')]

    def overview(self, p=None):
        """Route ``compute-stats/overview``: the account's figures, of every task."""
        robots = [{'id': robot['id'], 'name': robot.get('name'), 'sim': self.platform.sims.process_view(robot) if robot.get('sim') else None}
                  for robot in self.store.list('robots')]
        return build({'sessions': self._sessions(), 'runs': self.store.list('run_records'), 'robots': robots,
                      'evaluations': self.store.list('hub_evaluations'), 'rounds': self.store.list('hub_rounds'),
                      'versions': self.store.list('hub_versions'), 'models': self._models(),
                      'task_sims': self.store.list('task_sims'), 'projects': robot_scope.tasks(self.store.list('projects'))})   # the robots' home is not a task

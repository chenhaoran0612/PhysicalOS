"""Issue #94 — what this application shares with the cloud's open platform (docs/OPEN_PLATFORM.md).

``collect(platform)`` turns the account's own records into the summaries third parties may read:
names, states, times and counts. It never includes an address, a port, a user name, a token, a key,
a password, a file path, a parameter value, a log or an error text of a device, and it leaves out
the records that hold those entirely (connections, secrets, services, model settings).

Pure reading: nothing is written and no device is asked.
"""
import json
import re
from datetime import datetime

from . import robot_scope

# The kinds, in the order the cloud's catalogue lists them (cloud/neuxmind_cloud/open_catalog.py).
KINDS = ('tasks', 'applications', 'robots', 'runs', 'simulations', 'models', 'datasets', 'training-jobs', 'usage')
MAX_PER_KIND = 2000            # newest first; what is older is not shared
MAX_TEXT, MAX_LIST = 2000, 100
MAX_DATA_BYTES = 12 * 1024     # the cloud accepts 16 KiB
_ID = re.compile(r'[A-Za-z0-9_.:@-]{1,100}')
_IPV4 = re.compile(r'\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?')
_IPV4_INSIDE = re.compile(r'(?<!\d)\d{1,3}(?:\.\d{1,3}){3}(?!\d)')
_IPV6_INSIDE = re.compile(r'[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,}')
_LABEL = re.compile(r'[A-Za-z0-9._+-]{1,40}')        # a format or a version as a label, not a sentence that could hold a path
_HOSTLIKE = re.compile(r'[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?::\d+)?')     # ends like a host name: robot.local, dog.lab.example.com:22


def _text(value, limit=MAX_TEXT):
    return value.replace('\x00', '')[:limit] if isinstance(value, str) else ''


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value \
        and abs(value) < 1e15 else None


def epoch(value):
    """A time of a record (ISO text or seconds) as seconds, or None."""
    number = _number(value)
    if number is not None:
        return float(number) if 0 <= number < 1e11 else None
    if isinstance(value, str) and value:
        try:
            at = datetime.fromisoformat(value).timestamp()
        except (ValueError, OverflowError, OSError):
            return None
        return at if 0 <= at < 1e11 else None
    return None


def _label(value):
    return value if isinstance(value, str) and _LABEL.fullmatch(value) else ''


def _product(value):
    if not isinstance(value, dict):
        return None
    vendor, model = _text(value.get('vendor'), 100), _text(value.get('model'), 100)
    return {'vendor': vendor, 'model': model} if vendor or model else None


def looks_like_address(name):
    """A robot nobody named is called by its address, and some names carry one ("dog 10.0.0.8"): such a name is not shared."""
    name = name.strip()
    return bool(_IPV4_INSIDE.search(name) or _IPV6_INSIDE.search(name) or '/' in name or '\\' in name
                or any(_HOSTLIKE.fullmatch(word) for word in re.split(r'[\s()（）\[\]，,]+', name) if '.' in word)
                or name.startswith(('http://', 'https://', 'ssh://')) or '@' in name)


def _record(record_id, title='', status='', task_id='', updated_at=None, data=None):
    """One record as the cloud takes it, or None when it has no id the cloud accepts."""
    if not isinstance(record_id, str) or not _ID.fullmatch(record_id):
        return None
    data = {key: value for key, value in (data or {}).items() if value not in (None, '', [], {})}
    if len(json.dumps(data, ensure_ascii=False).encode()) > MAX_DATA_BYTES:
        data = {key: value for key, value in data.items() if not isinstance(value, (list, dict, str)) or
                len(json.dumps(value, ensure_ascii=False).encode()) <= 1024}
    record = {'id': record_id, 'title': _text(title, 200), 'status': _text(status, 40), 'data': data}
    if isinstance(task_id, str) and _ID.fullmatch(task_id) and task_id != robot_scope.HOME:
        record['task_id'] = task_id
    at = epoch(updated_at)
    if at is not None:
        record['updated_at'] = at
    return record


def _kept(records):
    return [record for record in records if record is not None][:MAX_PER_KIND]


def _rows(store, kind):
    return [row for row in store.list(kind) if isinstance(row, dict)]


# ---------------------------------------------------------------- one kind each
def tasks(store):
    bound = {}
    for binding in _rows(store, 'task_applications'):
        bound.setdefault(binding.get('project_id'), []).append(_text(binding.get('application_id'), 100))
    return _kept(_record(p.get('id'), p.get('name'), p.get('status'), '', p.get('updated_at') or p.get('created_at'),
                         {'objective': _text(p.get('objective')), 'created_at': epoch(p.get('created_at')),
                          'applications': sorted(filter(None, bound.get(p.get('id'), [])))[:MAX_LIST]})
                 for p in robot_scope.tasks(_rows(store, 'projects')))


def applications(store):
    used = {}
    for binding in _rows(store, 'task_applications'):
        used.setdefault(binding.get('application_id'), []).append(_text(binding.get('project_id'), 100))
    out = []
    for app in _rows(store, 'applications'):
        steps = [{'skill_id': _text(step.get('skill_id'), 100), 'name': _text(step.get('name'), 100),
                  'timeout_s': _number(step.get('timeout_s'))}
                 for step in app.get('steps') or [] if isinstance(step, dict)][:MAX_LIST]
        out.append(_record(app.get('id'), app.get('name'), app.get('status'), '', app.get('updated_at') or app.get('created_at'),
                           {'version': _text(app.get('version'), 50), 'product': _product(app.get('product')),
                            'steps': steps, 'failure_policy': _text(app.get('failure_policy'), 40),
                            'tasks': sorted(filter(None, used.get(app.get('id'), [])))[:MAX_LIST],
                            'created_at': epoch(app.get('created_at'))}))
    return _kept(out)


def robots(store):
    out = []
    for robot in _rows(store, 'robots'):
        name = _text(robot.get('name'), 200)
        capabilities = robot.get('capabilities')
        out.append(_record(robot.get('id'), '' if looks_like_address(name) else name, robot.get('status'), '',
                           robot.get('updated_at') or robot.get('created_at'),
                           {'family': _text(robot.get('family'), 40), 'product': _product(robot.get('product')),
                            'simulated': bool(robot.get('sim')),
                            'onboarding_status': _text(robot.get('onboarding_status'), 40),
                            'capabilities': len(capabilities) if isinstance(capabilities, (list, dict)) else None}))
    return _kept(out)


def runs(store):
    out = []
    for run in _rows(store, 'run_records'):
        out.append(_record(run.get('id'), run.get('target'), run.get('state'), run.get('project_id'),
                           run.get('ended_at') or run.get('started_at'),
                           {'kind': _text(run.get('kind'), 40), 'robot_id': _text(run.get('robot_id'), 100),
                            'run_status': _text(run.get('run_status'), 40), 'progress': _number(run.get('progress')),
                            'stop_reason': _text(run.get('stop_reason'), 100), 'failed': bool(run.get('error')),
                            'started_at': epoch(run.get('started_at')), 'ended_at': epoch(run.get('ended_at')),
                            'duration_s': _number(run.get('duration_s')), 'distance_m': _number(run.get('distance_m')),
                            'simulated': run.get('simulated') is True, 'steps': _number(run.get('steps')),
                            'steps_passed': _number(run.get('steps_passed'))}))
    return _kept(out)


def simulations(store):
    out = []
    for sim in _rows(store, 'task_sims'):
        envs = sim.get('envs') if isinstance(sim.get('envs'), dict) else {}
        out.append(_record(sim.get('id'), '', '', sim.get('project_id'), sim.get('updated_at') or sim.get('created_at'),
                           {'skills': sorted(_text(key, 100) for key in envs)[:MAX_LIST],
                            'saved': sum(1 for env in envs.values() if isinstance(env, dict) and env.get('saved'))}))
    return _kept(out)


def models(store):
    versions = {}
    for version in _rows(store, 'hub_versions'):
        versions[version.get('model_id')] = versions.get(version.get('model_id'), 0) + 1
    return _kept(_record(m.get('id'), m.get('name'), '', '', m.get('updated_at') or m.get('created_at'),
                         {'category': _text(m.get('category'), 40), 'summary': _text(m.get('summary')),
                          'product': _product(m.get('product')), 'builtin': m.get('builtin') is True,
                          'versions': versions.get(m.get('id'), 0)})
                 for m in _rows(store, 'hub_models'))


def datasets(store):
    return _kept(_record(d.get('id'), d.get('name'), d.get('status'), d.get('project_id'),
                         d.get('updated_at') or d.get('created_at'),
                         {'format': _label(d.get('format')), 'version': _label(d.get('version'))})     # not 来源说明: free text
                 for d in _rows(store, 'datasets'))


def training_jobs(store):
    return _kept(_record(j.get('id'), j.get('name'), j.get('status'), j.get('project_id'),
                         j.get('updated_at') or j.get('created_at'),
                         {'max_minutes': _number(j.get('max_minutes')), 'created_at': epoch(j.get('created_at'))})
                 for j in _rows(store, 'jobs') if j.get('kind') == 'training')


def usage(platform):
    bill = platform.usage_billing.overview()
    totals = {key: value for key, value in (bill.get('usage') or {}).items() if _number(value) is not None}
    ranked = [{key: (_text(value, 100) if isinstance(value, str) else _number(value))
               for key, value in entry.items() if isinstance(value, (str, int, float)) and not isinstance(value, bool)}
              for entry in (bill.get('models') or [])[:20] if isinstance(entry, dict)]
    return _kept([_record('summary', '模型用量', '', '', None, {'usage': totals, 'models': ranked})])


def collect(platform):
    """Every kind → the records to share, newest first."""
    store = platform.store
    return {'tasks': tasks(store), 'applications': applications(store), 'robots': robots(store), 'runs': runs(store),
            'simulations': simulations(store), 'models': models(store), 'datasets': datasets(store),
            'training-jobs': training_jobs(store), 'usage': usage(platform)}

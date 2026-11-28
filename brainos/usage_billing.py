"""What the account used, and who charges for it (issue #93, docs/USAGE_BILLING.md).

用量与账单 used to show a ledger of platform credits. Nothing writes to that ledger while no platform
resource is published and no payment channel exists, so the page was four zeros next to an account
that had used tens of thousands of Tokens. It now shows what was recorded on this computer:

* **usage** — the Tokens the sessions report (``agent_sessions.usage``), summed the way
  平台模型与算力 sums them (issue #88), so the two pages say the same number;
* **models** — the same Tokens per model and way of billing;
* **sources** — the same Tokens per who charges for them (TokenFans, the cloud, an own provider);
* **records** — one line per session that used Tokens, newest first;
* **account** — the TokenFans balance, only as TokenFans gave it at sign-in (with its time).

Nothing is estimated and nothing is priced here: Tokens are counted, money is said only when
TokenFans said it. The figures are asked for by the page (route ``usage-billing/overview``) and are
not part of ``/api/state``: a running session changes them every few seconds.
"""
import json
import sqlite3

from . import robot_scope

ROWS_MAX = 300                      # lines the list is given, newest first
TEXT_MAX = 200
MODE_NAMES = {'discovery': '本体调查', 'engineering': '工程任务', 'repair': '硬件修复'}
SOURCES = {'tokenfans': 'TokenFans', 'cloud': '云平台', 'provider': '自有模型的供应商', 'platform': '平台'}
OTHER = ('other', '其他')
USAGE = (('tokens', 'totalTokens'), ('input', 'inputTokens'), ('cached', 'cachedInputTokens'),
         ('output', 'outputTokens'), ('reasoning', 'reasoningOutputTokens'))
EARLIER = 'usage_earlier'           # what a session used before it was continued (see ``carried``)
SESSION_FIELDS = ('id', 'project_id', 'mode', 'model', 'billing', 'name', 'status', 'usage', EARLIER, 'created_at')
# Only these fields are taken out of a session (by SQLite, one parse a row): what it said and did can be megabytes.
PICK = ('SELECT json_extract(payload, ' + ', '.join(f"'$.{field}'" for field in SESSION_FIELDS)
        + ") FROM objects WHERE kind='agent_sessions' ORDER BY rowid DESC")


def _count(value):
    """A count a record holds, or 0 when it is not one."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _text(value):
    return str(value)[:TEXT_MAX] if isinstance(value, (str, int, float)) and not isinstance(value, bool) else ''


def _counts(usage):
    usage = usage if isinstance(usage, dict) else {}
    return {name: _count(usage.get(key)) for name, key in USAGE}


def _usage(session):
    """What a session used in all: its run now, and its runs before it was continued."""
    now, earlier = _counts(session.get('usage')), _counts(session.get(EARLIER))
    return {name: now[name] + earlier[name] for name in now}


def carried(session):
    """``usage_earlier`` for a session that is about to be continued.

    Continuing a session starts its ``usage`` at nothing again (the Token limit is per run), which
    used to drop what the earlier runs had used from every sum. The engine keeps it here instead."""
    total = _usage(session)
    return {key: total[name] for name, key in USAGE}


def _source(session):
    billing = session.get('billing')
    return (billing, SOURCES[billing]) if isinstance(billing, str) and billing in SOURCES else OTHER


def _account(summary):
    """The TokenFans account as the page may show it: never the key, its hint or the e-mail address."""
    summary = summary if isinstance(summary, dict) else {}
    balance = summary.get('balance')
    known = (isinstance(balance, dict) and isinstance(balance.get('minor'), int) and not isinstance(balance.get('minor'), bool)
             and isinstance(balance.get('currency'), str))
    return {'name': SOURCES['tokenfans'], 'connected': summary.get('connected') is True,
            'balance': {'minor': balance['minor'], 'currency': balance['currency'][:10]} if known else None,
            'balance_at': _text(summary.get('balance_at')) or None if known else None,
            'console_url': _text(summary.get('console_url')) or None}


def _ranked(groups):
    return [entry for _, entry in sorted(groups.items(), key=lambda item: (-item[1]['tokens'], item[0]))]


def build(sessions, projects, summary):
    """Sessions, the tasks' names and the TokenFans summary in; what the page shows out."""
    tasks = {p['id']: _text(p.get('name')) for p in projects if isinstance(p, dict) and isinstance(p.get('id'), str)}
    total, models, sources, records = {name: 0 for name, _ in USAGE}, {}, {}, []
    for session in sessions:
        if not isinstance(session, dict):
            continue
        usage = _usage(session)
        if not usage['tokens']:
            continue
        for name in total:
            total[name] += usage[name]
        billing, source = _source(session)
        model, mode = _text(session.get('model')), _text(session.get('mode')) or 'engineering'
        for groups, key, start in ((models, (model, billing), {'model': model, 'billing': billing, 'source': source}),
                                   (sources, (billing,), {'billing': billing, 'source': source})):
            entry = groups.setdefault(key, {**start, 'sessions': 0, 'tokens': 0})
            entry['sessions'] += 1
            entry['tokens'] += usage['tokens']
        records.append({'id': _text(session.get('id')), 'at': _text(session.get('created_at')), 'name': _text(session.get('name')),
                        'mode': mode, 'mode_name': MODE_NAMES.get(mode, mode), 'model': model, 'billing': billing, 'source': source,
                        'status': _text(session.get('status')), 'task': tasks.get(session.get('project_id'), ''), **usage})
    records.sort(key=lambda record: record['at'], reverse=True)
    return {'usage': {**total, 'sessions': len(records)}, 'models': _ranked(models), 'sources': _ranked(sources),
            'records': records[:ROWS_MAX], 'records_total': len(records), 'account': _account(summary)}


class UsageBilling:
    def __init__(self, platform):
        self.platform, self.store = platform, platform.store

    def _sessions(self):
        """Every session with only ``SESSION_FIELDS``."""
        try:
            with self.store.lock:
                rows = self.store.db.execute(PICK).fetchall()
            return [dict(zip(SESSION_FIELDS, json.loads(row[0]))) for row in rows]
        except (sqlite3.Error, ValueError):         # an SQLite without the JSON functions, or a row it cannot read
            return [{field: session.get(field) for field in SESSION_FIELDS} for session in self.store.list('agent_sessions')]

    def overview(self, p=None):
        """Route ``usage-billing/overview``: the account's usage, of every task. Reads only."""
        return build(self._sessions(), robot_scope.tasks(self.store.list('projects')), self.platform.model_compute.summary())

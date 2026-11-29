"""Issue #94 — 开放平台: third parties use what this account has through the cloud (docs/OPEN_PLATFORM.md).

The cloud serves the open platform (``/api/v1/open/*``). This module is the owner's side of it, for
the page 「开放平台」:

* API Keys of the signed-in cloud account: list, create (shown once, never stored here), revoke.
* Sharing: tasks, applications, runs and the other records live on this computer. When the owner
  switches sharing on, summaries of them (:mod:`brainos.open_share`) go to the cloud and are kept
  current by a timer; switching it off deletes them there. Off unless the owner switches it on.
* The calls third parties placed on the account's robots.

What this module returns changes by itself (keys used, calls, the last sync). The page asks for it
on its own routes; it is never part of the workspace snapshot.
"""
import hashlib
import json
import os
import re
import secrets
import threading
import time
import urllib.parse

from . import open_share
from .cloud_account import API_PREFIX, CloudError
from .errors import CodedError

SETTINGS_ID = 'open_platform'
READ_SCOPES = ('skills:read', 'library:read', 'workspace:read', 'robots', 'usage:read', 'wallet:read')
# What a new key may do: (id, name on the page, what it allows, scopes).
PRESETS = (
    ('read', '只查询', '查看技能库、资料库、共享的记录、告警和用量；不能让机器人做任何事', READ_SCOPES),
    ('call', '查询并调用技能', '另外可以让已连到云端、并且打开了「允许远程调用」的机器人运行技能、取消和请求停止',
     (*READ_SCOPES, 'skills:invoke')),
    ('publish', '查询、调用并发布技能', '另外可以向技能库发布技能包', (*READ_SCOPES, 'skills:invoke', 'skills:write')),
)
CHUNK = 200                     # records per request (the cloud takes 500 and 1 MB)
MAX_CHUNK_BYTES = 600_000
FULL_EVERY_SECONDS = 6 * 3600   # send everything again this often, changed or not
DEFAULT_INTERVAL_SECONDS = 300
CALL_TIMEOUT_S = 15
_KEY_ID = re.compile(r'[A-Za-z0-9_-]{1,64}')
_CURSOR = re.compile(r'[0-9.]{1,24}~cal_[0-9a-f]{20}')
CONFIRM_SHARE = '打开共享需要你的确认'
CONFIRM_REVOKE = '停用 API Key 需要你的确认'
LEFT_BEHIND = '共享已经关闭，但没能删除云平台上已同步的记录。登录打开共享时用的那个云平台账户，打开共享再停止一次，就会删除。'
ACCOUNT_CHANGED = '云平台账户换了，共享已经关闭。原来那个账户里已同步的记录还在云平台上；要删除，请登录原来的账户后停止共享。'


def _interval():
    try:
        return max(0.0, float(os.environ.get('NEUXMIND_OPEN_SHARE_SECONDS', DEFAULT_INTERVAL_SECONDS)))
    except ValueError:
        return float(DEFAULT_INTERVAL_SECONDS)


def _digest(records):
    return hashlib.sha256(json.dumps(records, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _parts(records):
    """The records in parts the cloud takes in one request each; an empty list is one empty part."""
    part, size, parts = [], 0, []
    for record in records:
        weight = len(json.dumps(record, ensure_ascii=False).encode()) + 2
        if part and (len(part) >= CHUNK or size + weight > MAX_CHUNK_BYTES):
            parts.append(part)
            part, size = [], 0
        part.append(record)
        size += weight
    return parts + [part] if part or not parts else parts


def key_view(key):
    """An API Key as the page shows it: never the key itself."""
    key = key if isinstance(key, dict) else {}
    scopes = [s for s in key.get('scopes') or [] if isinstance(s, str)][:40]
    return {'id': str(key.get('id') or '')[:64], 'name': str(key.get('name') or '')[:100],
            'prefix': str(key.get('prefix') or '')[:16], 'scopes': scopes, 'preset': preset_of(scopes),
            'created_at': key.get('created_at') if isinstance(key.get('created_at'), (int, float)) else None,
            'last_used_at': key.get('last_used_at') if isinstance(key.get('last_used_at'), (int, float)) else None,
            'revoked': key.get('revoked') is True}


def preset_of(scopes):
    held = set(scopes)
    for preset_id, _, _, wanted in PRESETS:
        if held == set(wanted):
            return preset_id
    return None


class OpenPlatform:
    def __init__(self, platform):
        self.platform, self.store = platform, platform.store
        self.cloud, self.skills = platform.cloud, platform.cloud_skills
        self.lock = threading.Lock()            # one sync at a time
        self.stopping = threading.Event()
        self.timer = None
        self.interval = _interval()
        if self.settings().get('sharing'):
            self._ensure_timer()

    # ------------------------------------------------------------ settings kept on this computer
    def settings(self):
        try:
            return self.store.get('settings', SETTINGS_ID)
        except ValueError:
            return {'id': SETTINGS_ID}

    def _save(self, **values):
        settings = {**self.settings(), **values, 'id': SETTINGS_ID}
        self.store.put('settings', settings)
        return settings

    def _installation(self):
        settings = self.settings()
        if not isinstance(settings.get('installation'), str):
            settings = self._save(installation='app-' + secrets.token_hex(8))
        return settings['installation']

    def sharing_view(self):
        s = self.settings()
        counts = s.get('counts') if isinstance(s.get('counts'), dict) else {}
        return {'enabled': s.get('sharing') is True, 'last_sync_at': s.get('last_sync_at'),
                'last_error': s.get('last_error') if isinstance(s.get('last_error'), dict) else None,
                'counts': {kind: int(counts.get(kind) or 0) for kind in open_share.KINDS},
                'interval_seconds': self.interval}

    # ------------------------------------------------------------ the cloud
    def _call(self, method, path, payload=None):
        return self.skills._call(method, path, payload, timeout=CALL_TIMEOUT_S)

    def _identity(self):
        """Which cloud account the records go to: sharing is switched on for one account, not for whoever signs in later."""
        settings = self.cloud.settings()
        return '%s|%s' % (settings.get('base_url') or '', (settings.get('email') or '').lower())

    def _account(self):
        summary = self.cloud.summary()
        base = summary.get('base_url') or summary.get('default_base_url') or ''
        return {'logged_in': summary.get('logged_in') is True, 'email_verified': summary.get('email_verified') is True,
                'base_url': base, 'api_base': (base + API_PREFIX) if base else ''}

    # ------------------------------------------------------------ routes of the page
    def overview(self, p=None):
        """Route ``open-platform/overview``: the account, its keys, what it shares. Reads only."""
        account = self._account()
        out = {'account': account, 'sharing': self.sharing_view(), 'keys': None, 'shared': None, 'cloud_error': None,
               'presets': [{'id': i, 'name': n, 'allows': a, 'scopes': list(s)} for i, n, a, s in PRESETS]}
        if not account['logged_in']:
            return out
        try:
            keys = self._call('GET', '/api-keys').get('api_keys')
            out['keys'] = [key_view(key) for key in keys if isinstance(key, dict)] if isinstance(keys, list) else []
            shared = self._call('GET', '/workspace/records')
            out['shared'] = {'records': shared.get('records') if isinstance(shared.get('records'), int) else 0,
                             'synced_at': shared.get('synced_at') if isinstance(shared.get('synced_at'), (int, float)) else None}
        except CloudError as exc:
            out['cloud_error'] = {'message': str(exc), 'code': exc.code or ''}
            out['account'] = self._account()        # a refused session is signed out by now
        return out

    def key_create(self, p):
        """Route ``open-platform/key-create`` ``{name, preset}`` → the key, once."""
        name = p.get('name')
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
            raise ValueError('请给这个 API Key 起个名字（1–60 个字）')
        scopes = next((list(s) for i, _, _, s in PRESETS if i == p.get('preset')), None)
        if scopes is None:
            raise ValueError('请选择这个 API Key 可以做什么')
        answer = self._call('POST', '/api-keys', {'name': name.strip(), 'scopes': scopes})
        secret = answer.get('key')
        if not isinstance(secret, str) or not secret:
            raise CloudError('云平台没有返回新的 API Key')
        self.platform.audit('open_platform.key_created', {'key_id': str(answer.get('id') or '')[:64],
                                                          'name': name.strip(), 'scopes': scopes})
        return {'key': {**key_view(answer), 'secret': secret}}

    def key_revoke(self, p):
        """Route ``open-platform/key-revoke`` ``{key_id, confirm: true}``."""
        key_id = p.get('key_id')
        if not isinstance(key_id, str) or not _KEY_ID.fullmatch(key_id):
            raise ValueError('API Key 编号无效')
        if p.get('confirm') is not True:
            raise CodedError(CONFIRM_REVOKE, 'open_confirm_required')
        self._call('DELETE', '/api-keys/' + urllib.parse.quote(key_id, safe=''))
        self.platform.audit('open_platform.key_revoked', {'key_id': key_id})
        return {'revoked': key_id}

    def calls(self, p=None):
        """Route ``open-platform/calls`` ``{before?}``: what third parties asked the account's robots to do."""
        before = (p or {}).get('before')
        if before is not None and (not isinstance(before, str) or not _CURSOR.fullmatch(before)):
            raise ValueError('翻页位置无效')
        query = '?limit=50' + ('&before=' + urllib.parse.quote(before, safe='') if before else '')
        answer = self._call('GET', '/skill-calls' + query)
        calls = [call for call in answer.get('calls') or [] if isinstance(call, dict)]
        return {'calls': [{key: call.get(key) for key in ('id', 'device_id', 'skill_id', 'version', 'status', 'progress',
                                                         'created_by', 'created_at', 'started_at', 'finished_at',
                                                         'cancel_requested')} | {'error': (call.get('error') or {}).get('code')
                                                                                if isinstance(call.get('error'), dict) else None}
                          for call in calls],
                'more': answer.get('more') is True, 'next_before': answer.get('next_before') if answer.get('more') else None}

    def share(self, p):
        """Route ``open-platform/share`` ``{enabled, confirm?}``: switch sharing on (and send now) or off (and delete there)."""
        enabled = p.get('enabled')
        if not isinstance(enabled, bool):
            raise ValueError('enabled 须为 true 或 false')
        if enabled:
            if p.get('confirm') is not True:
                raise CodedError(CONFIRM_SHARE, 'open_confirm_required')
            self.skills._require_login()
            self._save(sharing=True, shared_as=self._identity(), digests={}, counts={}, last_error=None)
            self.platform.audit('open_platform.sharing_on', {})
            try:
                self.sync(force=True, raising=True)
            except CloudError:          # sharing is not on; what already went up of the first kinds is taken back
                with self.lock:
                    cleared = self._forget()
                    self._save(sharing=False, digests={}, counts={}, last_sync_at=None, last_full_at=None,
                               last_error=None if cleared else {'message': LEFT_BEHIND, 'code': 'open_records_left', 'at': time.time()})
                raise
            self._ensure_timer()
            return {'sharing': self.sharing_view()}
        with self.lock:
            # Off first, whatever the cloud says: nothing more is sent from now on.
            self._save(sharing=False, digests={}, counts={}, last_error=None, last_sync_at=None, last_full_at=None)
            cleared = self._forget()
            if not cleared:
                self._save(last_error={'message': LEFT_BEHIND, 'code': 'open_records_left', 'at': time.time()})
        self.platform.audit('open_platform.sharing_off', {'cloud_cleared': cleared})
        return {'sharing': self.sharing_view(), 'cloud_cleared': cleared}

    def _forget(self):
        """Delete in the cloud what this installation sent, for the account sharing was on for. True when it is gone."""
        try:
            if not self.cloud.summary()['logged_in'] or self.settings().get('shared_as') != self._identity():
                return False
            self._call('DELETE', '/workspace/records?installation=' + self._installation())
            return True
        except (CloudError, CodedError):
            return False

    def sync_now(self, p=None):
        """Route ``open-platform/sync``: send everything again now."""
        if not self.settings().get('sharing'):
            raise ValueError('还没有打开共享')
        self.sync(force=True, raising=True)
        return {'sharing': self.sharing_view()}

    # ------------------------------------------------------------ sending
    def sync(self, force=False, raising=False):
        """Send what changed (or everything when ``force``). Returns the kinds sent; an error of the
        cloud is kept for the page and raised only when ``raising``."""
        with self.lock:
            settings = self.settings()
            if not settings.get('sharing') or not self.cloud.summary()['logged_in']:
                return []
            if settings.get('shared_as') != self._identity():       # another account signed in: it was never asked
                self._save(sharing=False, digests={}, counts={}, last_sync_at=None, last_full_at=None,
                           last_error={'message': ACCOUNT_CHANGED, 'code': 'open_account_changed', 'at': time.time()})
                self.platform.audit('open_platform.sharing_off', {'reason': 'account_changed'})
                return []
            due = (settings.get('last_full_at') or 0) + FULL_EVERY_SECONDS <= time.time()
            digests = dict(settings.get('digests') or {})       # what the cloud holds, as far as this side knows
            everything = force or due
            counts = dict(settings.get('counts') or {})
            installation, sent = self._installation(), []
            try:
                collected = open_share.collect(self.platform)
                for kind in open_share.KINDS:
                    if settings.get('shared_as') != self._identity():     # the account changed while this was under way
                        raise CloudError(ACCOUNT_CHANGED, code='open_account_changed')
                    records = collected.get(kind) or []
                    digest = _digest(records)
                    if not everything and digests.get(kind) == digest:
                        continue
                    digests.pop(kind, None)         # until every part arrived, the cloud's copy is not known to be whole
                    for index, part in enumerate(_parts(records)):
                        self._call('PUT', '/workspace/records/' + kind,
                                   {'installation': installation, 'reset': index == 0, 'records': part})
                    digests[kind], counts[kind] = digest, len(records)
                    sent.append(kind)
            except CloudError as exc:
                self._save(digests=digests, counts=counts, last_error={'message': str(exc), 'code': exc.code or '', 'at': time.time()})
                if raising:
                    raise
                return sent
            values = {'digests': digests, 'counts': counts, 'last_error': None, 'last_sync_at': time.time()}
            if everything:
                values['last_full_at'] = time.time()
            self._save(**values)
            return sent

    # ------------------------------------------------------------ the timer
    def _ensure_timer(self):
        if self.interval <= 0 or self.stopping.is_set() or (self.timer is not None and self.timer.is_alive()):
            return
        self.timer = threading.Thread(target=self._run, name='nx-open-share', daemon=True)
        self.timer.start()

    def _run(self):
        while not self.stopping.wait(self.interval):
            try:
                if not self.settings().get('sharing'):
                    return
                self.sync()
            except Exception:       # the store is closing, or a record nobody foresaw: try again next time
                continue

    def close(self):
        self.stopping.set()
        timer = self.timer
        if timer is not None and timer is not threading.current_thread():
            timer.join(timeout=2)

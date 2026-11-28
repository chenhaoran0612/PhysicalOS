"""Issue #93: 用量与账单 shows what the account really used — the Tokens its sessions report, per
session and per model — and who charges for it, not the zeros of a credit ledger nobody uses.

Nothing here starts a session or asks TokenFans: the records are put into the store.
The page is checked in ``tests/usage_billing_logic.cjs`` and ``tests/usage_billing_browser.cjs``."""
import http.client
import json
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from brainos import usage_billing
from brainos.server import Application, make_handler
from brainos.service import Platform
from test_product import Server

ROOT = Path(__file__).resolve().parents[1]
LINE = '<link rel="stylesheet" href="/usage_billing.css"><script src="/usage_billing.js" defer></script>'
USAGE = {'totalTokens': 31192, 'inputTokens': 30940, 'cachedInputTokens': 3200, 'cacheWriteInputTokens': 0,
         'outputTokens': 252, 'reasoningOutputTokens': 40}
NOTHING = {'tokens': 0, 'input': 0, 'cached': 0, 'output': 0, 'reasoning': 0}


def session(key, **values):
    return {'id': 'agent-session-' + key, 'project_id': 'project-1', 'mode': 'engineering', 'model': 'model-a', 'billing': 'tokenfans',
            'name': '会话 ' + key, 'status': 'completed', 'usage': {}, 'created_at': '2026-11-28T02:00:00+00:00',
            'updated_at': '2026-11-28T02:05:00+00:00', 'events': [{'text': 'x' * 50}], **values}


class Pure(unittest.TestCase):
    """``usage_billing.build``: sessions in, figures and rows out."""

    def test_nothing_recorded_gives_zeros_and_no_rows(self):
        bill = usage_billing.build([], [], None)
        self.assertEqual(bill['usage'], {**NOTHING, 'sessions': 0})
        self.assertEqual((bill['models'], bill['sources'], bill['records'], bill['records_total']), ([], [], [], 0))
        self.assertEqual(bill['account'], {'name': 'TokenFans', 'connected': False, 'balance': None, 'balance_at': None, 'console_url': None})

    def test_tokens_are_summed_over_sessions_as_the_compute_page_sums_them(self):
        # The same sessions and the same sums as tests/test_compute_stats.py of issue #88: the two pages agree.
        bill = usage_billing.build([session('a', usage=USAGE), session('b', usage={'totalTokens': 1000, 'inputTokens': 900, 'outputTokens': 100}),
                                    session('c', model='model-b', usage={'totalTokens': 50000, 'inputTokens': 49000, 'outputTokens': 1000}),
                                    session('d', model='model-b', status='failed')], [], None)
        self.assertEqual(bill['usage'], {'tokens': 82192, 'input': 80840, 'cached': 3200, 'output': 1352, 'reasoning': 40, 'sessions': 3})
        self.assertEqual(bill['models'], [
            {'model': 'model-b', 'billing': 'tokenfans', 'source': 'TokenFans', 'sessions': 1, 'tokens': 50000},
            {'model': 'model-a', 'billing': 'tokenfans', 'source': 'TokenFans', 'sessions': 2, 'tokens': 32192}])

    def test_usage_that_is_not_a_count_is_not_added(self):
        bill = usage_billing.build([session('a', usage={'totalTokens': '12', 'inputTokens': True, 'outputTokens': -5}),
                                    session('b', usage=None), session('c', usage='many')], [], None)
        self.assertEqual(bill['usage'], {**NOTHING, 'sessions': 0})
        self.assertEqual(bill['records'], [])

    def test_a_record_is_one_session_that_used_tokens_newest_first(self):
        bill = usage_billing.build([
            session('old', usage={'totalTokens': 5, 'inputTokens': 4, 'outputTokens': 1}, created_at='2026-11-27T01:00:00+00:00'),
            session('new', usage=USAGE, mode='discovery', status='interrupted', created_at='2026-11-28T03:00:00+00:00', project_id='project-2'),
            session('none', created_at='2026-11-28T04:00:00+00:00')],
            [{'id': 'project-1', 'name': '巡检任务'}, {'id': 'project-2', 'name': '迎宾任务'}], None)
        self.assertEqual([r['id'] for r in bill['records']], ['agent-session-new', 'agent-session-old'])
        self.assertEqual(bill['records'][0], {
            'id': 'agent-session-new', 'at': '2026-11-28T03:00:00+00:00', 'name': '会话 new', 'mode': 'discovery', 'mode_name': '本体调查',
            'model': 'model-a', 'billing': 'tokenfans', 'source': 'TokenFans', 'status': 'interrupted', 'task': '迎宾任务',
            'tokens': 31192, 'input': 30940, 'cached': 3200, 'output': 252, 'reasoning': 40})
        self.assertEqual(bill['records_total'], 2)
        self.assertNotIn('events', json.dumps(bill))

    def test_who_charges_is_said_per_way_of_billing(self):
        bill = usage_billing.build([session('a', usage={'totalTokens': 10}), session('b', billing='cloud', usage={'totalTokens': 30}),
                                    session('c', billing='provider', usage={'totalTokens': 20}), session('d', billing='platform', usage={'totalTokens': 1}),
                                    session('e', billing=None, usage={'totalTokens': 2}), session('f', billing='cloud', usage={'totalTokens': 5})], [], None)
        self.assertEqual(bill['sources'], [
            {'billing': 'cloud', 'source': '云平台', 'sessions': 2, 'tokens': 35},
            {'billing': 'provider', 'source': '自有模型的供应商', 'sessions': 1, 'tokens': 20},
            {'billing': 'tokenfans', 'source': 'TokenFans', 'sessions': 1, 'tokens': 10},
            {'billing': 'other', 'source': '其他', 'sessions': 1, 'tokens': 2},
            {'billing': 'platform', 'source': '平台', 'sessions': 1, 'tokens': 1}])

    def test_the_same_model_billed_two_ways_is_two_lines(self):
        bill = usage_billing.build([session('a', usage={'totalTokens': 10}), session('b', billing='provider', usage={'totalTokens': 30})], [], None)
        self.assertEqual([(m['model'], m['billing'], m['tokens']) for m in bill['models']], [('model-a', 'provider', 30), ('model-a', 'tokenfans', 10)])

    def test_the_list_is_cut_but_the_sums_are_not(self):
        many = [session(f'{i:04d}', usage={'totalTokens': 1}, created_at=f'2026-11-28T02:{i // 60:02d}:{i % 60:02d}+00:00')
                for i in range(usage_billing.ROWS_MAX + 20)]
        bill = usage_billing.build(many, [], None)
        self.assertEqual((len(bill['records']), bill['records_total'], bill['usage']['tokens']),
                         (usage_billing.ROWS_MAX, usage_billing.ROWS_MAX + 20, usage_billing.ROWS_MAX + 20))
        self.assertEqual(bill['records'][0]['id'], f'agent-session-{usage_billing.ROWS_MAX + 19:04d}')

    def test_the_account_says_the_balance_only_when_tokenfans_gave_one(self):
        summary = {'connected': True, 'balance': {'minor': 12345, 'currency': 'CNY'}, 'balance_at': '2026-11-27T09:11:42+00:00',
                   'console_url': 'https://tokenfans.ai', 'email': 'someone@example.test', 'key_hint': 'sk-…abcd', 'models': ['model-a']}
        self.assertEqual(usage_billing.build([], [], summary)['account'], {
            'name': 'TokenFans', 'connected': True, 'balance': {'minor': 12345, 'currency': 'CNY'},
            'balance_at': '2026-11-27T09:11:42+00:00', 'console_url': 'https://tokenfans.ai'})
        account = usage_billing.build([], [], {**summary, 'balance': None, 'balance_at': None})['account']
        self.assertEqual((account['connected'], account['balance'], account['balance_at']), (True, None, None))
        odd = usage_billing.build([], [], {**summary, 'balance': {'minor': '12', 'currency': 'CNY'}})['account']
        self.assertIsNone(odd['balance'])

    def test_a_continued_session_counts_what_its_earlier_runs_used(self):
        # Continuing a session starts its usage at nothing again; what it used before is kept in usage_earlier.
        first = session('a', usage={'totalTokens': 20000, 'inputTokens': 19000, 'outputTokens': 1000})
        again = {**first, 'usage_earlier': usage_billing.carried(first), 'usage': {}}
        self.assertEqual(again['usage_earlier'], {'totalTokens': 20000, 'inputTokens': 19000, 'cachedInputTokens': 0,
                                                  'outputTokens': 1000, 'reasoningOutputTokens': 0})
        self.assertEqual(usage_billing.build([again], [], None)['usage']['tokens'], 20000)
        again['usage'] = {'totalTokens': 3000, 'inputTokens': 2900, 'outputTokens': 100}
        bill = usage_billing.build([again], [], None)
        self.assertEqual((bill['usage']['tokens'], bill['usage']['input'], bill['usage']['output'], bill['usage']['sessions']), (23000, 21900, 1100, 1))
        third = {**again, 'usage_earlier': usage_billing.carried(again), 'usage': {'totalTokens': 7}}
        self.assertEqual(usage_billing.build([third], [], None)['records'][0]['tokens'], 23007)
        self.assertEqual(usage_billing.carried({'usage': 'odd', 'usage_earlier': None})['totalTokens'], 0)

    def test_the_engine_keeps_the_usage_when_a_session_is_continued(self):
        source = (ROOT / 'brainos/engineering.py').read_text()
        keep, reset = source.index("s['usage_earlier']=usage_billing.carried(s)"), source.index("error=None,usage={},turn_id=None")
        self.assertLess(keep, reset)
        self.assertNotIn('\n\n', source[keep:reset])       # kept right before the one place that starts usage again

    def test_odd_records_do_not_break_the_page(self):
        bill = usage_billing.build([{'id': 'x', 'usage': {'totalTokens': 7}}, 'not a record', None,
                                    session('a', usage={'totalTokens': 3}, name=None, model=None, created_at=None, mode='new-kind')], [None, {'id': 5}], None)
        self.assertEqual(bill['usage']['tokens'], 10)
        self.assertEqual({r['mode_name'] for r in bill['records']}, {'工程任务', 'new-kind'})


class FromTheStore(unittest.TestCase):
    """``UsageBilling.overview``: the account's sessions, of every task."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = Platform(self.tmp.name + '/platform')
        self.addCleanup(self.app.close)

    def test_a_new_workspace_has_used_nothing(self):
        bill = self.app.usage_billing.overview({})
        self.assertEqual((bill['usage']['tokens'], bill['records'], bill['account']['connected']), (0, [], False))

    def test_sessions_of_every_task_and_of_the_robots_are_read(self):
        from brainos import robot_scope
        one = self.app.add_project({'name': '任务一', 'objective': '巡检'})
        two = self.app.add_project({'name': '任务二', 'objective': '迎宾'})
        self.app.store.put('agent_sessions', session('a', project_id=one['id'], usage=USAGE))
        self.app.store.put('agent_sessions', session('b', project_id=two['id'], usage={'totalTokens': 8}))
        self.app.store.put('agent_sessions', session('c', project_id=robot_scope.HOME, mode='discovery', usage={'totalTokens': 100},
                                                     usage_earlier={'totalTokens': 50}))
        bill = self.app.usage_billing.overview({'project_id': one['id']})
        self.assertEqual((bill['usage']['tokens'], bill['usage']['sessions']), (31350, 3))
        self.assertEqual({r['id']: r['task'] for r in bill['records']},
                         {'agent-session-a': '任务一', 'agent-session-b': '任务二', 'agent-session-c': ''})

    def test_reading_does_not_parse_what_a_session_said(self):
        self.app.store.put('agent_sessions', session('a', usage=USAGE, events=[{'text': 'y' * 2000}] * 50))
        with mock.patch.object(self.app.store, 'list', side_effect=lambda kind: self.fail('whole sessions read') if kind == 'agent_sessions'
                               else type(self.app.store).list(self.app.store, kind)):
            self.assertEqual(self.app.usage_billing.overview()['usage']['tokens'], 31192)

    def test_a_store_without_json_functions_is_still_read(self):
        self.app.store.put('agent_sessions', session('a', usage=USAGE))
        with mock.patch.object(usage_billing, 'PICK', 'SELECT no_such_function(payload) FROM objects'):
            self.assertEqual(self.app.usage_billing.overview()['usage']['tokens'], 31192)

    def test_nothing_is_written(self):
        self.app.store.put('agent_sessions', session('a', usage=USAGE))
        before = {kind: self.app.store.list(kind) for kind in self.app.store.kinds()}
        self.app.usage_billing.overview()
        self.assertEqual({kind: self.app.store.list(kind) for kind in self.app.store.kinds()}, before)

    def test_the_balance_is_the_one_tokenfans_gave_at_sign_in(self):
        with mock.patch.object(self.app.model_compute, 'summary', return_value={
                'connected': True, 'balance': {'minor': 500, 'currency': 'CNY'}, 'balance_at': '2026-11-27T09:11:42+00:00',
                'console_url': 'https://tokenfans.ai', 'key_hint': 'sk-…abcd'}):
            account = self.app.usage_billing.overview()['account']
        self.assertEqual((account['balance'], account['connected']), ({'minor': 500, 'currency': 'CNY'}, True))
        self.assertNotIn('key_hint', account)


class OverHttp(unittest.TestCase):
    """The route and the page files, as the app serves them."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.application = Application(self.tmp.name)
        self.addCleanup(self.application.close)
        self.server = Server(make_handler(self.application))
        self.addCleanup(self.server.close)

    def call(self, path, payload=None, cookie=None):
        connection = http.client.HTTPConnection(self.server.url.removeprefix('http://'), timeout=20)
        headers = {'Content-Type': 'application/json', **({'Cookie': cookie} if cookie else {})}
        connection.request('POST' if payload is not None else 'GET', path, json.dumps(payload) if payload is not None else None, headers)
        response = connection.getresponse()
        body, set_cookie = response.read(), response.getheader('Set-Cookie')
        connection.close()
        return response.status, body, set_cookie

    def test_the_page_asks_the_route_and_gets_the_accounts_usage(self):
        form = {'name': 'bill', 'email': 'bill@example.test', 'password': 'Aa1-' + secrets.token_hex(8)}
        sent = json.loads(self.call('/api/register/start', form)[1])
        status, body, cookie = self.call('/api/register', {**form, 'code': sent['dev_code']})
        self.assertEqual(status, 200, body)
        cookie = cookie.split(';')[0]
        state = json.loads(self.call('/api/state', None, cookie)[1])
        self.application.workspace(state['user']).store.put('agent_sessions', session('a', usage=USAGE))
        status, body, _ = self.call('/api/usage-billing/overview', {}, cookie)
        self.assertEqual(status, 200, body)
        bill = json.loads(body)
        self.assertEqual((bill['usage']['tokens'], len(bill['records'])), (31192, 1))
        self.assertNotIn('agent-session-a', json.dumps(state))      # asked for by the page, not part of the snapshot
        self.assertEqual(self.call('/api/usage-billing/overview', {})[0], 401)

    def test_the_page_files_are_served_and_loaded_after_the_app(self):
        index = (ROOT / 'web/index.html').read_text()
        self.assertIn(LINE, index)
        self.assertLess(index.index('/app.js'), index.index('/usage_billing.js'))
        self.assertIn('views.billing', self.call('/usage_billing.js')[1].decode())
        self.assertIn('.ub-', self.call('/usage_billing.css')[1].decode())


if __name__ == '__main__':
    unittest.main()

"""Issue #94: 开放平台 and 使用说明.

* ``Catalogue``: what the pages say the open platform offers is what the cloud's catalogue says.
* ``Summaries``: what ``open_share.collect`` would send — and that nothing a third party must not
  see (an address, a token, a password, a parameter value, an error text) is in it.
* ``AgainstTheCloud``: the owner's side against the real cloud app of this checkout (a local uvicorn
  on SQLite, as ``tests/cloud_fixture.py`` starts it): keys, sharing on and off, what a third party
  then reads with a key. Skipped when the cloud's dependencies are not installed.
* ``OverHttp`` / ``Pages``: the routes need a sign-in, the page files are served, the guide has a
  chapter for every page of the sidebar.

Nothing leaves this computer. The pages are checked in ``tests/open_platform_browser.cjs``.
"""
import http.client
import importlib.util
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    import cloud_fixture
except ImportError as exc:      # cloud dependencies not installed in this interpreter
    cloud_fixture = None
    SKIP = 'cloud dependencies not installed: %s' % exc
else:
    SKIP = ''

from brainos import open_platform, open_share, robot_scope  # noqa: E402
from brainos.cloud_account import CloudError  # noqa: E402
from brainos.errors import CodedError  # noqa: E402
from brainos.server import Application, make_handler  # noqa: E402
from brainos.service import Platform  # noqa: E402
from test_product import Server  # noqa: E402

LINES = ('<link rel="stylesheet" href="/open_platform.css"><script src="/open_platform_api.js" defer></script><script src="/open_platform.js" defer></script>',
         '<link rel="stylesheet" href="/guide.css"><script src="/guide_content.js" defer></script><script src="/guide.js" defer></script>')
FILES = ('open_platform.js', 'open_platform.css', 'open_platform_api.js', 'guide.js', 'guide_content.js', 'guide.css')
ADDRESS, TOKEN, SECRET_PARAMETER = '10.20.30.40', 'tok-' + 'f' * 24, 'door-code-7391'


def constant(path, name):
    """A constant of a page script as JSON (the script is plain data: it runs in an empty sandbox)."""
    script = ("const vm=require('vm'),fs=require('fs');const box={};"
              "vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8')+';this.out=%s',box);"
              "process.stdout.write(JSON.stringify(box.out))" % name)
    return json.loads(subprocess.run(['node', '-e', script, str(path)], check=True, capture_output=True, text=True).stdout)


def cloud_catalogue():
    spec = importlib.util.spec_from_file_location('open_catalog_for_test', ROOT / 'cloud' / 'neuxmind_cloud' / 'open_catalog.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.catalog()


def plant(store):
    """Records of every kind that is shared, with things in them that must stay on this computer."""
    put = store.put
    put('projects', {'id': 'project-1', 'name': '巡检二楼', 'objective': '每天巡检一次', 'created_at': '2026-11-28T02:00:00+00:00'})
    put('projects', {'id': robot_scope.HOME, 'name': '我的机器人', 'created_at': '2026-11-28T01:00:00+00:00'})
    put('applications', {'id': 'application-1', 'project_id': robot_scope.HOME, 'name': '巡检', 'version': '0.1.0',
                         'product': {'vendor': 'Acme', 'model': 'D1', 'source': 'user'}, 'failure_policy': 'stop',
                         'steps': [{'skill_id': 'skill-1', 'name': '去会议室', 'timeout_s': 60, 'entrypoint': 'skill.py:run',
                                    'parameters': {'code': SECRET_PARAMETER}}], 'created_at': '2026-11-28T02:10:00+00:00'})
    put('task_applications', {'id': 'taskapp-project-1-application-1', 'project_id': 'project-1', 'application_id': 'application-1'})
    put('robots', {'id': 'robot-1', 'project_id': robot_scope.HOME, 'name': '巡检机器狗', 'family': 'quadruped', 'status': 'connected',
                   'endpoint': 'http://%s:8790' % ADDRESS, 'token': TOKEN, 'connection_id': 'connection-1',
                   'product': {'vendor': 'Acme', 'model': 'D1'}, 'capabilities': [{'id': 'base.velocity'}], 'error': 'ssh %s refused' % ADDRESS})
    put('robots', {'id': 'robot-3', 'project_id': robot_scope.HOME, 'name': 'dog7 %s' % ADDRESS, 'family': 'quadruped', 'status': 'unconnected'})
    put('robots', {'id': 'robot-2', 'project_id': robot_scope.HOME, 'name': ADDRESS, 'family': 'quadruped', 'status': 'unconnected',
                   'endpoint': 'http://%s:8790' % ADDRESS, 'sim': {'kind': 'quadruped', 'pid': 4242}})
    put('device_connections', {'id': 'connection-1', 'robot_id': 'robot-1', 'host': ADDRESS, 'port': 22, 'username': 'robotuser'})
    put('agent_secrets', {'id': 'connection-1', 'password': 'pw-' + TOKEN})
    put('run_records', {'id': 'run-op-1', 'project_id': 'project-1', 'operation_id': 'op-1', 'robot_id': 'robot-1', 'kind': 'skill_run',
                        'state': 'failed', 'target': '去会议室', 'progress': 0.4, 'error': 'connect to %s failed' % ADDRESS,
                        'started_at': 1_800_000_000.0, 'ended_at': 1_800_000_030.0, 'duration_s': 30.0, 'simulated': False,
                        'steps': 2, 'steps_passed': 1, 'note': 'at ' + ADDRESS})
    put('task_sims', {'id': 'tasksim-project-1', 'project_id': 'project-1', 'envs': {'goto_place': {'saved': {'scene': 'x'}}, 'wave': {}}})
    put('hub_models', {'id': 'hubmodel-1', 'name': '上楼', 'category': 'locomotion', 'summary': '上楼梯的策略', 'builtin': True,
                       'product': {'vendor': 'Acme', 'model': 'D1'}})
    put('hub_versions', {'id': 'hubversion-1', 'model_id': 'hubmodel-1', 'path': '/Users/someone/models/stairs.onnx'})
    put('datasets', {'id': 'dataset-1', 'project_id': 'project-1', 'name': '楼梯数据', 'uri': 's3://bucket-of-%s/stairs' % ADDRESS,
                     'format': 'rosbag', 'version': '1', 'source': '从 /Users/someone/bags 拷来，机器人 %s' % ADDRESS, 'status': 'ready'})
    put('jobs', {'id': 'job-1', 'project_id': 'project-1', 'kind': 'training', 'name': '训练上楼', 'status': 'completed',
                 'max_minutes': 30, 'config': {'key': TOKEN}, 'logs': ['token ' + TOKEN]})
    put('jobs', {'id': 'job-2', 'project_id': 'project-1', 'kind': 'evaluation', 'name': '不是训练'})
    put('services', {'id': 'service-1', 'endpoint': 'http://%s:9000' % ADDRESS, 'token': TOKEN})
    put('agent_sessions', {'id': 'agent-session-1', 'project_id': 'project-1', 'mode': 'engineering', 'model': 'model-a',
                           'billing': 'tokenfans', 'name': '会话', 'status': 'completed', 'usage': {'totalTokens': 1200, 'inputTokens': 1000, 'outputTokens': 200},
                           'created_at': '2026-11-28T02:00:00+00:00', 'events': [{'text': 'password is ' + TOKEN}]})


class Catalogue(unittest.TestCase):
    def test_the_pages_list_exactly_what_the_cloud_offers(self):
        shown, served = constant(ROOT / 'web' / 'open_platform_api.js', 'OPEN_API'), cloud_catalogue()
        self.assertEqual(shown['version'], served['version'])
        self.assertEqual(shown['prefix'], served['prefix'])
        self.assertEqual(shown['scopes'], served['scopes'])
        self.assertEqual(shown['kinds'], served['workspace_kinds'])
        self.assertEqual(shown['endpoints'], served['endpoints'])

    def test_the_application_shares_the_kinds_the_cloud_takes_and_keys_ask_for_scopes_it_knows(self):
        served = cloud_catalogue()
        self.assertEqual(list(open_share.KINDS), [entry['kind'] for entry in served['workspace_kinds']])
        known = {entry['scope'] for entry in served['scopes']}
        names = set()
        for preset_id, name, allows, scopes in open_platform.PRESETS:
            self.assertLessEqual(set(scopes), known, preset_id)
            self.assertTrue(name and allows)
            names.add(name)
        self.assertEqual(len(names), len(open_platform.PRESETS))
        read_only = {entry['scope'] for entry in served['scopes'] if not entry['write']}
        self.assertEqual(set(open_platform.PRESETS[0][3]), read_only)       # 「只查询」 is every scope that changes nothing


class Summaries(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='nx-issue94-')
        self.addCleanup(self.tmp.cleanup)
        self.platform = Platform(self.tmp.name + '/platform')
        self.addCleanup(self.platform.close)
        plant(self.platform.store)

    def test_every_kind_is_summarised(self):
        before = {kind: len(self.platform.store.list(kind)) for kind in ('projects', 'robots', 'events', 'settings')}
        shared = open_share.collect(self.platform)
        self.assertEqual(tuple(shared), open_share.KINDS)
        self.assertEqual([r['id'] for r in shared['tasks']], ['project-1'])                  # not the robots' home
        self.assertEqual(shared['tasks'][0]['data']['applications'], ['application-1'])
        app = shared['applications'][0]
        self.assertEqual((app['title'], app['data']['product'], app['data']['tasks']), ('巡检', {'vendor': 'Acme', 'model': 'D1'}, ['project-1']))
        self.assertEqual(app['data']['steps'], [{'skill_id': 'skill-1', 'name': '去会议室', 'timeout_s': 60}])
        robots = {r['id']: r for r in shared['robots']}
        self.assertEqual((robots['robot-1']['title'], robots['robot-1']['status'], robots['robot-1']['data']['simulated']), ('巡检机器狗', 'connected', False))
        self.assertEqual((robots['robot-2']['title'], robots['robot-2']['data']['simulated']), ('', True))   # named by its address: no name
        run = shared['runs'][0]
        self.assertEqual((run['id'], run['status'], run['task_id'], run['updated_at']), ('run-op-1', 'failed', 'project-1', 1_800_000_030.0))
        self.assertEqual((run['data']['failed'], run['data']['steps_passed']), (True, 1))
        self.assertEqual(shared['simulations'][0]['data'], {'skills': ['goto_place', 'wave'], 'saved': 1})
        self.assertEqual(shared['models'][0]['data']['versions'], 1)
        self.assertEqual(shared['datasets'][0]['data'], {'format': 'rosbag', 'version': '1'})          # not the free text of 来源说明
        self.assertEqual(robots['robot-3']['title'], '')                                    # a name with an address in it
        self.assertEqual([r['id'] for r in shared['training-jobs']], ['job-1'])
        self.assertEqual(shared['usage'][0]['data']['usage']['tokens'], 1200)
        self.assertEqual(before, {kind: len(self.platform.store.list(kind)) for kind in before})       # reading only

    def test_nothing_that_must_stay_here_is_in_it(self):
        text = json.dumps(open_share.collect(self.platform), ensure_ascii=False)
        for kept in (ADDRESS, TOKEN, SECRET_PARAMETER, 'robotuser', 'connection-1', '/Users/', 's3://', 'entrypoint', '4242', 'refused'):
            self.assertNotIn(kept, text)

    def test_names_that_are_addresses(self):
        for name in ('10.0.0.8', '192.168.1.20:8790', 'robot.local', 'dog-7.lab.example.com:22', 'http://x', 'pi@dog',
                     'dog7 10.20.30.41', '狗(192.168.1.5)', 'robotuser 10.20.30.41:22', '[fe80::1]:22', '/dev/ttyUSB0', '狗 dog.lab.example.com'):
            self.assertTrue(open_share.looks_like_address(name), name)
        for name in ('巡检机器狗', 'D1', 'Dog 7', 'v1.2', 'A.B'):
            self.assertFalse(open_share.looks_like_address(name), name)

    def test_what_the_cloud_would_refuse_is_left_out_or_cut(self):
        store = self.platform.store
        store.put('projects', {'id': 'has space', 'name': '编号不合规'})
        store.put('projects', {'id': 'project-big', 'name': 'x' * 500, 'objective': '长' * 20000})
        shared = {r['id']: r for r in open_share.tasks(store)}
        self.assertNotIn('has space', shared)
        self.assertEqual(len(shared['project-big']['title']), 200)
        self.assertLessEqual(len(json.dumps(shared['project-big']['data'], ensure_ascii=False).encode()), open_share.MAX_DATA_BYTES)

    def test_parts(self):
        records = [{'id': 'r%d' % i, 'data': {}} for i in range(450)]
        parts = open_platform._parts(records)
        self.assertEqual([len(part) for part in parts], [200, 200, 50])
        self.assertEqual(open_platform._parts([]), [[]])                                    # an empty list still replaces what was there
        heavy = [{'id': 'r%d' % i, 'data': {'t': 'x' * 10000}} for i in range(100)]
        self.assertTrue(all(len(json.dumps(part).encode()) <= open_platform.MAX_CHUNK_BYTES for part in open_platform._parts(heavy)))
        self.assertGreater(len(open_platform._parts(heavy)), 1)


class Offline(unittest.TestCase):
    """With no cloud sign-in: the page still opens, and nothing is sent or started."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='nx-issue94-')
        self.addCleanup(self.tmp.cleanup)
        self.platform = Platform(self.tmp.name + '/platform')
        self.addCleanup(self.platform.close)

    def test_the_overview_without_a_sign_in(self):
        view = self.platform.open_platform.overview()
        self.assertFalse(view['account']['logged_in'])
        self.assertEqual((view['keys'], view['shared'], view['cloud_error']), (None, None, None))
        self.assertEqual(view['sharing']['enabled'], False)
        self.assertEqual([p['id'] for p in view['presets']], ['read', 'call', 'publish'])
        self.assertIsNone(self.platform.open_platform.timer)                               # sharing is off: no timer

    def test_what_needs_the_cloud_says_so(self):
        op = self.platform.open_platform
        for call in (lambda: op.key_create({'name': 'k', 'preset': 'read'}), lambda: op.share({'enabled': True, 'confirm': True}), op.calls):
            with self.assertRaises(CodedError) as caught:
                call()
            self.assertEqual(caught.exception.code, 'cloud_login_required')
        self.assertFalse(op.settings().get('sharing'))

    def test_input_is_checked_before_anything_is_asked(self):
        op = self.platform.open_platform
        with mock.patch.object(op, '_call', side_effect=AssertionError('the cloud was asked')):
            for bad in ({}, {'name': '', 'preset': 'read'}, {'name': 'x' * 61, 'preset': 'read'}, {'name': 'k', 'preset': 'root'}, {'name': 5, 'preset': 'read'}):
                self.assertRaises(ValueError, op.key_create, bad)
            for bad in ({}, {'key_id': 'a b', 'confirm': True}, {'key_id': '../x', 'confirm': True}):
                self.assertRaises(ValueError, op.key_revoke, bad)
            with self.assertRaises(CodedError) as caught:
                op.key_revoke({'key_id': 'key_1'})
            self.assertEqual(caught.exception.code, 'open_confirm_required')
            with self.assertRaises(CodedError) as caught:
                op.share({'enabled': True})
            self.assertEqual(caught.exception.code, 'open_confirm_required')
            self.assertRaises(ValueError, op.share, {'enabled': 'yes'})
            self.assertRaises(ValueError, op.calls, {'before': 'x&limit=9999'})
            self.assertRaises(ValueError, op.sync_now)


@unittest.skipIf(cloud_fixture is None, SKIP)
class AgainstTheCloud(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cloud = cloud_fixture.CloudServer(models=())
        cls.count = 0

    @classmethod
    def tearDownClass(cls):
        cls.cloud.stop()

    verified = True

    def setUp(self):
        type(self).count += 1
        self.work = tempfile.TemporaryDirectory(prefix='nx-issue94-real-')
        self.addCleanup(self.work.cleanup)
        with mock.patch.dict(os.environ, {'NEUXMIND_OPEN_SHARE_SECONDS': '0'}):             # the tests send by hand
            self.platform = Platform(os.path.join(self.work.name, 'state'))
        self.addCleanup(self.platform.close)
        email = 'open%d-%s@issue94.test' % (self.count, secrets.token_hex(3))
        self.cloud.register(email, verify=self.verified)
        self.platform.cloud.configure({'base_url': self.cloud.url})
        self.platform.cloud.login({'email': email, 'password': cloud_fixture.PASSWORD})
        self.op = self.platform.open_platform
        plant(self.platform.store)

    def read(self, path, key, status=200):
        request = urllib.request.Request(self.cloud.url + '/api/v1' + path, headers={'Authorization': 'Bearer ' + key})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                self.assertEqual(response.status, status)
                return json.loads(response.read())
        except urllib.error.HTTPError as exc:
            body = exc.read()
            self.assertEqual(exc.code, status, body)
            return json.loads(body or b'{}')

    def key(self, preset='read'):
        return self.op.key_create({'name': '第三方 ' + preset, 'preset': preset})['key']


class Keys(AgainstTheCloud):
    def test_a_key_is_created_shown_once_listed_and_revoked(self):
        self.assertEqual(self.op.overview()['keys'], [])
        made = self.key('call')
        self.assertTrue(made['secret'].startswith('nx_live_'))
        self.assertEqual((made['preset'], made['revoked']), ('call', False))
        listed = self.op.overview()['keys']
        self.assertEqual([(k['id'], k['name'], k['preset']) for k in listed], [(made['id'], '第三方 call', 'call')])
        self.assertNotIn(made['secret'], json.dumps(self.op.overview()))                    # never again
        self.assertNotIn(made['secret'], json.dumps(self.platform.store.list('events')))
        self.assertEqual(self.read('/open/robots', made['secret'])['robots'], [])
        with self.assertRaises(CodedError):
            self.op.key_revoke({'key_id': made['id']})
        self.op.key_revoke({'key_id': made['id'], 'confirm': True})
        self.assertTrue(self.op.overview()['keys'][0]['revoked'])
        self.read('/open/robots', made['secret'], 401)
        actions = [e['action'] for e in self.platform.store.list('events')]
        self.assertIn('open_platform.key_created', actions)
        self.assertIn('open_platform.key_revoked', actions)

    def test_what_each_kind_of_key_may_do(self):
        read, call, publish = (self.key(preset)['secret'] for preset in ('read', 'call', 'publish'))
        self.read('/open/skills', read)
        self.read('/open/workspace', read)
        self.assertEqual(self.read('/open/robots', read, 403)['code'], 'scope_missing')       # a reader moves nothing
        self.read('/open/robots', call)
        self.read('/open/calls', publish)

    def test_the_calls_of_third_parties(self):
        self.assertEqual(self.op.calls(), {'calls': [], 'more': False, 'next_before': None})


class Sharing(AgainstTheCloud):
    def test_off_until_switched_on_then_third_parties_read_the_summaries(self):
        key = self.key()['secret']
        self.assertEqual(self.read('/open/workspace', key)['records'], 0)
        self.assertEqual(self.op.sync(), [])                                                # off: nothing is sent
        self.assertEqual(self.read('/open/workspace', key)['records'], 0)
        view = self.op.share({'enabled': True, 'confirm': True})['sharing']
        self.assertTrue(view['enabled'])
        self.assertEqual(view['counts'], {'tasks': 1, 'applications': 1, 'robots': 3, 'runs': 1, 'simulations': 1, 'models': 1,
                                          'datasets': 1, 'training-jobs': 1, 'usage': 1})
        summary = self.read('/open/workspace', key)
        self.assertEqual({k['kind']: k['records'] for k in summary['kinds']}, view['counts'])
        task = self.read('/open/workspace/tasks/project-1', key)['record']
        self.assertEqual((task['title'], task['data']['objective']), ('巡检二楼', '每天巡检一次'))
        runs = self.read('/open/workspace/runs?task_id=project-1', key)['records']
        self.assertEqual([r['id'] for r in runs], ['run-op-1'])
        everything = json.dumps([self.read('/open/workspace/' + kind, key) for kind in open_share.KINDS], ensure_ascii=False)
        for kept in (ADDRESS, TOKEN, SECRET_PARAMETER, 'robotuser'):
            self.assertNotIn(kept, everything)
        overview = self.op.overview()
        self.assertEqual(overview['shared']['records'], 11)

    def test_only_what_changed_is_sent_again_and_a_deleted_record_disappears(self):
        key = self.key()['secret']
        self.op.share({'enabled': True, 'confirm': True})
        self.assertEqual(self.op.sync(), [])                                                # nothing changed
        self.platform.store.put('projects', {'id': 'project-2', 'name': '送货', 'created_at': '2026-11-28T03:00:00+00:00'})
        self.assertEqual(self.op.sync(), ['tasks'])
        self.assertEqual({r['id'] for r in self.read('/open/workspace/tasks', key)['records']}, {'project-1', 'project-2'})
        self.platform.store.delete('projects', 'project-1')
        self.assertEqual(self.op.sync(), ['tasks'])
        self.assertEqual([r['id'] for r in self.read('/open/workspace/tasks', key)['records']], ['project-2'])
        self.assertEqual(len(self.op.sync_now()['sharing']['counts']), len(open_share.KINDS))  # by hand: everything again
        self.assertEqual(self.read('/open/workspace', key)['records'], 11)

    def test_switching_off_deletes_what_was_shared(self):
        key = self.key()['secret']
        self.op.share({'enabled': True, 'confirm': True})
        self.assertEqual(self.read('/open/workspace', key)['records'], 11)
        answer = self.op.share({'enabled': False})
        view = answer['sharing']
        self.assertTrue(answer['cloud_cleared'])
        self.assertEqual((view['enabled'], view['last_sync_at'], view['last_error'], sum(view['counts'].values())), (False, None, None, 0))
        self.assertEqual(self.read('/open/workspace', key)['records'], 0)
        self.assertEqual(self.op.sync(force=True), [])
        self.assertRaises(ValueError, self.op.sync_now)

    def test_a_cloud_that_cannot_be_reached_is_remembered_not_raised_by_the_timer(self):
        self.op.share({'enabled': True, 'confirm': True})
        self.platform.store.put('projects', {'id': 'project-3', 'name': '新任务'})
        with mock.patch.object(self.op, '_call', side_effect=CloudError('无法连接云平台', code='cloud_unreachable')):
            self.assertEqual(self.op.sync(), [])
            self.assertEqual(self.op.sharing_view()['last_error']['code'], 'cloud_unreachable')
            self.assertRaises(CloudError, self.op.sync_now)
        self.assertEqual(self.op.sync(), ['tasks'])                                         # sent once the cloud is back
        self.assertIsNone(self.op.sharing_view()['last_error'])

    def test_another_cloud_account_is_never_sent_what_the_first_one_agreed_to_share(self):
        first = self.key()['secret']
        self.op.share({'enabled': True, 'confirm': True})
        other = 'other%d-%s@issue94.test' % (self.count, secrets.token_hex(3))
        self.cloud.register(other)
        self.platform.cloud.logout({})
        self.platform.cloud.login({'email': other, 'password': cloud_fixture.PASSWORD})
        second = self.key()['secret']
        self.platform.store.put('projects', {'id': 'project-9', 'name': '换账户之后的任务'})
        self.assertEqual(self.op.sync(force=True), [])
        view = self.op.sharing_view()
        self.assertEqual((view['enabled'], view['last_error']['code']), (False, 'open_account_changed'))
        self.assertEqual(self.read('/open/workspace', second)['records'], 0)                # nothing went to the new account
        self.assertEqual(self.read('/open/workspace', first)['records'], 11)                # the first one's stay until it stops sharing
        self.op.share({'enabled': True, 'confirm': True})                                   # the new account agrees for itself
        self.assertEqual(self.read('/open/workspace', second)['records'], 12)
        self.assertIsNone(self.op.sharing_view()['last_error'])

    def test_a_switch_on_that_fails_half_way_takes_back_what_went_up(self):
        key = self.key()['secret']
        real, sent = self.op._call, []

        def fails_at_runs(method, path, payload=None):
            if method == 'PUT' and path.endswith('/runs'):
                raise CloudError('云平台出错', code='cloud_unreachable')
            sent.append((method, path))
            return real(method, path, payload)
        with mock.patch.object(self.op, '_call', side_effect=fails_at_runs):
            self.assertRaises(CloudError, self.op.share, {'enabled': True, 'confirm': True})
        self.assertIn(('PUT', '/workspace/records/robots'), sent)                           # three kinds did go up
        view = self.op.sharing_view()
        self.assertEqual((view['enabled'], view['last_error'], sum(view['counts'].values())), (False, None, 0))
        self.assertEqual(self.read('/open/workspace', key)['records'], 0)                   # and were taken back
        self.assertIsNone(self.op.timer)

    def test_switching_off_stops_sending_even_when_the_cloud_cannot_be_told(self):
        key = self.key()['secret']
        self.op.share({'enabled': True, 'confirm': True})
        with mock.patch.object(self.op, '_call', side_effect=CloudError('无法连接云平台', code='cloud_unreachable')):
            answer = self.op.share({'enabled': False})
        self.assertFalse(answer['cloud_cleared'])
        self.assertEqual((answer['sharing']['enabled'], answer['sharing']['last_error']['code']), (False, 'open_records_left'))
        self.platform.store.put('projects', {'id': 'project-5', 'name': '关了之后的任务'})
        self.assertEqual(self.op.sync(force=True), [])
        self.assertEqual(self.read('/open/workspace', key)['records'], 11)                  # still there, and the page says so
        self.op.share({'enabled': True, 'confirm': True})                                   # the way out the message names
        self.assertTrue(self.op.share({'enabled': False})['cloud_cleared'])
        self.assertEqual(self.read('/open/workspace', key)['records'], 0)

    def test_the_timer_runs_only_while_sharing_is_on(self):
        self.op.interval = 0.05
        self.assertIsNone(self.op.timer)
        self.op.share({'enabled': True, 'confirm': True})
        self.assertTrue(self.op.timer.is_alive())
        self.op.share({'enabled': False})
        self.op.timer.join(timeout=3)
        self.assertFalse(self.op.timer.is_alive())


class Unverified(AgainstTheCloud):
    verified = False

    def test_sharing_is_refused_and_stays_off(self):
        with self.assertRaises(CloudError) as caught:
            self.op.share({'enabled': True, 'confirm': True})
        self.assertEqual(caught.exception.code, 'email_unverified')
        self.assertFalse(self.op.sharing_view()['enabled'])
        self.assertIsNone(self.op.timer)


class OverHttp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='nx-issue94-http-')
        self.addCleanup(self.tmp.cleanup)
        self.app = Application(self.tmp.name)
        self.addCleanup(self.app.close)
        self.server = Server(make_handler(self.app))
        self.addCleanup(self.server.close)
        self.host = self.server.url.split('//')[1]

    def call(self, method, path, body=None, cookie=None):
        connection = http.client.HTTPConnection(self.host, timeout=10)
        headers = {'Content-Type': 'application/json'} if body is not None else {}
        if cookie:
            headers['Cookie'] = cookie
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, response.getheader('Content-Type', ''), data, response.getheader('Set-Cookie')

    def test_the_page_files_are_served(self):
        index = self.call('GET', '/')[2].decode()
        for line in LINES:
            self.assertIn(line, index)
            self.assertGreater(index.index(line), index.index('/app.js'))
        self.assertLess(index.index('/guide.js'), index.index('/icons.js'))                 # icons.js reads the table the pages added to
        for name in FILES:
            status, kind, data, _ = self.call('GET', '/' + name)
            self.assertEqual(status, 200, name)
            self.assertIn('javascript' if name.endswith('.js') else 'css', kind)
            self.assertGreater(len(data), 500, name)

    def test_the_routes_need_a_sign_in(self):
        for route in ('overview', 'calls', 'key-create', 'key-revoke', 'share', 'sync'):
            status, _, data, _ = self.call('POST', '/api/open-platform/' + route, {})
            self.assertEqual(status, 401, route)


class Pages(unittest.TestCase):
    def test_the_guide_has_a_chapter_for_every_page_of_the_sidebar(self):
        chapters = constant(ROOT / 'web' / 'guide_content.js', 'GUIDE_CHAPTERS')
        ids = [chapter['id'] for chapter in chapters]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids[0], 'start')
        app_js = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
        sidebar = dict(re.findall(r"\['([a-z-]+)','([^']+)'\]", re.search(r'const navigation=\[(.*?)\];', app_js).group(1)))
        sidebar.update({'library': '资料库', 'cloud-skills': '技能发布', 'cloud-skill-load': '技能加载'})
        hidden = set(re.findall(r"'([a-z]+)'", re.search(r'HIDDEN_PAGES\s*=[^\[]*\[(.*?)\]', (ROOT / 'web' / 'hidden_pages.js').read_text(encoding='utf-8')).group(1)))
        visible = {route: name for route, name in sidebar.items() if route not in hidden}
        by_route = {chapter['route']: chapter for chapter in chapters if chapter['route']}
        self.assertEqual(set(by_route), set(visible))
        for route, chapter in by_route.items():
            self.assertEqual(chapter['title'], visible[route], route)                       # a chapter is called what the sidebar calls the page
            self.assertEqual(chapter['id'], route)
        for chapter in chapters:
            self.assertTrue(chapter['intro'].strip(), chapter['id'])
            self.assertGreaterEqual(len(chapter['sections']), 1, chapter['id'])
            for section in chapter['sections']:
                self.assertTrue(section['title'].strip())
                self.assertLessEqual(set(section), {'title', 'text', 'steps', 'tips'}, chapter['id'])
                self.assertTrue(any(section.get(part) for part in ('text', 'steps', 'tips')), section['title'])
                for part in ('text', 'steps', 'tips'):
                    for line in section.get(part, []):
                        self.assertIsInstance(line, str)
                        self.assertNotRegex(line, r'[<>`]|issue|#\d', chapter['id'])           # plain text for a reader, nothing internal

    def test_names_in_the_guide_exist_on_the_pages(self):
        chapters = constant(ROOT / 'web' / 'guide_content.js', 'GUIDE_CHAPTERS')
        pages = ''.join(path.read_text(encoding='utf-8') for path in sorted((ROOT / 'web').glob('*.js'))
                        if path.name not in ('guide_content.js', 'guide.js')) + (ROOT / 'web' / 'index.html').read_text(encoding='utf-8')
        text = json.dumps(chapters, ensure_ascii=False) + (ROOT / 'web' / 'guide.js').read_text(encoding='utf-8')
        missing = sorted({name for name in re.findall(r'「([^」]{1,20})」', text) if name not in pages and '$' not in name})
        self.assertEqual(missing, [])

    def test_the_two_pages_are_titled_and_the_account_menu_opens_the_guide(self):
        titles = (ROOT / 'web' / 'page_titles.js').read_text(encoding='utf-8')
        self.assertIn("'open-platform': ['OPEN PLATFORM', '开放平台']", titles)
        self.assertIn("guide: ['USER GUIDE', '使用说明']", titles)
        guide = (ROOT / 'web' / 'guide.js').read_text(encoding='utf-8')
        self.assertIn("type === 'guide' || type === 'system-info'", guide)


if __name__ == '__main__':
    unittest.main()

"""The task display reads only the account's persisted evidence."""
import http.client
import json
import secrets
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from brainos.store import Store
from brainos import task_display


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name)
        self.addCleanup(self.store.close)
        self.platform = SimpleNamespace(store=self.store)
        self.put('projects', 'task', name='仓库', objective='巡检', robot_id='real')
        self.put('robots', 'real', name='真实机器人', endpoint='http://private', token='secret')
        self.put('robots', 'sim', name='仓库仿真', sim={'kind': 'mujoco'}, endpoint='http://local')
        self.put('applications', 'app1', name='旧版', created_at='1', steps=[])
        self.put('applications', 'app2', root_application_id='app1', name='新版', created_at='2',
                 product={'vendor': 'zs', 'model': 'L2U'}, steps=[{'skill_id': 'registered'}])
        self.put('task_applications', 'binding', project_id='task', application_id='app1')
        self.put('skills', 'registered', name='巡检', entrypoint='patrol_places')
        self.put('task_sims', 'scene-record', project_id='task', robot_id='sim', active='patrol_places',
                 envs={'patrol_places': {'saved': {'scene_id': 'scene1', 'preview': True, 'model_dir': '/private/model',
                    'product': {'vendor': 'zs', 'model': 'L2U'}, 'built_at': '2026-01-01',
                    'scene': {'summary': '仓库', 'floor': {}, 'sky': 'sky', 'objects': [{}, {}],
                              'props': [{}], 'places': [{'name': '会议室'}]}}}})

    def put(self, kind, key, **fields):
        return self.store.put(kind, {'id': key, **fields})

    def test_saved_scene_and_skill_are_sanitized_without_dependencies_or_writes(self):
        before = {kind: self.store.list(kind) for kind in self.store.kinds()}
        self.platform.sims = Mock(side_effect=AssertionError('no simulator'))
        self.platform.cloud = Mock(side_effect=AssertionError('no cloud'))
        with unittest.mock.patch.object(self.store, 'put', side_effect=AssertionError('no writes')):
            result = task_display.snapshot(self.platform, {'project_id': 'task'})
        self.assertEqual(result['robot'], {'id': 'sim', 'name': '仓库仿真', 'simulated': True})
        skill = result['skills'][0]
        self.assertEqual((skill['id'], skill['title']), ('patrol_places', '巡检'))
        self.assertEqual(skill['environment']['item_count'], 6)
        self.assertEqual(skill['environment']['places'], ['会议室'])
        self.assertNotIn('model_dir', skill['environment'])
        self.assertNotIn('scene', skill['environment'])
        self.assertEqual(result['active_skill_id'], 'patrol_places')
        self.assertEqual(before, {kind: self.store.list(kind) for kind in self.store.kinds()})
        self.assertEqual(self.platform.sims.mock_calls, [])
        self.assertEqual(self.platform.cloud.mock_calls, [])

    def test_task_records_include_application_versions_and_dedicated_sim_not_unrelated(self):
        self.put('operations', 'old-app', application_id='app1', robot_id='other')
        self.put('operations', 'sim-op', robot_id='sim')
        self.put('operations', 'real-op', robot_id='real')
        self.put('operations', 'unrelated', robot_id='other')
        for operation in ('old-app', 'sim-op', 'real-op', 'unrelated'):
            self.put('run_records', 'run-' + operation, operation_id=operation, duration_s=76.4,
                     distance_m=42.41, note='record', unsafe_path='/secret')
        result = task_display.snapshot(self.platform, {'project_id': 'task'})
        self.assertEqual(set(result['operation_ids']), {'old-app', 'sim-op', 'real-op'})
        self.assertEqual({r['operation_id'] for r in result['summaries']}, {'old-app', 'sim-op', 'real-op'})
        self.assertTrue(all('unsafe_path' not in r for r in result['summaries']))
        self.assertTrue(all('scene_matches' not in r for r in result['summaries']))

    def test_frozen_step_entrypoint_survives_changed_or_deleted_skill(self):
        app = self.store.get('applications', 'app2')
        self.store.put('applications', {**app, 'steps': [{'skill_id': 'registered', 'entrypoint': 'patrol_places'}]})
        self.put('skills', 'registered', name='巡检', entrypoint='changed')
        self.assertEqual([s['id'] for s in task_display.snapshot(self.platform, {'project_id': 'task'})['skills']], ['patrol_places'])
        self.store.delete('skills', 'registered')
        self.assertEqual([s['id'] for s in task_display.snapshot(self.platform, {'project_id': 'task'})['skills']], ['patrol_places'])

    def test_release_operation_resolves_application(self):
        self.put('deployments', 'release', application_id='app1')
        self.put('operations', 'start', release_id='release', robot_id='other')
        self.assertIn('start', task_display.snapshot(self.platform, {'project_id': 'task'})['operation_ids'])

    def test_empty_task_and_deleted_environment_have_explicit_empty_values(self):
        self.put('projects', 'empty', name='空任务')
        result = task_display.snapshot(self.platform, {'project_id': 'empty'})
        self.assertEqual(result['skills'], [])
        self.assertEqual(result['summaries'], [])
        self.assertIsNone(result['robot'])
        self.store.delete('task_sims', 'scene-record')
        result = task_display.snapshot(self.platform, {'project_id': 'task'})
        self.assertIsNone(result['skills'][0]['environment'])

    def test_wrong_product_marks_environment_stale(self):
        self.put('robots', 'real', name='不同机器人', product={'vendor': 'other', 'model': 'other'})
        self.assertTrue(task_display.snapshot(self.platform, {'project_id': 'task'})['skills'][0]['environment']['stale'])

    def test_missing_home_and_foreign_task_are_rejected(self):
        self.put('projects', 'project-robot-home', name='机器人')
        for key in ('missing', 'project-robot-home', '', None):
            with self.subTest(key=key), self.assertRaises(ValueError):
                task_display.snapshot(self.platform, {'project_id': key})
        with tempfile.TemporaryDirectory() as other_dir:
            other = Store(other_dir)
            try:
                with self.assertRaises(ValueError):
                    task_display.snapshot(SimpleNamespace(store=other), {'project_id': 'task'})
            finally:
                other.close()


class SnapshotHTTPTests(unittest.TestCase):
    def setUp(self):
        from brainos.server import Application, make_handler
        from test_product import Server
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = Application(self.tmp.name)
        self.addCleanup(self.app.close)
        self.server = Server(make_handler(self.app))
        self.addCleanup(self.server.close)

    def call(self, path, payload, cookie=None):
        connection = http.client.HTTPConnection(self.server.url.removeprefix('http://'), timeout=20)
        headers = {'Content-Type': 'application/json', **({'Cookie': cookie} if cookie else {})}
        connection.request('POST', '/api/' + path, json.dumps(payload), headers)
        response = connection.getresponse()
        body, status, set_cookie = json.loads(response.read()), response.status, response.getheader('Set-Cookie')
        connection.close()
        return status, body, set_cookie

    def account(self, email):
        form = {'name': 'display test', 'email': email, 'password': 'Aa1-' + secrets.token_hex(8)}
        _, sent, _ = self.call('register/start', form)
        status, body, cookie = self.call('register', {**form, 'code': sent['dev_code']})
        self.assertEqual(status, 200, body)
        return cookie.split(';')[0]

    def test_route_requires_account_and_scopes_snapshot_to_its_workspace(self):
        self.assertEqual(self.call('task-display/view', {'project_id': 'task'})[0], 401)
        first, second = self.account('first@example.test'), self.account('second@example.test')
        status, task, _ = self.call('projects', {'name': '仅第一个账号', 'objective': '巡检'}, first)
        self.assertEqual(status, 200, task)
        status, body, _ = self.call('task-display/view', {'project_id': task['id']}, first)
        self.assertEqual(status, 200, body)
        self.assertEqual(body['task']['name'], '仅第一个账号')
        self.assertEqual(self.call('task-display/view', {'project_id': task['id']}, second)[0], 400)


if __name__ == '__main__':
    unittest.main()

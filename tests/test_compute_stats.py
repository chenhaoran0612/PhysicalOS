"""Issue #88: 平台模型与算力 shows what the account really used — the model calls of the 工程助手, its
sessions, the simulations and the training that were recorded on this computer.

Nothing here starts a session, a simulation or an evaluation: the records are put into the store."""
import sqlite3
import tempfile
import unittest
from unittest import mock

from brainos import compute_stats
from brainos.service import Platform

USAGE = {'totalTokens': 31192, 'inputTokens': 30940, 'cachedInputTokens': 3200, 'cacheWriteInputTokens': 0,
         'outputTokens': 252, 'reasoningOutputTokens': 40}


def session(key, **values):
    return {'id': 'agent-session-' + key, 'project_id': 'project-1', 'mode': 'engineering', 'model': 'model-a', 'billing': 'tokenfans',
            'name': '会话 ' + key, 'status': 'completed', 'usage': {}, 'created_at': '2026-11-28T02:00:00+00:00',
            'updated_at': '2026-11-28T02:05:00+00:00', **values}


def run(key, **values):
    return {'id': 'run-' + key, 'operation_id': 'op-' + key, 'robot_id': 'robot-sim', 'kind': 'skill_run', 'state': 'final',
            'run_status': 'succeeded', 'target': 'patrol', 'started_at': 1795870225.2, 'ended_at': 1795870243.5, 'duration_s': 18.3,
            'simulated': True, 'followed_at': '2026-11-28T12:50:25+00:00', **values}


class Pure(unittest.TestCase):
    """``compute_stats.build``: lists of records in, figures and rows out."""

    def build(self, **given):
        return compute_stats.build({key: given.get(key, []) for key in compute_stats.SOURCES})

    def test_nothing_recorded_gives_zeros_and_no_rows(self):
        stats = self.build()
        self.assertEqual(stats['inference'], {'tokens': 0, 'input': 0, 'cached': 0, 'output': 0, 'reasoning': 0, 'sessions': 0, 'models': []})
        self.assertEqual(stats['agent'], {'sessions': 0, 'active': 0, 'completed': 0, 'failed': 0, 'interrupted': 0, 'modes': []})
        self.assertEqual(stats['simulation'], {'robots': 0, 'running': 0, 'runs': 0, 'succeeded': 0, 'seconds': 0, 'evaluations': 0,
                                               'cases': 0, 'environments': 0})
        self.assertEqual(stats['training'], {'rounds': 0, 'open': 0, 'accepted': 0, 'versions': 0, 'steps': 0, 'models': 0})
        self.assertEqual(stats['records'], [])

    def test_tokens_are_summed_over_sessions_and_split_by_model(self):
        stats = self.build(sessions=[session('a', usage=USAGE), session('b', usage={'totalTokens': 1000, 'inputTokens': 900, 'outputTokens': 100}),
                                     session('c', model='model-b', usage={'totalTokens': 50000, 'inputTokens': 49000, 'outputTokens': 1000}),
                                     session('d', model='model-b', status='failed')])
        self.assertEqual(stats['inference'], {
            'tokens': 82192, 'input': 80840, 'cached': 3200, 'output': 1352, 'reasoning': 40, 'sessions': 3,
            'models': [{'model': 'model-b', 'sessions': 1, 'tokens': 50000}, {'model': 'model-a', 'sessions': 2, 'tokens': 32192}]})

    def test_a_continued_session_counts_its_earlier_runs_too(self):
        earlier = {'totalTokens': 1000, 'inputTokens': 900, 'cachedInputTokens': 100, 'outputTokens': 100, 'reasoningOutputTokens': 10}
        stats = self.build(sessions=[session('a', usage=USAGE, usage_earlier=earlier), session('b', usage={}, usage_earlier=earlier),
                                     session('c', usage={'totalTokens': 5}, usage_earlier='a lot'), session('d', usage_earlier={'totalTokens': -3})])
        self.assertEqual(stats['inference'], {'tokens': 33197, 'input': 32740, 'cached': 3400, 'output': 452, 'reasoning': 60, 'sessions': 3,
                                              'models': [{'model': 'model-a', 'sessions': 3, 'tokens': 33197}]})
        self.assertEqual({r['id']: r['tokens'] for r in stats['records']},
                         {'agent-session-a': 32192, 'agent-session-b': 1000, 'agent-session-c': 5, 'agent-session-d': 0})

    def test_usage_that_is_not_a_count_is_not_added(self):
        stats = self.build(sessions=[session('a', usage={'totalTokens': '12', 'inputTokens': True, 'outputTokens': -5}),
                                     session('b', usage=None), session('c', usage='many')])
        self.assertEqual((stats['inference']['tokens'], stats['inference']['sessions']), (0, 0))
        self.assertEqual(stats['agent']['sessions'], 3)

    def test_sessions_are_counted_by_how_they_stand_and_by_what_they_were_for(self):
        stats = self.build(sessions=[session('a', mode='discovery'), session('b', mode='discovery', status='failed'),
                                     session('c', mode='repair', status='running'), session('d', status='waiting_input'),
                                     session('e', status='interrupted'), session('f', mode='something-new')])
        self.assertEqual({k: stats['agent'][k] for k in ('sessions', 'active', 'completed', 'failed', 'interrupted')},
                         {'sessions': 6, 'active': 2, 'completed': 2, 'failed': 1, 'interrupted': 1})
        self.assertEqual(stats['agent']['modes'], [{'mode': 'discovery', 'name': '本体调查', 'sessions': 2},
                                                   {'mode': 'engineering', 'name': '工程任务', 'sessions': 2},
                                                   {'mode': 'repair', 'name': '硬件修复', 'sessions': 1},
                                                   {'mode': 'something-new', 'name': 'something-new', 'sessions': 1}])

    def test_only_simulated_runs_count_as_simulation(self):
        stats = self.build(runs=[run('a'), run('b', run_status='failed', duration_s=1.7), run('c', simulated=False, duration_s=100),
                                 run('d', state='following', run_status=None, duration_s=None)],
                           robots=[{'id': 'robot-sim', 'name': '仿真小鸭', 'sim': {'state': 'running'}},
                                   {'id': 'robot-off', 'name': '仿真狗', 'sim': {'state': 'stopped'}}, {'id': 'robot-real', 'name': '真机'}])
        self.assertEqual({k: stats['simulation'][k] for k in ('robots', 'running', 'runs', 'succeeded', 'seconds')},
                         {'robots': 2, 'running': 1, 'runs': 3, 'succeeded': 1, 'seconds': 20.0})

    def test_evaluations_run_in_the_simulation_count_with_their_cases_and_time(self):
        evaluations = [{'id': 'hube-1', 'model_id': 'hubm-1', 'mode': 'run', 'status': 'done', 'passed': 2, 'total': 2,
                        'cases': [{'success': True, 'duration_s': 4.0}, {'success': True, 'duration_s': 4.5}], 'created_at': '2026-11-28T03:00:00+00:00'},
                       {'id': 'hube-2', 'model_id': 'hubm-1', 'mode': 'imported', 'status': 'done', 'passed': 10, 'total': 10, 'created_at': '2026-11-28T03:10:00+00:00'}]
        stats = self.build(evaluations=evaluations, models=[{'id': 'hubm-1', 'name': '点头'}])
        self.assertEqual({k: stats['simulation'][k] for k in ('evaluations', 'cases', 'seconds')}, {'evaluations': 1, 'cases': 2, 'seconds': 8.5})
        self.assertEqual([r['id'] for r in stats['records']], ['hube-1'])

    def test_saved_environments_are_counted_per_skill(self):
        sims = [{'id': 'task-sim-1', 'envs': {'patrol': {'saved': {'scene_id': 's1'}}, 'wave': {'build': {'status': 'failed'}}}},
                {'id': 'task-sim-2', 'envs': {}}, {'id': 'task-sim-3'}]
        self.assertEqual(self.build(task_sims=sims)['simulation']['environments'], 1)

    def test_training_counts_rounds_and_the_versions_that_say_how_they_were_trained(self):
        rounds = [{'id': 'hubr-1', 'model_id': 'hubm-1', 'number': 1, 'status': 'accepted', 'created_at': '2026-11-28T02:46:00+00:00', 'closed_at': '2026-11-28T13:23:00+00:00'},
                  {'id': 'hubr-2', 'model_id': 'hubm-1', 'number': 2, 'status': 'training', 'created_at': '2026-11-28T13:30:00+00:00'},
                  {'id': 'hubr-3', 'model_id': 'hubm-2', 'number': 1, 'status': 'rejected', 'created_at': '2026-11-27T10:00:00+00:00'}]
        versions = [{'id': 'hubv-1', 'model_id': 'hubm-1', 'label': '第 6 轮 · 第 108 次更新', 'origin': {'round': 6, 'update': 108, 'steps': 2048, 'device': 'GPU'},
                     'created_at': '2026-11-28T13:20:00+00:00'},
                    {'id': 'hubv-2', 'model_id': 'hubm-1', 'label': '上传的', 'origin': {}, 'created_at': '2026-11-28T13:21:00+00:00'},
                    {'id': 'hubv-3', 'model_id': 'hubm-3', 'label': '另一个', 'origin': {'steps': 1000}, 'created_at': '2026-11-28T13:22:00+00:00'}]
        stats = self.build(rounds=rounds, versions=versions, models=[{'id': 'hubm-1', 'name': '点头'}])
        self.assertEqual(stats['training'], {'rounds': 3, 'open': 1, 'accepted': 1, 'versions': 2, 'steps': 3048, 'models': 3})

    def test_rows_are_newest_first_and_say_which_figures_they_belong_to(self):
        stats = self.build(
            sessions=[session('a', usage=USAGE, created_at='2026-11-28T02:40:16+00:00'), session('b', created_at='2026-11-28T12:41:15+00:00', status='failed')],
            runs=[run('a', followed_at='2026-11-28T12:50:25+00:00')],
            rounds=[{'id': 'hubr-1', 'model_id': 'hubm-1', 'number': 1, 'status': 'accepted', 'created_at': '2026-11-28T02:46:00+00:00'}],
            versions=[{'id': 'hubv-1', 'model_id': 'hubm-1', 'label': '第 6 轮', 'origin': {'steps': 2048, 'device': 'GPU'}, 'created_at': '2026-11-28T13:20:00+00:00'}],
            models=[{'id': 'hubm-1', 'name': '点头'}], projects=[{'id': 'project-1', 'name': '办公室巡检'}],
            robots=[{'id': 'robot-sim', 'name': '仿真小鸭', 'sim': {'state': 'running'}}])
        rows = stats['records']
        self.assertEqual([(r['type'], r['id']) for r in rows], [('version', 'hubv-1'), ('run', 'run-a'), ('session', 'agent-session-b'),
                                                               ('round', 'hubr-1'), ('session', 'agent-session-a')])
        self.assertEqual([r['categories'] for r in rows], [['training'], ['simulation'], ['agent'], ['training'], ['agent', 'inference']])
        used = rows[4]
        self.assertEqual((used['name'], used['task'], used['model'], used['tokens'], used['status'], used['mode_name']),
                         ('会话 a', '办公室巡检', 'model-a', 31192, 'completed', '工程任务'))
        self.assertEqual((rows[1]['robot'], rows[1]['duration_s'], rows[1]['status'], rows[1]['operation_id'], rows[1]['at']),
                         ('仿真小鸭', 18.3, 'succeeded', 'op-a', '2026-11-28T12:50:25+00:00'))
        self.assertEqual((rows[0]['model_name'], rows[0]['steps'], rows[0]['device']), ('点头', 2048, 'GPU'))
        self.assertEqual((rows[3]['model_name'], rows[3]['number'], rows[3]['status']), ('点头', 1, 'accepted'))

    def test_a_run_without_a_followed_time_is_dated_by_its_start(self):
        rows = self.build(runs=[run('a', followed_at=None, started_at=1795870225.2)])['records']
        self.assertTrue(rows[0]['at'].startswith('2026-11-'), rows[0]['at'])

    def test_the_list_is_cut_and_says_how_many_there_were(self):
        many = [session(str(i), created_at=f'2026-11-{1 + i % 28:02d}T00:00:{i % 60:02d}+00:00') for i in range(compute_stats.ROWS_MAX + 7)]
        stats = self.build(sessions=many)
        self.assertEqual((len(stats['records']), stats['records_total'], stats['agent']['sessions']),
                         (compute_stats.ROWS_MAX, compute_stats.ROWS_MAX + 7, compute_stats.ROWS_MAX + 7))

    def test_a_damaged_record_does_not_take_the_figures_away(self):
        stats = self.build(
            sessions=['x', None, session('a', usage=USAGE, project_id=['p'], model={'m': 1}, name=None, created_at=None)],
            runs=[7, run('a', robot_id={'r': 1}, duration_s='long', started_at=float('inf'), followed_at=None)],
            robots=['x', {'id': ['r'], 'name': None, 'sim': 'yes'}, {'id': 'robot-sim', 'sim': {'state': 'running'}}],
            evaluations=[{'id': 'hube-1', 'mode': 'run', 'cases': 5, 'model_id': ['m']}, {'id': 'hube-2', 'mode': 'run', 'cases': ['x', {'duration_s': 2}]}],
            rounds=[{'id': 'hubr-1', 'model_id': ['m'], 'number': 'one'}, 3],
            versions=[{'id': 'hubv-1', 'model_id': {'m': 1}, 'origin': {'steps': 'many', 'device': ['GPU']}}, {'id': 'hubv-2', 'origin': 'cpu'}],
            models=[{'id': ['m'], 'name': 'x'}, None], task_sims=[{'envs': ['a']}, {'envs': {'s': 'saved', 't': {'saved': {}}, 'u': {'saved': {'scene_id': 's'}}}}, 4],
            projects=[{'id': {'p': 1}}, 'x'])
        self.assertEqual((stats['inference']['tokens'], stats['agent']['sessions']), (31192, 1))
        self.assertEqual(stats['simulation'], {'robots': 1, 'running': 1, 'runs': 1, 'succeeded': 1, 'seconds': 2.0, 'evaluations': 2, 'cases': 1, 'environments': 1})
        self.assertEqual(stats['training'], {'rounds': 1, 'open': 0, 'accepted': 0, 'versions': 1, 'steps': 0, 'models': 1})
        self.assertEqual(len(stats['records']), 6)
        self.assertEqual(self.build(sessions=None, runs='many')['records'], [])

    def test_no_row_carries_what_a_session_keeps_for_itself(self):
        rows = self.build(sessions=[session('a', objective='很长的提示', events=[{'message': 'x'}], error_details='provider said …', thread_id='t')])['records']
        self.assertFalse({'objective', 'events', 'error_details', 'thread_id', 'stream_text'} & set(rows[0]))


class FromTheStore(unittest.TestCase):
    """``ComputeStats.overview``: the account's records, of every task."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = Platform(self.tmp.name + '/platform')
        self.addCleanup(self.app.close)

    def test_a_new_workspace_has_nothing(self):
        stats = self.app.compute_stats.overview({})
        self.assertEqual((stats['inference']['tokens'], stats['agent']['sessions'], stats['simulation']['runs'], stats['training']['rounds']), (0, 0, 0, 0))
        self.assertEqual(stats['records'], [])

    def test_records_of_every_task_are_read(self):
        one = self.app.add_project({'name': '任务一', 'objective': '巡检'})
        two = self.app.add_project({'name': '任务二', 'objective': '迎宾'})
        self.app.store.put('agent_sessions', session('a', project_id=one['id'], usage=USAGE))
        self.app.store.put('agent_sessions', session('b', project_id=two['id'], usage={'totalTokens': 8}))
        self.app.store.put('run_records', run('a'))
        self.app.store.put('hub_rounds', {'id': 'hubr-1', 'model_id': 'hubm-x', 'number': 1, 'status': 'training', 'created_at': '2026-11-28T02:46:00+00:00'})
        stats = self.app.compute_stats.overview({'project_id': one['id']})
        self.assertEqual((stats['inference']['tokens'], stats['agent']['sessions'], stats['simulation']['runs'], stats['training']['open']), (31200, 2, 1, 1))
        self.assertEqual({r.get('task') for r in stats['records'] if r['type'] == 'session'}, {'任务一', '任务二'})

    def test_a_session_is_read_without_its_events(self):
        events = [{'id': f'event-{i}', 'kind': 'log', 'message': '很长的一行 ' * 400} for i in range(200)]
        self.app.store.put('agent_sessions', session('a', usage=USAGE, usage_earlier={'totalTokens': 7}, events=events, objective='提示词', name='带"引号"和\n换行的名字'))
        self.app.store.put('agent_sessions', session('b', created_at='2026-11-28T03:00:00+00:00'))
        read = self.app.compute_stats._sessions()
        self.assertEqual([set(s) for s in read], [set(compute_stats.SESSION_FIELDS)] * 2)
        self.assertEqual({s['id']: (s['usage'], s['usage_earlier'], s['name']) for s in read},
                         {'agent-session-a': (USAGE, {'totalTokens': 7}, '带"引号"和\n换行的名字'), 'agent-session-b': ({}, None, '会话 b')})
        real = self.app.store.db

        def without_json(sql, *args):
            if 'json_object' in sql:
                raise sqlite3.OperationalError('no such function: json_object')
            return real.execute(sql, *args)
        with mock.patch.object(self.app.store, 'db', mock.Mock(execute=without_json)):
            self.assertEqual(self.app.compute_stats._sessions(), read)       # without SQLite's JSON functions: the same, the slow way

    def test_asking_changes_nothing(self):
        self.app.store.put('agent_sessions', session('a', usage=USAGE))
        before = {kind: self.app.store.list(kind) for kind in self.app.store.kinds()}
        self.assertEqual(self.app.compute_stats.overview({}), self.app.compute_stats.overview(None))
        self.assertEqual({kind: self.app.store.list(kind) for kind in self.app.store.kinds()}, before)

    def test_a_round_of_a_packaged_duck_model_is_named_after_the_model(self):
        show = self.app.model_hub.overview()['models'][-1]
        self.app.store.put('hub_rounds', {'id': 'hubr-1', 'model_id': show['id'], 'number': 1, 'status': 'training', 'created_at': '2026-11-28T02:46:00+00:00'})
        row = self.app.compute_stats.overview({})['records'][0]
        self.assertEqual(row['model_name'], show['name'])

    def test_the_route_is_served(self):
        from brainos import server
        import inspect
        self.assertIn("'compute-stats/overview'", inspect.getsource(server))


if __name__ == '__main__':
    unittest.main()

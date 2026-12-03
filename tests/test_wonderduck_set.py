"""Issue #101, second part: the WonderDuck's whole set.

The robot's ready-made actions are skills of the simulated robot (one shared package, run by name); the kit
brings the runs recorded on the real robot and the fixed show; the app makes the show a task with an
application and writes the real runs as run records of the real robot. Everything here is made up
(``wonderduck_support``): nothing was measured on a robot."""
import json
import os
import time
import unittest
from pathlib import Path
from unittest import mock

import wonderduck_support as ws
from brainos import duck_real, robot_scope, wonderduck_kit
from brainos.service import now
from test_wonderduck_kit import ENDED, HAVE_MUJOCO, REAL_KIT, Case, RealKit, installed_mujoco

ACTIONS = ('wave', 'sit')
ACTS = [['nod'], ['long', 'nod']]


class SetCase(Case):
    EXTRAS = True

    def setUp(self):
        super().setUp()
        actions = ws.actions(self.kit, ACTIONS, installed_mujoco() if HAVE_MUJOCO else '0', wonderduck_kit)
        patch = mock.patch.object(wonderduck_kit, 'ACTIONS', actions, create=True)
        patch.start()
        self.addCleanup(patch.stop)
        if self.EXTRAS:
            ws.extras(self.kit, wonderduck_kit, {'nod': True, 'long': True, 'wave': False, 'sit': False}, ACTS)
        self.set = self.app.wonderduck.set()

    def real_robot(self, vendor=wonderduck_kit.VENDOR, model=wonderduck_kit.MODEL):
        robot = {'id': 'robot-real' + model[:4].lower(), 'project_id': robot_scope.HOME, 'name': '真机 ' + model, 'family': 'other', 'endpoint': '',
                 'token': 't', 'status': 'unconnected', 'capabilities': [], 'created_at': now(),
                 'product': {'vendor': vendor, 'model': model, 'source': 'user'}}
        self.app.store.put('robots', robot, owner=True)
        return robot


class Reading(unittest.TestCase):
    def test_what_is_not_a_run_or_a_step_is_left_out(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'real.json'
            path.write_text(json.dumps(ws.real()), encoding='utf-8')
            real = duck_real.read_real(path)
            self.assertEqual([r['id'] for r in real['runs']], ['voice_1', 'check_1', 'skill_1', 'show_1'])     # oldest first; no doubles
            fell = real['runs'][2]
            self.assertEqual(fell['started_at'], '2026-12-01T21:40:25+00:00')                                # kept as the store keeps times
            self.assertEqual([(s['skill'], s['status'], s['fell_at_s']) for s in fell['steps']],
                             [('wave', 'succeeded', None), ('nod', 'failed', 9.33), ('sit', 'succeeded', None)])
            self.assertEqual(len(fell['steps'][0]['parts']), 1)
            self.assertEqual(fell['samples'], [{'t': 0.0, 'x': 0.0, 'y': 0.0, 'yaw': 0.0, 'tilt_deg': 1.0}, {'t': 1.0, 'x': 0.3, 'y': 0.4, 'yaw': 0.1}])
            self.assertEqual(real['robot'], {'serial': 'abc123'})
            for bad in ('{"schema": "other"}', 'not json', json.dumps({'schema': duck_real.REAL_SCHEMA, 'runs': ['x']})):
                path.write_text(bad, encoding='utf-8')
                self.assertIsNone(duck_real.read_real(path))
            self.assertIsNone(duck_real.read_real(Path(tmp) / 'none.json'))

    def test_a_skills_real_runs_are_counted_without_the_voice_calls(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'real.json'
            path.write_text(json.dumps(ws.real()), encoding='utf-8')
            real = duck_real.read_real(path)
        nod = duck_real.of_skill(real, 'nod')
        self.assertEqual((nod['passed'], nod['total'], nod['serial']), (1, 2, 'abc123'))
        self.assertEqual([(r['run'], r['status'], r['seconds'], r['fell_at_s']) for r in nod['runs']],
                         [('show_1', 'succeeded', 17.0, None), ('skill_1', 'failed', 9.3, 9.33)])            # newest first
        self.assertIsNone(duck_real.of_skill(real, 'long'))
        self.assertIsNone(duck_real.of_skill(None, 'nod'))

    def test_the_show_keeps_only_the_skills_it_names_and_runs_them_in_its_order(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'script.json'
            path.write_text(json.dumps(ws.script({'nod': True, 'long': True, 'wave': False, 'sit': False}, ACTS)), encoding='utf-8')
            script = duck_real.read_script(path)
        self.assertEqual([(a['number'], a['skills']) for a in script['acts']], [(1, ['nod']), (2, ['long', 'nod'])])   # the act of an unknown skill is gone
        self.assertEqual((script['open'], script['close']), (['sit', 'wave'], ['sit']))
        self.assertEqual(script['skills']['nod']['lines'], ['嘎嘎'])
        # sitting down first is the real robot's way to start; a simulated one starts standing
        self.assertEqual(duck_real.script_steps(script), ['wave', 'nod', 'long', 'nod', 'sit'])


@unittest.skipUnless(HAVE_MUJOCO, 'MuJoCo is not installed')
class Actions(SetCase):
    def test_the_ready_made_actions_are_skills_of_the_simulated_robot_and_run_from_one_package(self):
        robot = self.add()
        bound = self.app.store.get('robots', robot['id'])['sim']['skills']
        self.assertEqual({k: (v['skill'], v['installed'], v['error']) for k, v in bound.items() if k in ACTIONS},
                         {'wave': ('wonderduck.wave', True, ''), 'sit': ('wonderduck.sit', True, '')})
        self.assertEqual(len(bound), len(self.TASKS) + len(ACTIONS))
        config = self.app.wonderduck._config(self.app.store.get('robots', robot['id']))
        self.assertEqual(config['shows']['wave'], config['shows']['sit'])                    # one package for both
        status = self.wait(robot['id'], self.app.wonderduck.perform({'robot_id': robot['id'], 'show': 'wave'})['run_id'])
        self.assertEqual((status['state'], status['result']['steps'], status['result']['phases']), ('succeeded', 12, ['抬手', '放下']))
        status = self.wait(robot['id'], self.app.wonderduck.perform({'robot_id': robot['id'], 'show': 'sit'})['run_id'])
        self.assertEqual((status['state'], status['result']['steps']), ('succeeded', 8))
        status = self.wait(robot['id'], self.app.wonderduck.perform({'robot_id': robot['id'], 'show': 'nod'})['run_id'])
        self.assertEqual(status['state'], 'succeeded')                                       # a trained skill still runs from its own

    def test_the_page_lists_them_apart_from_the_trained_models(self):
        catalog = self.app.wonderduck.catalog()
        self.assertEqual([(a['id'], a['packaged'], a['skill']['id']) for a in catalog['actions']],
                         [('wave', True, 'wonderduck.wave'), ('sit', True, 'wonderduck.sit')])
        self.assertEqual([s['id'] for s in catalog['shows']], list(self.TASKS))
        self.assertEqual(self.app.duck.catalog()['actions'], [])                             # the Microduck has none
        evidence = self.app.wonderduck.evidence({'show': 'wave'})
        self.assertEqual((evidence['action'], evidence['records'], evidence['problem'], evidence['versions']), (True, None, '', []))
        self.assertEqual((evidence['real']['passed'], evidence['real']['total']), (2, 2))
        self.assertFalse(self.app.wonderduck.evidence({'show': 'nod'})['action'])

    def test_an_action_the_package_does_not_list_is_not_run(self):
        from brainos import duck_engine
        package = self.app.wonderduck.package('wave')
        with self.assertRaises(duck_engine.EngineError) as caught:
            duck_engine.load_skill(package, 'nod')
        self.assertIn('没有这个动作', str(caught.exception))


@unittest.skipUnless(HAVE_MUJOCO, 'MuJoCo is not installed')
class WholeSet(SetCase):
    def test_the_set_is_a_simulated_robot_the_show_as_a_task_and_its_application(self):
        made = self.set.setup({})
        self.assertEqual((made['steps'], made['missing'], made['imported_now']), (5, [], None))
        self.assertTrue(made['sim_robot_id'] and made['task_id'] and made['application_id'])
        self.assertIn('还没有真机', made['notes'][0])
        task = next(p for p in self.app.store.list('projects') if p['id'] == made['task_id'])
        self.assertEqual((task['name'], task['robot_id']), ('WonderDuck 演出', made['sim_robot_id']))
        application = next(a for a in self.app.store.list('applications') if a['id'] == made['application_id'])
        self.assertEqual([s['entrypoint'] for s in application['steps']],
                         ['wonderduck.wave', 'wonderduck.nod', 'wonderduck.long', 'wonderduck.nod', 'wonderduck.sit'])
        self.assertEqual((application['product']['vendor'], application['product']['model']), ('幻尔科技', 'WonderDuck'))
        self.assertTrue(any(b['project_id'] == task['id'] and b['application_id'] == application['id'] for b in self.app.store.list('task_applications')))
        again = self.set.setup({})                                                           # asking again adds nothing
        self.assertEqual((again['sim_robot_id'], again['task_id'], again['application_id']), (made['sim_robot_id'], made['task_id'], made['application_id']))
        self.assertEqual(len([r for r in self.app.store.list('robots') if r.get('sim')]), 1)
        self.assertEqual(len(self.app.store.list('applications')), 1)

    def test_the_real_runs_become_run_records_of_the_real_robot_once(self):
        other = self.real_robot('别的厂', 'Other')
        self.assertEqual(self.refused('duck_real_robot_missing', self.set.import_runs, {}), '账号里没有真机「幻尔科技 WonderDuck」，请先在「我的机器人」里接入它')
        robot = self.real_robot()
        made = self.set.setup({})
        self.assertEqual(made['imported_now'], {'robot_id': robot['id'], 'added': 3, 'runs': 3})        # the voice session is not a run
        self.assertEqual((made['real_robot_id'], made['imported'], made['real']['runs'], made['real']['kinds']['voice']), (robot['id'], 3, 3, 1))
        ops = {op['source_run']: op for op in self.app.store.list('operations') if op.get('imported')}
        self.assertEqual(sorted(ops), ['check_1', 'show_1', 'skill_1'])
        self.assertTrue(all(op['robot_id'] == robot['id'] and op['simulated'] is False and op['application_id'] == made['application_id'] for op in ops.values()))
        self.assertEqual({k: (op['kind'], op['status'], op.get('skill_id', ''), op.get('error', '')) for k, op in ops.items()},
                         {'show_1': ('onsite', 'succeeded', '', ''), 'skill_1': ('skill_run', 'failed', 'wonderduck.nod', '机器人摔倒了'),
                          'check_1': ('onsite', 'failed', '', '电量不足：7.00 V')})
        self.assertFalse(any(op['robot_id'] == other['id'] for op in ops.values()))
        detail = self.app.run_records.detail({'operation_id': ops['skill_1']['id']})
        record = detail.get('record', detail)
        self.assertEqual((record['state'], record['run_status'], record['simulated'], record['duration_s'], record['distance_m']), ('final', 'failed', False, 30.0, 0.5))
        self.assertEqual([(s['name'], s['status']) for s in record['steps']], [('技能 wave', 'succeeded'), ('技能 nod', 'failed'), ('技能 sit', 'succeeded')])
        self.assertIn('第 9.33 秒摔倒', record['steps'][1]['detail'])
        self.assertEqual(record['samples'][1], {'t': 1.0, 'x': 0.3, 'y': 0.4, 'yaw': 0.1, 'speed': 0.5})
        self.assertIn('不是这个应用发起的运行', record['note'])
        summaries = [r for r in self.app.store.list('run_records') if r['operation_id'] in {op['id'] for op in ops.values()}]
        self.assertEqual(len(summaries), 3)
        self.assertEqual(self.set.import_runs({}), {'robot_id': robot['id'], 'added': 0, 'runs': 3})
        self.assertEqual(len([op for op in self.app.store.list('operations') if op.get('imported')]), 3)


class Missing(SetCase):
    EXTRAS = False

    def test_without_the_two_files_nothing_is_made_up(self):
        self.assertEqual((self.set.real(), self.set.script()), (None, None))
        overview = self.set.overview()
        self.assertEqual((overview['script'], overview['real'], overview['task_id']), (None, None, ''))
        self.refused('duck_script_missing', self.set.setup, {})
        self.refused('duck_real_missing', self.set.import_runs, {})
        self.assertIsNone(self.app.wonderduck.evidence({'show': 'nod'})['real'])
        self.assertEqual(self.app.store.list('projects'), [p for p in self.app.store.list('projects') if robot_scope.is_home(p['id'])])


if __name__ == '__main__':
    unittest.main()


@unittest.skipUnless(HAVE_MUJOCO and (REAL_KIT / wonderduck_kit.KIT_SUBDIR / 'kit.json').is_file() and os.environ.get('NX_DUCK_REAL_KIT'),
                     'needs a built kit with the WonderDuck packages and NX_DUCK_REAL_KIT=1')
class RealSet(unittest.TestCase):
    """The delivered set, on the engine the skills were accepted on (slow: every action and the whole show run in real time)."""
    setUp = RealKit.setUp

    def wait(self, read, seconds):
        end, found = time.time() + seconds, None
        while time.time() < end:
            found = read()
            if found:
                return found
            time.sleep(0.3)
        return found

    def test_the_kit_brings_the_actions_the_real_runs_and_the_show(self):
        kit = self.app.wonderduck
        catalog = kit.catalog()
        self.assertEqual([(a['id'], a['packaged']) for a in catalog['actions']], [(a['id'], True) for a in wonderduck_kit.ACTIONS])
        self.assertTrue(all(s['packaged'] for s in catalog['shows']), [s['id'] for s in catalog['shows'] if not s['packaged']])
        seen = kit.set().overview()
        script = seen['script']
        named = {name for act in script['acts'] for name in act['skills']} | set(script['open']) | set(script['close'])
        self.assertEqual(named - {s['id'] for s in wonderduck_kit.SHOWS} - {a['id'] for a in wonderduck_kit.ACTIONS}, set())
        self.assertGreaterEqual(seen['real']['runs'], 30)
        for show in wonderduck_kit.SHOWS:                    # every skill that ran on the real robot says so in its records
            found = kit.evidence({'show': show['id']})
            if found['real']:
                self.assertEqual(found['real']['total'], len(found['real']['runs']))
        self.assertTrue(kit.evidence({'show': 'get_up'})['action'])
        self.assertTrue(kit.evidence({'show': 'bow_roll'})['real'], 'bow_roll ran on the real robot')

    def test_a_simulated_wonderduck_does_every_action_and_then_the_whole_show(self):
        made = self.app.wonderduck.set().setup({})
        self.assertEqual(made['missing'], [])
        robot_id = made['sim_robot_id']
        for action in wonderduck_kit.ACTIONS:
            run = self.app.wonderduck.perform({'robot_id': robot_id, 'show': action['id']})
            status = self.wait(lambda: (lambda s: s if s['run_id'] == run['run_id'] and s['state'] in ENDED else None)(
                self.app.wonderduck.status({'robot_id': robot_id})), 90)
            self.assertEqual((status or {}).get('state'), 'succeeded', (action['id'], status))
        operation = self.app.onsite_test({'application_id': made['application_id'], 'robot_id': robot_id, 'hardware_authorized': True})
        self.assertEqual(operation['status'], 'running', operation)

        def read():
            found = self.app.poll_onsite({'operation_id': operation['id']})
            return found if found['status'] != 'running' else None
        ended = self.wait(read, 600)
        self.assertEqual((ended or {}).get('status'), 'succeeded', ended)
        self.assertEqual(made['steps'], len(self.app.store.get('applications', made['application_id'])['steps']))

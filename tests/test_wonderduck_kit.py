"""Issue #101: a second duck with trained skill models, the WonderDuck, next to the Microduck.

The packages here are made up (``wonderduck_support``, ``duck_support``): a box on a floor and shows that
count steps. What is tested is that the two ducks are kept apart everywhere (kit folder, simulated robots,
skills, model library, records) and that a package whose show is one ONNX skill is run through its own
runner. The real packages are tested by ``RealKit`` where a kit has been built."""
import importlib.util
import json
import os
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import duck_support as ds
import wonderduck_support as ws
from brainos import duck_evidence, duck_kit, duck_skills, model_hub, sim_profiles, wonderduck_kit
from brainos.errors import CodedError
from brainos.service import Platform

ROOT = Path(__file__).resolve().parents[1]
HAVE_MUJOCO = importlib.util.find_spec('mujoco') is not None
REAL_KIT = Path(os.environ.get('NEUXMIND_DUCK_KIT_DIR') or ROOT / '.build' / 'duck-kit')
ENDED = ('succeeded', 'failed', 'stopped', 'error')
# every name ``DuckKit`` reads through ``self.p``
PRODUCT_NAMES = ('PROFILE_ID', 'VENDOR', 'MODEL', 'ADAPTER', 'SIM_KIND', 'START_TIMEOUT_S', 'ENGINE', 'SHOWS', 'BY_ID', 'PACKAGED',
                 'REMOVED', 'RECORDINGS', 'SHOWTIME', 'HOME_SEEDS', 'dashboard_url')


def installed_mujoco():
    import mujoco
    return str(mujoco.__version__)


class Product(unittest.TestCase):
    def test_the_second_duck_has_every_name_the_kit_reads_and_its_own_profile(self):
        for name in PRODUCT_NAMES:
            self.assertTrue(hasattr(wonderduck_kit, name), name)
            self.assertTrue(hasattr(duck_kit, name), name)
        profile = sim_profiles.BY_ID[wonderduck_kit.PROFILE_ID]
        self.assertEqual((profile['vendor'], profile['model'], profile.get('duck')), (wonderduck_kit.VENDOR, wonderduck_kit.MODEL, True))
        self.assertNotEqual(wonderduck_kit.ADAPTER, duck_kit.ADAPTER)
        self.assertEqual(wonderduck_kit.dashboard_url(), '')
        self.assertEqual(wonderduck_kit.ENGINE, duck_kit.ENGINE)        # its packages run on the engine the Microduck's kit brings

    def test_its_shows_say_whose_they_are_and_their_skills_do_not_collide_with_the_microducks(self):
        for show in wonderduck_kit.SHOWS:
            self.assertEqual((show['hub'], show['kit'], show['vendor'], show['model']),
                             (wonderduck_kit.HUB, wonderduck_kit.PROFILE_ID, wonderduck_kit.VENDOR, wonderduck_kit.MODEL), show['id'])
            self.assertEqual(duck_skills.skill_id(show), 'wonderduck.' + show['id'])
            if show.get('package'):
                self.assertRegex(show['sha256'], r'^[0-9a-f]{64}$')
                self.assertEqual(len(show['independent_seeds']), 10)
        ours = {duck_skills.skill_id(show) for show in wonderduck_kit.SHOWS}
        self.assertFalse(ours & {duck_skills.skill_id(show) for show in duck_kit.SHOWS})
        self.assertEqual(duck_skills.skill_id({'id': 'penalty'}), 'duck.penalty')         # a show that says nothing is the Microduck's


class Evidence(unittest.TestCase):
    def test_a_package_may_list_more_groups_facts_and_what_happened_on_the_real_robot(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'nod.zip'
            path.write_bytes(ws.package_bytes('nod', '3.10.0'))
            records = duck_evidence.read_package(path)
        groups = {g['id']: g for g in records['groups']}
        # the listed group is added; one that takes the name of a standard group, or points outside evidence/, is not
        self.assertEqual(list(groups), ['fixed', 'independent', 'sweep-d3-v6.4-f0.4'])
        sweep = groups['sweep-d3-v6.4-f0.4']
        self.assertEqual((sweep['name'], sweep['passed'], sweep['total'], sweep['extra'], sweep['min_s']), ('延迟 3 步 · 6.4 V · 摩擦 0.4', 10, 10, True, 16.2))
        self.assertNotIn('extra', groups['fixed'])
        self.assertEqual(groups['fixed']['cases'][0]['duration_s'], 16.0)     # an episode may carry its own time
        self.assertEqual(records['facts'], [['力矩峰值', '0.94 N·m']])        # a row that is not two texts is dropped
        self.assertEqual(records['real_robot'], ['2026-12-02 真机：第 9.33 秒摔倒'])

    def test_a_microduck_package_has_none_of_these(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'nod.zip'
            path.write_bytes(ds.package_bytes('nod', '3.10.0'))
            records = duck_evidence.read_package(path)
        self.assertEqual((records['facts'], records['real_robot'], [g for g in records['groups'] if g.get('extra')]), ([], [], []))


class Case(unittest.TestCase):
    TASKS = ('nod', 'fall', 'long')
    BROKEN = ()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        version = installed_mujoco() if HAVE_MUJOCO else '0'
        self.kit, mine = ds.kit(Path(self.tmp.name) / 'kit', ('nod',), version)
        theirs = ws.kit(self.kit, self.TASKS, version, wonderduck_kit, self.BROKEN)
        for module, shows in ((duck_kit, mine), (wonderduck_kit, theirs)):
            for name, value in (('SHOWS', shows), ('BY_ID', {s['id']: s for s in shows}), ('PACKAGED', shows)):
                patch = mock.patch.object(module, name, value)
                patch.start()
                self.addCleanup(patch.stop)
        dead = mock.patch.dict(os.environ, {duck_kit.DASHBOARD_ENV: 'http://127.0.0.1:9'})
        dead.start()
        self.addCleanup(dead.stop)
        self.app = Platform(self.tmp.name + '/platform')
        self.addCleanup(lambda: self.app.close())
        for kit in self.app.ducks:
            kit.kit = self.kit

    def refused(self, code, call, *args):
        with self.assertRaises(CodedError) as caught:
            call(*args)
        self.assertEqual(caught.exception.code, code)
        return str(caught.exception)

    def add(self, product=wonderduck_kit):
        return self.app.add_sim_robot({'profile_id': product.PROFILE_ID})

    def wait(self, robot_id, run_id, seconds=60):
        end = time.time() + seconds
        while time.time() < end:
            status = self.app.duck_for({'robot_id': robot_id}).status({'robot_id': robot_id})
            if status['run_id'] == run_id and status['state'] in ENDED:
                return status
            time.sleep(0.05)
        self.fail(f'not ended within {seconds} s: {status}')


class TwoKits(Case):
    def test_the_page_gets_both_ducks_each_with_its_own_shows_and_adapter(self):
        state = self.app.snapshot()
        self.assertEqual(state['duck_kit']['profile_id'], duck_kit.PROFILE_ID)           # what pages read before issue #101 is unchanged
        kits = {k['profile_id']: k for k in state['duck_kits']}
        self.assertEqual(list(kits), [duck_kit.PROFILE_ID, wonderduck_kit.PROFILE_ID])
        theirs = kits[wonderduck_kit.PROFILE_ID]
        self.assertEqual((theirs['vendor'], theirs['model'], theirs['available'], theirs['problem'], theirs['adapter'], theirs['dashboard']),
                         ('幻尔科技', 'WonderDuck', True, '', 'brainos.duck_body:wonderduck', ''))
        self.assertEqual([(s['id'], s['packaged'], s['skill']['id']) for s in theirs['shows']],
                         [('nod', True, 'wonderduck.nod'), ('fall', True, 'wonderduck.fall'), ('long', True, 'wonderduck.long')])
        self.assertEqual(kits[duck_kit.PROFILE_ID]['shows'][0]['skill']['id'], 'duck.nod')
        row = next(p for p in state['sim_catalog']['profiles'] if p['id'] == wonderduck_kit.PROFILE_ID)
        self.assertEqual((row['type'], row['kit'], row['available']), ('other', True, True))

    def test_a_request_is_answered_by_the_kit_it_names_or_that_of_its_robot(self):
        self.assertIs(self.app.duck_for({}), self.app.duck)
        self.assertIs(self.app.duck_for({'kit': wonderduck_kit.PROFILE_ID}), self.app.wonderduck)
        self.assertIs(self.app.duck_for({'kit': 'nobody'}), self.app.duck)
        self.assertIs(self.app.duck_for({'robot_id': 'no-such-robot'}), self.app.duck)
        self.assertIs(self.app.duck_for(profile_id=wonderduck_kit.PROFILE_ID), self.app.wonderduck)
        # both ducks have a show called nod: each kit answers with its own package
        mine = self.app.duck.evidence({'show': 'nod'})['versions'][0]['sha256']
        theirs = self.app.duck_for({'kit': wonderduck_kit.PROFILE_ID}).evidence({'show': 'nod'})
        self.assertNotEqual(mine, theirs['versions'][0]['sha256'])
        self.assertEqual([g['id'] for g in theirs['records']['groups']], ['fixed', 'independent', 'sweep-d3-v6.4-f0.4'])
        self.assertTrue(self.app.wonderduck.replay('nod').is_file())
        self.assertIsNone(self.app.wonderduck.recording('nod', 'fixed', 1_700_003_000))  # it has no bundle of recordings

    def test_its_training_record_is_the_kits_and_nothing_on_this_computer_is_asked(self):
        training = self.app.wonderduck.training({})
        self.assertEqual((training['source'], training['dashboard'], training['checking'], training['trained_on']),
                         ('snapshot', '', False, '训练在 A100 服务器上进行'))
        self.assertEqual([t['id'] for t in training['tasks']], ['nod'])

    def test_without_its_folder_in_the_kit_only_this_duck_cannot_be_added(self):
        bare = Path(self.tmp.name) / 'bare'
        ds.kit(bare, ('nod',), installed_mujoco() if HAVE_MUJOCO else '0')
        for kit in self.app.ducks:
            kit.kit = bare
        self.assertEqual(self.app.duck.problem(), '')
        self.assertIn('没有它的机器人模型和技能模型', self.app.wonderduck.problem())
        self.assertIn('WonderDuck', self.refused('sim_profile_unavailable', self.app.add_sim_robot, {'profile_id': wonderduck_kit.PROFILE_ID}))


@unittest.skipUnless(HAVE_MUJOCO, 'needs the mujoco package')
class Performing(Case):
    def test_a_simulated_wonderduck_is_a_robot_of_its_own_brand_and_model_with_its_own_skills(self):
        robot = self.add()
        self.assertEqual((robot['status'], robot['sim']['state'], robot['sim']['duck'], robot['sim']['adapter'], robot['sim']['profile_id']),
                         ('connected', 'running', True, 'brainos.duck_body:wonderduck', wonderduck_kit.PROFILE_ID))
        self.assertEqual((robot['product']['vendor'], robot['product']['model']), ('幻尔科技', 'WonderDuck'))
        self.assertIs(self.app.duck_for({'robot_id': robot['id']}), self.app.wonderduck)
        bound = self.app.store.get('robots', robot['id'])['sim']['skills']
        self.assertEqual({k: (v['skill'], v['installed'], v['error']) for k, v in bound.items()},
                         {'nod': ('wonderduck.nod', True, ''), 'fall': ('wonderduck.fall', True, ''), 'long': ('wonderduck.long', True, '')})
        skills = [s for s in self.app.store.list('skills') if s.get('entrypoint', '').startswith('wonderduck.')]
        self.assertEqual(sorted(s['entrypoint'] for s in skills), ['wonderduck.fall', 'wonderduck.long', 'wonderduck.nod'])
        self.assertTrue(all((s['product']['vendor'], s['product']['model']) == ('幻尔科技', 'WonderDuck') for s in skills))

    def test_it_runs_the_one_file_skill_through_the_packages_own_runner(self):
        robot = self.add()
        run = self.app.duck_for({'robot_id': robot['id']}).perform({'robot_id': robot['id'], 'show': 'nod', 'seed': 7})
        status = self.wait(robot['id'], run['run_id'])
        self.assertEqual(status['state'], 'succeeded', status)
        self.assertEqual(status['result'], {'success': True, 'reason': 'complete', 'steps': 25, 'duration_s': 0.5, 'phases': ['低头', '抬头']})
        self.assertEqual((status['engine'], status['shows'], status['error']), (installed_mujoco(), sorted(self.TASKS), ''))
        status = self.wait(robot['id'], self.app.wonderduck.perform({'robot_id': robot['id'], 'show': 'fall'})['run_id'])
        self.assertEqual((status['state'], status['result']['reason']), ('failed', 'fell'))
        status = self.wait(robot['id'], self.app.wonderduck.perform({'robot_id': robot['id'], 'show': 'nod'})['run_id'])
        self.assertEqual(status['state'], 'succeeded')                   # and it performs again after a failed show

    def test_the_two_ducks_run_side_by_side_each_on_its_own_package(self):
        theirs, mine = self.add(), self.add(duck_kit)
        self.assertEqual(mine['sim']['adapter'], 'brainos.duck_body:body')
        self.assertIs(self.app.duck_for({'robot_id': mine['id']}), self.app.duck)
        first = self.app.duck_for({'robot_id': theirs['id']}).perform({'robot_id': theirs['id'], 'show': 'nod'})
        second = self.app.duck_for({'robot_id': mine['id']}).perform({'robot_id': mine['id'], 'show': 'nod'})
        self.assertEqual((self.wait(theirs['id'], first['run_id'])['state'], self.wait(mine['id'], second['run_id'])['state']), ('succeeded', 'succeeded'))
        # a show only the other duck has is refused by this duck's kit
        self.refused('duck_show_missing', self.app.duck_for({'robot_id': mine['id']}).perform, {'robot_id': mine['id'], 'show': 'long'})


@unittest.skipUnless(HAVE_MUJOCO, 'needs the mujoco package')
class Refused(Case):
    TASKS = ('nod',)
    BROKEN = ('nod',)

    def test_a_skill_file_that_is_not_the_one_its_package_names_is_not_run(self):
        robot = self.add()
        status = self.wait(robot['id'], self.app.wonderduck.perform({'robot_id': robot['id'], 'show': 'nod'})['run_id'])
        self.assertEqual(status['state'], 'error')
        self.assertIn('不是同一份', status['error'])


class Engine(unittest.TestCase):
    @unittest.skipUnless(HAVE_MUJOCO, 'needs the mujoco package')
    def test_a_skill_accepted_on_another_engine_version_is_not_run(self):
        from brainos import duck_engine
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(__import__('io').BytesIO(ws.package_bytes('nod', '0.0.1'))) as archive:
                archive.extractall(tmp)
            with self.assertRaises(duck_engine.EngineError) as caught:
                duck_engine.load(tmp)
        self.assertIn('MuJoCo 0.0.1', str(caught.exception))

    def test_a_package_without_its_runner_or_with_a_skill_outside_it_is_refused(self):
        from brainos import duck_engine
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'show.json').write_text(json.dumps({'id': 'nod', 'skill': '../outside.onnx', 'mujoco': '3.10.0'}), encoding='utf-8')
            with self.assertRaises(duck_engine.EngineError):
                duck_engine.load(root)
            (root / 'show.json').write_text('not json', encoding='utf-8')
            with self.assertRaises(duck_engine.EngineError) as caught:
                duck_engine.load(root)
        self.assertIn('说明文件', str(caught.exception))


class Hub(Case):
    def setUp(self):
        super().setUp()
        self.hub = self.app.model_hub

    def model(self, key):
        return next(m for m in self.hub.overview({})['models'] if m['id'] == key)

    def test_each_ducks_skill_models_are_models_of_its_own_brand_and_model(self):
        data = self.hub.overview({})
        ids = [m['id'] for m in data['models'] if m['builtin']]
        self.assertEqual(ids, ['hubm-duck-nod', 'hubm-wduck-nod', 'hubm-wduck-fall', 'hubm-wduck-long'])
        mine, theirs = self.model('hubm-duck-nod'), self.model('hubm-wduck-nod')
        self.assertEqual((mine['product'], mine['kit']), ({'vendor': 'Microduck', 'model': 'AD-P102'}, duck_kit.PROFILE_ID))
        self.assertEqual((theirs['product'], theirs['kit'], theirs['status']), ({'vendor': '幻尔科技', 'model': 'WonderDuck'}, wonderduck_kit.PROFILE_ID, 'delivered'))
        self.assertEqual([(v['id'][:15], v['label'], v['runnable']) for v in theirs['versions']], [('hubv-wduck-nod-', '第 3 轮 · 第 4 次更新', True)])
        self.assertEqual([d['profile_id'] for d in data['ducks']], [duck_kit.PROFILE_ID, wonderduck_kit.PROFILE_ID])
        self.assertEqual(data['duck']['profile_id'], duck_kit.PROFILE_ID)

    def test_its_acceptance_is_two_evaluations_on_its_own_sets_with_every_episode(self):
        theirs = self.model('hubm-wduck-nod')
        self.assertEqual([(e['set_id'], e['passed'], e['total'], e['metrics']['success_rate']) for e in theirs['evaluations']],
                         [('hubs-wduck-fixed', 10, 10, 100.0), ('hubs-wduck-independent-42', 10, 10, 100.0)])
        sets = {s['id']: s for s in self.hub.overview({})['sets']}
        self.assertEqual(sets['hubs-wduck-independent-42']['seeds'], list(range(42, 52)))
        self.assertEqual((sets['hubs-wduck-fixed']['product'], sets['hubs-wduck-fixed']['seeds'][0]), ({'vendor': '幻尔科技', 'model': 'WonderDuck'}, 1_700_003_000))
        self.assertEqual(sets['hubs-duck-fixed']['product'], {'vendor': 'Microduck', 'model': 'AD-P102'})      # the Microduck's sets are as they were
        detail = self.hub.evaluation({'evaluation_id': theirs['evaluations'][0]['id']})
        self.assertEqual((len(detail['cases']), detail['cases'][0]['seed'], detail['cases'][0]['duration_s']), (10, 1_700_003_000, 16.0))

    def test_a_model_is_evaluated_only_on_a_simulated_robot_of_its_own_brand_and_model(self):
        self.app.store.put('robots', {'id': 'robot-micro', 'project_id': 'project-robot-home', 'name': '仿真小鸭',
                                      'sim': {'duck': True, 'profile_id': duck_kit.PROFILE_ID}})
        self.app.store.put('robots', {'id': 'robot-wonder', 'project_id': 'project-robot-home', 'name': '仿真 WonderDuck',
                                      'sim': {'duck': True, 'profile_id': wonderduck_kit.PROFILE_ID}})
        theirs = self.model('hubm-wduck-nod')
        ask = {'model_id': theirs['id'], 'version_id': theirs['versions'][0]['id'], 'set_id': 'hubs-wduck-fixed'}
        self.assertIn('不是这个技能模型的品牌和型号', self.refused('hub_duck_needed', self.hub.run_evaluation, {**ask, 'robot_id': 'robot-micro'}))
        asked = []
        self.hub.perform = lambda p: asked.append(p) or {'run_id': 'run-1'}
        self.hub.status = lambda p: {'run_id': 'run-1', 'state': 'succeeded', 'running': True, 'error': '',
                                     'result': {'success': True, 'reason': 'complete', 'steps': 800, 'duration_s': 16.0, 'phases': []}}
        self.hub.poll_s = 0
        started = self.hub.run_evaluation({**ask, 'robot_id': 'robot-wonder'})
        end = time.time() + 20
        while time.time() < end and self.hub.evaluation({'evaluation_id': started['id']})['status'] == 'running':
            time.sleep(0.02)
        done = self.hub.evaluation({'evaluation_id': started['id']})
        self.assertEqual((done['status'], done['passed'], done['total']), ('done', 10, 10))
        self.assertEqual({p['robot_id'] for p in asked}, {'robot-wonder'})


class Curves(Case):
    """Issue #101, second round: how each training run went, from the kit's curves.json."""

    def test_a_models_records_come_with_the_curves_of_every_training_run(self):
        curves = self.app.wonderduck.evidence({'show': 'nod'})['curves']
        self.assertEqual([(r['number'], r['label'], r['first'], r['last'], r['logged']) for r in curves['runs']],
                         [(1, 'v1', 0, 3, 300), (2, 'v2', 2, 5, 400)])
        self.assertEqual(curves['runs'][0]['points'], [[0, 1.5, 20.0], [1, 2.5, 40.0], [3, 6.0, 80.0]])     # malformed rows are dropped
        self.assertEqual(curves['delivered'], {'run': 2, 'iteration': 4})
        self.assertEqual(curves['source'], '训练服务器上每次训练的日志')

    def test_the_page_is_told_which_shows_have_curves_and_the_other_duck_has_none(self):
        kits = {k['profile_id']: k for k in self.app.snapshot()['duck_kits']}
        self.assertEqual([s['curves'] for s in kits[wonderduck_kit.PROFILE_ID]['shows']], [True, False, False])
        self.assertEqual([s['curves'] for s in kits[duck_kit.PROFILE_ID]['shows']], [False])
        self.assertIsNone(self.app.wonderduck.evidence({'show': 'fall'})['curves'])
        self.assertIsNone(self.app.duck.evidence({'show': 'nod'})['curves'])

    def test_a_curves_file_that_is_not_one_shows_nothing(self):
        path = self.kit / wonderduck_kit.KIT_SUBDIR / duck_kit.CURVES_FILE
        made = ws.curves('nod')
        for text in ('not json', '[]', json.dumps({'shows': {'nod': {'runs': 'x'}}}), json.dumps({'shows': {'nod': {'runs': [{'points': [[-1, 1, 1]]}]}}})):
            path.write_text(text, encoding='utf-8')
            self.assertIsNone(duck_kit.read_curves(path, 'nod'), text)
        # a delivered mark outside the run it names is not shown
        made['shows']['nod']['delivered'] = {'run': 1, 'iteration': 99}
        path.write_text(json.dumps(made), encoding='utf-8')
        self.assertIsNone(duck_kit.read_curves(path, 'nod')['delivered'])
        self.assertFalse(self.app.wonderduck.catalog()['shows'][1]['curves'])
        path.unlink()
        self.assertIsNone(self.app.wonderduck.evidence({'show': 'nod'})['curves'])
        self.assertEqual([s['curves'] for s in self.app.wonderduck.catalog()['shows']], [False, False, False])


@unittest.skipUnless(HAVE_MUJOCO and (REAL_KIT / wonderduck_kit.KIT_SUBDIR / 'kit.json').is_file() and os.environ.get('NX_DUCK_REAL_KIT'),
                     'needs a built kit with the WonderDuck packages and NX_DUCK_REAL_KIT=1')
class RealKit(unittest.TestCase):
    """The delivered packages, on the engine they were accepted on (slow: each show runs in real time)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = Platform(self.tmp.name + '/platform')
        self.addCleanup(lambda: self.app.close())
        for kit in self.app.ducks:
            kit.kit = REAL_KIT

    def test_every_registered_package_is_in_the_kit_unpacks_and_has_its_records(self):
        kit = self.app.wonderduck
        self.assertEqual(kit.problem(), '')
        for show in wonderduck_kit.PACKAGED:
            folder = kit.package(show['id'])
            manifest = json.loads((folder / 'show.json').read_text(encoding='utf-8'))
            self.assertEqual((manifest['id'], manifest['mujoco']), (show['id'], wonderduck_kit.ENGINE['mujoco']))
            groups = {g['id']: g for g in kit.evidence({'show': show['id']})['records']['groups']}
            self.assertEqual([groups['fixed']['passed'], groups['fixed']['total']], show['acceptance']['fixed'], show['id'])
            self.assertEqual([groups['independent']['passed'], groups['independent']['total']], show['acceptance']['independent'], show['id'])
            self.assertEqual([c['seed'] for c in groups['independent']['cases']], show['independent_seeds'], show['id'])
            self.assertTrue(kit.replay(show['id']).is_file())

    def test_a_simulated_wonderduck_performs_every_delivered_skill(self):
        robot = self.app.add_sim_robot({'profile_id': wonderduck_kit.PROFILE_ID})
        self.assertEqual(robot['sim']['state'], 'running', robot['sim'])
        for show in wonderduck_kit.PACKAGED:
            run = self.app.wonderduck.perform({'robot_id': robot['id'], 'show': show['id']})
            end, status = time.time() + 180, {}
            while time.time() < end:
                status = self.app.wonderduck.status({'robot_id': robot['id']})
                if status['run_id'] == run['run_id'] and status['state'] in ENDED:
                    break
                time.sleep(0.2)
            self.assertEqual(status.get('state'), 'succeeded', (show['id'], status))
            low, high = show['seconds']
            self.assertTrue(low - 1.5 <= status['result']['duration_s'] <= high + 6, (show['id'], status['result']))


if __name__ == '__main__':
    unittest.main()

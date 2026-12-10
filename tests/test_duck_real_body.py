"""Issue #104: a real WonderDuck is installed with its own body and made ready for the app.

Rules under test:

* the management layer of a robot whose brand and model are the WonderDuck's is installed with the body
  ``wonderduck`` (``runtime_install_plan.adapter_for``); a person's choice of the robot's own ROS 2 comes first,
  every other robot gets the simulated body of its type; an install made for another kind of body is never
  linked as it is;
* the names the real body declares are the simulated duck's, so one application runs on both;
* ``RealBody.prepare`` sends each show's ONNX file out of the pinned package and then their list, installs
  the skills, and keeps what happened on the robot; a file that is not the pinned one is not sent and not listed.

Nothing here reaches a robot: the transfer, the manifest and the skill install are stand-ins.
"""
import hashlib
import json
import unittest
from pathlib import Path
from unittest import mock

from brainos import connector, delivery, device_transfer, duck_real_body, duck_voice, robot_caps, wonderduck_kit
from brainos import runtime_install_plan as planning
from neuxmind_runtime.adapters import wonderduck as real_adapter
from brainos.errors import CodedError
from test_wonderduck_kit import HAVE_MUJOCO
from test_wonderduck_set import ACTIONS, SetCase

SKILL = b'made-up-onnx'                             # what ``wonderduck_support`` puts into every package


def robot_of(vendor, model, family='other', **more):
    return {'id': 'robot-x', 'family': family, 'product': {'vendor': vendor, 'model': model, 'source': 'user'}, **more}


class Choosing(unittest.TestCase):
    def test_a_real_wonderduck_gets_its_own_body_whatever_its_type_says(self):
        for vendor, model in (('幻尔科技', 'WonderDuck'), ('hiwonder', 'wonderduck'), ('幻尔', 'WonderDuck')):
            self.assertEqual(planning.adapter_for(robot_of(vendor, model), 'sim'), 'wonderduck', (vendor, model))
        self.assertEqual(planning.adapter_for(robot_of('幻尔科技', 'WonderDuck'), 'ros2'), 'ros2')       # a person's choice comes first

    def test_every_other_robot_gets_the_simulated_body_of_its_type(self):
        self.assertEqual(planning.adapter_for(robot_of('Acme', 'D1', 'quadruped'), 'sim'), 'sim_quadruped')
        self.assertEqual(planning.adapter_for(robot_of('Acme', 'A1', 'manipulator'), 'sim'), 'sim_arm')
        self.assertIsNone(planning.adapter_for(robot_of('Acme', 'O1', 'other'), 'sim'))
        self.assertIsNone(planning.adapter_for({'id': 'robot-y', 'family': 'other'}, 'sim'))             # no brand and model
        self.assertEqual(planning.adapter_for(robot_of('幻尔科技', 'Microduck', 'quadruped'), 'sim'), 'sim_quadruped')

    def test_an_install_for_another_kind_of_body_is_not_the_one_wanted(self):
        differs = planning.body_differs
        self.assertTrue(differs({'adapter': 'sim_quadruped'}, 'wonderduck'))
        self.assertTrue(differs({'adapter': 'wonderduck'}, 'sim_quadruped'))
        self.assertTrue(differs({'adapter': 'ros2'}, 'wonderduck'))
        self.assertTrue(differs({'adapter': ''}, 'wonderduck'))                    # an install from before bodies: simulated
        self.assertFalse(differs({'adapter': 'wonderduck'}, 'wonderduck'))
        self.assertFalse(differs({'adapter': 'sim_arm'}, 'sim_quadruped'))         # as before: both simulated
        self.assertFalse(differs({'adapter': 'wonderduck'}, None))

    def test_the_real_body_declares_the_names_of_the_simulated_duck(self):
        ours = {show['id'] for show in wonderduck_kit.SHOWS} | {action['id'] for action in wonderduck_kit.ACTIONS}
        self.assertEqual(set(real_adapter.POLICIES), ours)
        self.assertEqual(set(real_adapter.SHOWS), {show['id'] for show in wonderduck_kit.SHOWS})
        self.assertEqual((real_adapter.VENDOR, real_adapter.MODEL), (wonderduck_kit.VENDOR, wonderduck_kit.MODEL))


class Preparing(SetCase):
    def setUp(self):
        super().setUp()
        self.sent, self.installed, self.declared = [], [], ['nod', 'long', 'wave', 'sit', 'not_in_this_kit']
        self.simulated, self.refuse = False, {}
        for target, stand_in in ((device_transfer, 'send_to_robot'), (robot_caps, 'fetch_manifest_v2'), (connector, 'call')):
            patch = mock.patch.object(target, stand_in, getattr(self, '_' + stand_in))
            patch.start()
            self.addCleanup(patch.stop)
        self.body = self.app.wonderduck.real_body()

    # ---- stand-ins for the robot ------------------------------------------------------------------
    def _send_to_robot(self, platform, connection_id, local, remote, **options):
        name = remote.rsplit('/', 1)[-1]
        if name in self.refuse:
            raise device_transfer.TransferError('send', self.refuse[name], '链路断了', False)
        data = Path(local).read_bytes()
        self.sent.append((connection_id, remote, data, options))
        return {'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}

    def _fetch_manifest_v2(self, robot):
        return {'simulated': self.simulated, 'vendor': wonderduck_kit.VENDOR, 'model': wonderduck_kit.MODEL,
                'capabilities': [{'id': 'safety.stop'}, {'id': 'system.health'},
                                 {'id': 'policy.run', 'params': {'policies': list(self.declared)}}]}

    def _call(self, endpoint, path, token='', payload=None, **more):
        self.assertEqual(path, '/v2/skills/install')
        self.installed.append(payload['package']['id'])
        return {'installed': True}

    def linked(self, **more):
        robot = self.real_robot()
        robot.update(endpoint='ssh-forward:' + robot['id'], status='connected', connection_id='connection-1', **more)
        self.app.store.put('robots', robot, owner=True)
        return robot

    # ---- the rules --------------------------------------------------------------------------------------
    def test_it_needs_the_real_robot_linked_through_its_own_body(self):
        self.refused('duck_real_robot_missing', self.body.prepare, {})
        robot = self.real_robot()
        self.assertIn('安装管理层', self.refused('duck_real_not_linked', self.body.prepare, {}))
        robot.update(endpoint='ssh-forward:x', status='connected', connection_id='connection-1')
        self.app.store.put('robots', robot, owner=True)
        self.simulated = True

        words = self.refused('duck_real_wrong_body', self.body.prepare, {})

        self.assertIn('仿真本体', words)
        self.assertEqual((self.sent, self.installed), ([], []))

    def test_the_show_files_their_list_and_the_skills_reach_the_robot(self):
        robot = self.linked()

        done = self.body.prepare({'robot_id': robot['id']})

        self.assertTrue(done['ready'])
        digest = hashlib.sha256(SKILL).hexdigest()
        self.assertEqual([(remote, data) for _, remote, data, _ in self.sent[:2]],
                         [('~/neuxmind/wonderduck/shows/nod.onnx', SKILL), ('~/neuxmind/wonderduck/shows/long.onnx', SKILL)])
        connection, remote, data, options = self.sent[2]                             # the list goes last
        self.assertEqual((connection, remote), ('connection-1', '~/neuxmind/wonderduck/shows/index.json'))
        self.assertEqual(json.loads(data), {'nod': {'sha256': digest, 'version': '3.4.0'}, 'long': {'sha256': digest, 'version': '3.4.0'}})
        self.assertEqual(options['roots'], ('~/neuxmind/wonderduck',))
        self.assertEqual(len(self.sent), 3)                                          # the ready-made actions have no file
        self.assertEqual(self.installed, ['wonderduck.nod', 'wonderduck.long', *('wonderduck.' + name for name in ACTIONS)])
        kept = self.app.store.get('robots', robot['id'])[duck_real_body.FIELD]
        self.assertEqual(kept['files']['nod'], {'sha256': digest, 'sent': True, 'error': ''})
        self.assertTrue(all(row['installed'] for row in kept['skills'].values()))
        registered = {s['entrypoint'] for s in self.app.store.list('skills')}
        self.assertTrue({'wonderduck.nod', 'wonderduck.wave'} <= registered)
        self.assertNotIn('fall', kept['files'])                                      # the body does not declare it

    def test_a_file_that_is_not_the_pinned_one_or_does_not_arrive_is_not_listed(self):
        robot = self.linked()
        package = self.kit / wonderduck_kit.KIT_SUBDIR / 'shows' / 'nod.zip'
        package.write_bytes(package.read_bytes() + b'\n')                           # changed after this version pinned it
        self.refuse['long.onnx'] = 'interrupted'

        done = self.body.prepare({})

        self.assertFalse(done['ready'])
        self.assertIn('不是同一份', done['files']['nod']['error'])
        self.assertIn('链路断了', done['files']['long']['error'])
        self.assertEqual([remote for _, remote, _, _ in self.sent], ['~/neuxmind/wonderduck/shows/index.json'])
        self.assertEqual(json.loads(self.sent[0][2]), {})
        self.assertEqual(self.app.store.get('robots', robot['id'])[duck_real_body.FIELD]['files']['nod']['sent'], False)

    def test_a_list_that_does_not_arrive_means_no_file_counts(self):
        self.linked()
        self.refuse['index.json'] = 'interrupted'

        done = self.body.prepare({})

        self.assertFalse(done['ready'])
        self.assertEqual({row['sent'] for row in done['files'].values()}, {False})
        self.assertIn('文件清单没有送到', done['files']['nod']['error'])

    def test_a_robot_without_an_ssh_connection_still_gets_its_skills(self):
        robot = self.real_robot()
        robot.update(endpoint='http://127.0.0.1:1', status='connected')
        self.app.store.put('robots', robot, owner=True)

        done = self.body.prepare({})

        self.assertEqual(self.sent, [])
        self.assertIn('没有 SSH 连接', done['files']['nod']['error'])
        self.assertEqual(len(self.installed), 2 + len(ACTIONS))
        self.assertFalse(done['ready'])

    def with_voice(self):
        source = self.kit / 'narration'
        source.mkdir()
        (source / 'nod_1.pcm').write_bytes(b'\x00\x01' * 100)
        (source / 'narration.json').write_text(json.dumps({'rate': 24000, 'lines': {'nod': [{'text': '点头', 'file': 'nod_1.pcm'}]}}))
        voice = self.kit / wonderduck_kit.KIT_SUBDIR / duck_voice.FILE
        duck_voice.pack(source, voice)
        return voice.read_bytes()

    def test_the_voice_lines_go_with_the_skills_and_their_checksum_after_them(self):
        robot = self.linked()
        data = self.with_voice()

        done = self.body.prepare({'robot_id': robot['id']})

        self.assertTrue(done['ready'])
        voice = [(remote, sent) for _, remote, sent, _ in self.sent if '/voice/' in remote]
        self.assertEqual([remote for remote, _ in voice],
                         ['~/neuxmind/wonderduck/voice/voice.zip', '~/neuxmind/wonderduck/voice/index.json'])
        self.assertEqual(voice[0][1], data)
        self.assertEqual(json.loads(voice[1][1]), {'file': 'voice.zip', 'sha256': hashlib.sha256(data).hexdigest()})
        self.assertEqual(done['voice'], {'sent': True, 'lines': 1, 'sha256': hashlib.sha256(data).hexdigest(), 'error': ''})

    def test_voice_lines_that_do_not_arrive_keep_the_robot_from_being_ready_but_a_kit_without_any_does_not(self):
        self.linked()
        self.assertIsNone(self.body.prepare({})['voice'])                           # no lines in the kit: nothing to send
        self.with_voice()
        self.refuse['voice.zip'] = 'interrupted'

        done = self.body.prepare({})

        self.assertFalse(done['ready'])
        self.assertFalse(done['voice']['sent'])
        self.assertIn('链路断了', done['voice']['error'])
        self.assertNotIn('~/neuxmind/wonderduck/voice/index.json', [remote for _, remote, _, _ in self.sent])

    def test_after_an_install_it_is_made_ready_and_a_failure_there_is_only_noted(self):
        robot = self.linked()

        done = duck_real_body.after_install(self.app, self.app.store.get('robots', robot['id']))

        self.assertTrue(done['ready'])
        self.simulated = True
        self.assertIsNone(duck_real_body.after_install(self.app, self.app.store.get('robots', robot['id'])))
        self.assertIsNone(duck_real_body.after_install(self.app, robot_of('Acme', 'D1')))
        self.assertTrue(any(e['action'] == 'duck.real_prepare_failed' for e in self.app.store.list('events')))


class ImportedRuns(unittest.TestCase):
    """A run read from the robot's own log is a record, not a request this app sent and still waits for."""

    class _Platform:
        def __init__(self, operations):
            self.store = mock.Mock()
            self.store.list = lambda kind: operations if kind == 'operations' else []

    def test_an_imported_run_of_unknown_outcome_does_not_hold_the_on_site_test(self):
        app, robot = {'id': 'app-1', 'digest': 'd'}, {'id': 'robot-1', 'manifest_digest': 'm'}
        run = {'id': 'real-1', 'application_id': 'app-1', 'kind': 'onsite', 'robot_id': 'robot-1', 'status': 'unknown',
               'created_at': '2026-12-01T00:00:00+00:00'}

        self.assertEqual(delivery.evidence(self._Platform([{**run, 'imported': 'hiwonder-wonderduck'}]), app, robot), (None, None))
        self.assertEqual(delivery.evidence(self._Platform([run]), app, robot)[1], run)       # one this app sent still does


@unittest.skipUnless(HAVE_MUJOCO, 'MuJoCo is not installed')
class MakingTheSet(SetCase):
    def made(self, prepare):
        with mock.patch.object(duck_real_body.RealBody, 'prepare', prepare):
            return self.set.setup({})

    def test_a_real_robot_of_the_account_is_made_ready_with_the_set(self):
        self.real_robot()
        asked = []

        made = self.made(lambda body, p=None: asked.append(p) or {'ready': True})

        self.assertEqual(asked, [{}])
        self.assertFalse(any('真机' in note for note in made['notes']))

    def test_what_is_still_missing_on_it_is_said_and_a_robot_not_linked_yet_is_not_a_problem(self):
        self.real_robot()

        made = self.made(lambda body, p=None: {'ready': False})

        self.assertTrue(any('真机上还缺' in note for note in made['notes']))

        def not_linked(body, p=None):
            raise CodedError('还没有接入管理层', 'duck_real_not_linked')

        def wrong(body, p=None):
            raise CodedError('装的是仿真本体', 'duck_real_wrong_body')
        self.assertFalse(any('管理层' in note for note in self.made(not_linked)['notes']))
        self.assertIn('装的是仿真本体', self.made(wrong)['notes'])

    def test_without_a_real_robot_nothing_is_sent_anywhere(self):
        asked = []

        self.made(lambda body, p=None: asked.append(p))

        self.assertEqual(asked, [])


if __name__ == '__main__':
    unittest.main()

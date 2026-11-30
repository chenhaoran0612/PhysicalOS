"""Issue #98: 「添加仿真机器人」 also offers every brand and model the library has a robot model for, and the
habits of published models that MuJoCo refuses are repaired while a model is prepared.

The cloud is a stand-in (the library of tests/test_mujoco_sim.py plus the list of brands and models);
the robots are made-up URDFs, built and started in the real MuJoCo when it is installed."""
import struct
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import mujoco_support as ms
from brainos import mujoco_compat, mujoco_model, robot_model, robot_scope, sim_library
from brainos.cloud_account import CloudError
from brainos.errors import CodedError
from brainos.service import Platform
from test_mujoco_sim import HAVE_MUJOCO, Case, Library

BEAM = {'vendor': 'Beam Works', 'model': 'Arm-6'}


class Cloud(Library):
    """The stand-in library, which also says what brands and models it keeps materials for."""
    fail = None

    def _call(self, method, path, payload=None, timeout=None):
        if path == '/library/products':
            if self.fail:
                raise self.fail
            found = {}
            for m in self.materials:
                row = found.setdefault((m['vendor'], m['model']), {'vendor': m['vendor'], 'model': m['model'],
                                                                   'body_type': m['body_type'], 'materials': 0, 'usable_models': 0})
                row['materials'] += 1
                row['usable_models'] += m['kind'] == 'model' and m['status'] == 'usable'
            return {'products': list(found.values())}
        return super()._call(method, path, payload, timeout)


class Ids(unittest.TestCase):
    def test_an_id_names_a_brand_and_model_by_their_full_names(self):
        for vendor, model in (('Beam Works', 'Arm-6'), ('智身科技', '钢镚 L1'), ('A/B+C', 'x y_z')):
            with self.subTest(vendor=vendor):
                identifier = sim_library.profile_id(vendor, model)
                self.assertTrue(identifier.startswith('library:'))
                self.assertEqual(sim_library.product_of(identifier), {'vendor': vendor, 'model': model})
        self.assertEqual(sim_library.product_of(sim_library.profile_id('zs', 'L1')), {'vendor': '智身科技', 'model': '钢镚 L1'})

    def test_the_longest_names_still_fit(self):
        long = {'vendor': '厂' * 100, 'model': '型' * 100}
        self.assertEqual(sim_library.product_of(sim_library.profile_id(**long)), long)

    def test_what_is_not_such_an_id_names_nothing(self):
        for bad in (None, 7, 'unitree-go2', 'library:', 'library:!!!', 'library:' + 'A' * 1300, sim_library.profile_id('only', '').rstrip('=')):
            with self.subTest(bad=bad):
                self.assertIsNone(sim_library.product_of(bad))

    def test_the_type_and_how_it_is_simulated(self):
        self.assertEqual([sim_library.type_of(t) for t in ('manipulator', 'wheel_legged', 'quadruped', 'biped', 'other', 'humanoid', 'mobile', '', None)],
                         ['manipulator', 'wheel_legged', 'quadruped', 'biped', 'other', 'biped', 'other', 'other', 'other'])
        self.assertEqual([sim_library.family_of(t) for t in ('manipulator', 'wheel_legged', 'quadruped', 'biped', 'other')],
                         ['manipulator', 'quadruped', 'quadruped', 'humanoid', 'humanoid'])


class TheList(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = Platform(tmp.name + '/platform')
        self.addCleanup(self.app.close)
        self.cloud = self.app.library = Cloud()
        self.account = {'logged_in': True, 'base_url': 'http://cloud.test', 'email': 'a@example.test'}
        for target, value in ((self.app.cloud, ('summary', lambda: dict(self.account))),
                              (self.app.sim_profiles, ('_engine', lambda: True))):
            patcher = mock.patch.object(target, *value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.lib = self.app.sim_library
        self.cloud.add('arm.urdf', ms.arm_urdf(), 'urdf', body_type='manipulator', **BEAM)
        self.cloud.add('dog.zip', ms.dog_archive(), 'zip', vendor='zs', model='L1')                     # another spelling of 智身科技 钢镚 L1
        self.cloud.add('go2.zip', ms.dog_archive(), 'zip', vendor='宇树科技', model='Go2')              # a built-in profile has it
        self.cloud.add('manual.md', b'# manual\n', 'markdown', kind='document', vendor='Doc Only', model='D1')
        self.cloud.add('broken.urdf', b'<robot/>', 'urdf', status='failed', vendor='Broken', model='B1')
        self.cloud.add('cad.stp', b'ISO-10303-21;', 'stp', status='stored', vendor='Cad Only', model='C1')

    def library_rows(self, catalog):
        return [(p['vendor'], p['model'], p['type'], p['available']) for p in catalog['profiles'] if p.get('library')]

    def test_what_the_library_has_a_usable_model_for_is_listed_after_the_built_in_ones(self):
        catalog = self.lib.refresh()
        self.assertEqual(self.library_rows(catalog), [('智身科技', '钢镚 L1', 'quadruped', True), ('Beam Works', 'Arm-6', 'manipulator', True)])
        self.assertEqual(catalog['library'], {'state': 'ready', 'problem': '', 'count': 2})
        built_in = [p for p in catalog['profiles'] if not p.get('library')]
        self.assertEqual(catalog['profiles'][:len(built_in)], built_in)
        self.assertTrue(any((p['vendor'], p['model']) == ('宇树科技', 'Go2') for p in built_in))        # offered once, as the built-in one
        self.assertEqual(self.app.snapshot()['sim_catalog']['library']['count'], 2)

    def test_the_state_never_waits_for_the_cloud(self):
        asked = []
        self.cloud._call = lambda *a, **k: asked.append(a) or (_ for _ in ()).throw(AssertionError('asked in the state'))
        with mock.patch.object(sim_library.threading, 'Thread') as thread:
            first = self.lib.merged(self.app.sim_profiles.catalog())
        self.assertEqual((self.library_rows(first), first['library']['state'], asked), ([], 'loading', []))
        self.assertEqual(thread.call_count, 1)                                                         # fetched in the background instead

    def test_signed_out_there_is_no_library_part(self):
        self.account = {'logged_in': False}
        catalog = self.lib.refresh()
        self.assertEqual((self.library_rows(catalog), catalog['library']['state']), ([], 'signed_out'))
        self.assertEqual(self.lib.cached()['state'], 'signed_out')

    def test_a_list_that_could_not_be_read_keeps_the_last_one(self):
        self.lib.refresh()
        self.cloud.fail = CloudError('云平台没有答复', 503)
        catalog = self.lib.refresh()
        self.assertEqual((len(self.library_rows(catalog)), catalog['library']['state']), (2, 'failed'))
        self.assertIn('没有答复', catalog['library']['problem'])

    def test_whatever_the_connection_does_the_list_is_marked_as_not_read_and_not_asked_for_at_every_poll(self):
        import http.client
        self.cloud.fail = http.client.IncompleteRead(b'')
        catalog = self.lib.refresh()
        self.assertEqual(catalog['library']['state'], 'failed')
        with mock.patch.object(sim_library.threading, 'Thread') as thread:
            self.lib.cached()
            self.lib.cached()
        self.assertEqual(thread.call_count, 0)                                                         # not until the list is old

    def test_another_account_does_not_see_the_last_ones_list(self):
        self.lib.refresh()
        self.account = {**self.account, 'email': 'b@example.test'}
        with mock.patch.object(sim_library.threading, 'Thread'):
            self.assertEqual(self.lib.cached(), {'rows': [], 'state': 'loading', 'problem': ''})

    def test_without_the_engine_they_are_listed_as_not_available(self):
        with mock.patch.object(self.app.sim_profiles, '_engine', lambda: False):
            catalog = self.lib.refresh()
        self.assertEqual({(available, p) for *_x, available in self.library_rows(catalog) for p in [1]}, {(False, 1)})


class AddedFromTheLibrary(Case):
    def setUp(self):
        super().setUp()
        self.library = self.app.library = Cloud()
        patcher = mock.patch.object(self.app.cloud, 'summary', lambda: {'logged_in': True, 'base_url': 'http://cloud.test', 'email': 'a@example.test'})
        patcher.start()
        self.addCleanup(patcher.stop)

    def add(self, product, **more):
        return self.app.add_sim_robot({'profile_id': sim_library.profile_id(**product), 'project_id': robot_scope.HOME, **more})

    def test_a_robot_starts_from_the_librarys_model(self):
        material = self.library.add('arm.urdf', ms.arm_urdf(), 'urdf', body_type='manipulator', **BEAM)
        robot = self.add(BEAM)
        self.assertEqual((robot['status'], robot['sim']['kind'], robot['sim']['state'], robot['family']),
                         ('connected', 'mujoco', 'running', 'manipulator'))
        self.assertEqual(robot['name'], 'Beam Works Arm-6 仿真')
        saved = self.app.store.get('robots', robot['id'])
        self.assertEqual(robot_model.of(saved), BEAM)
        self.assertEqual(saved['sim']['library'], {'material_id': material['id'], 'sha256': material['sha256'], 'filename': 'arm.urdf'})
        self.assertEqual(self.fetched, [material['id']])
        self.assertEqual(list(self.app.mujoco.scenes_dir.glob('library-*')), [])                        # the trial build leaves nothing
        again = self.add(BEAM)
        self.assertEqual((again['name'], self.fetched), ('Beam Works Arm-6 仿真 2', [material['id']]))   # the model is fetched once

    def test_a_model_that_waits_for_confirmation_on_an_older_cloud_is_used_too(self):
        self.library.add('dog.zip', ms.dog_archive(), 'zip', status='parsed', vendor='Beam Works', model='Dog-1')
        robot = self.add({'vendor': 'Beam Works', 'model': 'Dog-1'})
        self.assertEqual((robot['status'], robot['family']), ('connected', 'quadruped'))

    def test_without_a_model_it_says_so_and_no_robot_is_left(self):
        self.library.add('cad.stp', b'ISO-10303-21;', 'stp', status='stored', **BEAM)
        message = self.refused('sim_no_robot_model', self.add, BEAM)
        self.assertIn('Beam Works Arm-6', message)
        self.assertIn('已入库 cad.stp', message)
        self.assertEqual([r for r in self.app.store.list('robots') if r.get('sim')], [])

    def test_a_model_that_does_not_build_is_refused_in_words(self):
        loop = b'<robot name="loop"><link name="a"/><link name="b"/><joint name="j1" type="fixed"><parent link="a"/><child link="b"/></joint>' \
               b'<joint name="j2" type="fixed"><parent link="b"/><child link="a"/></joint></robot>'
        self.library.add('loop.urdf', loop, 'urdf', **BEAM)
        message = self.refused('sim_model_invalid', self.add, BEAM)
        self.assertIn('loop.urdf', message)
        self.assertEqual([r for r in self.app.store.list('robots') if r.get('sim')], [])

    def test_an_unknown_id_is_refused(self):
        self.refused('sim_profile_unknown', self.app.add_sim_robot, {'profile_id': 'library:!!!'})


def big_stl(side):
    """A flat grid of ``2 * side * side`` triangles as a binary STL."""
    out = [b'grid'.ljust(80, b' '), struct.pack('<I', 2 * side * side)]
    for i in range(side):
        for j in range(side):
            a, b, c, d = (i, j, 0), (i + 1, j, 0), (i + 1, j + 1, 0), (i, j + 1, 0)
            out.append(struct.pack('<12fH', 0, 0, 1, *map(float, a), *map(float, b), *map(float, c), 0))
            out.append(struct.pack('<12fH', 0, 0, 1, *map(float, a), *map(float, c), *map(float, d), 0))
    return b''.join(out)


class MeshesMuJoCoRefuses(unittest.TestCase):
    def test_a_mesh_within_the_limit_is_not_touched(self):
        data = big_stl(10)
        self.assertEqual(mujoco_compat.thin_stl(data), (data, 0))

    def test_a_mesh_over_the_limit_keeps_its_shape_with_fewer_triangles(self):
        data = big_stl(40)                                                   # 3200 triangles
        thinned, before = mujoco_compat.thin_stl(data, limit=1000, target=600)
        count = struct.unpack_from('<I', thinned, 80)[0]
        self.assertEqual(before, 3200)
        self.assertTrue(100 <= count <= 1000, count)
        self.assertEqual(len(thinned), 84 + 50 * count)
        xs = [struct.unpack_from('<9f', thinned, 84 + 50 * n + 12)[k] for n in range(count) for k in (0, 3, 6)]
        self.assertLessEqual(min(xs), 4)
        self.assertGreaterEqual(max(xs), 36)                                 # still spans the whole grid

    def test_a_mesh_that_is_not_numbers_is_given_up(self):
        data = bytearray(big_stl(40))
        struct.pack_into('<f', data, 84 + 12, float('nan'))
        self.assertEqual(mujoco_compat.thin_stl(bytes(data), limit=1000), (None, 0))

    def test_an_obj_keeps_points_and_faces_only(self):
        obj = b'mtllib a.mtl\no part\nv 0 0 0\nv 1 0 0 0.5 0.5 0.5\nv 0 1 0\nvn 0 0 1\nvt 0 0\nusemtl m\ns off\nf 1/1/1 2//9 3\nf -3 -2 -1\nl 1 2\n'
        self.assertEqual(mujoco_compat.plain_obj(obj), b'v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\nf -3 -2 -1\n')
        for empty in (b'', b'v 0 0 0\nv 1 0 0\n', b'f 1 2 3\n', b'v 0 0 0\nv 1 0 0\nv 0 1 0\nf a b c\n',
                      b'v 0 0 0\nv 1 0\nv 0 1 0\nv 1 1 0\nf 1 2 3\n',                      # a point left out would move the faces onto other points
                      b'v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n# ' + b'x' * 5000 + b'\n'):     # one endless line
            self.assertIsNone(mujoco_compat.plain_obj(empty))

    def test_thinning_gives_up_in_time_and_on_a_cloud_of_unrelated_triangles(self):
        import random
        rng = random.Random(98)
        out = [b'cloud'.ljust(80, b' '), struct.pack('<I', 3000)]
        out.extend(struct.pack('<12fH', 0, 0, 0, *(rng.uniform(0, 100) for _ in range(9)), 0) for _ in range(3000))
        self.assertEqual(mujoco_compat.thin_stl(b''.join(out), limit=40, target=30), (None, 0))            # no surface to keep
        self.assertEqual(mujoco_compat.thin_stl(big_stl(40), limit=1000, target=600, seconds=-1.0), (None, 0))

    def test_only_a_few_meshes_of_one_model_are_thinned(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(mujoco_compat, 'MUJOCO_STL_FACES', 1000), \
                mock.patch.object(mujoco_compat, 'MAX_THINNED', 2), mock.patch.object(mujoco_compat.thin_stl, '__defaults__', (1000, 600, 30.0)):
            written, unusable, thinned = {}, set(), []
            members = {f'm{n}.stl': big_stl(40 + n) for n in range(4)}
            targets = [mujoco_model.write_mesh(name, members, Path(tmp), written, unusable, thinned) for name in members]
        self.assertEqual(([bool(t) for t in targets], thinned, sorted(unusable)), ([True, True, False, False], ['m0.stl', 'm1.stl'], ['m2.stl', 'm3.stl']))


HABITS = b'''<robot name="habits">
  <link name="world"/>
  <link name="base"><visual><geometry><mesh filename="package://x/meshes/base.fbx"/></geometry></visual>
    <collision><geometry><mesh filename="package://x/meshes/base.fbx"/></geometry></collision>
    <inertial><mass value="2"/><inertia ixx="0.01" iyy="0.01" izz="0.01" ixy="0" ixz="0" iyz="0"/></inertial></link>
  <link name="arm"><visual><geometry><box size="0 0 0"/></geometry></visual>
    <visual><geometry><cylinder radius="0.02" length="0.2"/></geometry></visual>
    <collision><geometry><sphere radius="0"/></geometry></collision>
    <inertial><mass value="1"/><inertia ixx="0.01" iyy="0.01" izz="0.01" ixy="0" ixz="0" iyz="0"/></inertial></link>
  <link name="hand"><visual><geometry><mesh filename="hand.glb"/></geometry></visual>
    <inertial><mass value="0.2"/><inertia ixx="0.001" iyy="0.001" izz="0.001" ixy="0" ixz="0" iyz="0"/></inertial></link>
  <joint name="world_joint" type="floating"><parent link="world"/><child link="base"/></joint>
  <joint name="shoulder" type="revolute"><parent link="base"/><child link="arm"/><origin xyz="0 0 0.3"/><axis/>
    <limit lower="-1" upper="1" velocity="1" effort="5"/></joint>
  <joint name="wrist" type="revolute"><parent link="arm"/><child link="hand"/><origin xyz="0 0 0.2"/><axis xyz="0 0 0"/>
    <limit lower="-1" upper="1" velocity="1" effort="5"/></joint>
  <joint name="imu" type="fixed"><parent link="base"/><child link="imu_link.STL"/><axis xyz="0 0 0"/></joint>
  <joint name="loose" type="fixed"><child link="arm"/></joint>
</robot>'''


class HabitsOfPublishedModels(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        source = self.root / 'habits.urdf'
        source.write_bytes(HABITS)
        self.meta = mujoco_model.prepare(source, 'urdf', self.root / 'model')

    def test_each_repair_is_said_in_the_warnings(self):
        text = '\n'.join(self.meta['warnings'])
        for words in ('有 2 个关节连到模型里没有的连杆（例如 imu、loose）', '有 2 个活动关节没有写转轴方向', '自由或平面关节（world_joint）改成了固定',
                      '有 2 个大小为 0 的基本形状', '有 2 个网格文件没有或读不了', '其中 2 个连杆一个形状也没有了，按关节位置画了简单的方块和圆柱代替'):
            self.assertIn(words, text)
        self.assertEqual([j['name'] for j in self.meta['joints']], ['shoulder', 'wrist'])

    def test_what_is_written_has_none_of_them(self):
        from xml.etree import ElementTree as ET
        root = ET.parse(self.root / 'model' / 'model.urdf').getroot()
        self.assertEqual([j.get('name') for j in root.findall('joint')], ['world_joint', 'shoulder', 'wrist'])
        self.assertEqual(root.find("joint[@name='world_joint']").get('type'), 'fixed')
        self.assertEqual(root.findall('.//axis'), [])
        shapes = {link.get('name'): [g[0].tag for g in link.iter('geometry')] for link in root.findall('link')}
        # A link gets stand-ins only for what it lost: the hand had no collision shape and gets none.
        self.assertEqual(shapes, {'world': [], 'base': ['cylinder', 'cylinder'], 'arm': ['cylinder'], 'hand': ['sphere']})
        self.assertEqual([len(link.findall('collision')) for link in root.findall('link')], [0, 1, 0, 0])

    @unittest.skipUnless(HAVE_MUJOCO, 'needs the mujoco package')
    def test_it_builds_in_mujoco(self):
        from brainos import mujoco_build, mujoco_scene
        world = mujoco_build.build(self.root / 'model', mujoco_scene.validate(mujoco_scene.EMPTY), 'manipulator')
        self.assertEqual(mujoco_build.settle(world)['joints'], ['shoulder', 'wrist'])

    def test_a_mesh_over_mujocos_limit_is_thinned_while_preparing(self):
        with mock.patch.object(mujoco_compat, 'MUJOCO_STL_FACES', 1000), mock.patch.object(mujoco_compat, 'THIN_TARGET', 600), \
                mock.patch.object(mujoco_compat.thin_stl, '__defaults__', (1000, 600, 30.0)):
            archive = ms.zip_of({'dog/dog.urdf': ms.dog_urdf('package://dog/meshes/trunk.stl'), 'dog/meshes/trunk.stl': big_stl(40)})
            source = self.root / 'dog.zip'
            source.write_bytes(archive)
            meta = mujoco_model.prepare(source, 'zip', self.root / 'dog')
        self.assertTrue(any('已简化（例如 trunk.stl）' in w for w in meta['warnings']), meta['warnings'])
        mesh = next((self.root / 'dog' / 'meshes').glob('*.stl')).read_bytes()
        self.assertLessEqual(struct.unpack_from('<I', mesh, 80)[0], 1000)


if __name__ == '__main__':
    unittest.main()

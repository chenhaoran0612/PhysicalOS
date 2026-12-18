"""Issue #96: simulation environments that look like real places (docs/SIM_REALISM.md).

What is tested here: the asset catalogue and what the app takes from the network; the scene format with a sky,
surfaces and props; turning downloaded files into what MuJoCo reads; building and drawing such a scene; and the
whole build of a skill's environment with an agent that names assets.

No test reaches Poly Haven: downloads come from a server on the loopback interface with made-up files
(``sim_assets_fixture``). The tests that convert or build need numpy, Pillow and mujoco and skip without them.
"""
import contextlib
import hashlib
import importlib.util
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from brainos import mujoco_scene, sim_assets

HAVE = {name: importlib.util.find_spec(name) is not None for name in ('numpy', 'PIL', 'mujoco')}
CAN_PREPARE = HAVE['numpy'] and HAVE['PIL']
CAN_BUILD = CAN_PREPARE and HAVE['mujoco']
V2 = mujoco_scene.SCHEMA_V2


def scene(**changes):
    return {'schema': V2, 'summary': '', 'floor': {'size': [5, 5]}, 'robot': {'x': 0, 'y': 0, 'yaw': 0}, 'objects': [], 'props': [],
            'places': [], **changes}


class TheCatalogue(unittest.TestCase):
    def test_the_apps_catalogue_lists_props_surfaces_and_skies_from_one_https_host(self):
        catalog = sim_assets.catalog()
        self.assertTrue(catalog['host'].startswith('https://') and catalog['host'].endswith('/'))
        self.assertGreater(len(catalog['props']), 100)
        self.assertGreater(len(catalog['surfaces']), 100)
        self.assertGreater(len(catalog['skies']), 50)
        for kind in sim_assets.KINDS:
            for asset_id, entry in catalog[kind].items():
                self.assertTrue(entry['files'], asset_id)
                for item in entry['files']:
                    self.assertTrue(sim_assets._safe(item['src']) and sim_assets._safe(item['path']), (asset_id, item))
                    self.assertEqual(len(item['md5']), 32)
                    self.assertLessEqual(item['size'], sim_assets.MAX_FILE_BYTES)

    def test_what_the_app_itself_names_is_in_the_catalogue(self):
        # 「空场地」 and the example given to the agent: a catalogue written again without them would break both.
        self.assertEqual(mujoco_scene.validate(mujoco_scene.DRESSED_EMPTY)['sky'], mujoco_scene.DRESSED_EMPTY['sky'])
        self.assertEqual(len(mujoco_scene.validate(mujoco_scene.EXAMPLE)['props']), 3)

    def test_the_tables_for_the_agent_have_one_asset_a_line_with_its_size(self):
        for kind, columns in (('props', 4), ('surfaces', 3), ('skies', 2)):
            rows = sim_assets.listing(kind)
            self.assertEqual(len(rows), len(sim_assets.catalog()[kind]))
            self.assertTrue(all(len(row.split('\t')) == columns for row in rows), kind)
        first = sim_assets.listing('props')[0].split('\t')
        self.assertEqual(len(first[1].split('x')), 3)

    def test_an_entry_that_is_not_as_expected_is_dropped_not_trusted(self):
        good = {'src': 'a/b.jpg', 'md5': '0' * 32, 'size': 10}
        raw = {'host': 'https://h.invalid/', 'props': {}, 'skies': {
            'fine': {'name': 'Fine', 'file': {'src': 'x/sky.hdr', 'md5': 'a' * 32, 'size': 5}},
            'climbs': {'file': {'src': '../../etc/passwd.hdr', 'md5': 'a' * 32, 'size': 5}},
            'absolute': {'file': {'src': '/etc/x.hdr', 'md5': 'a' * 32, 'size': 5}},
            'other kind of file': {'file': {'src': 'x/run.sh', 'md5': 'a' * 32, 'size': 5}},
            'huge': {'file': {'src': 'x/big.hdr', 'md5': 'a' * 32, 'size': sim_assets.MAX_FILE_BYTES + 1}},
            'no md5': {'file': {'src': 'x/sky.hdr', 'md5': 'zz', 'size': 5}},
            'bad/id': {'file': {'src': 'x/sky.hdr', 'md5': 'a' * 32, 'size': 5}}},
            'surfaces': {'tiles': {'tile': [1, 1], 'files': {'diff': good, 'nor': good, 'arm': good}},
                         'no normal map': {'tile': [1, 1], 'files': {'diff': good, 'arm': good}},
                         'no size': {'tile': [0, 1], 'files': {'diff': good, 'nor': good, 'arm': good}}}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'c.json'
            path.write_text(json.dumps(raw))
            loaded = sim_assets._load(path)
            self.assertEqual((sorted(loaded['skies']), sorted(loaded['surfaces'])), (['fine'], ['tiles']))
            path.write_text(json.dumps({**raw, 'host': 'http://h.invalid/'}))
            with self.assertRaises(ValueError):
                sim_assets._load(path)


class TheSceneFormat(unittest.TestCase):
    def test_a_scene_of_the_first_version_is_read_and_comes_back_as_it_was(self):
        self.assertEqual(mujoco_scene.validate(mujoco_scene.EMPTY), mujoco_scene.EMPTY)
        for field, value in (('sky', 'kloofendal_48d_partly_cloudy_puresky'), ('props', [])):
            with self.assertRaises(mujoco_scene.SceneError):
                mujoco_scene.validate({**mujoco_scene.EMPTY, field: value})
        with self.assertRaises(mujoco_scene.SceneError):
            mujoco_scene.validate({**mujoco_scene.EMPTY, 'floor': {'size': [5, 5], 'surface': 'asphalt_02'}})

    def test_the_second_version_names_a_sky_surfaces_and_props(self):
        made = mujoco_scene.validate(scene(
            sky='kloofendal_48d_partly_cloudy_puresky', floor={'size': [6, 6], 'surface': 'asphalt_02'},
            objects=[{'name': '墙', 'shape': 'box', 'size': [4, 0.2, 3], 'pos': [0, 3, 1.5], 'surface': 'red_brick_03'}],
            props=[{'name': '桶', 'asset': 'Barrel_01', 'pos': [1, 2]},
                   {'name': '箱', 'asset': 'cardboard_box_01', 'pos': [2, 2, 0.8], 'yaw': 0.5, 'scale': 1.5, 'movable': True, 'mass': 2}]))
        self.assertEqual((made['sky'], made['floor']['surface'], made['objects'][0]['surface']),
                         ('kloofendal_48d_partly_cloudy_puresky', 'asphalt_02', 'red_brick_03'))
        self.assertEqual(made['props'][0], {'name': '桶', 'asset': 'Barrel_01', 'pos': [1.0, 2.0, 0.0], 'yaw': 0.0, 'scale': 1.0, 'movable': False})
        self.assertEqual((made['props'][1]['pos'], made['props'][1]['mass']), ([2.0, 2.0, 0.8], 2.0))
        self.assertEqual(sim_assets.needed(made), [('skies', 'kloofendal_48d_partly_cloudy_puresky'), ('surfaces', 'asphalt_02'),
                                                   ('surfaces', 'red_brick_03'), ('props', 'Barrel_01'), ('props', 'cardboard_box_01')])
        lines = mujoco_scene.describe(made)
        self.assertTrue(any('模型 Barrel_01' in line for line in lines) and any(line.startswith('天空和光照') for line in lines), lines)

    def test_a_stored_scene_with_an_asset_the_catalogue_lacks_is_refused(self):
        for change in ({'sky': 'no_such_sky'}, {'floor': {'size': [5, 5], 'surface': 'no_such'}},
                       {'props': [{'name': '桶', 'asset': 'no_such', 'pos': [1, 1]}]},
                       {'props': [{'name': '桶', 'asset': '../../etc', 'pos': [1, 1]}]}):
            with self.assertRaises(mujoco_scene.SceneError, msg=change):
                mujoco_scene.validate(scene(**change))

    def test_what_an_agent_wrote_loses_the_assets_the_catalogue_lacks_and_says_so(self):
        notes = []
        made = mujoco_scene.validate(scene(
            sky='no_such_sky', floor={'size': [5, 5], 'surface': 'asphalt_02'},
            objects=[{'name': '墙', 'shape': 'box', 'size': [4, 0.2, 3], 'pos': [0, 3, 1.5], 'surface': 'bricks_i_made_up', 'color': '#aa5533'}],
            props=[{'name': '桶', 'asset': 'Barrel_01', 'pos': [1, 2]}, {'name': '叉车', 'asset': 'forklift_9000', 'pos': [3, 3]}]), notes)
        self.assertNotIn('sky', made)
        self.assertEqual((made['objects'][0].get('surface'), made['objects'][0]['color']), (None, '#aa5533'))
        self.assertEqual([p['name'] for p in made['props']], ['桶'])
        self.assertEqual(len(notes), 3)
        self.assertTrue(any('forklift_9000' in note for note in notes), notes)

    def test_other_mistakes_of_an_agent_are_still_refused(self):
        for props in ([{'name': '桶', 'asset': 'Barrel_01', 'pos': [1]}], [{'name': '桶', 'asset': 'Barrel_01', 'pos': [1, 1], 'file': '/etc/passwd'}],
                      [{'name': '桶', 'asset': 'Barrel_01', 'pos': [1, 1], 'scale': 50}], [{'name': '桶', 'pos': [1, 1]}],
                      [{'name': '桶', 'asset': 'no_such_model', 'pos': [1, 1], 'scale': 50}],       # a model the catalogue lacks is still read in full
                      [{'name': '桶', 'asset': 'Barrel_01', 'pos': [1, 1], 'mass': 3}],
                      [{'name': '桶', 'asset': 'Barrel_01', 'pos': [1, 1]}, {'name': '桶', 'asset': 'Barrel_01', 'pos': [2, 2]}]):
            with self.assertRaises(mujoco_scene.SceneError, msg=props):
                mujoco_scene.validate(scene(props=props), [])
        with self.assertRaises(mujoco_scene.SceneError):     # a prop and an object share one set of names
            mujoco_scene.validate(scene(objects=[{'name': '桶', 'shape': 'sphere', 'size': [0.2], 'pos': [0, 2, 0.2]}],
                                        props=[{'name': '桶', 'asset': 'Barrel_01', 'pos': [1, 1]}]), [])

    def test_a_wall_may_be_as_long_as_the_largest_floor(self):
        # The real agent's first scene (2026-11-29): a floor of 36 x 32 m with a 32 m wall, refused at 20 m.
        def wall(length):
            return scene(objects=[{'name': '东侧长墙', 'shape': 'box', 'size': [0.24, length, 3.5], 'pos': [17.88, 0, 1.75]}])
        self.assertEqual(mujoco_scene.validate(wall(32), [])['objects'][0]['size'], [0.24, 32, 3.5])
        self.assertEqual(mujoco_scene.MAX_SIZE, 2 * mujoco_scene.MAX_FLOOR)
        mujoco_scene.validate(wall(mujoco_scene.MAX_SIZE), [])
        with self.assertRaises(mujoco_scene.SceneError):
            mujoco_scene.validate(wall(mujoco_scene.MAX_SIZE + 1), [])
        from brainos import mujoco_sim
        self.assertEqual(mujoco_sim.FORMAT['limits']['size_m'], [mujoco_scene.MIN_SIZE, mujoco_scene.MAX_SIZE])     # the agent is told

    def test_a_scene_holds_a_bounded_number_of_props_and_of_different_models(self):
        many = [{'name': f'桶{i}', 'asset': 'Barrel_01', 'pos': [i % 10, i // 10]} for i in range(mujoco_scene.MAX_PROPS + 1)]
        with self.assertRaises(mujoco_scene.SceneError):
            mujoco_scene.validate(scene(props=many), [])
        kinds = sorted(sim_assets.catalog()['props'])[:mujoco_scene.MAX_PROP_KINDS + 2]
        notes = []
        made = mujoco_scene.validate(scene(props=[{'name': f'物{i}', 'asset': kind, 'pos': [0, 0]} for i, kind in enumerate(kinds)]), notes)
        self.assertEqual((len(made['props']), len(notes)), (mujoco_scene.MAX_PROP_KINDS, 2))
        with self.assertRaises(mujoco_scene.SceneError):
            mujoco_scene.validate(scene(props=[{'name': f'物{i}', 'asset': kind, 'pos': [0, 0]} for i, kind in enumerate(kinds)]))

    def test_a_long_prop_beside_the_start_stays(self):
        long_one = max(sim_assets.catalog()['props'].items(), key=lambda kv: kv[1]['size'][0] / kv[1]['size'][1])
        width, depth, _ = long_one[1]['size']
        self.assertGreater(width, 2 * depth)
        beside = depth / 2 + mujoco_scene.START_CLEARANCE + 0.1      # clear of its narrow side, well inside its length
        for yaw, pos in ((0.0, [0.0, beside]), (1.5708, [beside, 0.0])):
            made = mujoco_scene.validate(scene(props=[{'name': '架子', 'asset': long_one[0], 'pos': pos, 'yaw': yaw}]))
            self.assertEqual(len(mujoco_scene.clear_start(made, [])['props']), 1, (yaw, pos))
        made = mujoco_scene.validate(scene(props=[{'name': '架子', 'asset': long_one[0], 'pos': [width / 2 - 0.05, 0.0]}]))
        self.assertEqual(mujoco_scene.clear_start(made, [])['props'], [])        # its end reaches the start

    def test_a_prop_an_agent_put_on_the_robots_start_is_left_out(self):
        notes = []
        made = mujoco_scene.validate(scene(robot={'x': 1, 'y': 1, 'yaw': 0}, props=[
            {'name': '脚下的桶', 'asset': 'Barrel_01', 'pos': [1.2, 1.1]}, {'name': '远处的桶', 'asset': 'Barrel_01', 'pos': [3, 1]},
            {'name': '头顶的灯', 'asset': 'Barrel_01', 'pos': [1, 1, 2.5]}]))
        cleared = mujoco_scene.clear_start(made, notes)
        self.assertEqual([p['name'] for p in cleared['props']], ['远处的桶', '头顶的灯'])
        self.assertEqual(len(notes), 1)
        self.assertEqual(mujoco_scene.clear_start(mujoco_scene.EMPTY, []), mujoco_scene.EMPTY)


class Bytes:
    """A catalogue of files that are just bytes, and a server for them: fetching needs nothing else."""

    def __init__(self, folder):
        self.folder = Path(folder)
        (self.folder / 'files' / 'sky').mkdir(parents=True)
        (self.folder / 'files' / 'tiles').mkdir(parents=True)
        self.files = {'sky/a.hdr': b'#?RADIANCE' + os.urandom(300), 'tiles/diff.jpg': os.urandom(900), 'tiles/nor.jpg': os.urandom(800),
                      'tiles/arm.jpg': os.urandom(700)}
        for name, data in self.files.items():
            (self.folder / 'files' / name).write_bytes(data)
        entry = lambda name: {'src': name, 'md5': hashlib.md5(self.files[name]).hexdigest(), 'size': len(self.files[name])}   # noqa: E731,S324
        self.catalog = self.folder / 'catalog.json'
        self.catalog.write_text(json.dumps({
            'host': 'https://assets.invalid/files/', 'props': {},
            'skies': {'a': {'name': 'A', 'file': entry('sky/a.hdr')}, 'gone': {'name': 'Gone', 'file': {'src': 'sky/gone.hdr', 'md5': 'a' * 32, 'size': 9}}},
            'surfaces': {'tiles': {'name': 'Tiles', 'tile': [1, 1], 'files': {r: entry(f'tiles/{r}.jpg') for r in ('diff', 'nor', 'arm')}}}}))


class Fetching(unittest.TestCase):
    def setUp(self):
        import sim_assets_fixture
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.made = Bytes(self.tmp.name + '/host')
        self.root = Path(self.tmp.name) / 'sim-assets'
        sim_assets.use_catalog(self.made.catalog)
        self.addCleanup(sim_assets.use_catalog, None)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.url = stack.enter_context(sim_assets_fixture.serve(self.made.folder))
        self.env = stack.enter_context(mock.patch.dict(os.environ, {sim_assets.URL_ENV: self.url}))
        self.online = stack.enter_context(mock.patch.object(sim_assets, 'ONLINE', True))

    def test_nothing_is_fetched_unless_the_app_itself_turned_fetching_on(self):
        self.assertFalse(sim_assets.__dict__['ONLINE'] is False)        # this test class turned it on …
        with mock.patch.object(sim_assets, 'ONLINE', False):            # … a Platform made by a test has it off
            with self.assertRaises(sim_assets.AssetError):
                sim_assets.fetch(self.root, 'skies', 'a')
            result = sim_assets.fetch_all(self.root, [('skies', 'a'), ('surfaces', 'tiles')])
        self.assertEqual((result['fetched'], len(result['missing'])), (0, 2))
        self.assertFalse(self.root.exists())
        with mock.patch.dict(os.environ, {sim_assets.OFF_ENV: '0'}):
            with self.assertRaises(sim_assets.AssetError):
                sim_assets.fetch(self.root, 'skies', 'a')
        source = (Path(sim_assets.__file__).parent / 'server.py').read_text(encoding='utf-8')
        self.assertIn('sim_assets.ONLINE=True', source)

    def test_an_asset_is_fetched_once_checked_and_kept_under_the_catalogues_names(self):
        self.assertFalse(sim_assets.is_fetched(self.root, 'surfaces', 'tiles'))
        got = sim_assets.fetch(self.root, 'surfaces', 'tiles')
        self.assertEqual(got, 900 + 800 + 700)
        folder = sim_assets.source_dir(self.root, 'surfaces', 'tiles')
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ['arm.jpg', 'diff.jpg', 'nor.jpg'])
        self.assertEqual((folder / 'diff.jpg').read_bytes(), self.made.files['tiles/diff.jpg'])
        self.assertTrue(sim_assets.is_fetched(self.root, 'surfaces', 'tiles'))
        self.assertEqual(sim_assets.fetch(self.root, 'surfaces', 'tiles'), 0)          # nothing is downloaded twice

    def test_a_file_that_is_not_what_the_catalogue_lists_is_not_kept(self):
        served = self.made.folder / 'files' / 'sky' / 'a.hdr'
        for wrong in (self.made.files['sky/a.hdr'][:-1] + b'!', self.made.files['sky/a.hdr'] + b'more', self.made.files['sky/a.hdr'][:50]):
            served.write_bytes(wrong)
            with self.assertRaises(sim_assets.AssetError):
                sim_assets.fetch(self.root, 'skies', 'a')
            folder = sim_assets.source_dir(self.root, 'skies', 'a')
            self.assertEqual([p.name for p in folder.iterdir()] if folder.exists() else [], [])
            self.assertFalse(sim_assets.is_fetched(self.root, 'skies', 'a'))

    def test_one_asset_the_server_does_not_have_does_not_stop_the_others(self):
        seen = []
        result = sim_assets.fetch_all(self.root, [('skies', 'gone'), ('surfaces', 'tiles'), ('skies', 'not in the catalogue')],
                                      progress=lambda index, total, kind, name: seen.append((index, total, kind, name)))
        self.assertEqual(result['fetched'], 1)
        self.assertEqual([(m['id'], '404' in m['error'] or '没有' in m['error']) for m in result['missing']], [('gone', True), ('not in the catalogue', True)])
        self.assertEqual(seen[1], (1, 3, 'surfaces', 'Tiles'))

    def test_a_computer_that_is_offline_gives_up_after_a_few_assets(self):
        with mock.patch.dict(os.environ, {sim_assets.URL_ENV: 'http://127.0.0.1:9/files/'}):        # nothing listens there
            started = time.monotonic()
            result = sim_assets.fetch_all(self.root, [('skies', 'a'), ('surfaces', 'tiles'), ('skies', 'gone'), ('skies', 'a2'), ('skies', 'a3')])
        self.assertEqual(result['fetched'], 0)
        self.assertEqual(len(result['missing']), 5)
        self.assertIn('没有再试', result['missing'][-1]['error'])
        self.assertLess(time.monotonic() - started, 20)

    def test_a_build_that_was_given_up_stops_fetching(self):
        result = sim_assets.fetch_all(self.root, [('skies', 'a'), ('surfaces', 'tiles')], stop=lambda: True)
        self.assertEqual((result['fetched'], self.root.exists() and any(self.root.rglob('*.jpg'))), (0, False))


@unittest.skipUnless(CAN_PREPARE, 'needs numpy and Pillow')
class Preparing(unittest.TestCase):
    def setUp(self):
        import sim_assets_fixture as fixture
        self.fixture = fixture
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.catalog = fixture.make(self.tmp.name + '/host')
        self.root = Path(self.tmp.name) / 'sim-assets'
        sim_assets.use_catalog(self.catalog)
        self.addCleanup(sim_assets.use_catalog, None)
        fixture.place(self.tmp.name + '/host', self.root)

    def test_an_asset_that_was_never_fetched_cannot_be_prepared(self):
        from brainos import sim_asset_prepare
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(sim_asset_prepare.PrepareError):
                sim_asset_prepare.prepare(empty, 'props', self.fixture.CRATE)
        with self.assertRaises(sim_asset_prepare.PrepareError):
            sim_asset_prepare.prepare(self.root, 'props', 'not in the catalogue')

    def test_a_model_becomes_meshes_that_stand_on_the_floor_centred_with_its_maps(self):
        import numpy as np
        from brainos import sim_asset_prepare
        folder, meta = sim_asset_prepare.prepare(self.root, 'props', self.fixture.CRATE)
        self.assertEqual(meta['size'], self.fixture.CRATE_SIZE)
        self.assertEqual([sorted(k for k in part if k in ('diff', 'nor', 'arm')) for part in meta['parts']], [['arm', 'diff', 'nor']])
        text = (folder / meta['parts'][0]['obj']).read_text()
        vertices = np.array([[float(v) for v in line.split()[1:]] for line in text.splitlines() if line.startswith('v ')])
        np.testing.assert_allclose(vertices.min(axis=0), [-0.3, -0.2, 0.0], atol=1e-5)     # glTF's y is up; here z is, and the node's offset is gone
        np.testing.assert_allclose(vertices.max(axis=0), [0.3, 0.2, 0.5], atol=1e-5)
        self.assertEqual(text.count('\nf '), 12)
        coords = np.array([[float(v) for v in line.split()[1:]] for line in text.splitlines() if line.startswith('vt ')])
        self.assertTrue(((coords >= 0) & (coords <= 1)).all())
        for part in meta['parts']:
            for role in ('diff', 'nor', 'arm'):
                self.assertTrue((folder / part[role]).read_bytes().startswith(b'\x89PNG'))
        self.assertEqual(len((folder / 'hull.f32').read_bytes()), 24 * 3 * 4)
        again, meta2 = sim_asset_prepare.prepare(self.root, 'props', self.fixture.CRATE)      # made once
        self.assertEqual((again, meta2['size']), (folder, meta['size']))

    def test_a_model_in_other_units_or_a_quarter_turn_off_is_brought_to_the_catalogues_size(self):
        from brainos import sim_asset_prepare
        entry = sim_assets.catalog()['props'][self.fixture.CRATE]
        with mock.patch.dict(entry, {'size': [4.0, 6.0, 5.0]}):         # ten times the file's size, length and width swapped
            _folder, meta = sim_asset_prepare.prepare(self.root, 'props', self.fixture.CRATE)
        self.assertEqual((meta['size'], meta['rescaled'], meta['turned']), ([4.0, 6.0, 5.0], 10.0, True))

    def test_a_model_that_points_outside_its_folder_is_refused(self):
        from brainos import sim_asset_prepare
        source = sim_assets.source_dir(self.root, 'props', self.fixture.CRATE)
        gltf = json.loads((source / f'{self.fixture.CRATE}.gltf').read_text())
        for uri in ('../../../../etc/hosts', '/etc/hosts', 'data:application/octet-stream;base64,AAAA', 'https://example.invalid/a.bin'):
            broken = {**gltf, 'buffers': [{**gltf['buffers'][0], 'uri': uri}]}
            path = source / 'broken.gltf'
            path.write_text(json.dumps(broken))
            with self.assertRaises(sim_asset_prepare.PrepareError, msg=uri):
                sim_asset_prepare.read_gltf(path)
        (source / 'broken.gltf').write_text(json.dumps({**gltf, 'accessors': [{**gltf['accessors'][0], 'count': 10 ** 9}] + gltf['accessors'][1:]}))
        with self.assertRaises(sim_asset_prepare.PrepareError):
            sim_asset_prepare.read_gltf(source / 'broken.gltf')

    def test_a_surface_becomes_three_png_maps_with_the_size_of_a_tile(self):
        from brainos import sim_asset_prepare
        folder, meta = sim_asset_prepare.prepare(self.root, 'surfaces', self.fixture.TILES)
        self.assertEqual(meta['tile'], [0.5, 0.5])
        self.assertEqual(sorted(p.name for p in folder.glob('*.png')), ['arm.png', 'diff.png', 'nor.png'])

    def test_a_sky_becomes_six_faces_and_says_where_its_sun_is(self):
        import numpy as np
        from PIL import Image
        from brainos import sim_asset_prepare
        folder, meta = sim_asset_prepare.prepare(self.root, 'skies', self.fixture.SKY)
        self.assertEqual(sorted(p.stem for p in folder.glob('*.png')), sorted(sim_asset_prepare.FACES))
        self.assertGreater(float(np.dot(meta['sun'], self.fixture.SUN)), 0.97)
        self.assertGreater(meta['sun_strength'], 0.9)                   # one pixel thousands of times brighter than the sky
        up, down = (np.asarray(Image.open(folder / f'{face}.png')).reshape(-1, 3).mean(axis=0) for face in ('up', 'down'))
        self.assertGreater(up[2], up[0] + 20)                           # the cube's upper face is the blue sky …
        self.assertLess(abs(float(down[2]) - float(down[0])), 12)       # … its lower face the grey ground

    def test_a_file_that_is_not_a_picture_fails_only_that_asset(self):
        from brainos import sim_asset_prepare
        (sim_assets.source_dir(self.root, 'skies', self.fixture.SKY) / 'sky.hdr').write_bytes(b'not a sky at all' * 40)
        with self.assertRaises(sim_asset_prepare.PrepareError):
            sim_asset_prepare.prepare(self.root, 'skies', self.fixture.SKY)
        self.assertFalse(sim_assets.is_ready(self.root, 'skies', self.fixture.SKY))
        self.assertTrue(sim_asset_prepare.prepare(self.root, 'surfaces', self.fixture.TILES))


@unittest.skipUnless(CAN_BUILD, 'needs numpy, Pillow and mujoco')
class Building(unittest.TestCase):
    def setUp(self):
        import mujoco_support as ms
        import sim_assets_fixture as fixture
        self.fixture, self.ms = fixture, ms
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        sim_assets.use_catalog(fixture.make(self.tmp.name + '/host'))
        self.addCleanup(sim_assets.use_catalog, None)
        self.root = Path(self.tmp.name) / 'sim-assets'
        from brainos import mujoco_model
        (Path(self.tmp.name) / 'robot.urdf').write_bytes(ms.dog_urdf())
        self.model_dir = Path(self.tmp.name) / 'model'
        mujoco_model.prepare(Path(self.tmp.name) / 'robot.urdf', 'urdf', self.model_dir)
        self.scene = mujoco_scene.validate(fixture.SCENE)

    def build(self, scene=None, assets=True):
        from brainos import mujoco_build
        return mujoco_build.build(self.model_dir, scene or self.scene, 'quadruped', None, self.root if assets else None)

    def test_a_scene_with_assets_builds_with_their_meshes_and_maps_and_nothing_is_replaced(self):
        import mujoco
        self.fixture.place(self.tmp.name + '/host', self.root)
        world = self.build()
        self.assertEqual(world.missing, [])
        self.assertEqual(world.summary()['assets_missing'], [])
        self.assertEqual(sorted(world.object_of_geom.values()), ['墙', '箱子', '薄板'])          # the lane line is not a thing in the way
        self.assertGreaterEqual(world.model.nmesh, 4)       # the crate, its hull, the sheet, the wall with its tiles
        self.assertGreaterEqual(world.model.ntex, 8)
        self.assertEqual(mujoco.mj_name2id(world.model, mujoco.mjtObj.mjOBJ_LIGHT, 'sun') >= 0, True)
        crate = mujoco.mj_name2id(world.model, mujoco.mjtObj.mjOBJ_GEOM, 'object/箱子')
        self.assertEqual((int(world.model.geom_group[crate]), int(world.model.geom_contype[crate])), (3, 2))    # the hull collides, unseen
        world.step(1.0)
        x, y, z = world.object_poses()['箱子']
        self.assertAlmostEqual(z, 0.25, delta=0.03)          # the movable crate rests on the floor, half its height up
        self.assertTrue(all(sim_assets.is_ready(self.root, kind, asset_id) for kind, asset_id in sim_assets.needed(self.scene)))

    def test_the_robot_is_stopped_by_a_prop_as_by_any_object(self):
        self.fixture.place(self.tmp.name + '/host', self.root)
        fixed = {**self.fixture.SCENE, 'props': [{'name': '箱子', 'asset': self.fixture.CRATE, 'pos': [0.9, 0.0]}]}
        world = self.build(mujoco_scene.validate(fixed))
        for _ in range(150):
            world.command_base(0.5, 0.0, 0.0, world.stand_height)
            world.step(0.02)
        self.assertEqual(world.touching(), ['箱子'])
        self.assertLess(world.base_pose()[0], 0.75)

    def test_assets_that_are_not_on_this_computer_are_drawn_as_stand_ins_and_listed(self):
        self.fixture.place(self.tmp.name + '/host', self.root, only=[self.fixture.TILES])
        world = self.build()
        self.assertEqual(sorted((m['kind'], m['id']) for m in world.missing),
                         [('props', self.fixture.CRATE), ('props', self.fixture.SHEET), ('skies', self.fixture.SKY)])
        self.assertEqual(sorted(world.object_of_geom.values()), ['墙', '箱子', '薄板'])          # a box of the model's size stands in
        world.step(0.5)
        none = self.build(assets=False)
        self.assertEqual(len(none.missing), 4)
        self.assertEqual(self.build(mujoco_scene.validate(mujoco_scene.EMPTY), assets=False).missing, [])

    def test_a_model_mujoco_cannot_compile_is_found_out_once_and_replaced_by_a_box(self):
        from brainos import mujoco_look
        self.fixture.place(self.tmp.name + '/host', self.root)
        with mock.patch.object(mujoco_look.Look, '_prop_geoms', side_effect=ValueError('mesh volume is too small')):
            with self.assertRaises(Exception):
                self.build()
        ready = json.loads((sim_assets.ready_dir(self.root, 'props', self.fixture.CRATE) / sim_assets.READY_FILE).read_text())
        self.assertEqual(ready['compiles'], False)
        world = self.build()                                 # the verdict is kept: this time the scene builds, with a box for it
        self.assertIn(('props', self.fixture.CRATE), [(m['kind'], m['id']) for m in world.missing])

    def test_both_renderers_draw_the_scene_and_the_camera_does_not_look_from_behind_the_wall(self):
        import mujoco
        from brainos import mujoco_render
        self.fixture.place(self.tmp.name + '/host', self.root)
        world = self.build()
        camera = mujoco.MjvCamera()
        camera.type = mujoco.mjtCamera.mjCAMERA_FREE
        camera.lookat[:] = [0.0, 0.0, 0.4]
        camera.azimuth, camera.elevation = 270.0, -10.0      # from the north, where the wall is, 3 m away
        self.assertLess(mujoco_render.clear_distance(world.model, world.data, camera, 8.0), 3.0)
        azimuth, _elevation, free = mujoco_render.aim(world.model, world.data, camera, 8.0)
        self.assertEqual((azimuth, free), (90.0, 8.0))       # from the south nothing is in the way
        kinds = [mujoco_render.CLASSIC] + ([mujoco_render.FILAMENT] if mujoco_render.available() else [])
        for kind in kinds:
            try:
                picture = mujoco_render.Picture(world.model, 120, 160, prefer=kind)
                rgb = picture.render(world.data, camera)
            except Exception as exc:                         # a computer without graphics: the scene is still valid
                self.skipTest(f'no off-screen graphics here: {exc}')
            self.assertEqual((picture.kind, rgb.shape), (kind, (120, 160, 3)))
            self.assertGreater(float(rgb.std()), 5.0, kind)  # not one flat colour

    def test_a_wall_of_the_floors_surface_keeps_its_own_tiling(self):
        import mujoco
        self.fixture.place(self.tmp.name + '/host', self.root)
        world = self.build()                                 # the fixture's floor and wall are both TILES (0.5 m), the floor 8 × 8 m
        model = world.model
        floor = int(model.geom_matid[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, 'floor')])
        self.assertEqual(model.mat_texrepeat[floor].tolist(), [16.0, 16.0])
        wall_body = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, 'object/墙')
        seen = [int(model.geom_matid[g]) for g in range(model.ngeom) if model.geom_bodyid[g] == wall_body and model.geom_group[g] == 2]
        self.assertEqual([model.mat_texrepeat[m].tolist() for m in seen], [[1.0, 1.0]])      # its mesh already counts in tiles
        self.assertNotIn(floor, seen)

    def test_a_low_kerb_of_an_older_scene_still_stops_the_robot_and_a_marking_of_a_new_one_does_not(self):
        kerb = {'name': '路沿', 'shape': 'box', 'size': [0.2, 3, 0.04], 'pos': [0.8, 0, 0.02]}
        old = self.build(mujoco_scene.validate({**mujoco_scene.EMPTY, 'objects': [kerb]}), assets=False)
        new = self.build(mujoco_scene.validate(scene(objects=[kerb])), assets=False)
        self.assertEqual((sorted(old.object_of_geom.values()), sorted(new.object_of_geom.values())), (['路沿'], []))

    def test_the_live_picture_comes_from_a_child_that_ends_with_its_input_and_a_child_that_cannot_draw_is_closed(self):
        import sys
        from brainos import mujoco_view, runtime_bridge
        self.fixture.place(self.tmp.name + '/host', self.root)
        view = Path(self.tmp.name) / 'view'
        view.mkdir()
        config = Path(self.tmp.name) / 'mujoco.json'
        config.write_text(json.dumps({'model_dir': str(self.model_dir), 'scene': self.scene, 'family': 'quadruped', 'assets_dir': str(self.root), 'view_dir': str(view)}))
        world = self.build()
        env = {**runtime_bridge.child_env(), sim_assets.CATALOG_ENV: str(Path(self.tmp.name) / 'host' / 'catalog.json')}
        with mock.patch.dict(os.environ, env):
            try:
                painter = mujoco_view.Painter(config)
            except mujoco_view.PainterError as exc:
                self.skipTest(f'no off-screen graphics here: {exc}')
            child = painter._child
            painter.paint(world.data.qpos, world.base_pose())
            self.assertIn(painter.renderer, ('filament', 'classic'))
            self.assertTrue((view / 'frame.png').read_bytes().startswith(b'\x89PNG'))
            if sys.platform == 'darwin':                     # it has no window: no Dock icon for it (brainos/background_process.py)
                import subprocess
                kind = subprocess.run(['lsappinfo', 'info', '-only', 'ApplicationType', str(child.pid)], capture_output=True, text=True).stdout
                self.assertNotIn('Foreground', kind)
            painter.close()
            self.assertIsNotNone(child.poll())               # it ended with its input: nothing is left behind
            with self.assertRaises(mujoco_view.PainterError):
                painter.paint(world.data.qpos, world.base_pose())
        for answer in ('{"ok": false, "error": "no graphics"}', '1', 'not json'):
            script = f"import sys,time; print('@nx ' + {answer!r}, flush=True); time.sleep(60)"
            with mock.patch.object(mujoco_view, 'command', lambda _path: [sys.executable, '-c', script]):
                started = []
                real = mujoco_view.subprocess.Popen
                with mock.patch.object(mujoco_view.subprocess, 'Popen', lambda *a, **k: started.append(real(*a, **k)) or started[-1]):
                    with self.assertRaises(mujoco_view.PainterError):
                        mujoco_view.Painter(config)
                self.assertIsNotNone(started[0].poll(), answer)          # closed, not left running beside the robot

    def test_the_checking_tool_converts_builds_draws_and_says_which_renderer_drew(self):
        import subprocess
        from brainos import mujoco_sim, runtime_bridge
        self.fixture.place(self.tmp.name + '/host', self.root)
        out = Path(self.tmp.name) / 'out'
        out.mkdir()
        (out / 'check.json').write_text(json.dumps({'model_dir': str(self.model_dir), 'scene': self.scene, 'family': 'quadruped', 'assets_dir': str(self.root)}))
        env = {**runtime_bridge.child_env(), sim_assets.CATALOG_ENV: str(Path(self.tmp.name) / 'host' / 'catalog.json')}
        done = subprocess.run(mujoco_sim.tool_command(['check', str(out / 'check.json'), str(out)]), env=env, capture_output=True, timeout=300, cwd=str(out))
        result = json.loads(done.stdout.decode().strip().splitlines()[-1])
        self.assertEqual((result['ok'], result['summary']['assets_missing']), (True, []), result)
        if result['preview']:
            self.assertIn(result['renderer'], ('filament', 'classic'))
            self.assertTrue((out / 'preview.png').read_bytes().startswith(b'\x89PNG'))
            if mujoco_render_available():
                self.assertEqual(result['renderer'], 'filament', result)


@unittest.skipUnless(CAN_BUILD, 'needs numpy, Pillow and mujoco')
class TheWholeBuild(unittest.TestCase):
    """A skill's environment, written by the (scripted) engineering agent with assets of the catalogue: fetched from the
    (loopback) server, converted, built, saved — and the robot of the task starts in it."""

    def setUp(self):
        import sim_assets_fixture as fixture
        import test_task_sim
        from brainos import agent_runtime
        from codex_standin import CodexStandIn
        from test_mujoco_sim import REAL_AVAILABLE, SceneModel
        from test_product import Server
        self.fixture, self.skill_of = fixture, test_task_sim.skill_of
        self.case = test_task_sim.Case('setUp')
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.app, self.sim = self.case.app, self.case.sim
        self.host = self.case.tmp.name + '/host'
        catalog = fixture.make(self.host)
        sim_assets.use_catalog(catalog)
        self.addCleanup(sim_assets.use_catalog, None)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.url = stack.enter_context(fixture.serve(self.host))
        stack.enter_context(mock.patch.dict(os.environ, {sim_assets.URL_ENV: self.url, sim_assets.CATALOG_ENV: str(catalog)}))
        if not agent_runtime.binary_path():
            stack.enter_context(mock.patch.object(agent_runtime, 'AgentProcess', CodexStandIn))
            stack.enter_context(mock.patch.object(agent_runtime, 'available', lambda: {**REAL_AVAILABLE(), 'available': True}))
        SceneModel.requests = []
        self.model = SceneModel
        self.server = Server(SceneModel)
        self.addCleanup(self.server.close)
        self.task = self.case.task(steps=(('goto_place', {'place': '门口'}),))
        agent_model = self.app.engineering.model_add({'project_id': self.task['id'], 'name': 'Fixture', 'model': 'fixture-agent',
                                                      'base_url': self.server.url + '/v1', 'api_key': 'fixture-' + 'k' * 20})
        self.ask = {'project_id': self.task['id'], 'skill_id': 'goto_place', 'mode': 'agent', 'model_id': agent_model['id'], 'data_authorized': True}

    def built(self, written):
        from test_mujoco_sim import writes
        self.model.command = writes(written)
        self.sim.build(self.ask)
        row = self.case.built(self.task, 'goto_place')
        self.assertIsNone(row['build'], row)
        return row['environment']

    def test_the_agent_is_given_the_catalogue_and_half_an_hour_and_what_it_names_is_fetched_and_used(self):
        from brainos import mujoco_sim
        with mock.patch.object(sim_assets, 'ONLINE', True):
            saved = self.built({**self.fixture.SCENE, 'props': self.fixture.SCENE['props'] + [{'name': '叉车', 'asset': 'forklift_9000', 'pos': [3, 3]}]})
        self.assertEqual((saved['source'], saved['places']), ('agent', ['门口']))
        self.assertEqual([note for note in saved['notes'] if '代替' in note], [])            # nothing was drawn as a stand-in
        self.assertTrue(any('forklift_9000' in note for note in saved['notes']), saved['notes'])     # what the catalogue lacks is said
        self.assertTrue(any('模型 Test Crate' in line for line in saved['lines']), saved['lines'])
        root = self.app.mujoco.assets_dir
        self.assertTrue(all(sim_assets.is_ready(root, kind, asset_id) for kind, asset_id in sim_assets.needed(mujoco_scene.validate(self.fixture.SCENE))))
        record = self.sim._record(self.task['id'])['envs']['goto_place']['saved']
        self.assertEqual((record['scene']['schema'], [p['asset'] for p in record['scene']['props']]), (V2, [self.fixture.CRATE, self.fixture.SHEET]))
        session = self.app.store.get('agent_sessions', record['session_id'])
        self.assertEqual((session['max_minutes'], session['max_tokens']), (30, mujoco_sim.AGENT_TOKENS))
        self.assertIn('看起来像一个真实的地方', session['objective'])
        work = Path(self.app.store.root) / 'engineering' / session['id'] / 'workspace'
        tables = {kind: (work / 'ASSETS' / f'{kind}.tsv').read_text(encoding='utf-8').splitlines() for kind in sim_assets.KINDS}
        self.assertEqual({kind: len(rows) for kind, rows in tables.items()}, {'props': 2, 'surfaces': 1, 'skies': 1})
        self.assertTrue(tables['props'][0].startswith(self.fixture.CRATE + '\t0.6x0.4x0.5\t'))
        seen = json.loads((work / 'seen.json').read_text())
        self.assertEqual((seen['format']['schema'], seen['example']['schema']), (V2, V2))
        if saved['preview']:
            self.assertTrue(self.sim.preview(saved['scene_id']).startswith(b'\x89PNG'))
        entered = self.sim.enter({'project_id': self.task['id'], 'skill_id': 'goto_place'})
        self.addCleanup(self.app.sims.stop_process, entered['robot']['id'])
        self.case.connected(self.task, 'goto_place')
        config = json.loads((self.app.sims.root / entered['robot']['id'] / 'mujoco.json').read_text())
        self.assertEqual((config['assets_dir'], config['scene']['sky']), (str(root), self.fixture.SKY))

    def test_without_the_network_the_environment_is_still_built_and_the_page_says_what_was_replaced(self):
        saved = self.built(self.fixture.SCENE)            # a Platform made by a test never fetches
        self.assertEqual(saved['source'], 'agent')
        replaced = [note for note in saved['notes'] if '代替' in note]
        self.assertEqual(len(replaced), 1, saved['notes'])
        self.assertIn('有 4 个素材没有用上', replaced[0])
        self.assertIn('重新构建', replaced[0])
        self.assertFalse((self.app.mujoco.assets_dir / 'src').exists())

    def test_an_empty_field_is_under_a_real_sky_only_when_assets_can_be_fetched(self):
        self.assertEqual(self.app.mujoco.empty_scene(), mujoco_scene.EMPTY)
        with mock.patch.object(sim_assets, 'ONLINE', True), mock.patch.object(mujoco_scene, 'DRESSED_EMPTY', {
                **mujoco_scene.DRESSED_EMPTY, 'sky': self.fixture.SKY, 'floor': {'size': [5.0, 5.0], 'surface': self.fixture.TILES}}):
            dressed = self.app.mujoco.empty_scene()
            self.assertEqual((dressed['schema'], dressed['sky'], dressed['floor']['surface']), (V2, self.fixture.SKY, self.fixture.TILES))
            seen = []
            self.app.mujoco.fetch_assets('scene-x', dressed, lambda scene_id, **changes: seen.append((scene_id, changes)))
        self.assertEqual([(scene_id, changes['status']) for scene_id, changes in seen], [('scene-x', 'fetching'), ('scene-x', 'fetching')])
        self.assertIn('1 / 2', seen[0][1]['progress'])
        self.assertTrue(sim_assets.is_fetched(self.app.mujoco.assets_dir, 'skies', self.fixture.SKY))


def mujoco_render_available():
    from brainos import mujoco_render
    return mujoco_render.available() and os.environ.get(mujoco_render.RENDERER_ENV) != mujoco_render.CLASSIC


if __name__ == '__main__':
    unittest.main()

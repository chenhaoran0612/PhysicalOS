"""Issue #98: brands and models are unified: stored, compared and shown by their full names, never a short spelling.

The owner's words: 「所有的品牌型号，要做统一化处理，不要用简写，不要出现zs 这样的简写，都展示全名」. The one table is
``neuxmind_spec.product_names``; the pages have the same list with pictures in ``web/robot_catalog.js``.
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from brainos import model_library, product_display, robot_model, sim_profiles
from brainos.service import Platform
from neuxmind_spec import product_names

ROOT = Path(__file__).resolve().parents[1]
FULL = {'vendor': '智身科技', 'model': '钢镚 L2-U'}
DUMP = ("const fs=require('fs'),vm=require('vm');const c={};vm.createContext(c);"
        "vm.runInContext(fs.readFileSync(process.argv[1],'utf8')+';globalThis.out=ROBOT_CATALOG;',c);"
        "process.stdout.write(JSON.stringify(c.out.map(b=>[b.vendor,b.aliases,b.models.map(m=>[m.model,m.aliases])])))")


class Table(unittest.TestCase):
    def test_short_and_foreign_spellings_are_the_full_names(self):
        for vendor, model in (('zs', 'L2U'), ('ZS', 'l2-u'), ('zsibot', 'L2 Ultra'), ('智身', '钢镚L2U'), ('智身科技', '钢镚 L2-U')):
            self.assertEqual(product_names.canonical(vendor, model), ('智身科技', '钢镚 L2-U'), (vendor, model))
        self.assertEqual(product_names.canonical('unitree robotics', 'go2'), ('宇树科技', 'Go2'))
        self.assertEqual(product_names.canonical('xingji', 'CS-DOG1'), ('星玑科技', 'CS1'))
        self.assertEqual(product_names.canonical('Deep Robotics', 'lite3'), ('云深处科技', '绝影 Lite3'))

    def test_what_is_not_listed_stays_as_written(self):
        self.assertEqual(product_names.canonical('Acme Robotics', 'Go-7'), ('Acme Robotics', 'Go-7'))
        self.assertEqual(product_names.canonical('zs', 'Prototype 9'), ('智身科技', 'Prototype 9'))
        self.assertEqual(product_names.canonical('', ''), ('', ''))

    def test_no_spelling_stands_for_two_brands_or_two_models_of_a_brand(self):
        brands = {}
        for brand, aliases, models in product_names.BRANDS:
            for name in (brand, *aliases):
                self.assertEqual(brands.setdefault(product_names.fold(name), brand), brand, name)
            seen = {}
            for model, others in models:
                for name in (model, *others):
                    self.assertEqual(seen.setdefault(product_names.fold(name), model), model, (brand, name))

    def test_every_full_name_is_its_own_full_name(self):
        for brand, _aliases, models in product_names.BRANDS:
            for model, _others in models:
                self.assertEqual(product_names.canonical(brand, model), (brand, model))

    def test_the_spellings_to_match_stored_rows_by(self):
        self.assertEqual(product_names.spellings('ZS')[:3], ['智身科技', '智身', 'zs'])
        self.assertEqual(product_names.spellings('Acme Robotics'), ['acme robotics'])
        self.assertEqual(product_names.model_spellings('zs', 'L2 Ultra'), ['钢镚 l2-u', 'l2u', 'l2 ultra', 'l2w ultra'])
        self.assertEqual(product_names.model_spellings('zs', 'Prototype 9'), ['prototype 9'])

    def test_the_tables_this_app_had_before_are_covered(self):
        for vendor, aliases in sim_profiles.VENDOR_ALIASES.items():
            for name in (vendor, *aliases):
                self.assertEqual(product_names.brand(name), vendor, name)
        for (vendor, model), aliases in sim_profiles.MODEL_ALIASES.items():
            for name in (model, *aliases):
                self.assertEqual(product_names.canonical(vendor, name), (vendor, model), name)
        self.assertEqual(sim_profiles.canonical('zs', 'L2U'), ('智身科技', '钢镚 L2-U'))
        self.assertEqual(sim_profiles.aliases()['vendors']['zs'], '智身科技')
        self.assertEqual(sim_profiles.aliases()['models']['智身科技']['l2u'], '钢镚 L2-U')

    @unittest.skipUnless(shutil.which('node'), 'node is needed to read web/robot_catalog.js')
    def test_the_list_of_the_pages_and_this_table_are_the_same(self):
        done = subprocess.run(['node', '-e', DUMP, str(ROOT / 'web' / 'robot_catalog.js')], capture_output=True, timeout=60, check=True)
        page = [(vendor, tuple(aliases), tuple((model, tuple(others)) for model, others in models))
                for vendor, aliases, models in json.loads(done.stdout.decode('utf-8'))]
        self.assertEqual(page, list(product_names.BRANDS),
                         'web/robot_catalog.js (ROBOT_CATALOG) and spec/neuxmind_spec/product_names.py (BRANDS) must list the same '
                         'brands, models and other spellings in the same order: change both')


class Stored(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name + '/platform'
        self.app = Platform(self.root)

    def tearDown(self):
        self.app.close()

    def test_what_a_device_reports_and_what_a_person_types_is_kept_by_the_full_names(self):
        self.assertEqual(robot_model.reported({'vendor': 'zs', 'model': 'L2U'}), FULL)
        self.assertEqual(robot_model.typed({'vendor': ' ZSIBOT ', 'model': 'l2 ultra'}), FULL)
        self.assertEqual(robot_model.reported({'vendor': 'Acme', 'model': 'X1'}), {'vendor': 'Acme', 'model': 'X1'})
        self.assertIsNone(robot_model.reported({'vendor': 'unknown', 'model': 'unknown'}))

    def test_a_robot_saved_under_a_short_spelling_gets_the_full_names_when_the_workspace_opens(self):
        robot = self.app.add_robot({'name': '狗', 'family': 'quadruped', 'project_id': self.app.add_project({'name': 'T', 'objective': 'o'})['id'],
                                    'endpoint': '', 'vendor': 'Acme', 'model': 'X1'})
        old = {'vendor': 'zs', 'model': 'L2U', 'source': 'device', 'updated_at': '2026-11-20T00:00:00+00:00'}
        self.app.robot_models._keep('robots', {**self.app.store.get('robots', robot['id']), 'product': old})
        self.app.close()
        self.app = Platform(self.root)
        saved = self.app.store.get('robots', robot['id'])['product']
        self.assertEqual(saved, {**old, **FULL})
        self.assertEqual(self.app.robot_models.full_names(), [])          # nothing left to do: it can run at every opening

    def test_an_application_keeps_what_its_digest_covers_and_is_still_of_the_same_brand_and_model(self):
        self.assertEqual(robot_model.key({'vendor': 'zs', 'model': 'L2U'}), robot_model.key(FULL))
        self.assertEqual(model_library.product_key({'vendor': 'zs', 'model': 'L2U'}), model_library.product_key(FULL))
        self.assertNotEqual(model_library.product_key({'vendor': 'zs', 'model': 'L2-W'}), model_library.product_key(FULL))
        self.assertEqual(model_library.product_key(None), '')

    def test_a_robots_materials_are_asked_for_by_the_full_names(self):
        asked = []

        class Library:
            def list(self, query):
                asked.append(query)
                rows = [{'id': 'm1', 'kind': 'document', 'vendor': 'zs', 'model': 'L2U'},
                        {'id': 'm2', 'kind': 'document', 'vendor': '智身科技', 'model': '钢镚 L2-U'},
                        {'id': 'm3', 'kind': 'document', 'vendor': '智身科技', 'model': '钢镚 L2-W'}]
                return {'materials': rows if 'vendor' in query else []}

        robot = {'id': 'robot-1', 'product': {'vendor': 'zs', 'model': 'L2U'}}
        rows = model_library.listing(Library(), robot)
        self.assertEqual({k: asked[0][k] for k in ('vendor', 'model')}, FULL)
        self.assertEqual([m['id'] for m in rows['materials']], ['m1', 'm2'])


class Shown(unittest.TestCase):
    def test_every_brand_and_model_in_an_answer_is_named_in_full(self):
        answer = {'robots': [{'id': 'r1', 'product': {'vendor': 'zs', 'model': 'L2U', 'source': 'device'},
                              'manifest': {'vendor': 'zs', 'model': 'L2U', 'family': 'quadruped'}}],
                  'applications': [{'id': 'a1', 'digest': 'd', 'product': {'vendor': 'zs', 'model': 'L2U'}}],
                  'rows': [[{'vendor': 'unitree', 'model': 'go2'}]], 'note': 'zs'}
        shown = product_display.shown(answer)
        self.assertEqual(shown['robots'][0]['product'], {**FULL, 'source': 'device'})
        self.assertEqual(shown['robots'][0]['manifest'], {**FULL, 'family': 'quadruped'})
        self.assertEqual(shown['applications'][0], {'id': 'a1', 'digest': 'd', 'product': FULL})
        self.assertEqual(shown['rows'], [[{'vendor': '宇树科技', 'model': 'Go2'}]])
        self.assertNotIn('"zs"', json.dumps({k: v for k, v in shown.items() if k != 'note'}, ensure_ascii=False))
        self.assertEqual(shown['note'], 'zs')                              # free text is not a brand field

    def test_what_is_given_in_is_not_changed(self):
        answer = {'robots': [{'product': {'vendor': 'zs', 'model': 'L2U'}}]}
        before = json.dumps(answer)
        product_display.shown(answer)
        self.assertEqual(json.dumps(answer), before)

    def test_an_answer_without_a_short_spelling_is_the_same_object(self):
        answer = {'robots': [{'product': dict(FULL)}, {'product': {'vendor': 'Acme', 'model': 'X1'}}],
                  'devices': [{'vendor': '0x10de', 'class': '0x0300'}], 'n': 3, 'none': None, 'model': 'gpt', 'vendor': 7}
        self.assertIs(product_display.shown(answer), answer)
        for value in (None, 3, 'zs', [], {}):
            self.assertIs(product_display.shown(value), value)

    def test_a_computer_as_a_hardware_scan_read_it_is_not_a_robots_brand_and_model(self):
        from brainos import product_display
        scan = {'system': {'vendor': 'UR', 'model': 'Box-1'}, 'robot': {'product': {'vendor': 'UR', 'model': 'ur5e'}},
                'boards': [{'system': {'vendor': 'zs', 'model': 'L2U'}}]}
        shown = product_display.shown(scan)
        self.assertEqual(shown['system'], {'vendor': 'UR', 'model': 'Box-1'})
        self.assertEqual(shown['boards'][0]['system'], {'vendor': 'zs', 'model': 'L2U'})
        self.assertEqual(shown['robot']['product'], {'vendor': 'Universal Robots', 'model': 'UR5e'})

    def test_the_large_tables_of_numbers_are_left_alone(self):
        self.assertTrue(product_display.skipped('/api/duck/training?robot_id=r1'))
        self.assertTrue(product_display.skipped('/api/model-hub/rounds/history/training'))
        self.assertFalse(product_display.skipped('/api/state'))
        self.assertFalse(product_display.skipped('/api/library/overview'))
        self.assertFalse(product_display.skipped(''))


if __name__ == '__main__':
    unittest.main()

"""Issue #106: the group show as data, and the rehearsal sheet written from it."""
import copy
import unittest

from brainos import duck_group_score as scores
from brainos import duck_group_sheet as sheet
from brainos import wonderduck_kit


class Building(unittest.TestCase):
    def test_every_size_from_six_to_ten_is_a_show_of_five_to_ten_minutes(self):
        for count in range(scores.MIN_ROBOTS, scores.MAX_ROBOTS + 1):
            for solo in scores.SOLOS:
                with self.subTest(count=count, solo=solo):
                    score = scores.build(count, solo)
                    self.assertEqual((score['robot_count'], len(score['positions'])), (count, count))
                    self.assertTrue(300 <= score['duration_s'] <= 600, score['duration_s'])
                    self.assertEqual(len(scores.validate(score)), count)

    def test_other_sizes_and_solos_are_refused(self):
        for count in (5, 11, True, '10', None):
            with self.subTest(count=count), self.assertRaises(ValueError):
                scores.build(count)
        with self.assertRaises(ValueError):
            scores.build(10, 'recharge')

    def test_the_silent_duck_moves_only_after_everybody_else_sat_down(self):
        score = scores.build(10)
        silent = score['roles']['silent']
        first = min(cue['at_s'] for cue in score['cues'] if cue['robot'] == silent)
        before = [cue for cue in score['cues'] if cue['robot'] != silent and cue['at_s'] < first]
        self.assertEqual({cue['action'] for cue in before if cue['at_s'] + scores.seconds(cue['action']) > first - 3}, set())
        self.assertEqual(max(before, key=lambda cue: cue['at_s'])['action'], 'rest')
        self.assertEqual(score['sections'][-1]['id'], 'last_beat')
        self.assertEqual([cue['action'] for cue in score['cues'] if cue['robot'] == silent],
                         ['get_up', 'walk_forward', 'bow_roll', 'look_around', 'ground_pick', 'rest'])
        salute = [cue for cue in score['cues'] if cue['robot'] != silent and cue['at_s'] > first]
        self.assertEqual({cue['action'] for cue in salute}, {'get_up', 'ground_pick', 'rest'})
        self.assertEqual(len(salute), 3 * 9)

    def test_the_trained_version_uses_every_trained_skill_and_the_basic_one_uses_none(self):
        for count in range(scores.MIN_ROBOTS, scores.MAX_ROBOTS + 1):
            trained = scores.build(count, 'trained')
            self.assertEqual({a for a in scores.actions_used(trained) if a in scores.TRAINED}, set(scores.TRAINED))
            self.assertEqual([a for a in scores.actions_used(scores.build(count, 'basic')) if a in scores.TRAINED], [])
        self.assertEqual(set(scores.BASIC), set(scores.TRAINED))
        self.assertEqual({step for steps in scores.BASIC.values() for step in steps} & set(scores.TRAINED), set())

    def test_every_duck_but_the_silent_one_dances_in_every_section_before_the_last(self):
        score = scores.build(9)
        silent = score['roles']['silent']
        for section in score['sections'][:-1]:
            dancers = {cue['robot'] for cue in score['cues'] if cue['section'] == section['id']}
            self.assertNotIn(silent, dancers, section['id'])
        self.assertEqual({cue['robot'] for cue in score['cues'] if cue['section'] in ('opening', 'pass', 'flat')},
                         set(range(9)) - {silent})

    def test_every_action_is_a_skill_the_wonderduck_has(self):
        known = {show['id'] for show in wonderduck_kit.SHOWS + wonderduck_kit.ACTIONS}
        self.assertLessEqual(set(scores.ACTIONS), known)
        self.assertEqual(scores.skill_of('get_up'), wonderduck_kit.SKILL_PREFIX + 'get_up')

    def test_the_times_are_the_ones_the_real_ducks_management_layer_allows(self):
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
        from neuxmind_runtime.adapters import wonderduck
        for action in scores.ACTIONS:
            self.assertEqual(scores.seconds(action), wonderduck.EXPECTED_S[action], action)
        self.assertLess(scores.MAX_IDLE_STANDING_S, wonderduck.Timing().idle_rest_s)

    def test_numbers_rise_from_stage_left_to_stage_right_and_nobody_shares_a_spot(self):
        for count in (6, 9, 10):
            score = scores.build(count)
            wings = score['roles']['left'] + score['roles']['right']
            xs = [score['positions'][robot][0] for robot in wings]
            self.assertEqual(xs, sorted(xs))
            spots = [tuple(spot) for spot in score['positions']]
            self.assertEqual(len(set(spots)), count)
            for a in range(count):
                for b in range(a + 1, count):
                    gap = ((spots[a][0] - spots[b][0]) ** 2 + (spots[a][1] - spots[b][1]) ** 2) ** 0.5
                    self.assertGreaterEqual(gap, 0.55, (a, b))


class Validating(unittest.TestCase):
    def setUp(self):
        self.score = scores.build(8)

    def broken(self, change):
        score = copy.deepcopy(self.score)
        change(score)
        with self.assertRaises(ValueError) as refused:
            scores.validate(score)
        return str(refused.exception)

    def cue(self, score, robot, action, nth=0):
        return [cue for cue in score['cues'] if cue['robot'] == robot and cue['action'] == action][nth]

    def test_an_action_before_the_last_one_ended(self):
        def change(score):
            first = self.cue(score, 2, 'get_up')
            self.cue(score, 2, 'look_around')['at_s'] = first['at_s'] + 1
            score['cues'].sort(key=lambda cue: (cue['at_s'], cue['robot']))
        self.assertIn('还没做完', self.broken(change))

    def test_an_action_from_the_wrong_posture(self):
        def change(score):
            self.cue(score, 2, 'get_up')['action'] = 'look_around'
        self.assertIn('要先站着', self.broken(change))

    def test_standing_idle_longer_than_the_management_layer_lets_it(self):
        def change(score):
            for cue in score['cues']:
                if cue['robot'] == 1 and cue['action'] != 'get_up':
                    cue['at_s'] += 20
            score['duration_s'] += 20
            score['cues'].sort(key=lambda cue: (cue['at_s'], cue['robot']))
        self.assertIn('站着空等', self.broken(change))

    def test_a_duck_left_standing_at_the_end(self):
        def change(score):
            score['cues'].remove(self.cue(score, 1, 'rest'))
        self.assertIn('还没坐好', self.broken(change))

    def test_a_duck_nobody_calls_an_unknown_action_and_a_duck_that_is_not_there(self):
        self.assertIn('没有任何口令', self.broken(lambda s: s.update(cues=[c for c in s['cues'] if c['robot'] != 3])))
        self.assertIn('没有「fly」', self.broken(lambda s: self.cue(s, 2, 'look_around').update(action='fly')))
        self.assertIn('不在场', self.broken(lambda s: s['cues'][0].update(robot=8)))

    def test_cues_out_of_order_duplicate_ids_and_a_wrong_length(self):
        self.assertIn('排好', self.broken(lambda s: s['cues'].reverse()))
        self.assertIn('自己的编号', self.broken(lambda s: s['cues'][1].update(id=s['cues'][0]['id'])))
        self.assertIn('5 到 10 分钟', self.broken(lambda s: s.update(duration_s=900)))
        self.assertIn('不是一份', self.broken(lambda s: s.update(schema='x')))

    def test_too_long_on_its_feet(self):
        def change(score):
            rest = self.cue(score, 0, 'rest', 1)
            at = rest['at_s']
            extra = []
            for number in range(5):
                extra.append({'id': f'x{number}', 'at_s': at, 'robot': 0, 'action': 'look_around', 'section': 'battle'})
                at += 10
            cut = rest['at_s']
            shift = at - cut
            for cue in score['cues']:
                if cue['at_s'] >= cut:
                    cue['at_s'] += shift
            score['cues'].extend(extra)
            score['duration_s'] += shift
            score['cues'].sort(key=lambda cue: (cue['at_s'], cue['robot']))
        self.assertIn('连续站了', self.broken(change))


class Sheet(unittest.TestCase):
    def test_the_sheet_names_every_duck_section_and_call(self):
        score = scores.build(scores.DEFAULT_ROBOTS)
        text = sheet.markdown(score)
        self.assertIn('《最后一拍》｜9 只 WonderDuck', text)
        for robot in range(scores.DEFAULT_ROBOTS):
            self.assertIn(f'| {scores.label(robot)} |', text)
        for section in score['sections']:
            self.assertIn(section['title'], text)
            self.assertIn(section['call'], text)
        self.assertIn('0:02 左翼（03 04 05 06） 起身'.replace('） ', '）'), text.replace('） ', '）'))
        self.assertIn('`wonderduck.bow_roll`', text)
        self.assertIn('`wonderduck.flash_step`', text)
        self.assertIn('实到 ____ / 9', text)

    def test_groups_are_called_by_their_stage_names(self):
        score = scores.build(9)
        who = score['roles']
        self.assertTrue(sheet.who_is_called(score, who['left']).startswith('左翼'))
        self.assertTrue(sheet.who_is_called(score, who['right']).startswith('右翼'))
        self.assertTrue(sheet.who_is_called(score, who['left'] + who['right']).startswith('两翼'))
        self.assertEqual(sheet.who_is_called(score, who['left'] + who['right'] + [0]), '除 02 外全体')
        self.assertEqual(sheet.who_is_called(score, [0]), '01')

    def test_the_basic_sheet_says_it_uses_only_shipped_actions(self):
        text = sheet.markdown(scores.build(6, 'basic'))
        self.assertIn('这一版只用出厂动作', text)
        self.assertNotIn('flash_step', text)


class CommandLine(unittest.TestCase):
    def setUp(self):
        import importlib.util
        from pathlib import Path
        self.root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location('duck_group_show_cli', self.root / 'scripts' / 'duck_group_show.py')
        self.cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.cli)

    def test_the_sheet_in_the_docs_is_the_one_the_score_gives(self):
        kept = (self.root / 'docs' / 'WONDERDUCK_SHOW.md').read_text(encoding='utf-8')
        self.assertEqual(kept, sheet.markdown(scores.build(scores.DEFAULT_ROBOTS)), 'run: python scripts/duck_group_show.py sheet --out docs/WONDERDUCK_SHOW.md')

    def test_sheet_writes_the_file_and_refuses_a_wrong_size(self):
        import contextlib
        import io
        import tempfile
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.cli.main(['sheet', '--count', '7', '--solo', 'basic', '--out', folder + '/s.md']), 0)
            with open(folder + '/s.md', encoding='utf-8') as written:
                self.assertIn('7 只 WonderDuck', written.read())
        with self.assertRaises(SystemExit) as refused:
            self.cli.main(['sheet', '--count', '3'])
        self.assertIn('6 到 10 台', str(refused.exception))

    def ducks(self, real, simulated, offline=0):
        made = [{'id': f'r{n}', 'name': f'真 {n}', 'simulated': False, 'connected': True} for n in range(real)]
        made += [{'id': f's{n}', 'name': f'仿 {n}', 'simulated': True, 'connected': True} for n in range(simulated)]
        made += [{'id': f'o{n}', 'name': f'断 {n}', 'simulated': False, 'connected': False} for n in range(offline)]
        return {'ducks': made}

    def args(self, **given):
        from types import SimpleNamespace
        return SimpleNamespace(**{'robots': None, 'count': None, 'sim_only': False, **given})

    def test_the_ducks_of_a_show_are_the_connected_ones_in_order(self):
        picked = self.cli.chosen(self.ducks(2, 9, offline=3), self.args())
        self.assertEqual([duck['id'] for duck in picked], ['r0', 'r1'] + [f's{n}' for n in range(scores.DEFAULT_ROBOTS - 2)])
        picked = self.cli.chosen(self.ducks(2, 9), self.args(sim_only=True, count=6))
        self.assertEqual([duck['id'] for duck in picked], [f's{n}' for n in range(6)])
        picked = self.cli.chosen(self.ducks(1, 6), self.args(robots='s3, r0,s1,s2,s4,s5'))
        self.assertEqual([duck['id'] for duck in picked], ['s3', 'r0', 's1', 's2', 's4', 's5'])

    def test_too_few_ducks_or_an_unknown_one_ends_before_anything_starts(self):
        for plan, args in ((self.ducks(1, 3), self.args()), (self.ducks(3, 6), self.args(count=10)),
                           (self.ducks(8, 0), self.args(sim_only=True)), (self.ducks(1, 6), self.args(robots='s1,nobody'))):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.cli.chosen(plan, args)


if __name__ == '__main__':
    unittest.main()

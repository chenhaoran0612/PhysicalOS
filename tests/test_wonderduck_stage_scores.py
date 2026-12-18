"""Structural and narrative checks for the three full-length stage scores."""
import json
import math
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from wonderduck_stage.scores import ACTION_DURATIONS, build_score, validate_score


class StageScores(unittest.TestCase):
    def test_nine_duck_a_is_centered_and_retains_eight_then_one_story(self):
        for prepare_heading in (False, True):
            for gap in (0, 0.6, 2):
                with self.subTest(prepare_heading=prepare_heading, gap=gap):
                    score = build_score('A', robot_count=9, gap=gap, prepare_heading=prepare_heading)
                    self.assertEqual(score['robot_count'], 9)
                    self.assertEqual(len(score['positions']), 9)
                    self.assertAlmostEqual(sum(p[0] for p in score['positions']), 0.)
                    self.assertEqual(score['roles']['lead'], 0)
                    self.assertEqual(score['roles']['silent_protagonist'], 1)
                    self.assertEqual(score['roles']['chorus'], list(range(2, 9)))
                    self.assertEqual({c['robot'] for c in score['cues']}, set(range(9)))
                    self.assertTrue(300 <= score['duration_s'] <= 600)
                    silent = [c for c in score['cues'] if c['robot'] == 1]
                    moving = [c for c in score['cues'] if c['robot'] != 1]
                    self.assertEqual(silent[0]['action'], 'rise')
                    self.assertGreater(silent[0]['at_s'], 0.85 * score['duration_s'])
                    self.assertLess(max(c['at_s'] + ACTION_DURATIONS[c['action']] for c in moving), silent[0]['at_s'])
                    self.assertIn('八动一静', ' '.join(s['title'] for s in score['sections']))
                    self.assertNotIn('九动一静', ' '.join(s['title'] for s in score['sections']))
                    for section in score['sections']:
                        self.assertTrue(all(0 <= r < 9 for r in section['lighting']['focus']))
                    for robot in range(9):
                        self.assertEqual([c for c in score['cues'] if c['robot'] == robot][-1]['action'], 'stage_seated_hold')
                    validate_score(score)

    def test_default_ten_duck_scores_are_unchanged_by_explicit_count(self):
        for show in 'ABC':
            self.assertEqual(build_score(show), build_score(show, robot_count=10))
            self.assertEqual(build_score(show)['robot_count'], 10)

    def test_invalid_robot_counts_and_out_of_range_focus_rejected(self):
        for show, count in [('A', n) for n in (8, 11, 9.0, True, None, '9')] + [('B', 9), ('C', 9)]:
            with self.subTest(show=show, count=count), self.assertRaises(ValueError):
                build_score(show, robot_count=count)
        score = build_score('A', robot_count=9)
        score['sections'][0]['lighting']['focus'] = [9]
        with self.assertRaises(ValueError):
            validate_score(score)
        score = build_score('A', robot_count=9)
        score['cues'][0]['robot'] = 9
        with self.assertRaises(ValueError):
            validate_score(score)

    def test_three_complete_scores_preserve_posture_and_clearance(self):
        for show in 'ABC':
            for gap in (0, 0.6, 1):
                with self.subTest(show=show, gap=gap):
                    score = build_score(show, gap=gap)
                    self.assertTrue(300 <= score['duration_s'] <= 600)
                    self.assertEqual(len(score['positions']), 10)
                    self.assertEqual(score['initial_posture'], 'seated')
                    self.assertEqual(score['cues'], sorted(score['cues'], key=lambda c: (c['at_s'], c['robot'])))
                    self.assertGreater(len(score['cues']), 60)
                    posture, free = ['seated'] * 10, [0.] * 10
                    for cue in score['cues']:
                        robot, action, start = cue['robot'], cue['action'], cue['at_s']
                        self.assertGreaterEqual(start + 1e-8, free[robot])
                        self.assertEqual(posture[robot], 'seated' if action == 'rise' else 'standing')
                        posture[robot] = 'seated' if action in ('rest', 'stage_seated_hold') else 'standing'
                        free[robot] = start + ACTION_DURATIONS[action] + gap
                    self.assertEqual(posture, ['seated'] * 10)
                    self.assertLessEqual(max(free), score['duration_s'])
                    self.assertEqual(json.loads(json.dumps(score)), score)
                    validate_score(score)

    def test_a_last_duck_waits_until_nine_are_seated(self):
        score = build_score('A')
        solo = [cue for cue in score['cues'] if cue['robot'] == 1]
        self.assertEqual([cue['action'] for cue in solo], ['rise', 'heading_adjust', 'look_around', 'stage_seated_hold'])
        self.assertGreater(solo[0]['at_s'], 0.85 * score['duration_s'])
        others = [cue for cue in score['cues'] if cue['robot'] != 1]
        self.assertLess(max(cue['at_s'] + ACTION_DURATIONS[cue['action']] for cue in others), solo[0]['at_s'])

    def test_b_only_full_ensemble_in_finale(self):
        score = build_score('B')
        finale = next(s for s in score['sections'] if s['id'] == 'reconcile')
        at = {}
        for cue in score['cues']:
            if cue['action'] == 'look_around':
                at.setdefault(cue['at_s'], set()).add(cue['robot'])
        full = [t for t, robots in at.items() if len(robots) == 10]
        self.assertTrue(full)
        self.assertGreaterEqual(min(full), finale['start_s'])
        self.assertEqual(score['roles']['left'], [0, 2, 3, 4, 5])
        self.assertEqual(score['roles']['right'], [1, 6, 7, 8, 9])

    def test_c_broken_pair_is_silent_then_rejoins(self):
        score = build_score('C')
        broken = next(s for s in score['sections'] if s['id'] == 'broken_clock')
        recovery = next(s for s in score['sections'] if s['id'] == 'repair')
        missing = score['roles']['missing_pair']
        self.assertFalse([c for c in score['cues'] if c['robot'] in missing and broken['start_s'] <= c['at_s'] < broken['end_s'] and c['action'] not in ('rest', 'stage_seated_hold')])
        self.assertTrue([c for c in score['cues'] if c['robot'] in missing and recovery['start_s'] <= c['at_s'] < recovery['end_s'] and c['action'] == 'rise'])

    def test_spacing_and_fresh_objects(self):
        a, b = build_score('A'), build_score('A', spacing=1.6)
        self.assertEqual(b['positions'], [[2*x, 2*y] for x, y in a['positions']])
        a['cues'].clear()
        self.assertTrue(build_score('A')['cues'])

    def test_powered_seating_is_explicit_and_legacy_rest_is_reproducible(self):
        for show in 'ABC':
            with self.subTest(show=show):
                powered = build_score(show)
                legacy = build_score(show, seated_action='rest')
                self.assertEqual(powered['initialization_action'], 'stage_seated_hold')
                self.assertEqual(powered['seated_hold_mode'], 'powered')
                self.assertTrue(powered['seated_hold_powered'])
                self.assertEqual(legacy['initialization_action'], 'rest')
                self.assertEqual(legacy['seated_hold_mode'], 'motors_off')
                self.assertFalse(legacy['seated_hold_powered'])
                self.assertNotIn('rest', [c['action'] for c in powered['cues']])
                self.assertNotIn('stage_seated_hold', [c['action'] for c in legacy['cues']])
                restored = [{**c, 'action': 'rest' if c['action'] == 'stage_seated_hold' else c['action']} for c in powered['cues']]
                self.assertEqual(restored, legacy['cues'])
                self.assertEqual(powered['duration_s'], legacy['duration_s'])
                self.assertEqual(powered['sections'], legacy['sections'])
                validate_score(legacy)

    def test_invalid_seated_action_is_rejected(self):
        for action in ('sit', '', None, [], True):
            with self.subTest(action=action), self.assertRaises(ValueError):
                build_score('A', seated_action=action)

    def test_heading_preparation_preserves_original_cues_and_groups(self):
        for show in 'ABC':
            with self.subTest(show=show):
                score, original = build_score(show), build_score(show, prepare_heading=False)
                headings = [c for c in score['cues'] if c['action'] == 'heading_adjust']
                originals = [c for c in score['cues'] if c['action'] != 'heading_adjust']
                look_times = sorted({c['at_s'] for c in original['cues'] if c['action'] == 'look_around'})
                self.assertEqual(len(originals), len(original['cues']))
                offsets = []
                for cue, previous in zip(originals, original['cues']):
                    self.assertEqual({k: v for k, v in cue.items() if k != 'at_s'}, {k: v for k, v in previous.items() if k != 'at_s'})
                    offsets.append(round(cue['at_s'] - previous['at_s'], 6))
                self.assertEqual(offsets, sorted(offsets))
                self.assertGreaterEqual(min(offsets), 0)
                for look in (c for c in score['cues'] if c['action'] == 'look_around'):
                    prep = [c for c in headings if c['robot'] == look['robot'] and abs(look['at_s'] - c['at_s'] - 7.1) < 1e-7]
                    self.assertEqual(len(prep), 1)
                    self.assertEqual(prep[0]['section'], look['section'])
                for at in look_times:
                    robots = {c['robot'] for c in original['cues'] if c['at_s'] == at and c['action'] == 'look_around'}
                    new_group = [new for new, old in zip(originals, original['cues']) if old['at_s'] == at and old['action'] == 'look_around']
                    self.assertEqual(len({c['at_s'] for c in new_group}), 1)
                    prep_at = new_group[0]['at_s'] - 7.1
                    self.assertEqual({c['robot'] for c in headings if abs(c['at_s'] - prep_at) < 1e-7}, robots)
                self.assertAlmostEqual(score['duration_s'], original['duration_s'] + score['heading_preparation']['added_s'])
                self.assertLess(score['heading_preparation']['added_s'], len(look_times)*7.1)
                self.assertEqual(score['heading_preparation']['groups'], len(look_times))
                self.assertFalse(original['heading_preparation']['enabled'])
                self.assertFalse([c for c in original['cues'] if c['action'] == 'heading_adjust'])
                by_section = {s['id']: s for s in score['sections']}
                for cue in score['cues']:
                    section = by_section[cue['section']]
                    self.assertLessEqual(section['start_s'], cue['at_s'])
                    self.assertLess(cue['at_s'], section['end_s'])

    def test_heading_option_and_ten_minute_budget_are_validated(self):
        for option in (None, 1, 'yes', []):
            with self.subTest(option=option), self.assertRaises(ValueError):
                build_score('A', prepare_heading=option)
        too_long = build_score('C')
        too_long['duration_s'] = 601
        with self.assertRaisesRegex(ValueError, '600'):
            validate_score(too_long)
        self.assertLess(build_score('C', gap=2, prepare_heading=False)['duration_s'], 600)

    def test_available_standing_gaps_preserve_wave_overlap(self):
        for show, section in (('A', 'nine_and_one'), ('C', 'clockwork')):
            score = build_score(show)
            original = build_score(show, prepare_heading=False)
            before = [c for c in original['cues'] if c['action'] == 'look_around' and c['section'] == section]
            after = [c for c in score['cues'] if c['action'] == 'look_around' and c['section'] == section]
            for old_a, old_b, new_a, new_b in zip(before, before[1:], after, after[1:]):
                if abs(old_b['at_s'] - old_a['at_s'] - 3.09) < 1e-7:
                    self.assertAlmostEqual(new_b['at_s'] - new_a['at_s'], 3.09)
        expected = {'A': 354.22, 'B': 411.05, 'C': 351.6}
        for show, duration in expected.items():
            self.assertAlmostEqual(build_score(show)['duration_s'], duration)

    def test_inconsistent_seating_metadata_is_rejected(self):
        for key, value in (('initialization_action', 'rest'), ('seated_hold_mode', 'motors_off'), ('seated_hold_powered', False)):
            score = build_score('A')
            score[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_score(score)

    def test_invalid_inputs_rejected(self):
        for show in ('', 'D', None, 1):
            with self.subTest(show=show), self.assertRaises(ValueError):
                build_score(show)
        for name, values in [('spacing', (0, -1, math.inf, math.nan, True, '1')), ('gap', (-1, 3, math.nan, True, '1'))]:
            for value in values:
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    build_score('A', **{name: value})

    def test_validator_catches_overlap_invalid_posture_and_robot(self):
        for replacement in ({'at_s': 0., 'robot': 0, 'action': 'look_around'}, {'at_s': 0., 'robot': 10, 'action': 'rise'}, {'at_s': -1., 'robot': 0, 'action': 'rise'}):
            score = build_score('B')
            score['cues'] = [replacement] + score['cues']
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                validate_score(score)


if __name__ == '__main__':
    unittest.main()

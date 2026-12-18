"""Nine- or ten-duck stage scores using complete vendor-policy action phrases.

Positions are [stage-horizontal, depth-away-from-audience] metres. These are
choreography inputs, not claims of trained motor policies or real-robot safety.
Every run starts seated after a separately simulated preparation. ``rise`` is
an uninterrupted seated-to-standing transition, never a reset to a fallen pose.
"""
import math
from itertools import groupby

ACTION_DURATIONS = {'rise': 6.5, 'rest': 6.5, 'stage_seated_hold': 6.5, 'look_around': 7.5, 'heading_adjust': 6.5}
SEATED_ACTIONS = ('rest', 'stage_seated_hold')
TITLES = {'A': '最后一拍', 'B': '镜面对决', 'C': '午夜发条'}
LEFT, RIGHT = (2, 3, 4, 5), (6, 7, 8, 9)
PAIRS = ((4, 5), (3, 6), (2, 7), (1, 8), (0, 9))


def _number(value, name, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'{name} must be a finite number in [{low}, {high}]')
    return float(value)


def _robot_count(show, count):
    if isinstance(count, bool) or not isinstance(count, int) or count not in (9, 10):
        raise ValueError('robot_count must be the integer 9 or 10')
    if count == 9 and show != 'A':
        raise ValueError('Only show A supports robot_count=9; B and C require 10')
    return count


def _check_robot_reference(value, count):
    if isinstance(value, list):
        for item in value:
            _check_robot_reference(item, count)
    elif isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < count:
        raise ValueError(f'Robot references must be indices from 0 through {count - 1}')


def _section(key, start, end, title, focus, mode='group', sound='rhythm'):
    return {'id': key, 'start_s': start, 'end_s': end, 'title': title,
            'lighting': {'mode': mode, 'focus': list(focus), 'work_light': True}, 'sound_intent': sound}


def _a(robot_count=10):
    right = RIGHT if robot_count == 10 else RIGHT[:-1]
    moving_word = "九" if robot_count == 10 else "八"
    contrast_id = "nine_and_one" if robot_count == 10 else "eight_and_one"
    sections = [
        _section('opening', 0, 45, f'{moving_word}只醒来，一只不理', [0, 1], 'spot', 'two_drums'),
        _section(contrast_id, 45, 138, f'{moving_word}动一静，波浪汇入中央', range(robot_count)),
        _section('invitation', 138, 210, '两次邀请都没有回应', [0, 1], 'spot'),
        _section('audience', 210, 278, '借观众一拍', range(robot_count), sound='clap_response'),
        _section('false_ending', 278, 300, f'假谢幕，{moving_word}只坐定', range(robot_count), 'dim', 'silence'),
        _section('last_beat', 300, 330, '最后一只拿走掌声', [1], 'spot', 'final_hit'),
    ]
    cues = []
    def add(at, robots, action):
        cues.extend({'at_s': at, 'robot': r, 'action': action} for r in robots)
    add(8, LEFT, 'rise')
    add(18, right, 'rise')
    add(28, [0], 'rise')
    add(40, LEFT, 'look_around')
    add(52, right, 'look_around')
    add(64, [0], 'look_around')
    for i, robot in enumerate((*LEFT, *reversed(right))):
        add(78 + 3*i, [robot], 'look_around')
    add(114, [0], 'look_around')
    add(126, [0, *LEFT, *right], 'rest')
    add(140, [0], 'rise')
    add(150, [0], 'look_around')
    add(160, [0], 'rest')
    add(172, [*LEFT, *right], 'rise')
    add(180, [0], 'rise')
    add(184, [*LEFT, *right], 'look_around')
    add(196, [0], 'look_around')
    add(210, [*LEFT, *right], 'rest')
    add(224, [*LEFT, *right], 'rise')
    add(236, LEFT, 'look_around')
    add(248, right, 'look_around')
    add(250, [0], 'look_around')
    add(260, [*LEFT, *right], 'look_around')
    add(280, [0, *LEFT, *right], 'rest')
    add(300, [1], 'rise')
    add(310, [1], 'look_around')
    add(320, [1], 'rest')
    roles = {'lead': 0, 'silent_protagonist': 1}
    if robot_count == 9:
        roles = {**roles, 'chorus': list(range(2, 9)), 'left': list(LEFT), 'right': list(right)}
    return 330, cues, sections, roles


def _b():
    sections = [
        _section('challenge', 0, 108, '阵营对答，双主角登场', range(10), 'alternating', 'call_response'),
        _section('mirror', 108, 206, '波浪向中央推进，再还给另一边', range(10), 'alternating'),
        _section('paired', 206, 280, '外侧到中央，逐对回应', range(10), 'pairs', 'clap_response'),
        _section('reconcile', 280, 330, '第一次十只共同合奏', range(10), 'full', 'ensemble'),
        _section('curtain', 330, 365, '两翼退场，主角并肩谢幕', [0, 1], 'spot', 'resolve'),
    ]
    cues = []
    def add(at, robots, action):
        cues.extend({'at_s': at, 'robot': r, 'action': action} for r in robots)
    for at, group in ((8, LEFT), (28, RIGHT)):
        add(at, group, 'rise')
        add(at+10, group, 'look_around')
        add(at+20, group, 'rest')
    for at, robot in ((48, 0), (68, 1)):
        add(at, [robot], 'rise')
        add(at+10, [robot], 'look_around')
    add(88, [0], 'rest')
    add(98, [1], 'rest')
    for at, group, lead in ((110, LEFT, 0), (146, tuple(reversed(RIGHT)), 1)):
        add(at, [lead, *group], 'rise')
        for i, robot in enumerate(group):
            add(at+10+3*i, [robot], 'look_around')
        add(at+26, [lead], 'look_around')
    add(184, [0, *LEFT], 'rest')
    add(194, [1, *RIGHT], 'rest')
    for i, pair in enumerate(((2, 9), (3, 8), (4, 7), (5, 6), (0, 1))):
        add(210+8*i, pair, 'rise')
        add(220+8*i, pair, 'look_around')
        add(230+8*i, pair, 'rest')
    add(280, range(10), 'rise')
    add(300, range(10), 'look_around')
    add(316, range(10), 'look_around')
    add(332, LEFT, 'rest')
    add(342, RIGHT, 'rest')
    add(352, [0, 1], 'rest')
    return 365, cues, sections, {'leads': [0, 1], 'left': [0, *LEFT], 'right': [1, *RIGHT]}


def _c():
    sections = [
        _section('wind_up', 0, 54, '从中心上紧发条', range(10), 'pairs', 'winding'),
        _section('clockwork', 54, 138, '正向波与反向波', range(10), 'wave', 'tick_tock'),
        _section('broken_clock', 138, 220, '缺失一对齿轮，整机停住', [3, 6], 'wave', 'broken_tick'),
        _section('repair', 220, 278, '中央接力修好缺口', range(10), 'pairs', 'restart'),
        _section('midnight', 278, 330, '整机合奏，午夜停钟', range(10), 'full', 'midnight_bell'),
    ]
    cues = []
    def add(at, robots, action):
        cues.extend({'at_s': at, 'robot': r, 'action': action} for r in robots)
    for i, pair in enumerate(PAIRS):
        add(8+8*i, pair, 'rise')
    for i in range(10):
        add(58+3*i, [i], 'look_around')
        add(100+3*i, [9-i], 'look_around')
    add(138, range(10), 'rest')
    working = (PAIRS[0], *PAIRS[2:])
    for i, pair in enumerate(working):
        add(152+3*i, pair, 'rise')
        add(176+3*i, pair, 'look_around')
        add(200, pair, 'rest')
    for i, pair in enumerate(PAIRS):
        add(220+8*i, pair, 'rise')
        add(230+8*i, pair, 'look_around')
    add(286, range(10), 'look_around')
    for i, pair in enumerate(reversed(PAIRS)):
        add(304+4*i, pair, 'rest')
    return 330, cues, sections, {'pairs': [list(p) for p in PAIRS], 'missing_pair': [3, 6]}


def _positions(show, spacing, robot_count=10):
    if show == 'C':
        return [[round((i-4.5)*spacing, 6), round(0.04*(i-4.5)**2*spacing, 6)] for i in range(10)]
    units = [(-0.65, 0), (0.65, 0), (-4.5, 1.0), (-3.5, 0.85), (-2.5, 0.7), (-1.5, 0.6),
             (1.5, 0.6), (2.5, 0.7), (3.5, 0.85), (4.5, 1.0)]
    if robot_count == 9:
        units = [(-0.65, 0), (0.65, 0), (-3, 1.0), (-2, 0.85), (-1, 0.7), (0, 1.25),
                 (1, 0.7), (2, 0.85), (3, 1.0)]
    return [[round(x*spacing, 6), round(y*spacing, 6)] for x, y in units]


def validate_score(score):
    """Reject schedules that overlap, act from the wrong pose or end unfinished."""
    duration = _number(score.get('duration_s'), 'duration_s', 300, 600)
    gap = _number(score.get('gap_s'), 'gap_s', 0, 2)
    count = _robot_count(score.get('id'), score.get('robot_count', 10))
    positions = score.get('positions', [])
    if len(positions) != count or any(len(p) != 2 for p in positions):
        raise ValueError(f'A score must provide {count} two-dimensional positions')
    for reference in score.get('roles', {}).values():
        _check_robot_reference(reference, count)
    for section in score.get('sections', []):
        _check_robot_reference(section.get('lighting', {}).get('focus', []), count)
    for position in positions:
        for value in position:
            _number(value, 'position', -100, 100)
    if score.get('initial_posture') != 'seated':
        raise ValueError('Scores must start seated after physical preparation')
    seated_action = score.get('initialization_action')
    if seated_action not in SEATED_ACTIONS:
        raise ValueError('initialization_action must specify the seated control mode')
    powered = seated_action == 'stage_seated_hold'
    if score.get('seated_hold_mode') != ('powered' if powered else 'motors_off') or score.get('seated_hold_powered') is not powered:
        raise ValueError('Seated control metadata must match initialization_action')
    posture, free = ['seated'] * count, [0.] * count
    cues = score.get('cues', [])
    for cue in cues:
        robot, action = cue.get('robot'), cue.get('action')
        if isinstance(robot, bool) or not isinstance(robot, int) or not 0 <= robot < count:
            raise ValueError(f'robot must be an index from zero through {count - 1}')
        if action not in ACTION_DURATIONS:
            raise ValueError('Unsupported stage action')
        if action in SEATED_ACTIONS and action != seated_action:
            raise ValueError('Seated actions must match the declared control mode')
        start = _number(cue.get('at_s'), 'at_s', 0, duration)
        if start + 1e-8 < free[robot]:
            raise ValueError(f'Overlapping actions or insufficient recovery for robot {robot}')
        expected = 'seated' if action == 'rise' else 'standing'
        if posture[robot] != expected:
            raise ValueError(f'{action} requires {expected} posture on robot {robot}')
        posture[robot] = 'seated' if action in SEATED_ACTIONS else 'standing'
        free[robot] = start + ACTION_DURATIONS[action] + gap
    if not cues or posture != ['seated'] * count or max(free) > duration:
        raise ValueError('All robots must finish seated before the score ends')
    if cues != sorted(cues, key=lambda c: (c['at_s'], c['robot'])):
        raise ValueError('Cues must be sorted by time and robot')


def _prepare_heading(cues, sections, duration, gap, enabled, robot_count):
    """Use each group's existing standing gap, shifting later cues only if needed."""
    block = ACTION_DURATIONS['heading_adjust'] + gap
    if not enabled:
        return cues, sections, duration, {'enabled': False, 'groups': 0, 'added_s': 0.0}
    free, output, shifts, offset, groups = [0.] * robot_count, [], [], 0., 0
    for at, grouped in groupby(sorted(cues, key=lambda c: (c['at_s'], c['robot'])), key=lambda c: c['at_s']):
        group = list(grouped)
        look = [c for c in group if c['action'] == 'look_around']
        if look:
            extra = max(0., max(free[c['robot']] for c in look) + block - (at + offset))
            offset = round(offset + extra, 6)
            if extra > 1e-8:
                shifts.append((at, offset))
            output.extend({**c, 'action': 'heading_adjust', 'at_s': round(at + offset - block, 6)} for c in look)
            groups += 1
        moved = [{**c, 'at_s': round(at + offset, 6)} for c in group]
        output.extend(moved)
        for cue in moved:
            free[cue['robot']] = cue['at_s'] + ACTION_DURATIONS[cue['action']] + gap
    total = round(duration + offset, 6)
    starts = []
    for section in sections:
        earlier = [shift for at, shift in shifts if at < section['start_s']]
        mapped = section['start_s'] + (earlier[-1] if earlier else 0.)
        earliest = min((c['at_s'] for c in output if c['section'] == section['id']), default=mapped)
        starts.append(round(min(mapped, earliest), 6))
    mapped_sections = [{**s, 'start_s': starts[i], 'end_s': starts[i + 1] if i + 1 < len(starts) else total}
                       for i, s in enumerate(sections)]
    metadata = {'enabled': True, 'action': 'heading_adjust', 'duration_s': ACTION_DURATIONS['heading_adjust'],
                'gap_s': gap, 'groups': groups, 'added_s': round(offset, 6),
                'scheduling': 'existing_standing_gaps_then_minimum_global_shift',
                'preserves_original_action_duration': True}
    return output, mapped_sections, total, metadata


def build_score(show, spacing=0.8, gap=0.6, seated_action='stage_seated_hold', prepare_heading=True, robot_count=10):
    """Build A/B/C with fixed action lengths and extra recovery pacing.

    ``gap`` is the minimum per-robot recovery allowance. Cue times and section
    boundaries expand by ``1 + gap / 20``; physical action lengths never change.
    ``spacing`` scales formation positions, and does not assert collision safety.
    ``stage_seated_hold`` keeps the sitting policy powered during seated waits;
    ``rest`` reproduces the earlier motors-off programme for failure comparison.
    Heading preparation uses available standing gaps before each display group;
    insufficient gaps shift that group and later cues without truncating actions.
    Set ``prepare_heading=False`` to reproduce the earlier score's timeline.
    Only A supports nine robots: lead 0, silent protagonist 1, and seven chorus
    robots split four-plus-three, with a centered formation and eight moving.
    """
    if not isinstance(show, str) or show not in TITLES:
        raise ValueError('show must be A, B or C')
    robot_count = _robot_count(show, robot_count)
    if not isinstance(seated_action, str) or seated_action not in SEATED_ACTIONS:
        raise ValueError('seated_action must be stage_seated_hold or rest')
    if not isinstance(prepare_heading, bool):
        raise ValueError('prepare_heading must be a boolean')
    spacing = _number(spacing, 'spacing', 0.4, 2)
    gap = _number(gap, 'gap', 0, 2)
    duration, cues, sections, roles = _a(robot_count) if show == 'A' else {'B': _b, 'C': _c}[show]()
    scale = 1 + gap/20
    timed_sections = [{**s, 'start_s': round(s['start_s']*scale, 3), 'end_s': round(s['end_s']*scale, 3)} for s in sections]
    timed_cues = [{**c, 'at_s': round(c['at_s']*scale, 3),
                   'action': seated_action if c['action'] == 'rest' else c['action'],
                   'section': next(s['id'] for s in sections if s['start_s'] <= c['at_s'] < s['end_s'])} for c in cues]
    timed_cues, timed_sections, timed_duration, heading = _prepare_heading(
        timed_cues, timed_sections, round(duration*scale, 3), gap, prepare_heading, robot_count)
    score = {'schema': 'wonderduck.stage-score.v1', 'id': show, 'title': TITLES[show],
             'duration_s': timed_duration, 'positions': _positions(show, spacing, robot_count), 'robot_count': robot_count,
             'initial_posture': 'seated', 'action_durations_s': dict(ACTION_DURATIONS),
             'initialization_action': seated_action,
             'seated_hold_mode': 'powered' if seated_action == 'stage_seated_hold' else 'motors_off',
             'seated_hold_powered': seated_action == 'stage_seated_hold',
             'spacing_m': spacing, 'gap_s': gap, 'roles': roles,
             'heading_preparation': heading,
             'cues': sorted(timed_cues, key=lambda c: (c['at_s'], c['robot'])), 'sections': timed_sections,
             'evidence_scope': 'Choreography input; requires continuous physics verification and real-robot rehearsal.'}
    validate_score(score)
    return score

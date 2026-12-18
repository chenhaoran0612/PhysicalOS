"""Issue #106: the group show of six to ten WonderDucks as data (docs/WONDERDUCK_GROUP_SHOW.md).

《最后一拍》: everybody dances except one duck that sits in plain sight; after the false ending it
gets up alone and takes the last beat. The show is a list of cues ``{at_s, robot, action}`` on one clock.
Nothing here moves a robot: :mod:`brainos.duck_group_conductor` sends the cues.

What the times are built on is the real duck, not the simulation:

* every action lasts what the management layer on the real duck allows for it
  (``runtime/neuxmind_runtime/adapters/wonderduck.py`` ``EXPECTED_S``), plus ``GAP_S`` for sending the cue
  and settling;
* a duck that is not acting sits with its joints let go. Standing costs heat (a knee servo reached 74 C
  after a few minutes of standing) and the management layer sits an idle duck down after 20 s anyway,
  so the score never leaves one standing idle for longer than ``MAX_IDLE_STANDING_S``;
* the ducks have no shared position and their heading drifts, so nobody walks through the formation: the
  only travel is the whole line going about 0.6 m towards the audience at once (the end of 没电了又满了),
  and the silent one following it.

The limits on standing time are this module's own caution (my reading of the single-duck runs of issue
#100: 219 s of acting without a rest took the hottest servo from 39 C to 66 C; the layer refuses at 75 C).
The share was 0.5 until the show grew to the full action set on 2026-12-11; no duck stands longer in all
than that one run did in one go, and every duck sits at least five times. The first rehearsal has to
confirm them.
"""
import math

SCHEMA = 'wonderduck.group-show.v1'
SHOW_ID, TITLE = 'last_beat', '最后一拍'
MIN_ROBOTS, MAX_ROBOTS = 6, 10
DEFAULT_ROBOTS = 9      # the count asked for on 2026-12-10 (「9只小鸭子一起跳舞」); the sheet in docs/ is this one
SOLOS = ('trained', 'basic')
SEATED, STANDING = 'seated', 'standing'
GAP_S = 2.0                      # between two actions of one duck: the cue travels, the voice line, settling
BREATH_S = 6.0                   # everybody sits between two sections: the host's line, the servos' rest
MAX_IDLE_STANDING_S = 15.0       # the management layer rests a duck that stands idle for 20 s
MAX_STANDING_S = 75.0            # one stretch on its feet
MAX_STANDING_SHARE = 0.55        # of the whole show
SKILL_PREFIX = 'wonderduck.'

# action: (what the sheet calls it, seconds allowed, posture it starts from, posture it ends in)
ACTIONS = {
    'get_up': ('起身', 4.0, SEATED, STANDING),
    'rest': ('坐下休息', 9.0, STANDING, SEATED),
    'look_around': ('站立展示', 8.0, STANDING, STANDING),
    'sit_and_stand': ('坐下再站起', 13.0, STANDING, STANDING),
    'ground_pick': ('俯身鞠躬', 11.0, STANDING, STANDING),
    'walk_forward': ('向前走', 6.0, STANDING, STANDING),
    'turn_left': ('原地左转', 5.0, STANDING, STANDING),
    'turn_right': ('原地右转', 5.0, STANDING, STANDING),
    'kick_right': ('右脚踢球', 6.0, STANDING, STANDING),
    'flash_step': ('闪身步', 21.0, STANDING, STANDING),
    'water': ('单脚探水', 20.0, STANDING, STANDING),
    'floor_spin': ('地板舞定格', 21.0, STANDING, STANDING),
    'penalty': ('假动作点球', 23.0, STANDING, STANDING),
    'recharge': ('没电了又满了', 24.0, STANDING, STANDING),
    'bow_roll': ('鞠躬举过头', 24.0, STANDING, STANDING),
}
# trained skill models; everything else is an action the robot ships with
TRAINED = ('flash_step', 'water', 'floor_spin', 'penalty', 'recharge', 'bow_roll')
# what a duck does instead of a trained skill in the version that uses shipped actions only (``solo='basic'``)
BASIC = {'flash_step': ('turn_left', 'turn_right'), 'water': ('ground_pick',), 'floor_spin': ('sit_and_stand',),
         'penalty': ('kick_right', 'look_around'), 'recharge': ('sit_and_stand', 'walk_forward'), 'bow_roll': ('sit_and_stand', 'ground_pick')}


def seconds(action):
    return ACTIONS[action][1]


def skill_of(action):
    return SKILL_PREFIX + action


def label(index):
    """The number painted on the duck and called on stage: 01 is the lead."""
    return f'{index + 1:02d}'


def clock(at_s):
    whole = int(round(at_s))
    return f'{whole // 60}:{whole % 60:02d}'


def roles(count):
    """Who is who among ``count`` ducks. Left and right are as the audience sees them; ``left`` runs from
    the outside in, ``right`` from the inside out, so the numbers rise from stage left to stage right."""
    if isinstance(count, bool) or not isinstance(count, int) or not MIN_ROBOTS <= count <= MAX_ROBOTS:
        raise ValueError(f'群体演出需要 {MIN_ROBOTS} 到 {MAX_ROBOTS} 台小鸭')
    chorus = count - 2
    on_left = (chorus + 1) // 2
    return {'lead': 0, 'silent': 1, 'left': list(range(2, 2 + on_left)), 'right': list(range(2 + on_left, count))}


def positions(count):
    """Where each duck sits, in metres: ``[to the audience's right, away from the audience]``. First values
    for taping the floor; the rehearsal moves them."""
    who = roles(count)
    spots = [None] * count
    spots[who['lead']], spots[who['silent']] = [-0.6, 0.0], [0.6, 0.0]
    for step, index in enumerate(reversed(who['left'])):          # inside out
        spots[index] = [round(-(1.1 + 0.6 * step), 2), round(0.8 + 0.1 * step, 2)]
    for step, index in enumerate(who['right']):
        spots[index] = [round(1.1 + 0.6 * step, 2), round(0.8 + 0.1 * step, 2)]
    return spots


class _Builder:
    def __init__(self):
        self.cues, self.sections = [], []

    def phrase(self, at, robots, actions, section):
        """Each of ``robots`` does ``actions`` one after the other from ``at``; returns when they are done."""
        for action in actions:
            self.cues.extend({'at_s': at, 'robot': robot, 'action': action, 'section': section} for robot in robots)
            at += seconds(action) + GAP_S
        return at - GAP_S

    def section(self, key, title, start, end, call, sees):
        self.sections.append({'id': key, 'title': title, 'start_s': start, 'end_s': end, 'call': call, 'sees': sees})


def build(count=DEFAULT_ROBOTS, solo='trained'):
    """The score for ``count`` ducks. ``solo='basic'`` replaces every trained skill with actions the robot
    ships with (``BASIC``), for a floor or a duck the trained ones have not been tried on."""
    who = roles(count)
    if solo not in SOLOS:
        raise ValueError('只能是 trained（用训练出来的技能）或 basic（只用出厂动作）')
    lead, silent, left, right = who['lead'], who['silent'], who['left'], who['right']
    line = left + [lead] + right                      # everybody but the silent one, from stage left to right
    b = _Builder()
    show_sit = ('get_up', 'look_around', 'rest')

    def move(action):
        return (action,) if solo == 'trained' else BASIC[action]

    def solo_of(action):
        return ('get_up', *move(action), 'rest')

    def moved_by(at, action):                         # when a duck that got up at ``at`` has finished ``action``
        return at + sum(seconds(step) + GAP_S for step in ('get_up', *move(action))) - GAP_S

    # 1 the wings wake up one after the other, the two in the middle do not; the lead bows to the silent one
    b.phrase(2, left, show_sit, 'opening')
    b.phrase(5, right, show_sit, 'opening')
    end = b.phrase(22, [lead], ('get_up', 'look_around', 'ground_pick', 'rest'), 'opening')
    b.section('opening', '迟到', 0, end + 1, '左起，右起，01 请 02。',
              '两翼一前一后醒来，中间两只还坐着。01 起身，朝 02 深深一鞠躬；02 一动不动。')

    # 2 backs to the audience: a mirrored wave of turns from the two ends to the middle
    start = end + 1
    for step, robot in enumerate(left):
        end = b.phrase(start + BREATH_S + 2 * step, [robot], ('get_up', 'turn_left', 'turn_right', 'rest'), 'turn')
        if step < len(right):
            b.phrase(start + BREATH_S + 2 * step, [right[-1 - step]], ('get_up', 'turn_right', 'turn_left', 'rest'), 'turn')
    b.section('turn', '背影浪', start, end + 1, '两头转，往里收。',
              '从舞台两端开始，一对一对背过身去再转回来，左边向左转、右边向右转，像两扇门向中间合上。')

    # 3 the battle: the two inner ducks trade solos, then the two outer ones duel at once with the lead as referee
    start = end + 1
    first = start + BREATH_S
    b.phrase(first, [left[-1]], solo_of('flash_step'), 'battle')
    b.phrase(first + 8, left[1:-1], show_sit, 'battle')
    answer = moved_by(first, 'flash_step') - seconds('get_up')
    b.phrase(answer, [right[0]], solo_of('water'), 'battle')
    b.phrase(answer + 8, right[1:-1], show_sit, 'battle')
    duel = moved_by(answer, 'water') - seconds('get_up')
    end = max(b.phrase(duel, [left[0]], solo_of('floor_spin'), 'battle'),
              b.phrase(duel, [right[-1]], solo_of('penalty'), 'battle'),
              b.phrase(duel, [lead], ('get_up', 'look_around', 'look_around', 'rest'), 'battle'))
    b.section('battle', '斗舞', start, end + 1, f'{label(left[-1])} 出招，{label(right[0])} 接；两头对决。',
              f'左队派 {label(left[-1])}：' + ('左闪、右闪、后撤。' if solo == 'trained' else '背身、回身。')
              + f'右队 {label(right[0])} 回一招' + ('单脚探水。' if solo == 'trained' else '深鞠躬。')
              + f'然后舞台两头同时开打：{label(left[0])} ' + ('坐地蹬转、低位定格' if solo == 'trained' else '蹲下再起')
              + f'，{label(right[-1])} ' + ('虚晃一脚再射门' if solo == 'trained' else '起脚射门') + '，01 在中间左看右看当裁判。')

    # 4 an invisible ball goes down the line; it stops dead at the one that will not play
    start = end + 1
    at = start + BREATH_S
    for robot in line:
        if robot == right[0]:
            at += 4
        end = b.phrase(at, [robot], ('get_up', 'kick_right', 'look_around', 'rest'), 'pass')
        at += 3
    b.section('pass', '传球', start, end + 1, f'球从左传到右，过 {label(silent)} 停一拍。',
              f'一只看不见的球从最左边一脚一脚传过来，每只踢完都探头看球去了哪。传到 {label(silent)} 脚下，它不接；'
              f'全场等了一拍，{label(right[0])} 自己把球捡走，接着往右传。')

    # 5 the false ending: the whole line walks to the audience and runs out of battery, from the middle outwards
    start = end + 1
    walked = b.phrase(start + BREATH_S, line, ('get_up',), 'flat')
    order = [[lead]] + [[robot for robot in (left[-1 - step], right[step] if step < len(right) else None) if robot is not None]
                        for step in range(len(left))]
    for step, robots in enumerate(order):
        end = b.phrase(walked + GAP_S + 2 * step, robots, (*move('recharge'), 'rest'), 'flat')
    b.section('flat', '集体没电', start, end + 1, f'全体起。没电，从中间倒。留 {label(silent)}。',
              f'{count - 1} 只一起起身。然后从 01 开始向两边，'
              + ('一只接一只耷拉下去，像没电了；又一只接一只充满、抬头，快步冲到台口' if solo == 'trained' else '一只接一只蹲下去再站起来，走到台口')
              + f'，把 {label(silent)} 一个留在后面。全体坐下，音乐收掉，观众以为演完了。')

    # 6 the last beat belongs to the one that never moved
    start = end + 1
    mine = start + 5
    done = b.phrase(mine, [silent], ('get_up', 'walk_forward', *move('bow_roll')), 'last_beat')
    b.phrase(done - seconds('get_up'), line, ('get_up', 'ground_pick', 'rest'), 'last_beat')
    end = b.phrase(done + GAP_S, [silent], ('look_around', 'ground_pick', 'rest'), 'last_beat')
    b.section('last_beat', '最后一拍', start, end + 2, f'两声鼓。{label(silent)}，起。全体还礼。',
              f'静场五秒，两声低鼓。整晚没动的 {label(silent)} 第一次起身，自己走到台口，'
              + ('一个鞠躬把自己举过头顶、翻过去站稳' if solo == 'trained' else '蹲下、站起，深深一鞠躬')
              + f'。{count - 1} 只同时起身向它鞠躬，它左右看了一圈，回了一礼。全体坐下。')

    cues = sorted(b.cues, key=lambda cue: (cue['at_s'], cue['robot']))
    score = {'schema': SCHEMA, 'id': SHOW_ID, 'title': TITLE, 'robot_count': count, 'solo': solo,
             'duration_s': end + 2, 'roles': who, 'positions': positions(count), 'gap_s': GAP_S,
             'action_seconds': {name: seconds(name) for name in ACTIONS},
             'sections': b.sections,
             'cues': [{'id': f'c{number:03d}', **cue} for number, cue in enumerate(cues, 1)]}
    validate(score)
    return score


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError(f'{name} 必须是不小于 0 的数')
    return float(value)


def validate(score):
    """Raise ``ValueError`` when the score cannot be performed as written; else what each duck does:
    ``[{robot, cues, standing_s, longest_standing_s, standing_share}]``."""
    if not isinstance(score, dict) or score.get('schema') != SCHEMA:
        raise ValueError('这不是一份群体演出的时码')
    count = score.get('robot_count')
    roles(count)
    duration = _number(score.get('duration_s'), '总时长')
    if not 300 <= duration <= 600:
        raise ValueError('总时长要在 5 到 10 分钟之间')
    cues = score.get('cues')
    if not isinstance(cues, list) or not cues:
        raise ValueError('时码里没有口令')
    ids = [cue.get('id') for cue in cues if isinstance(cue, dict)]
    if len(ids) != len(cues) or len(set(ids)) != len(ids) or not all(isinstance(key, str) and 0 < len(key) <= 40 for key in ids):
        raise ValueError('每条口令要有自己的编号')
    if any(isinstance(cue.get('robot'), bool) or cue.get('robot') not in range(count) for cue in cues):
        raise ValueError('口令点到了不在场的小鸭')
    order = [(_number(cue.get('at_s'), '口令时间'), cue['robot']) for cue in cues]
    if order != sorted(order):
        raise ValueError('口令要按时间和小鸭编号排好')
    report = []
    for robot in range(count):
        posture, free, stood_up, standing, longest, mine = SEATED, 0.0, None, 0.0, 0.0, 0
        for cue in cues:
            if cue.get('robot') != robot:
                continue
            action, at = cue.get('action'), cue['at_s']
            if not isinstance(action, str) or action not in ACTIONS:
                raise ValueError(f'口令 {cue["id"]}：没有「{action}」这个动作')
            name, lasts, begins, ends = ACTIONS[action]
            if at + 1e-9 < free:
                raise ValueError(f'口令 {cue["id"]}：{label(robot)} 号上一个动作还没做完（{clock(free)} 才空）')
            if posture != begins:
                raise ValueError(f'口令 {cue["id"]}：{label(robot)} 号做「{name}」前要先{"站着" if begins == STANDING else "坐着"}')
            if posture == STANDING and at - (free - GAP_S) > MAX_IDLE_STANDING_S + 1e-9:
                raise ValueError(f'口令 {cue["id"]}：{label(robot)} 号站着空等超过 {MAX_IDLE_STANDING_S:g} 秒，管理层会让它坐下')
            if begins == SEATED:
                stood_up = at
            posture, free, mine = ends, at + lasts + GAP_S, mine + 1
            if ends == SEATED:
                stretch = at + lasts - stood_up
                standing, longest = standing + stretch, max(longest, stretch)
                if stretch > MAX_STANDING_S + 1e-9:
                    raise ValueError(f'口令 {cue["id"]}：{label(robot)} 号连续站了 {stretch:g} 秒，超过 {MAX_STANDING_S:g} 秒')
        if not mine:
            raise ValueError(f'{label(robot)} 号没有任何口令')
        if posture != SEATED or free - GAP_S > duration + 1e-9:
            raise ValueError(f'{label(robot)} 号在结束时还没坐好')
        if standing / duration > MAX_STANDING_SHARE + 1e-9:
            raise ValueError(f'{label(robot)} 号有 {standing / duration:.0%} 的时间站着，超过 {MAX_STANDING_SHARE:.0%}')
        report.append({'robot': robot, 'cues': mine, 'standing_s': round(standing, 1), 'longest_standing_s': round(longest, 1),
                       'standing_share': round(standing / duration, 3)})
    return report


def actions_used(score, robot=None):
    return sorted({cue['action'] for cue in score['cues'] if robot is None or cue['robot'] == robot})

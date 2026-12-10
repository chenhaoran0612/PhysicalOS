"""Issue #106: the group show of six to ten WonderDucks as data (docs/WONDERDUCK_GROUP_SHOW.md).

《最后一拍》: everybody dances except one duck that sits in plain sight; after the false curtain call it
gets up alone and takes the last beat. The show is a list of cues ``{at_s, robot, action}`` on one clock.
Nothing here moves a robot: :mod:`brainos.duck_group_conductor` sends the cues.

What the times are built on is the real duck, not the simulation:

* every action lasts what the management layer on the real duck allows for it
  (``runtime/neuxmind_runtime/adapters/wonderduck.py`` ``EXPECTED_S``), plus ``GAP_S`` for sending the cue
  and settling;
* a duck that is not acting sits with its joints let go. Standing costs heat (a knee servo reached 74 C
  after a few minutes of standing) and the management layer sits an idle duck down after 20 s anyway,
  so the score never leaves one standing idle for longer than ``MAX_IDLE_STANDING_S``;
* every group move is done on the spot. The ducks have no shared position and their heading drifts, so
  nobody walks through the formation.

The limits on standing time are this module's own caution (my reading of the single-duck runs of issue
#100: 219 s of acting took the hottest servo from 39 C to 66 C); the first rehearsal has to confirm them.
"""
import math

SCHEMA = 'wonderduck.group-show.v1'
SHOW_ID, TITLE = 'last_beat', '最后一拍'
MIN_ROBOTS, MAX_ROBOTS = 6, 10
DEFAULT_ROBOTS = 9      # the count asked for on 2026-12-10 (「9只小鸭子一起跳舞」); the sheet in docs/ is this one
SOLOS = ('trained', 'basic')
SEATED, STANDING = 'seated', 'standing'
GAP_S = 2.0                      # between two actions of one duck: the cue travels, the voice line, settling
MAX_IDLE_STANDING_S = 15.0       # the management layer rests a duck that stands idle for 20 s
MAX_STANDING_S = 75.0            # one stretch on its feet
MAX_STANDING_SHARE = 0.5         # of the whole show
SKILL_PREFIX = 'wonderduck.'

# action: (what the sheet calls it, seconds allowed, posture it starts from, posture it ends in)
ACTIONS = {
    'get_up': ('起身', 4.0, SEATED, STANDING),
    'rest': ('坐下休息', 9.0, STANDING, SEATED),
    'look_around': ('站立展示', 8.0, STANDING, STANDING),
    'sit_and_stand': ('坐下再站起', 13.0, STANDING, STANDING),
    'ground_pick': ('俯身鞠躬', 11.0, STANDING, STANDING),
    'flash_step': ('闪身步', 21.0, STANDING, STANDING),
}
TRAINED = ('flash_step',)        # a trained skill model; everything else is an action the robot ships with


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


def build(count=MAX_ROBOTS, solo='trained'):
    """The score for ``count`` ducks. ``solo='basic'`` replaces the lead's trained solo (闪身步) with actions
    the robot ships with, for a floor or a duck the trained one has not been tried on."""
    who = roles(count)
    if solo not in SOLOS:
        raise ValueError('独舞只能是 trained（闪身步）或 basic（只用出厂动作）')
    lead, silent, left, right = who['lead'], who['silent'], who['left'], who['right']
    chorus = left + right
    b = _Builder()
    stand_show_sit = ('get_up', 'look_around', 'rest')

    # 1 the wings wake up, the two in the middle do not; then only one of them does
    b.phrase(2, left, stand_show_sit, 'opening')
    b.phrase(7, right, stand_show_sit, 'opening')
    end = b.phrase(26, [lead], stand_show_sit, 'opening')
    b.section('opening', '迟到', 0, end + 1, '左起，右起，空。',
              '两翼先后醒来，中间两只还坐着。停一拍，只有 01 肯起，02 一动不动。')

    # 2 a wave from the outside of the left wing to the middle, and back from the right
    start = at = end + 1
    for robot in left:
        b.phrase(at, [robot], stand_show_sit, 'wave')
        at += 3
    at += 6
    for robot in reversed(right):
        last = at
        b.phrase(at, [robot], stand_show_sit, 'wave')
        at += 3
    solo_start = b.phrase(last + 16, [lead], ('get_up', 'look_around'), 'wave') + GAP_S
    b.section('wave', '传浪', start, solo_start, '左递，右还，切中。',
              '律动从左外一只一只传到中间，再从右外传回来，最后落在 01 身上。')

    # 3 the lead's solo
    steps = ('flash_step', 'rest') if solo == 'trained' else ('sit_and_stand', 'ground_pick', 'rest')
    end = b.phrase(solo_start, [lead], steps, 'solo')
    b.section('solo', '独舞', solo_start, end + 1, '收边，给 01。',
              '全场只有 01 在动：' + ('左闪、右闪、后撤、点头。' if solo == 'trained' else '蹲下、站起，再深深一鞠躬。')
              + '它收住之后全场陪它静两拍。')

    # 4 pairs rise and dip from the middle outwards; the lead bows to the one that will not move
    start = at = end + 1
    pairs = [[robot for robot in pair if robot is not None]
             for pair in zip(list(reversed(left)), right + [None] * (len(left) - len(right)))]
    for pair in pairs:
        last = at + 2
        b.phrase(last, pair, ('get_up', 'sit_and_stand', 'look_around', 'rest'), 'swell')
        at += 4
    end = b.phrase(last + 31, [lead], ('get_up', 'look_around', 'ground_pick', 'rest'), 'swell')
    b.section('swell', '起伏与邀请', start, end + 1, '内圈起，外圈接；01 去请 02。',
              '一对一对从中间向两边蹲下再站起，像被 01 带起来的浪。01 转头看 02，鞠躬邀请；02 不理。')

    # 5 the audience gets the beat: left answers, right answers
    start = end + 1
    b.phrase(start + 2, left, stand_show_sit, 'audience')
    end = b.phrase(start + 14, right, stand_show_sit, 'audience')
    b.section('audience', '借观众一拍', start, end + 1, '借观众一拍。',
              '主持人只说一句「听到两声鼓，就拍一下手」。左翼接第一轮掌声，右翼接第二轮。')

    # 6 the false curtain call: nine dance, nine sit
    start = end + 1
    b.phrase(start + 2, chorus, stand_show_sit, 'curtain')
    end = b.phrase(start + 2, [lead], ('get_up', 'look_around', 'ground_pick', 'rest'), 'curtain')
    b.section('curtain', '假谢幕', start, end + 1, '假谢幕。留 02。',
              f'{count - 1} 只一起起身、展示，01 鞠躬，全体坐下。音乐收掉，观众以为演完了。')

    # 7 the last beat belongs to the one that never moved
    start = end + 1
    end = b.phrase(start + 5, [silent], ('get_up', 'look_around', 'ground_pick', 'rest'), 'last_beat')
    b.section('last_beat', '最后一拍', start, end + 2, '两声鼓。02，起。',
              '静场五秒，两声低鼓。整晚没动的 02 第一次起身，展示，鞠躬，坐下。结束画面和开场一样：全体坐着。')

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

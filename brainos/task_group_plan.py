"""Issue #108: what several robots of one task do, on one clock, as data (docs/TASK_GROUP.md).

A plan is ``{robots, cues}``. ``robots`` are the ids of the robots of the task's line-up, in order: the
first is 01, the second 02 and so on (a *lane* is a position in that list). A cue says that the robot of
one lane starts one of its installed skills ``at_s`` seconds after the start and is given ``duration_s``
seconds for it::

    {'id': 'c1', 'lane': 0, 'at_s': 12.0, 'skill_id': 'wonderduck.get_up', 'title': '起身',
     'parameters': {}, 'duration_s': 4.0}

The robots may be of different brands and models: a cue names a skill of its own robot. Nothing here
moves a robot or reads one; :mod:`brainos.task_group_conductor` sends the cues.
"""
import json
import math
import secrets

MAX_ROBOTS = 20
MAX_CUES = 500
MAX_AT_S = 6 * 3600.0
MAX_DURATION_S = 3600.0
DEFAULT_DURATION_S = 10.0
MAX_PARAMETERS_CHARS = 4000
EPSILON = 1e-6


def label(lane):
    """The number a robot of the line-up is called by: 01 is the first."""
    return f'{lane + 1:02d}'


def clock(at_s):
    whole = int(math.floor(at_s + EPSILON))
    return f'{whole // 60}:{whole % 60:02d}'


def _number(value, what, low, high, open_low=False):
    try:
        value = None if isinstance(value, bool) or not isinstance(value, (int, float)) else float(value)
    except OverflowError:                      # an integer too large for a float
        value = None
    if value is None or not math.isfinite(value):
        raise ValueError(f'{what}要填一个数')
    value = round(value, 2) + 0.0              # + 0.0: a tiny negative number rounds to -0.0, kept as 0.0
    if value > high or value < low or (open_low and value <= low):
        raise ValueError(f'{what}要{"大于" if open_low else "不小于"} {low:g}、不超过 {high:g} 秒')
    return value


def _text(value, what, limit, required=True):
    if value is None and not required:
        return ''
    if not isinstance(value, str) or (required and not value.strip()) or len(value) > limit:
        raise ValueError(f'{what}要填写，不超过 {limit} 个字' if required else f'{what}不超过 {limit} 个字')
    return value.strip()


def _name(cue):
    return cue['title'] or cue['skill_id']


def clean(plan):
    """``plan`` as it is kept: checked, numbers rounded, cues in the order of the clock. Raises
    ``ValueError`` with a sentence for the person who edits the plan."""
    if not isinstance(plan, dict):
        raise ValueError('多机编排的内容格式不对')
    robots, cues = plan.get('robots', []), plan.get('cues', [])
    if not isinstance(robots, list) or not all(isinstance(robot_id, str) and robot_id for robot_id in robots):
        raise ValueError('参加的机器人要按 01、02……的顺序给出')
    if len(set(robots)) != len(robots):
        raise ValueError('同一台机器人不能占两个编号')
    if len(robots) > MAX_ROBOTS:
        raise ValueError(f'一个任务最多编排 {MAX_ROBOTS} 台机器人')
    if not isinstance(cues, list) or not all(isinstance(cue, dict) for cue in cues):
        raise ValueError('动作要一条一条给出')
    if len(cues) > MAX_CUES:
        raise ValueError(f'一份编排最多 {MAX_CUES} 个动作')
    kept, seen = [], set()
    for cue in cues:
        lane = cue.get('lane')
        if isinstance(lane, bool) or not isinstance(lane, int) or not 0 <= lane < len(robots):
            raise ValueError('有动作排给了不在阵容里的机器人')
        parameters = cue.get('parameters', {})
        if not isinstance(parameters, dict):
            raise ValueError('动作的参数须为 JSON 对象')
        try:
            written = json.dumps(parameters, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError):
            raise ValueError('动作的参数须为 JSON 对象') from None
        if len(written) > MAX_PARAMETERS_CHARS:
            raise ValueError(f'动作的参数太长（超过 {MAX_PARAMETERS_CHARS} 个字符）')
        cue_id = cue.get('id') or 'c' + secrets.token_hex(4)
        if not isinstance(cue_id, str) or len(cue_id) > 40 or cue_id in seen or not cue_id.replace('-', '').replace('_', '').isalnum():
            raise ValueError('动作的标识重复或不合法')
        seen.add(cue_id)
        kept.append({'id': cue_id, 'lane': lane, 'at_s': _number(cue.get('at_s'), '开始时间', 0.0, MAX_AT_S),
                     'skill_id': _text(cue.get('skill_id'), '技能', 100), 'title': _text(cue.get('title'), '动作名称', 100, required=False),
                     'parameters': json.loads(written),
                     'duration_s': _number(cue.get('duration_s', DEFAULT_DURATION_S), '预计用时', 0.0, MAX_DURATION_S, open_low=True)})
    kept.sort(key=lambda cue: (cue['at_s'], cue['lane'], cue['id']))
    for lane in range(len(robots)):
        mine = [cue for cue in kept if cue['lane'] == lane]
        for before, after in zip(mine, mine[1:]):
            if after['at_s'] < before['at_s'] + before['duration_s'] - EPSILON:
                raise ValueError(f'{label(lane)} 号在 {clock(before["at_s"])} 开始的「{_name(before)}」要做 {before["duration_s"]:g} 秒，'
                                 f'还没做完，{clock(after["at_s"])} 的「{_name(after)}」就开始了。一台机器人一次只能做一个动作')
    return {'robots': list(robots), 'cues': kept}


def duration(plan):
    """Seconds from the start to the end of the last action."""
    return round(max((cue['at_s'] + cue['duration_s'] for cue in plan['cues']), default=0.0), 2)


def skills_used(plan, lane):
    return sorted({cue['skill_id'] for cue in plan['cues'] if cue['lane'] == lane})


def lanes_used(plan):
    return sorted({cue['lane'] for cue in plan['cues']})

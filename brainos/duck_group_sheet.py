"""Issue #106: the rehearsal sheet of a group show, written from its score (``brainos.duck_group_score``).

The sheet is for people: the stage manager, whoever tapes the floor, whoever watches a duck. It is made
from the same data the conductor sends, so the two cannot disagree. ``docs/WONDERDUCK_SHOW.md`` is the
sheet for ten ducks (``python scripts/duck_group_show.py sheet``).
"""
from itertools import groupby

from . import duck_group_score as scores

ROLE_NAMES = {'lead': '领舞', 'silent': '静角（最后一拍）', 'left': '左翼', 'right': '右翼'}


def role_of(score, robot):
    who = score['roles']
    if robot == who['lead']:
        return ROLE_NAMES['lead']
    if robot == who['silent']:
        return ROLE_NAMES['silent']
    return ROLE_NAMES['left' if robot in who['left'] else 'right']


def who_is_called(score, robots):
    """A group of ducks as the stage manager would call it."""
    who, robots = score['roles'], sorted(robots)
    numbers = ' '.join(scores.label(robot) for robot in robots)
    chorus = sorted(who['left'] + who['right'])
    if robots == sorted(who['left']):
        return f'左翼（{numbers}）'
    if robots == sorted(who['right']):
        return f'右翼（{numbers}）'
    if robots == chorus:
        return f'两翼（{numbers}）'
    if robots == sorted(chorus + [who['lead']]):
        return f'除 {scores.label(who["silent"])} 外全体'
    return numbers


def calls(score, section_id):
    """The cues of one section as lines: ``0:02 左翼（03 04 05 06）起身``."""
    mine = [cue for cue in score['cues'] if cue['section'] == section_id]
    lines = []
    for (at, action), group in groupby(sorted(mine, key=lambda cue: (cue['at_s'], cue['action'], cue['robot'])),
                                       key=lambda cue: (cue['at_s'], cue['action'])):
        lines.append(f'{scores.clock(at)} {who_is_called(score, [cue["robot"] for cue in group])} {scores.ACTIONS[action][0]}')
    return lines


def markdown(score):
    report = {row['robot']: row for row in scores.validate(score)}
    count, who = score['robot_count'], score['roles']
    trained = [scores.ACTIONS[action][0] for action in scores.actions_used(score) if action in scores.TRAINED]
    out = [f'# 《{score["title"]}》｜{count} 只 WonderDuck 群体展示排练单', '',
           f'**时长 {scores.clock(score["duration_s"])}，{count} 台。** '
           f'{count - 1} 只跳了一整场，{scores.label(who["silent"])} 号从头坐到尾；全场装作演完之后，它一个人起身，拿走最后一拍。', '',
           '这份排练单由时码数据生成（`brainos/duck_group_score.py`），群控发的就是这里的每一条口令。'
           '时间按真机每个动作允许的用时排，不演的小鸭坐着、关节松开。'
           + (f'用到训练出来的技能：{"、".join(trained)}；换成只用出厂动作的版本：`--solo basic`。' if trained
              else '这一版只用出厂动作。'), '',
           '## 站位', '',
           '从观众席看。位置是贴地标用的初值，单位米；首排后按实际动作范围调整。', '',
           '| 编号 | 角色 | 向右 | 向后 |', '|---|---|---:|---:|']
    for robot, (x, y) in enumerate(score['positions']):
        out.append(f'| {scores.label(robot)} | {role_of(score, robot)} | {x:+.2f} | {y:.2f} |')
    out += ['', '## 控场单', '', '时码是主计时器的绝对时间，发令到小鸭起动的延迟首排时量出来再修。', '',
            '| 时码 | 口令 | 逐条发令 | 观众看见什么 |', '|---|---|---|---|']
    for section in score['sections']:
        out.append(f'| {scores.clock(section["start_s"])}–{scores.clock(section["end_s"])} | **{section["title"]}**　“{section["call"]}” '
                   f'| {"<br>".join(calls(score, section["id"]))} | {section["sees"]} |')
    out += ['', '## 每只小鸭', '', '| 编号 | 角色 | 口令数 | 站着的时间 | 最长一次连续站 |', '|---|---|---:|---:|---:|']
    for robot in range(count):
        row = report[robot]
        out.append(f'| {scores.label(robot)} | {role_of(score, robot)} | {row["cues"]} | {row["standing_s"]:g} 秒（{row["standing_share"]:.0%}） '
                   f'| {row["longest_standing_s"]:g} 秒 |')
    out += ['', '## 用到的动作', '', '| 动作 | 技能名 | 排练单给的时间 | 来历 |', '|---|---|---:|---|']
    for action in scores.actions_used(score):
        out.append(f'| {scores.ACTIONS[action][0]} | `{scores.skill_of(action)}` | {scores.seconds(action):g} 秒 '
                   f'| {"训练出来的技能" if action in scores.TRAINED else "出厂动作"} |')
    out += ['', f'每个动作之后留 {score["gap_s"]:g} 秒给发令和站稳。站着空等不超过 {scores.MAX_IDLE_STANDING_S:g} 秒，'
            f'一次连续站不超过 {scores.MAX_STANDING_S:g} 秒，全场站着的时间不超过 {scores.MAX_STANDING_SHARE:.0%}：'
            '这三条是按单只小鸭的真机记录定的保守值，全体联排时要用实测温度确认。', '',
            '## 联排记录', '',
            '日期 ____　实到 ____ / ' + str(count) + '　实测 ____ 分 ____ 秒　全景视频 ____　掉队的小鸭和时码 ____　要调的时码 ____', '']
    return '\n'.join(out)

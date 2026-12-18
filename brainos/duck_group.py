"""Issue #106: a group show of WonderDucks, run from the application (docs/WONDERDUCK_GROUP_SHOW.md).

``duck/group/plan`` gives the score, the rehearsal sheet and the ducks of the account that could take
part; ``duck/group/start`` checks the chosen ducks and starts the conductor; ``duck/group/status`` and
``duck/group/stop`` follow and end it. One show at a time.

Every cue is an ordinary skill run on the duck's own management layer (``robots/run-skill``): the
authorization, a real robot's on-site confirmation, the device's pre-run checks, the operation record
and the run record are the ones a single run has. The confirmations are given once, for the whole show.
"""
import secrets
import threading
import time
from urllib.parse import quote

from . import connector, duck_group_conductor, duck_group_score, duck_group_sheet, robot_caps, robot_model, skill_run
from . import wonderduck_kit
from .errors import CodedError

KIND = 'group_shows'                 # one record per show: what was sent to whom, when, and how it ended
RUN_ENDED = ('succeeded', 'failed', 'stopped', 'cancelled', 'timeout', 'unknown')   # as brainos/run_records.py
LOST_AFTER = 20                      # reads of a run that failed in a row: the duck cannot be followed any more
READ_TIMEOUT_S = 3
CLOSE_WAIT_S = 30                    # on exit: the ducks are stopped and asked to sit before the store closes
REAL_NEEDS = '演出里有真机：开始前要确认现场有人看着每一台、场地里没有人和障碍物、急停够得着'
INTERRUPTED = '应用在这场演出结束之前退出了，之后发生了什么没有记下来'


def is_wonderduck(robot):
    product = robot_model.of(robot)
    if product is None:
        return False
    return robot_model.key(product) == robot_model.key({'vendor': wonderduck_kit.VENDOR, 'model': wonderduck_kit.MODEL})


class PlatformStage:
    """The conductor's stage: the application's own skill runs."""

    def __init__(self, platform, confirmations):
        self.platform, self.confirmations = platform, dict(confirmations)

    def _robot(self, robot_id):
        try:
            return self.platform.store.get('robots', robot_id)
        except ValueError:
            raise duck_group_conductor.StageError('这台机器人已经不在账号里了', maybe_running=True) from None

    def check(self, robot_id, actions):
        try:
            robot = self.platform.store.get('robots', robot_id)
        except ValueError:
            return '找不到这台机器人'
        if not is_wonderduck(robot):
            return '这台机器人不是 WonderDuck'
        if not robot.get('endpoint'):
            return '没有接入管理层，不能让它做动作'
        if not skill_run.is_simulated(robot) and self.confirmations.get('onsite_confirmed') is not True:
            return REAL_NEEDS
        try:
            self.platform.connect_robot({'robot_id': robot_id})
        except (ValueError, CodedError, OSError) as exc:
            return f'连不上：{str(exc)[:200]}'
        robot = self.platform.store.get('robots', robot_id)
        if robot.get('estop_latched') is True:
            return '急停已锁存，要先解除'
        installed = robot_caps.installed_skills(robot)
        if not installed.get('available'):
            return str(installed.get('error') or '读不到已安装的技能')[:200]
        have = {item['id'] for item in installed['items'] if item.get('compatible')}
        missing = [duck_group_score.ACTIONS[action][0] for action in actions if duck_group_score.skill_of(action) not in have]
        return f'没有装这些技能：{"、".join(missing)}' if missing else ''

    def start(self, robot_id, action, request_id):
        robot = self._robot(robot_id)
        try:
            operation = self.platform.run_robot_skill({
                'robot_id': robot_id, 'project_id': robot.get('project_id'), 'skill_id': duck_group_score.skill_of(action),
                'request_id': request_id[:100], 'parameters': {}, **self.confirmations})
        except (ValueError, CodedError, OSError) as exc:      # refused before anything was sent to the duck
            raise duck_group_conductor.StageError(str(exc)[:300]) from None
        if operation.get('status') == 'accepted' and isinstance(operation.get('run_id'), str):
            return {'operation_id': operation['id'], 'run_id': operation['run_id'], 'misses': 0}
        # 'unknown': the request may have reached the duck and its answer was lost; 'rejected' and 'failed' did not start
        raise duck_group_conductor.StageError(str(operation.get('error') or '设备没有接受这个动作')[:300],
                                              maybe_running=operation.get('status') not in ('rejected', 'failed'))

    def poll(self, robot_id, handle):
        robot = self._robot(robot_id)
        try:
            run = connector.call(robot.get('endpoint', ''), '/v2/runs/' + quote(handle['run_id'], safe=''), robot.get('token', ''),
                                 timeout=READ_TIMEOUT_S)
        except connector.DeviceError as exc:
            handle['misses'] += 1
            if handle['misses'] >= LOST_AFTER:
                raise duck_group_conductor.StageError(f'连续读不到这台小鸭：{str(exc)[:200]}', maybe_running=True) from None
            return {'done': False}
        handle['misses'] = 0
        status = run.get('status') if isinstance(run, dict) else None
        if status == 'succeeded':
            return {'done': True, 'ok': True}
        if status in RUN_ENDED or (isinstance(run, dict) and run.get('ended_at')):
            return {'done': True, 'ok': False, 'error': str(run.get('error') or run.get('stop_reason') or f'动作没有做完（{status}）')[:300]}
        return {'done': False}

    def stop(self, robot_id):
        """``''`` when the duck confirmed the stop, else what is known."""
        robot = self._robot(robot_id)
        operation = self.platform.stop_robot({'robot_id': robot_id, 'project_id': robot.get('project_id')})
        return '' if operation.get('status') == 'accepted' else str(operation.get('error') or '没有确认停止')[:300]


class GroupShows:
    def __init__(self, platform):
        self.platform, self._lock, self._current = platform, threading.Lock(), None
        self._starting = False
        self.time_scale = 1.0            # a test runs the show clock faster; the application never changes it
        self.late_out_s = duck_group_conductor.LATE_OUT_S

    # ------------------------------------------------------------------ what could be shown
    def ducks(self):
        """The WonderDucks of the account, real ones first, each with whether it can be sent anything."""
        found = []
        for robot in self.platform.store.list('robots'):
            if not is_wonderduck(robot):
                continue
            found.append({'id': robot['id'], 'name': str(robot.get('name') or ''), 'simulated': skill_run.is_simulated(robot),
                          'connected': bool(robot.get('endpoint')) and robot.get('status') == 'connected'})
        return sorted(found, key=lambda duck: (duck['simulated'], duck['name'], duck['id']))

    def plan(self, p):
        ducks = self.ducks()
        ready = [duck for duck in ducks if duck['connected']]
        count = p.get('count')
        if count is None:
            count = max(duck_group_score.MIN_ROBOTS, min(duck_group_score.DEFAULT_ROBOTS, len(ready)))
        score = duck_group_score.build(count, p.get('solo') or 'trained')
        return {'score': score, 'sheet': duck_group_sheet.markdown(score), 'ducks': ducks, 'ready': len(ready),
                'enough': len(ready) >= duck_group_score.MIN_ROBOTS, 'current': self.status({})['show']}

    # ------------------------------------------------------------------ one show
    def _keep(self, conductor, home):
        view = conductor.view()
        self.platform.store.put(KIND, {**view, 'project_id': home})
        self.platform.audit('duck.group_show', {'show_id': view['id'], 'state': view['state'], 'robots': view['robot_count'],
                                               **{key: view['summary'][key] for key in ('succeeded', 'failed', 'skipped', 'out')}},
                            home)

    def _busy(self):
        if getattr(self.platform, 'task_groups', None) is not None and self.platform.task_groups.active():
            raise ValueError('任务的多机运行正在进行，先等它结束或停止它')    # issue #108: a robot follows one clock
        return self._starting or (self._current is not None and self._current.state == 'running')

    def start(self, p):
        robot_ids = p.get('robot_ids')
        if not isinstance(robot_ids, list) or not all(isinstance(robot_id, str) and robot_id for robot_id in robot_ids):
            raise ValueError('要给出参加演出的小鸭，按编号 01、02……的顺序')
        if p.get('hardware_authorized') is not True:
            raise CodedError('群体演出会让每一台小鸭运动，需要先授权', 'authorization_required')
        score = duck_group_score.build(len(robot_ids), p.get('solo') or 'trained')
        robots = [self.platform.store.get('robots', robot_id) for robot_id in robot_ids]
        confirmations = {'hardware_authorized': True}
        if any(not skill_run.is_simulated(robot) for robot in robots):
            if p.get('onsite_confirmed') is not True:
                raise CodedError(REAL_NEEDS, 'onsite_confirmation_required')
            confirmations['onsite_confirmed'] = True
        with self._lock:
            if self._busy():
                raise ValueError('已经有一场群体演出在进行，先等它结束或停止它')
            self._starting = True
        try:
            home = robots[0].get('project_id')
            show_id = f'gs-{time.strftime("%Y%m%d-%H%M%S")}-{secrets.token_hex(2)}'
            conductor = duck_group_conductor.Conductor(
                PlatformStage(self.platform, confirmations), score, robot_ids, show_id, time_scale=self.time_scale,
                late_out_s=self.late_out_s, on_end=lambda ended: self._keep(ended, home))
            problems = conductor.check()                 # talks to every duck: not under the lock
            if problems:
                names = {robot['id']: str(robot.get('name') or robot['id']) for robot in robots}
                lines = [f'{duck_group_score.label(robot_ids.index(robot_id))} 号（{names[robot_id]}）：{reason}'
                         for robot_id, reason in problems.items()]
                raise ValueError('有小鸭还不能上场，演出没有开始。' + '；'.join(lines))
            with self._lock:
                # kept before the first cue, so that the record of a show that ends at once is never overwritten by this one
                self.platform.store.put(KIND, {**conductor.view(), 'state': 'running', 'started_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
                                               'project_id': home})
                self._current = conductor
                view = conductor.start()
        finally:
            with self._lock:
                self._starting = False
        return {'show': view}

    def status(self, p):
        with self._lock:
            conductor = self._current
        if conductor is not None:
            return {'show': conductor.view()}
        latest = max(self.platform.store.list(KIND), key=lambda record: str(record.get('started_at') or ''), default=None)
        if latest is not None and latest.get('state') == 'running':      # kept by an application that is gone
            latest = {**latest, 'state': 'interrupted', 'stop_reason': INTERRUPTED}
        return {'show': latest}

    def stop(self, p):
        with self._lock:
            conductor = self._current
        if conductor is None:
            raise ValueError('现在没有群体演出在进行')
        return {'show': conductor.stop(str(p.get('reason') or duck_group_conductor.STOPPED_BY_PERSON))}

    def close(self):
        with self._lock:
            conductor = self._current
        if conductor is not None and conductor.state == 'running':
            conductor.stop('应用退出了')
            conductor.wait(CLOSE_WAIT_S)

"""Issue #108: a task arranges several robots on one clock (docs/TASK_GROUP.md).

Until now a task was done with one robot. A task can now have a *line-up* of robots of the account, of
any brands and models, numbered 01, 02 … in the order chosen, and a plan that says which robot starts
which of its installed skills at which second (:mod:`brainos.task_group_plan`). Running the plan sends
every cue at its time (:mod:`brainos.task_group_conductor`).

Every cue is an ordinary skill run on the robot's own management layer (``robots/run-skill``): the
authorization, a real robot's on-site confirmation, the device's own checks, the operation record and
the run record are the ones a single run has. The confirmations are given once, for the whole run.

Requests (all for the task ``project_id``): ``task-group/view`` (line-up, plan, the robots of the account
that could join, the run under way or the last one), ``task-group/skills`` (what each robot of the
line-up has installed; reads the devices), ``task-group/save`` (the whole plan), ``task-group/start``,
``task-group/status``, ``task-group/stop``. One multi-robot run at a time in the account.

The line-up is kept apart from the robot a task was created with (issue #42) and from the rule that a
task binds applications of one brand and model (issue #50): neither is changed here.
"""
import secrets
import threading
import time

from . import robot_caps, robot_model, robot_scope, skill_run, task_group_conductor, task_group_plan
from .duck_group import PlatformStage as SkillRunStage
from .errors import CodedError

KIND = 'task_groups'                 # one record per task: its line-up and its plan
RUNS = 'task_group_runs'             # one record per run: what was sent to whom, when, and how it ended
CLOSE_WAIT_S = 30                    # on exit: the robots are stopped before the store closes
SKILLS_WAIT_S = 20                   # reading what the robots have installed, all at once
RUNS_SHOWN = 5
NOT_A_TASK = '这个任务已经不在了，可能已经被删除；请刷新页面'
REAL_NEEDS = '编排里有真机：开始前要确认现场有人看着每一台、场地里没有人和障碍物、急停够得着'
INTERRUPTED = '应用在这次运行结束之前退出了，之后发生了什么没有记下来'
BUSY = '已经有一次多机运行在进行，先等它结束或停止它'
KEPT_WAIT_S = 5.0
SHOW_BUSY = '小鸭群体演出正在进行，先等它结束或停止它'
CLOSING = '应用正在退出，没有开始'
RUNNING_HERE = '这个任务的多机运行正在进行；请先点「全部停止」，等它停下再删除'


def record_id(task_id):
    return 'tgroup-' + task_id


class PlanStage(SkillRunStage):
    """The conductor's stage: the application's own skill runs, for a robot of any brand and model.
    Following a run and stopping a robot are those of the duck show."""

    def check(self, robot_id, skill_ids):
        try:
            robot = self.platform.store.get('robots', robot_id)
        except ValueError:
            return '这台机器人已经不在账号里了'
        if not robot.get('endpoint'):
            return '没有接入管理层，不能让它做动作'
        if not skill_run.is_simulated(robot) and self.confirmations.get('onsite_confirmed') is not True:
            return REAL_NEEDS
        try:
            self.platform.connect_robot({'robot_id': robot_id})
        except (ValueError, CodedError, OSError) as exc:
            return f'连不上：{str(exc)[:200]}'
        robot = self.platform.store.get('robots', robot_id)
        if robot.get('status') != 'connected':
            return f'连不上：{str(robot.get("error") or "没有连接")[:200]}'
        if robot.get('estop_latched') is True:
            return '急停已锁存，要先解除'
        installed = robot_caps.installed_skills(robot)
        if not installed.get('available'):
            return str(installed.get('error') or '读不到已安装的技能')[:200]
        have = {item['id'] for item in installed['items'] if item.get('compatible')}
        missing = [skill_id for skill_id in skill_ids if skill_id not in have]
        return f'没有装这些技能：{"、".join(missing)}' if missing else ''

    def start(self, robot_id, cue, request_id):
        robot = self._robot(robot_id)
        try:
            operation = self.platform.run_robot_skill({
                'robot_id': robot_id, 'project_id': robot.get('project_id'), 'skill_id': cue['skill_id'],
                'request_id': request_id[:100], 'parameters': dict(cue.get('parameters') or {}), **self.confirmations})
        except (ValueError, CodedError, OSError) as exc:      # refused before anything was sent to the robot
            raise task_group_conductor.StageError(str(exc)[:300]) from None
        if operation.get('status') == 'accepted' and isinstance(operation.get('run_id'), str):
            return {'operation_id': operation['id'], 'run_id': operation['run_id'], 'misses': 0}
        # 'unknown': the request may have reached the robot and its answer was lost; 'rejected' and 'failed' did not start
        raise task_group_conductor.StageError(str(operation.get('error') or '设备没有接受这个动作')[:300],
                                              maybe_running=operation.get('status') not in ('rejected', 'failed'))


class TaskGroups:
    def __init__(self, platform):
        self.platform, self.store = platform, platform.store
        self._lock, self._current, self._task_id, self._starting = threading.Lock(), None, None, False
        self._closed, self._starting_for = False, None
        self.time_scale = 1.0            # a test runs the clock faster; the application never changes it
        self.late_out_s = task_group_conductor.LATE_OUT_S
        self.countdown_s = task_group_conductor.COUNTDOWN_S

    # ------------------------------------------------------------------ what is kept
    def _task(self, p):
        key = p.get('project_id') if isinstance(p, dict) else None
        if not isinstance(key, str) or not key or robot_scope.is_home(key):
            raise ValueError(NOT_A_TASK)
        try:
            return self.platform.project(key)
        except ValueError:
            raise ValueError(NOT_A_TASK) from None

    def _plan(self, task_id):
        try:
            record = self.store.get(KIND, record_id(task_id))
        except ValueError:
            return {'robots': [], 'cues': [], 'updated_at': ''}
        return {'robots': list(record.get('robots') or []), 'cues': list(record.get('cues') or []),
                'updated_at': str(record.get('updated_at') or '')}

    def _robots(self):
        return {robot['id']: robot for robot in self.store.list('robots')}

    @staticmethod
    def _fact(robot):
        product = robot_model.of(robot)
        return {'id': robot['id'], 'name': str(robot.get('name') or ''), 'product': product,
                'product_label': robot_model.label(product), 'simulated': skill_run.is_simulated(robot),
                'connected': bool(robot.get('endpoint')) and robot.get('status') == 'connected'}

    def _running(self, task_id=None):
        """The conductor under way (of ``task_id`` when one is given), or None. A run is under way until its
        record is kept: a task deleted, or a run started, between the last cue and the record would lose it."""
        conductor = self._current
        if conductor is None or conductor.kept.is_set():
            return None
        return conductor if task_id in (None, self._task_id) else None

    def _run_view(self, task_id):
        with self._lock:
            conductor = self._current if self._task_id == task_id else None
        if conductor is not None:
            return conductor.view()
        latest = max((record for record in self.store.list(RUNS) if record.get('project_id') == task_id),
                     key=lambda record: str(record.get('started_at') or ''), default=None)
        if latest is not None and latest.get('state') == 'running':      # kept by an application that is gone
            latest = {**latest, 'state': 'interrupted', 'stop_reason': INTERRUPTED}
        return latest

    def view(self, p):
        task = self._task(p)
        plan, robots = self._plan(task['id']), self._robots()
        lineup = [{**self._fact(robots[robot_id]), 'label': task_group_plan.label(lane)} if robot_id in robots else
                  {'id': robot_id, 'label': task_group_plan.label(lane), 'gone': True, 'name': '', 'product': None,
                   'product_label': '', 'simulated': False, 'connected': False}
                  for lane, robot_id in enumerate(plan['robots'])]
        account = sorted((self._fact(robot) for robot in robots.values()), key=lambda fact: (fact['name'], fact['id']))
        with self._lock:
            elsewhere = self._running() is not None and self._task_id != task['id']
        return {'project_id': task['id'], 'robots': lineup, 'cues': plan['cues'], 'updated_at': plan['updated_at'],
                'duration_s': task_group_plan.duration(plan), 'account_robots': account, 'run': self._run_view(task['id']),
                'busy_elsewhere': elsewhere,
                'limits': {'robots': task_group_plan.MAX_ROBOTS, 'cues': task_group_plan.MAX_CUES,
                           'default_duration_s': task_group_plan.DEFAULT_DURATION_S}}

    def skills(self, p):
        """What each connected robot of the line-up has installed. Read-only requests to the devices, all at once."""
        task = self._task(p)
        robots, answers, threads = self._robots(), {}, []

        def read(robot):
            found = robot_caps.installed_skills(robot)
            answers[robot['id']] = {'available': bool(found.get('available')), 'error': found.get('error') or '',
                                    'items': [{key: item.get(key) for key in ('id', 'title', 'summary', 'version', 'compatible', 'parameters')}
                                              for item in found.get('items', [])]}

        for robot_id in self._plan(task['id'])['robots']:
            robot = robots.get(robot_id)
            if robot is None:
                answers[robot_id] = {'available': False, 'items': [], 'error': '这台机器人已经不在账号里了'}
            elif not robot.get('endpoint') or robot.get('status') != 'connected':
                answers[robot_id] = {'available': False, 'items': [], 'error': '这台机器人还没有连接，读不到它的技能'}
            else:
                answers[robot_id] = {'available': False, 'items': [], 'error': '读取已安装技能超时'}
                thread = threading.Thread(target=read, args=(robot,), name='nx-task-group-skills', daemon=True)
                threads.append(thread)
                thread.start()
        deadline = time.monotonic() + SKILLS_WAIT_S
        for thread in threads:
            thread.join(max(0.0, deadline - time.monotonic()))
        return {'project_id': task['id'], 'skills': dict(answers)}

    def save(self, p):
        """Keep the whole plan of the task (line-up and cues). Refused while the task's plan is running."""
        task = self._task(p)
        plan = task_group_plan.clean({'robots': p.get('robots', []), 'cues': p.get('cues', [])})
        robots = self._robots()
        before = self._plan(task['id'])
        for robot_id in plan['robots']:
            if robot_id not in robots and robot_id not in before['robots']:      # one that was deleted since may stay until it is taken out
                raise ValueError('找不到所选的机器人，它可能已经被删除；请重新选择')
        with self._lock:
            if (self._starting and self._starting_for == task['id']) or self._running(task['id']) is not None:
                raise ValueError('这份编排正在运行，结束或停止之后才能修改')
            with self.store.atomic():
                self._task(p)                                                    # not for a task deleted meanwhile
                self.store.put(KIND, {'id': record_id(task['id']), 'project_id': task['id'], **plan,
                                      'updated_at': time.strftime('%Y-%m-%dT%H:%M:%S%z')})
        self.platform.audit('task.group_saved', {'robots': len(plan['robots']), 'cues': len(plan['cues'])}, task['id'])
        return self.view({'project_id': task['id']})

    # ------------------------------------------------------------------ one run
    def _keep(self, conductor, task_id):
        view = conductor.view()
        self.store.put(RUNS, {**view, 'project_id': task_id})
        self.platform.audit('task.group_run', {'run_id': view['id'], 'state': view['state'], 'robots': view['robot_count'],
                                              **{key: view['summary'][key] for key in ('succeeded', 'failed', 'skipped', 'out')}},
                            task_id)

    def active(self):
        """Whether a multi-robot run is under way or about to start (asked by the duck show, brainos/duck_group.py)."""
        return self._starting or self._running() is not None

    def refuse_removal(self, task_id):
        """Before a task is deleted (brainos/task_remove.py): not while its plan is running or about to."""
        with self._lock:
            if (self._starting and self._starting_for == task_id) or self._running(task_id) is not None:
                raise ValueError(RUNNING_HERE)

    def _refuse_during_a_show(self):
        """A robot follows one clock: not while a duck show (issue #106) is under way or starting. Asked
        under the show's own lock, after ``_starting`` is set here, so of two starts at once one is refused."""
        shows = self.platform.group_shows
        with shows._lock:
            if shows._starting or (shows._current is not None and shows._current.state == 'running'):
                raise ValueError(SHOW_BUSY)

    def start(self, p):
        task = self._task(p)
        if p.get('hardware_authorized') is not True:
            raise CodedError('多机运行会让每一台机器人运动，需要先授权', 'authorization_required')
        with self._lock:
            if self._closed:
                raise ValueError(CLOSING)
            if self.active():
                raise ValueError(BUSY)
            self._starting, self._starting_for = True, task['id']
        try:
            self._refuse_during_a_show()
            plan = self._plan(task['id'])                # read once nothing can change it any more: save() is refused from here on
            if not plan['cues']:
                raise ValueError('这份编排里还没有动作，先给机器人排上动作')
            robots, used = self._robots(), task_group_plan.lanes_used(plan)
            gone = [task_group_plan.label(lane) for lane in used if plan['robots'][lane] not in robots]
            if gone:
                raise ValueError(f'{"、".join(gone)} 号机器人已经不在账号里了，先把它换掉或者删掉它的动作')
            confirmations = {'hardware_authorized': True}
            if any(not skill_run.is_simulated(robots[plan['robots'][lane]]) for lane in used):
                if p.get('onsite_confirmed') is not True:
                    raise CodedError(REAL_NEEDS, 'onsite_confirmation_required')
                confirmations['onsite_confirmed'] = True
            run_id = f'tgr-{time.strftime("%Y%m%d-%H%M%S")}-{secrets.token_hex(2)}'
            conductor = task_group_conductor.Conductor(
                PlanStage(self.platform, confirmations), plan, run_id, time_scale=self.time_scale,
                late_out_s=self.late_out_s, countdown_s=self.countdown_s, on_end=lambda ended: self._keep(ended, task['id']))
            problems = conductor.check()                 # talks to every robot: not under the lock
            if problems:
                lines = [f'{task_group_plan.label(plan["robots"].index(robot_id))} 号（{robots[robot_id].get("name") or robot_id}）：{reason}'
                         for robot_id, reason in problems.items()]
                raise ValueError('有机器人还不能开始，运行没有开始。' + '；'.join(lines))
            # The lock that deleting a task holds from its checks to its last delete (brainos/task_remove.py), taken
            # first as there: the task cannot go between the look below and the first cue.
            with self.platform.engineering.lock, self._lock:
                if self._closed:                         # the application began to exit while the robots were being checked
                    raise ValueError(CLOSING)
                self._task(p)                            # and not for a task deleted meanwhile
                # kept before the first cue, so that the record of a run that ends at once is never overwritten by this one
                self.store.put(RUNS, {**conductor.view(), 'state': 'running', 'started_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
                                      'project_id': task['id']})
                self._current, self._task_id = conductor, task['id']
                view = conductor.start()
        finally:
            with self._lock:
                self._starting, self._starting_for = False, None
        return {'run': view}

    def status(self, p):
        return {'run': self._run_view(self._task(p)['id'])}

    def stop(self, p):
        task = self._task(p)
        with self._lock:
            conductor = self._current if self._task_id == task['id'] else None
        if conductor is None or conductor.state != 'running':
            raise ValueError('这个任务现在没有多机运行在进行')
        return {'run': conductor.stop(str(p.get('reason') or task_group_conductor.STOPPED_BY_PERSON))}

    def history(self, p):
        """The last runs of the task, newest first, without their cues."""
        task = self._task(p)
        runs = sorted((record for record in self.store.list(RUNS) if record.get('project_id') == task['id']),
                      key=lambda record: str(record.get('started_at') or ''), reverse=True)[:RUNS_SHOWN]
        return {'runs': [{key: run.get(key) for key in ('id', 'state', 'started_at', 'ended_at', 'duration_s', 'robot_count', 'summary', 'stop_reason')}
                         for run in runs]}

    def close(self):
        with self._lock:
            self._closed = True                          # a start that is still checking its robots will not begin
            conductor = self._current
        if conductor is not None and conductor.state == 'running':
            conductor.stop('应用退出了')
            conductor.wait(CLOSE_WAIT_S)
        if conductor is not None:
            conductor.kept.wait(KEPT_WAIT_S)             # its record is written before the store closes

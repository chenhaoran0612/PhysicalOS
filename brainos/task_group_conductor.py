"""Issue #108: one clock sends the cues of a task's plan to several robots (docs/TASK_GROUP.md).

The general form of the conductor of issue #106 (:mod:`brainos.duck_group_conductor`), for robots of any
brand and model. It knows nothing about robots. A *stage* does the talking: ``check(robot_id, skill_ids)``
says why a robot cannot take part (``''`` when it can), ``start(robot_id, cue, request_id)`` starts the
skill of one cue and returns a handle, ``poll(robot_id, handle)`` says whether it ended and how,
``stop(robot_id)`` stops a robot.

How a run is conducted:

* each robot has its own thread and its own list of cues, so a robot that answers slowly delays nobody;
* a cue is sent when the clock reaches it and the robot's previous action has ended. What it was late by
  is kept with the cue. No cue is ever sent early or twice;
* a robot whose action fails, is refused, or that reaches a cue more than ``late_out_s`` late is *out*:
  its remaining cues are skipped and the others go on. When it may still be moving it is stopped;
* ``stop()`` ends the run for everybody: nothing more is sent and a robot in the middle of an action is
  stopped. A stop that a robot did not confirm is kept with that robot (``stop_error``).

Unlike the duck show, a robot that is out is not sent anything afterwards (the conductor does not know
which skill would be safe for a robot it knows nothing about): it is stopped and left to its own
management layer.
"""
import threading
import time

from . import task_group_plan as plans
from .duck_group_conductor import StageError       # the same error for both conductors: a stage serves either

LATE_OUT_S = 15.0        # later than this at a cue: the robot is out of step for good
RUN_GRACE_S = 120.0      # an action is waited for its planned seconds and this long on top
COUNTDOWN_S = 3.0
POLL_S = 0.25
HALT_WAIT_S = 10.0       # after a stop: how long the stopped action is given to end
ENDED = ('finished', 'stopped')
STOPPED_BY_PERSON = '运行被停止'
STATUSES = ('pending', 'sent', 'running', 'succeeded', 'failed', 'skipped')


def _now():
    return time.strftime('%Y-%m-%dT%H:%M:%S%z')


class Conductor:
    def __init__(self, stage, plan, run_id, *, time_scale=1.0, countdown_s=COUNTDOWN_S, late_out_s=LATE_OUT_S,
                 poll_s=POLL_S, run_grace_s=RUN_GRACE_S, on_end=None):
        plan = plans.clean(plan)
        if not plan['cues']:
            raise ValueError('这份编排里还没有动作')
        if not isinstance(time_scale, (int, float)) or isinstance(time_scale, bool) or time_scale <= 0:
            raise ValueError('time_scale 必须大于 0')
        self.stage, self.plan, self.robots, self.id = stage, plan, list(plan['robots']), run_id
        self.scale, self.countdown_s, self.late_out_s = float(time_scale), countdown_s, late_out_s
        self.poll_s, self.run_grace_s, self.on_end = poll_s, run_grace_s, on_end
        self.duration_s = plans.duration(plan)
        self._lock, self._stop = threading.RLock(), threading.Event()
        self._threads, self._t0, self._handles, self.record_error = [], None, {}, ''
        self.state, self.stop_reason, self.started_at, self.ended_at = 'ready', '', '', ''
        self._cues = [{**cue, 'status': 'pending'} for cue in plan['cues']]
        used = plans.lanes_used(plan)
        self.kept = threading.Event()          # set once the run has ended and its record was kept (or could not be)
        self._lanes = [{'robot_id': robot_id, 'label': plans.label(lane), 'state': 'ready' if lane in used else 'idle',
                        'reason': '', 'acting': False} for lane, robot_id in enumerate(self.robots)]

    # ------------------------------------------------------------------ before the run
    def check(self):
        """Why each robot cannot take part: ``{robot_id: reason}``; empty when all of them can. A robot of
        the line-up that has no cue is not asked anything."""
        problems = {}
        for lane in plans.lanes_used(self.plan):
            robot_id = self.robots[lane]
            try:
                reason = self.stage.check(robot_id, plans.skills_used(self.plan, lane))
            except Exception as exc:           # a stage that breaks must not start a run
                reason = f'检查没有做完：{exc}'
            if reason:
                problems[robot_id] = reason
        return problems

    # ------------------------------------------------------------------ the clock
    def clock(self):
        """Seconds of the run; negative during the countdown."""
        return 0.0 if self._t0 is None else (time.monotonic() - self._t0) * self.scale

    def _sleep_until(self, at_s):
        """Wait for the clock; ``False`` when the run was stopped first."""
        while not self._stop.is_set():
            left = (at_s - self.clock()) / self.scale
            if left <= 0:
                return True
            self._stop.wait(min(left, 0.5))
        return False

    # ------------------------------------------------------------------ running
    def start(self):
        with self._lock:
            if self.state != 'ready':
                raise ValueError('这次运行已经开始过了')
            self.state, self.started_at = 'running', _now()
            self._t0 = time.monotonic() + self.countdown_s / self.scale
        for lane in plans.lanes_used(self.plan):
            thread = threading.Thread(target=self._perform, args=(lane,), name=f'nx-task-group-{lane}', daemon=True)
            self._threads.append(thread)
            thread.start()
        threading.Thread(target=self._finish, name='nx-task-group-end', daemon=True).start()
        return self.view()

    def _finish(self):
        for thread in self._threads:
            thread.join()
        with self._lock:
            self.state, self.ended_at = ('stopped' if self._stop.is_set() else 'finished'), _now()
        try:
            if self.on_end is not None:
                self.on_end(self)
        except Exception as exc:               # keeping the record must not take the conductor down; it is said in the view
            self.record_error = f'这次运行的记录没有存下来：{exc}'[:300]
        finally:
            self.kept.set()                    # from here on nothing of this run is written any more

    def wait(self, timeout=None):
        end = None if timeout is None else time.monotonic() + timeout
        while self.state not in ENDED:
            if end is not None and time.monotonic() >= end:
                return False
            time.sleep(0.02)
        return True

    def stop(self, reason=STOPPED_BY_PERSON):
        """End the run for every robot. Returns at once; the robots are stopped by their own threads."""
        with self._lock:
            if self.state != 'running':
                return self.view()
            self.stop_reason = str(reason)[:200]
        self._stop.set()
        return self.view()

    # ------------------------------------------------------------------ one robot
    def _mine(self, lane):
        return [cue for cue in self._cues if cue['lane'] == lane]

    def _set(self, target, **fields):
        with self._lock:
            target.update(fields)

    def _act(self, lane, cue):
        """Send one cue and wait for its end. Returns ``(problem, maybe_running)``: ``''`` when it went
        through; otherwise why not, and whether the robot may still be doing it."""
        robot, robot_id = self._lanes[lane], self.robots[lane]
        if self._stop.is_set():                    # a stop that landed after the clock was read: nothing is sent
            return self.stop_reason or STOPPED_BY_PERSON, False
        self._set(cue, status='sent', called_s=round(self.clock(), 2))
        self._set(robot, acting=True)
        try:
            try:
                handle = self.stage.start(robot_id, dict(cue), f'{self.id}-{cue["id"]}')
            except StageError as exc:
                return (str(exc) or '没有发出去'), exc.maybe_running
            except Exception as exc:               # a stage that breaks: the robot may have got the cue
                return f'发令时出错：{exc}', True
            self._set(cue, status='running', accepted_s=round(self.clock(), 2),
                      **({'operation_id': handle['operation_id']} if isinstance(handle, dict) and handle.get('operation_id') else {}))
            with self._lock:
                self._handles[lane] = handle
            waited = cue['duration_s'] + self.run_grace_s
            limit = time.monotonic() + waited / self.scale
            while True:
                if self._stop.is_set():
                    return self.stop_reason or STOPPED_BY_PERSON, True
                try:
                    answer = self.stage.poll(robot_id, handle)
                except StageError as exc:
                    return (str(exc) or '读不到这个动作的结果'), True
                except Exception as exc:
                    return f'读结果时出错：{exc}', True
                if answer.get('done'):
                    return ('' if answer.get('ok') else (str(answer.get('error') or '') or '动作没有做完')), False
                if time.monotonic() >= limit:
                    return f'等了 {waited:g} 秒动作还没有结束', True
                self._stop.wait(self.poll_s / self.scale)
        finally:
            self._set(robot, acting=False)

    def _halt(self, lane):
        """Stop a robot that may be in the middle of an action and wait until that action has ended."""
        robot, robot_id = self._lanes[lane], self.robots[lane]
        try:
            problem = self.stage.stop(robot_id)
        except Exception as exc:
            problem = f'停止没有发出去：{exc}'
        if problem:
            self._set(robot, stop_error=str(problem)[:300])
        with self._lock:
            handle = self._handles.get(lane)
        if handle is None:
            return
        limit = time.monotonic() + HALT_WAIT_S / self.scale
        while time.monotonic() < limit:
            try:
                if self.stage.poll(robot_id, handle).get('done'):
                    return
            except Exception:                      # it cannot be read: what is known is already kept with the robot
                return
            time.sleep(self.poll_s / self.scale)

    def _out(self, lane, reason, cue=None, maybe_running=False):
        """The run is over for this robot: say why, skip what is left, and stop it when it may be moving."""
        robot = self._lanes[lane]
        stopping = self._stop.is_set()
        with self._lock:
            if cue is not None:
                cue.update(status='failed', error=reason[:300], ended_s=round(self.clock(), 2))
            for later in self._mine(lane):
                if later['status'] == 'pending':
                    later.update(status='skipped', error=(self.stop_reason or STOPPED_BY_PERSON) if stopping else f'{robot["label"]} 号已经退出')
            robot.update(state='stopped' if stopping else 'out', reason=reason[:300])
        if maybe_running:
            self._halt(lane)

    def _perform(self, lane):
        robot, cue = self._lanes[lane], None
        try:
            for cue in self._mine(lane):
                if not self._sleep_until(cue['at_s']):
                    return self._out(lane, self.stop_reason or STOPPED_BY_PERSON)
                late = self.clock() - cue['at_s']
                if late > self.late_out_s:
                    return self._out(lane, f'{plans.clock(cue["at_s"])} 的动作已经晚了 {late:.0f} 秒，跟不上了')
                self._set(cue, late_s=round(max(late, 0.0), 2))
                problem, maybe_running = self._act(lane, cue)
                if problem:
                    sent = cue.get('status') != 'pending'
                    return self._out(lane, problem, cue if sent else None, maybe_running)
                self._set(cue, status='succeeded', ended_s=round(self.clock(), 2))
                with self._lock:
                    self._handles.pop(lane, None)
            self._set(robot, state='done')
        except Exception as exc:                   # nothing may leave a robot's thread dead and its robot forgotten
            try:
                self._out(lane, f'群控内部出错：{exc}', cue if cue is not None and cue.get('status') in ('sent', 'running') else None, True)
            except Exception as again:
                self._set(robot, state='out', reason=f'群控内部出错：{exc}；收尾也没有做完：{again}'[:300])

    # ------------------------------------------------------------------ what happened
    def view(self):
        with self._lock:
            cues = [dict(cue) for cue in self._cues]
            robots = [dict(robot) for robot in self._lanes]
            state = self.state
        sent = [cue for cue in cues if 'late_s' in cue]
        counted = {status: sum(1 for cue in cues if cue['status'] == status) for status in STATUSES}
        return {'id': self.id, 'state': state, 'robot_count': len(robots), 'duration_s': self.duration_s,
                'clock_s': round(min(self.clock(), self.duration_s) if state == 'running' else 0.0, 1),
                'started_at': self.started_at, 'ended_at': self.ended_at, 'stop_reason': self.stop_reason,
                'record_error': self.record_error, 'robots': robots, 'cues': cues,
                'summary': {**counted, 'out': [robot['label'] for robot in robots if robot['state'] == 'out'],
                            'look_at': [robot['label'] for robot in robots if robot.get('stop_error')],
                            'latest_s': round(max((cue['late_s'] for cue in sent), default=0.0), 2),
                            'last_ended_s': round(max((cue.get('ended_s', 0.0) for cue in cues), default=0.0), 2)}}

"""Issue #106: one clock sends the cues of a group show to every duck (docs/WONDERDUCK_GROUP_SHOW.md).

The conductor knows nothing about robots. A *stage* does the talking: ``check(robot_id, actions)`` says why
a duck cannot take part (``''`` when it can), ``start(robot_id, action, request_id)`` starts one action and
returns a handle, ``poll(robot_id, handle)`` says whether it ended and how, ``stop(robot_id)`` stops a duck.
``brainos.duck_group.PlatformStage`` is the stage of the application: every action is an ordinary skill
run through the duck's own management layer, with its checks and its record.

How a show is conducted:

* each duck has its own thread and its own list of cues, so a duck that answers slowly delays nobody else;
* a cue is sent when the show clock reaches it and the duck's previous action has ended. What it was late
  by is kept with the cue. No cue is ever sent early or twice;
* a duck whose action fails, is refused, or runs so late that its next cue is more than ``late_out_s``
  behind is *out*: it is asked once to sit down, its remaining cues are skipped, and the others go on;
* ``stop()`` ends the show for everybody: nothing more is sent, a duck in the middle of an action is
  stopped and, once that action has ended, asked to sit down like a duck that was standing idle;
* a duck that could not be confirmed sitting says so (``standing_warning``): somebody has to look at it.
"""
import threading
import time

from . import duck_group_score as scores

LATE_OUT_S = 15.0        # later than this at a cue: the duck is out of step for good
RUN_LIMIT_S = 150.0      # an action is waited for this long (the device's own limit is 120 s)
COUNTDOWN_S = 5.0
POLL_S = 0.25
ENDED = ('finished', 'stopped')
STOPPED_BY_PERSON = '演出被停止'
HALT_WAIT_S = 10.0       # after a stop: how long the stopped action is given to end before the duck is asked to sit


class StageError(Exception):
    """The stage could not start or follow an action; the message is for the person watching.
    ``maybe_running``: the duck may be doing the action all the same (the answer was lost)."""

    def __init__(self, message='', maybe_running=False):
        super().__init__(message)
        self.maybe_running = maybe_running


def _now():
    return time.strftime('%Y-%m-%dT%H:%M:%S%z')


class Conductor:
    def __init__(self, stage, score, robots, show_id, *, time_scale=1.0, countdown_s=COUNTDOWN_S,
                 late_out_s=LATE_OUT_S, poll_s=POLL_S, run_limit_s=RUN_LIMIT_S, on_end=None):
        scores.validate(score)
        if len(robots) != score['robot_count'] or len(set(robots)) != len(robots):
            raise ValueError(f'这份时码要 {score["robot_count"]} 台不同的小鸭，给了 {len(set(robots))} 台')
        if not isinstance(time_scale, (int, float)) or isinstance(time_scale, bool) or time_scale <= 0:
            raise ValueError('time_scale 必须大于 0')
        self.stage, self.score, self.robots, self.id = stage, score, list(robots), show_id
        self.scale, self.countdown_s, self.late_out_s = float(time_scale), countdown_s, late_out_s
        self.poll_s, self.run_limit_s, self.on_end = poll_s, run_limit_s, on_end
        self._lock, self._stop = threading.RLock(), threading.Event()
        self._threads, self._t0, self._handles, self.record_error = [], None, {}, ''
        self.state, self.stop_reason, self.started_at, self.ended_at = 'ready', '', '', ''
        self._cues = [{**cue, 'status': 'pending'} for cue in score['cues']]
        self._ducks = [{'robot_id': robot_id, 'label': scores.label(index), 'state': 'ready', 'reason': '',
                        'posture': scores.SEATED, 'acting': False} for index, robot_id in enumerate(self.robots)]

    # ------------------------------------------------------------------ before the show
    def check(self):
        """Why each duck cannot take part: ``{robot_id: reason}``; empty when all of them can."""
        problems = {}
        for index, robot_id in enumerate(self.robots):
            try:
                reason = self.stage.check(robot_id, scores.actions_used(self.score, index))
            except Exception as exc:           # a stage that breaks must not start a show
                reason = f'检查没有做完：{exc}'
            if reason:
                problems[robot_id] = reason
        return problems

    # ------------------------------------------------------------------ the clock
    def clock(self):
        """Seconds of the show; negative during the countdown."""
        return 0.0 if self._t0 is None else (time.monotonic() - self._t0) * self.scale

    def _sleep_until(self, at_s):
        """Wait for the show clock; ``False`` when the show was stopped first."""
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
                raise ValueError('这场演出已经开始过了')
            self.state, self.started_at = 'running', _now()
            self._t0 = time.monotonic() + self.countdown_s / self.scale
        for index in range(len(self.robots)):
            thread = threading.Thread(target=self._perform, args=(index,), name=f'nx-group-show-{index}', daemon=True)
            self._threads.append(thread)
            thread.start()
        threading.Thread(target=self._finish, name='nx-group-show-end', daemon=True).start()
        return self.view()

    def _finish(self):
        for thread in self._threads:
            thread.join()
        with self._lock:
            self.state, self.ended_at = ('stopped' if self._stop.is_set() else 'finished'), _now()
        if self.on_end is not None:
            try:
                self.on_end(self)
            except Exception as exc:           # keeping the record must not take the conductor down; it is said in the view
                self.record_error = f'这场演出的记录没有存下来：{exc}'[:300]

    def wait(self, timeout=None):
        end = None if timeout is None else time.monotonic() + timeout
        while self.state not in ENDED:
            if end is not None and time.monotonic() >= end:
                return False
            time.sleep(0.02)
        return True

    def stop(self, reason=STOPPED_BY_PERSON):
        """End the show for every duck. Returns at once; the ducks are stopped by their own threads."""
        with self._lock:
            if self.state != 'running':
                return self.view()
            self.stop_reason = str(reason)[:200]
        self._stop.set()
        return self.view()

    # ------------------------------------------------------------------ one duck
    def _mine(self, index):
        return [cue for cue in self._cues if cue['robot'] == index]

    def _set(self, target, **fields):
        with self._lock:
            target.update(fields)

    def _act(self, index, cue):
        """Send one cue and wait for its end. Returns ``(problem, maybe_running)``: ``''`` when it went
        through; otherwise why not, and whether the duck may still be doing it."""
        duck, robot_id = self._ducks[index], self.robots[index]
        if self._stop.is_set():                    # a stop that landed after the clock was read: nothing is sent
            return self.stop_reason or STOPPED_BY_PERSON, False
        self._set(cue, status='sent', called_s=round(self.clock(), 2))
        self._set(duck, acting=True)
        try:
            try:
                handle = self.stage.start(robot_id, cue['action'], f'{self.id}-{cue["id"]}')
            except StageError as exc:
                return (str(exc) or '没有发出去'), exc.maybe_running
            except Exception as exc:               # a stage that breaks: the duck may have got the cue
                return f'发令时出错：{exc}', True
            self._set(cue, status='running', accepted_s=round(self.clock(), 2),
                      **({'operation_id': handle['operation_id']} if isinstance(handle, dict) and handle.get('operation_id') else {}))
            with self._lock:
                self._handles[index] = handle
            limit = time.monotonic() + self.run_limit_s / self.scale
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
                    return f'等了 {self.run_limit_s:g} 秒动作还没有结束', True
                self._stop.wait(self.poll_s / self.scale)
        finally:
            self._set(duck, acting=False)

    def _halt(self, index):
        """Stop a duck that may be in the middle of an action and wait until that action has ended."""
        duck, robot_id = self._ducks[index], self.robots[index]
        try:
            problem = self.stage.stop(robot_id)
        except Exception as exc:
            problem = f'停止没有发出去：{exc}'
        if problem:
            self._set(duck, stop_error=str(problem)[:300])
        with self._lock:
            handle = self._handles.get(index)
        if handle is None:
            return
        limit = time.monotonic() + HALT_WAIT_S / self.scale
        while time.monotonic() < limit:
            try:
                if self.stage.poll(robot_id, handle).get('done'):
                    return
            except Exception:                      # it cannot be read: the sit-down below says what the duck answers
                return
            time.sleep(self.poll_s / self.scale)

    def _sit_down(self, index, why):
        """Ask a duck that is out, or left standing by a stop, to sit down. Best effort, kept as a cue of its own."""
        extra = {'id': f'sit-{scores.label(index)}', 'at_s': round(self.clock(), 2), 'robot': index, 'action': 'rest',
                 'section': '', 'status': 'pending', 'extra': why}
        with self._lock:
            self._cues.append(extra)
        duck, robot_id = self._ducks[index], self.robots[index]
        self._set(extra, status='sent', called_s=round(self.clock(), 2))
        try:
            handle = self.stage.start(robot_id, 'rest', f'{self.id}-{extra["id"]}')
            limit = time.monotonic() + self.run_limit_s / self.scale
            while time.monotonic() < limit:
                answer = self.stage.poll(robot_id, handle)
                if answer.get('done'):
                    ok = bool(answer.get('ok'))
                    self._set(extra, status='succeeded' if ok else 'failed', ended_s=round(self.clock(), 2),
                              **({} if ok else {'error': str(answer.get('error') or '没有坐下')[:300]}))
                    if ok:
                        self._set(duck, posture=scores.SEATED)
                    return
                time.sleep(self.poll_s / self.scale)
            self._set(extra, status='failed', error='没有等到它坐下')
        except Exception as exc:
            self._set(extra, status='failed', error=f'没有让它坐下：{exc}'[:300])

    def _out(self, index, reason, cue=None, maybe_running=False):
        """The show is over for this duck: say why, skip what is left, and leave it sitting if that can be done."""
        duck = self._ducks[index]
        stopping = self._stop.is_set()
        with self._lock:
            if cue is not None:
                cue.update(status='failed', error=reason[:300], ended_s=round(self.clock(), 2))
            for later in self._mine(index):
                if later['status'] == 'pending':
                    later.update(status='skipped', error=(self.stop_reason or STOPPED_BY_PERSON) if stopping else f'{duck["label"]} 号已经退出')
            duck.update(state='stopped' if stopping else 'out', reason=reason[:300])
        if maybe_running:
            self._halt(index)
        # Seated for certain (it never got up, or the cue that failed was not sent): nothing more to do. Every other
        # duck may be on its feet and is asked to sit down, also one whose own sit-down just failed.
        if cue is None and duck['posture'] == scores.SEATED:
            return
        self._sit_down(index, reason)
        if duck['posture'] != scores.SEATED:
            self._set(duck, standing_warning='没有确认它坐下了：请到现场看这台小鸭')

    def _perform(self, index):
        duck, cue = self._ducks[index], None
        try:
            for cue in self._mine(index):
                if not self._sleep_until(cue['at_s']):
                    return self._out(index, self.stop_reason or STOPPED_BY_PERSON)
                late = self.clock() - cue['at_s']
                if late > self.late_out_s:
                    return self._out(index, f'{scores.clock(cue["at_s"])} 的口令已经晚了 {late:.0f} 秒，跟不上了')
                self._set(cue, late_s=round(max(late, 0.0), 2))
                problem, maybe_running = self._act(index, cue)
                if problem:
                    sent = cue.get('status') != 'pending'
                    return self._out(index, problem, cue if sent else None, maybe_running)
                self._set(cue, status='succeeded', ended_s=round(self.clock(), 2))
                self._set(duck, posture=scores.ACTIONS[cue['action']][3])
                with self._lock:
                    self._handles.pop(index, None)
            self._set(duck, state='done')
        except Exception as exc:                   # nothing may leave a duck's thread dead and its duck forgotten
            try:
                self._out(index, f'群控内部出错：{exc}', cue if cue is not None and cue.get('status') in ('sent', 'running') else None, True)
            except Exception as again:
                self._set(duck, state='out', reason=f'群控内部出错：{exc}；收尾也没有做完：{again}'[:300],
                          standing_warning='没有确认它坐下了：请到现场看这台小鸭')

    # ------------------------------------------------------------------ what happened
    def view(self):
        with self._lock:
            cues = [dict(cue) for cue in self._cues]
            ducks = [dict(duck) for duck in self._ducks]
            state = self.state
        sent = [cue for cue in cues if 'late_s' in cue]
        counted = {status: sum(1 for cue in cues if cue['status'] == status and not cue.get('extra'))
                   for status in ('pending', 'sent', 'running', 'succeeded', 'failed', 'skipped')}
        waits = [cue['accepted_s'] - cue['called_s'] for cue in cues if 'accepted_s' in cue]
        return {'id': self.id, 'show': self.score['id'], 'title': self.score['title'], 'state': state,
                'robot_count': len(ducks), 'solo': self.score.get('solo'), 'duration_s': self.score['duration_s'],
                'clock_s': round(min(self.clock(), self.score['duration_s']) if state == 'running' else 0.0, 1),
                'started_at': self.started_at, 'ended_at': self.ended_at, 'stop_reason': self.stop_reason,
                'record_error': self.record_error,
                'ducks': ducks, 'cues': cues,
                'summary': {**counted, 'out': [duck['label'] for duck in ducks if duck['state'] == 'out'],
                            'look_at': [duck['label'] for duck in ducks if duck.get('standing_warning')],
                            'latest_s': round(max((cue['late_s'] for cue in sent), default=0.0), 2),
                            'slowest_accept_s': round(max(waits, default=0.0), 2),
                            'last_ended_s': round(max((cue.get('ended_s', 0.0) for cue in cues), default=0.0), 2)}}

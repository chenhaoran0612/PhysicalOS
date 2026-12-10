"""The real WonderDuck (幻尔科技) as a robot body (issue #104, docs/WONDERDUCK_REAL.md).

The duck has its own robot program, ``robotd``: it owns the motor bus, runs the vendor's control policies
(standing, walking, sitting, kicks) and answers newline JSON-RPC on a unix socket. This adapter is a client
of that program and nothing else: it never opens the motor bus and it runs on the duck itself
(``serve --adapter wonderduck``).

What the body can do is ``policy.run``, by name, the same names a simulated WonderDuck declares
(``brainos/wonderduck_kit.py``), so one skill package and one application run on both:

* the robot's ready-made actions (get up, rest, look around, walk, turn, sit and stand, right kick, ground
  pick) are sent as the intents the gamepad sends (``robot.move`` / ``robot.head`` / ``robot.pose`` 25 times
  a second, ``robot.do`` for a one-shot skill);
* a trained show is one ONNX file. robotd only runs the skills it was started with, so a show rides in the
  ``kick_left`` slot: the file is loaded there (``robotctl policy load``), started with ``robot.do``, and
  ends itself. The file robotd shipped with is put back when the duck rests, and ``robotd.toml`` with it:
  byte for byte where this user may write it, and otherwise (robotd rewrites it as its own user) it must say
  the same as before, the slot's line naming a file with the same content. The slot is never reset and
  never swapped while its own network runs. A slot holding a file some other program put there is left alone
  and the show refused.

Rules found on the real robot (2026-12-01 .. 12-04) that this file keeps:

* before anything moves: battery at least 7.1 V (robotd stops itself below 7.0 V), hottest servo below
  75 C; before a show that integrates the gyro, the gyro bias measured while the duck lies still. A hotter
  servo does not fail the action: the duck sits, lets go and cools first, as long as the step's time allows
  (issue #105: in a show of a dozen acts a servo reaching 75 C is normal);
* joint power is cut only by sitting first (``robot.rest``); ``robot.relax`` drops the duck and is not used;
* the duck is not left standing: its knee servos reach 74 C within minutes. After the last action this
  adapter started, it rests the duck by itself (``Timing.idle_rest_s``). A duck somebody else stood up (the
  gamepad, the vendor's page) is left alone;
* ``held`` is what robotd reports both for joints let go and for joints holding a pose under power; only the
  servo loads tell them apart.

Files (``NEUXMIND_WONDERDUCK_DIR``, default ``~/neuxmind/wonderduck``): ``shows/<name>.onnx`` and
``shows/index.json`` (``{name: {"sha256": ...}}``), delivered by the console; ``voice/voice.zip`` and
``voice/index.json``, the line each skill says as it starts (``wonderduck_voice.py``); a show whose file is missing or
does not have that checksum is refused before anything moves. ``slot.json`` and ``robotd.toml.before`` are
this adapter's own notes about the slot it borrows.

The manifest is fixed: every name is declared whether or not its file has arrived (a manifest must not
change while the runtime runs).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import socket
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from ..clock import RealClock
from ..hal import ActionHandle, ActionStatus, RobotAdapter
from .wonderduck_voice import LINE_FINISH_MAX_S, SPEECH_LAG_S, Voice, find_player

ADAPTER_VERSION = "0.1.0"
VENDOR, MODEL = "幻尔科技", "WonderDuck"
POLICY = "policy.run"
SOCKET_ENV, DIR_ENV, ROBOTCTL_ENV, TOML_ENV, ID_ENV = (
    "NEUXMIND_WONDERDUCK_SOCKET", "NEUXMIND_WONDERDUCK_DIR", "NEUXMIND_WONDERDUCK_ROBOTCTL",
    "NEUXMIND_WONDERDUCK_TOML", "NEUXMIND_WONDERDUCK_ID")
SOCKET, ROBOTD_TOML = "/run/robotd.sock", "/etc/robot/robotd.toml"
ROBOTCTL_PLACES = ("~/wonderduck/bin/robotctl", "/usr/local/bin/robotctl")
SHOW_SLOT = "kick_left"
TRACE_S = 15.0                     # how much of the robot's posture before a fall is kept with it
FALLS_KEPT = 20
SHIPPED_DIRS = ("model-current", "policies")   # where robotd keeps the files it shipped with; anything else was put there by a program

MIN_BATTERY_V = 7.1
MAX_START_TEMPERATURE_C = 75.0
COOL_TO_C = 50.0                    # too hot to start: sit, let go and wait until the hottest servo is below this
RUN_LIMIT_S = 120.0                 # the time the console gives one run of a WonderDuck skill (brainos/duck_skills.py)
AFTER_COOLING_S = 25.0              # getting up again, settling, a show's slot change and gyro check, and a margin
MAX_GYRO_BIAS_RAD_S = 0.03          # a show that does not integrate the gyro
DRIVING = ("stand", "walk", "sit", "rise", "kick_left", "kick_right", "ground_pick")
STANDING = ("stand", "walk")
STANDING_GRAVITY_Z = -0.95
LIMP_LOAD_PERCENT = 2.0             # joints let go: no servo carries more than this
WALK_VX, WALK_S = 0.15, 4.0         # about 0.55 m forward
TURN_WZ, TURN_S = 0.8, 3.0          # about 135 degrees
HEAD_YAW, BODY_PITCH, BODY_ROLL = 0.5, 0.15, 0.12
LONGEST_S = 60.0
CLOSE_WAIT_S = 5.0                  # on shutdown: how long the action that was just stopped gets to let go of the robot


@dataclass(frozen=True)
class Show:
    """A trained show: the latest it may still be running, the shortest a whole run takes, how long robotd's
    fallen flag is ignored at its start (a show that rolls over on purpose), and the gyro bias it stands."""
    latest_s: float
    shortest_s: float
    tip_over_s: float = 0.0
    gyro_limit: float = MAX_GYRO_BIAS_RAD_S


SHOWS = {
    "penalty": Show(35.0, 12.0),
    "water": Show(30.0, 10.0),
    "floor_spin": Show(30.0, 10.0),
    "recharge": Show(35.0, 12.0),
    # walks two circles on its integrated heading: ran through at 0.005 rad/s of bias (2026-12-04, measured
    # here as 0.0053 on the day it ran through), failed at 0.01; the limit sits between the two
    "drunk_circle": Show(45.0, 20.0, gyro_limit=0.007),
    "flash_step": Show(30.0, 10.0),
    "bow_roll": Show(35.0, 12.0, tip_over_s=6.0),     # on its head 0.6-2.5 s, the flag clears at about 4.3 s
}
ACTIONS = ("get_up", "rest", "look_around", "walk_forward", "turn_left", "turn_right", "sit_and_stand",
           "kick_right", "ground_pick")
POLICIES = ACTIONS + tuple(SHOWS)
EXPECTED_S = {"get_up": 4, "rest": 9, "look_around": 8, "walk_forward": 6, "turn_left": 5, "turn_right": 5,
              "sit_and_stand": 13, "kick_right": 6, "ground_pick": 11, "penalty": 23, "water": 20,
              "floor_spin": 21, "recharge": 24, "drunk_circle": 31, "flash_step": 21, "bow_roll": 24}


@dataclass(frozen=True)
class Timing:
    """Every wait of this adapter, in seconds. ``scale`` shortens them all (tests against a stand-in)."""
    scale: float = 1.0
    rate_hz: float = 25.0
    stale_s: float = 2.0             # no state for this long: the robot program is not answering
    request_s: float = 3.0
    reconnect_s: float = 1.0
    wake_timeout_s: float = 25.0
    standing_for_s: float = 2.0
    power_down_timeout_s: float = 40.0
    limp_settle_s: float = 3.0
    skill_start_s: float = 2.0
    skill_least_s: float = 1.0
    slot_change_timeout_s: float = 8.0
    slot_settle_s: float = 2.0
    slot_poll_s: float = 0.5
    show_settle_s: float = 2.0
    gyro_check_s: float = 3.0
    gyro_valid_s: float = 1800.0     # a bias measured at rest is believed this long
    idle_rest_s: float = 20.0
    watch_s: float = 0.5
    cool_poll_s: float = 1.0

    def of(self, seconds: float) -> float:
        return seconds * self.scale

    @property
    def tick(self) -> float:
        return self.scale / self.rate_hz


class Problem(Exception):
    """Why an action was not done; the text is what the person reads."""


class Fell(Problem):
    pass


class Stopped(Exception):
    pass


class Robotd:
    """The connection to the robot program: the latest state, requests, intents. Reconnects by itself."""

    def __init__(self, path: str, timing: Timing):
        self.path, self.timing = path, timing
        self.state: dict | None = None
        self.state_at = 0.0
        self._sock: socket.socket | None = None
        self._send = threading.Lock()
        self._answers: dict[int, dict] = {}
        self._answered = threading.Condition()
        self._next = 0
        self._halt_sock: socket.socket | None = None
        self._halt = threading.Lock()
        self._closed = threading.Event()
        threading.Thread(target=self._read, name="nx-wonderduck-robotd", daemon=True).start()

    # ---- the reader -------------------------------------------------------------------------------
    def _read(self) -> None:
        while not self._closed.is_set():
            sock = None
            try:
                sock = socket.socket(socket.AF_UNIX)
                sock.connect(self.path)
                self._sock = sock
                self._write(sock, {"jsonrpc": "2.0", "id": 0, "method": "robot.subscribe",
                                   "params": {"hz": int(self.timing.rate_hz), "devices": False}})
                for line in sock.makefile("r", encoding="utf-8"):
                    self._take(line)
                    if self._closed.is_set():
                        break
            except (OSError, ValueError):
                pass
            finally:
                self._sock = None
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
            self._closed.wait(self.timing.of(self.timing.reconnect_s))

    def _take(self, line: str) -> None:
        try:
            message = json.loads(line)
        except ValueError:
            return
        if not isinstance(message, dict):
            return
        if message.get("method") == "robot.state" and isinstance(message.get("params"), dict):
            self.state, self.state_at = message["params"], time.monotonic()
        elif isinstance(message.get("id"), int) and message["id"] > 0:
            with self._answered:
                self._answers[message["id"]] = message
                self._answered.notify_all()

    def _write(self, sock: socket.socket, message: dict) -> None:
        with self._send:
            sock.sendall((json.dumps(message) + "\n").encode())

    # ---- what the adapter uses --------------------------------------------------------------------
    def fresh(self) -> dict | None:
        """The latest state, or ``None`` when the robot program has not said anything lately."""
        state = self.state
        if state is None or time.monotonic() - self.state_at > self.timing.of(self.timing.stale_s):
            return None
        return state

    def notify(self, method: str, params: dict) -> None:
        sock = self._sock
        if sock is None:
            raise Problem("和机器人自己的控制程序（robotd）的连接断了")
        try:
            self._write(sock, {"jsonrpc": "2.0", "method": method, "params": params})
        except OSError:
            raise Problem("和机器人自己的控制程序（robotd）的连接断了") from None

    def request(self, method: str, params: dict | None = None, timeout_s: float | None = None):
        sock = self._sock
        if sock is None:
            raise Problem("和机器人自己的控制程序（robotd）的连接断了")
        with self._answered:
            self._next += 1
            ident = self._next
        message = {"jsonrpc": "2.0", "id": ident, "method": method}
        if params is not None:
            message["params"] = params
        try:
            self._write(sock, message)
        except OSError:
            raise Problem("和机器人自己的控制程序（robotd）的连接断了") from None
        deadline = time.monotonic() + self.timing.of(timeout_s or self.timing.request_s)
        with self._answered:
            while ident not in self._answers:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise Problem(f"机器人的控制程序没有回答 {method}")
                self._answered.wait(left)
            answer = self._answers.pop(ident)
        if "error" in answer:
            raise Problem(f"机器人的控制程序拒绝了 {method}：{json.dumps(answer['error'], ensure_ascii=False)[:200]}")
        result = answer.get("result")
        return result if isinstance(result, dict) else {}

    def halt(self) -> None:
        """``robot.stop`` on a connection of its own, without waiting for the answer: callable while a
        request on the main connection is still waiting, and from any thread."""
        line = (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "robot.stop"}) + "\n").encode()
        with self._halt:
            for _ in range(2):
                try:
                    if self._halt_sock is None:
                        sock = socket.socket(socket.AF_UNIX)
                        sock.settimeout(0.5)
                        sock.connect(self.path)
                        self._halt_sock = sock
                    self._halt_sock.sendall(line)
                    self._drain()
                    return
                except OSError:
                    self._drop_halt()

    def _drain(self) -> None:
        """Throw away the answers to earlier stops, so they never fill the connection."""
        sock = self._halt_sock
        try:
            sock.setblocking(False)
            while sock.recv(4096):
                pass
        except (BlockingIOError, InterruptedError):
            pass
        finally:
            sock.settimeout(0.5)

    def _drop_halt(self) -> None:
        sock, self._halt_sock = self._halt_sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def close(self) -> None:
        self._closed.set()
        sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        with self._halt:
            self._drop_halt()


# ---- reading a state --------------------------------------------------------------------------------
def policy_of(state: dict):
    return state.get("policy")


def fallen(state: dict) -> bool:
    return bool((state.get("safety") or {}).get("fallen"))


def standing(state: dict) -> bool:
    gravity = (state.get("safety") or {}).get("gravity") or (0.0, 0.0, 0.0)
    return policy_of(state) in STANDING and not fallen(state) and gravity[2] < STANDING_GRAVITY_Z


def powered_down(state: dict) -> bool:
    return policy_of(state) not in DRIVING


def servos(state: dict) -> list:
    return [servo for servo in state.get("servo_status") or [] if isinstance(servo, dict)]


def hottest_c(state: dict):
    values = [servo.get("temperature") for servo in servos(state) if isinstance(servo.get("temperature"), (int, float))]
    return max(values) if values else None


def battery_v(state: dict):
    values = [servo.get("voltage") for servo in servos(state) if isinstance(servo.get("voltage"), (int, float))]
    return min(values) if values else None


def let_go(state: dict) -> bool:
    """Joints without power: not on a driving policy and no servo carrying a load."""
    loads = [abs(servo.get("load_percent") or 0.0) for servo in servos(state)]
    return powered_down(state) and (not loads or max(loads) <= LIMP_LOAD_PERCENT)


def _file_sha256(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Slot:
    """The ``kick_left`` slot a show borrows: what is in it, putting a file in, putting the shipped one back."""

    def __init__(self, folder: Path, robotctl: str, toml: Path, timing: Timing):
        self.folder, self.robotctl, self.toml, self.timing = folder, robotctl, toml, timing
        self.note, self.toml_copy = folder / "slot.json", folder / "robotd.toml.before"
        self.error = ""

    def file(self):
        """The ONNX file robotd runs for the slot (``None`` when it cannot be read)."""
        try:
            done = subprocess.run([self.robotctl, "policy", "list"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return None
        for line in done.stdout.splitlines():
            parts = [part for part in line.split() if part != "*"]
            if parts[:1] == ["SKILL"]:
                break
            if len(parts) >= 3 and parts[0] == SHOW_SLOT:
                return parts[-1]
        return None

    def ours(self, path) -> bool:
        return isinstance(path, str) and Path(path).parent == self.folder / "shows"

    def original(self):
        try:
            noted = json.loads(self.note.read_text(encoding="utf-8")).get("original")
        except (OSError, ValueError, AttributeError):
            return None
        return noted if isinstance(noted, str) and noted else None

    def remember(self) -> None:
        """Note the file robotd shipped with and keep robotd.toml as it is, before the first swap. Raises
        when the slot already holds a show and nothing was noted: it could never be put back."""
        current = self.file()
        if current is None:
            raise Problem("读不到机器人的技能槽位（robotctl policy list）")
        if self.ours(current):
            if self.original() is None:
                raise Problem("技能槽位里是一个表演文件，又没有记下出厂的文件，不能再换")
            return
        if not os.path.isfile(current):
            raise Problem("找不到出厂的技能文件，换完槽位就换不回来")
        if not set(SHIPPED_DIRS) & set(Path(current).parts[:-1]):
            raise Problem("技能槽位里现在是别的程序放进去的文件，可能有别的程序正在用这台机器人；等它结束、槽位换回出厂文件后再运行")
        self.folder.mkdir(parents=True, exist_ok=True)
        if self.original() != current or not self.toml_copy.exists():
            if self.toml.is_file():
                shutil.copyfile(self.toml, self.toml_copy)
            part = self.note.with_suffix(".json.part")
            part.write_text(json.dumps({"original": current}, ensure_ascii=False), encoding="utf-8")
            os.replace(part, self.note)

    def load(self, path: str) -> bool:
        try:
            subprocess.run([self.robotctl, "policy", "load", SHOW_SLOT, path], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=20)
        except (OSError, subprocess.SubprocessError):
            return False
        deadline = time.monotonic() + self.timing.of(self.timing.slot_change_timeout_s)
        while self.file() != path and time.monotonic() < deadline:
            time.sleep(self.timing.of(self.timing.slot_poll_s))
        return self.file() == path

    def restore(self) -> bool:
        """The shipped file back in the slot and robotd.toml as it was. Nothing to do when no show is in it."""
        current = self.file()
        if current is None and self.original() is not None:      # a show may be in it: not known is not put back
            self.error = "读不到机器人的技能槽位，不知道出厂的技能文件换回去没有"
            return False
        if not self.ours(current):
            self.error = ""
            return True
        original = self.original()
        if original is None or not self.load(original):
            self.error = "出厂的技能文件没有换回槽位"
            return False
        try:
            before = self.toml_copy.read_bytes()
            if self.toml.read_bytes() != before:      # policy load rewrites a line of it
                self.toml.write_bytes(before)
        except OSError as exc:
            if not self._same_setting(original):
                self.error = f"robotd.toml 没有恢复原样：{type(exc).__name__}"
                return False
        self.error = ""
        return True

    def _same_setting(self, original: str) -> bool:
        """robotd.toml cannot be written here (robotd rewrote it as its own user). True when it says the
        same as before the swap: only the slot's line differs, and names a file with the same content."""
        try:
            before = self.toml_copy.read_text(encoding="utf-8").splitlines()
            after = self.toml.read_text(encoding="utf-8").splitlines()
            if len(before) != len(after):
                return False
            changed = [(a, b) for a, b in zip(before, after) if a != b]
            if not changed:
                return True
            (was, now), = changed
            name, _, was_path = was.partition("=")
            if name.strip() != SHOW_SLOT or now.partition("=")[0].strip() != SHOW_SLOT:
                return False
            if now.partition("=")[2].strip().strip('"') != original:
                return False
            return _file_sha256(was_path.strip().strip('"')) == _file_sha256(original)
        except (OSError, ValueError):
            return False


class Job(ActionHandle):
    """One ``policy.run``."""

    def __init__(self, body: "WonderDuck", name: str):
        self.body, self.name = body, name
        self.cancelled = threading.Event()
        self.started = time.monotonic()
        self.phase_name, self.phase_started = "", self.started
        self.said = ""                                   # the line it said as it started, if any
        self.trace = deque(maxlen=int(TRACE_S * body.timing.rate_hz))
        self._status = ActionStatus()
        self._lock = threading.Lock()
        self.cooled: dict | None = None                  # issue #105: {from_c, to_c, waited_s} when it cooled first

    def poll(self) -> ActionStatus:
        with self._lock:
            status = self._status
        if status.done:
            return status
        expected = self.body.timing.of(EXPECTED_S.get(self.name, 20))
        return ActionStatus(progress=min(0.95, (time.monotonic() - self.started) / expected), feedback=dict(status.feedback))

    def cancel(self) -> None:
        if not self.poll().done:
            self.cancelled.set()
            self.body.robotd.halt()

    def phase(self, text: str) -> None:
        self.phase_name, self.phase_started = text, time.monotonic()
        with self._lock:
            if not self._status.done:
                self._status = ActionStatus(feedback={"phase": text})

    def saw(self, state: dict) -> None:
        """Keep what the robot reported just now (the last ``TRACE_S`` seconds stay)."""
        safety = state.get("safety") or {}
        loads = [abs(servo.get("load_percent") or 0.0) for servo in servos(state)]
        self.trace.append({"t": round(time.monotonic() - self.started, 3), "phase": self.phase_name, "policy": policy_of(state),
                           "fallen": bool(safety.get("fallen")), "gravity": [round(float(v), 3) for v in (safety.get("gravity") or [])[:3]],
                           "max_load_percent": round(max(loads), 1) if loads else None})

    def end(self, state: str, result: dict | None = None, error: str | None = None) -> None:
        if result is not None and self.cooled is not None:
            result = {**result, "cooled": self.cooled}
        with self._lock:
            if not self._status.done:
                self._status = ActionStatus(state=state, progress=1.0 if state == "succeeded" else 0.0, result=result, error=error)


class Refused(ActionHandle):
    def __init__(self, reason: str):
        self.reason = reason

    def poll(self) -> ActionStatus:
        return ActionStatus(state="failed", error=self.reason)

    def cancel(self) -> None:
        pass


def instance_id() -> str:
    given = os.environ.get(ID_ENV, "").strip()
    if given:
        return given[:80]
    try:
        seed = Path("/etc/machine-id").read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        seed = ""
    seed = seed or socket.gethostname()
    return "wonderduck-" + hashlib.sha256(seed.encode()).hexdigest()[:12]


def find_robotctl() -> str:
    given = os.environ.get(ROBOTCTL_ENV, "").strip()
    if given:
        return given
    for place in ROBOTCTL_PLACES:
        path = os.path.expanduser(place)
        if os.path.isfile(path):
            return path
    return shutil.which("robotctl") or os.path.expanduser(ROBOTCTL_PLACES[0])


class WonderDuck(RobotAdapter):
    def __init__(self, socket_path: str | None = None, folder: str | os.PathLike | None = None, robotctl: str | None = None,
                 toml: str | os.PathLike | None = None, timing: Timing | None = None, identity: str | None = None):
        self.clock = RealClock()
        self.timing = timing or Timing()
        self.folder = Path(folder or os.environ.get(DIR_ENV) or Path.home() / "neuxmind" / "wonderduck")
        self.robotd = Robotd(socket_path or os.environ.get(SOCKET_ENV) or SOCKET, self.timing)
        self.slot = Slot(self.folder, robotctl or find_robotctl(), Path(toml or os.environ.get(TOML_ENV) or ROBOTD_TOML), self.timing)
        self.voice = Voice(self.folder, find_player(self.slot.toml))          # issue #104: a line as each skill starts
        self._job: Job | None = None
        self._jobs = threading.Lock()            # the current job; never held while the robot is asked anything
        self._robot = threading.Lock()           # one thing at a time moves the robot: an action, or the rest after the last one
        self._ours = False                       # this adapter got the duck up: it also sits it down again
        self._idle_since = time.monotonic()
        self._recovered = False
        self._bias: tuple[float, float] | None = None       # (largest |mean gyro|, when measured)
        self._closed = threading.Event()
        self._manifest = {
            "schema": "robot.adapter.v2", "spec_version": "1.3", "instance_id": identity or instance_id(),
            "name": f"{VENDOR} {MODEL}", "vendor": VENDOR, "model": MODEL, "family": "humanoid",
            "adapter_version": ADAPTER_VERSION, "simulated": False,
            "capabilities": [{"id": "safety.stop", "params": {"hardware_estop": False}}, {"id": "system.health"},
                             {"id": "base.odometry", "params": {"frame": "odom"}},     # so a run's record has where it went
                             {"id": POLICY, "params": {"policies": list(POLICIES), "max_duration_s": LONGEST_S}}],
            "model_runtimes": [], "safety": {"hardware_estop": False}}
        threading.Thread(target=self._watch, name="nx-wonderduck-watch", daemon=True).start()

    # ------------------------------------------------------------------------------- adapter API
    def manifest(self) -> dict:
        return json.loads(json.dumps(self._manifest))

    def read(self, cap_id: str) -> dict:
        if cap_id == "base.odometry":
            return self._odometry(self._state())
        if cap_id != "system.health":
            raise ValueError(f"WonderDuck 不能读取 {cap_id}")
        state = self.robotd.fresh()
        if state is None:
            return {"ok": False, "mode": "robotd:offline", "errors": {"robotd": "连不上机器人自己的控制程序（robotd）"}}
        return {"ok": True, "mode": f"robotd:{policy_of(state)}", "errors": {}}

    @staticmethod
    def _odometry(state: dict) -> dict:
        """robotd's own estimate of where the duck is (it drifts; it is what the robot believes, not a measurement)."""
        odom, move = state.get("odom") or {}, state.get("move") or {}
        place = [float(v) for v in (list(odom.get("position") or []) + [0.0, 0.0, 0.0])[:3]]
        yaw = float(odom.get("yaw") or 0.0)
        speed = [float(v) for v in (list(move.get("applied") or []) + [0.0, 0.0, 0.0])[:3]]
        return {"pose": place + [0.0, 0.0, math.sin(yaw / 2.0), math.cos(yaw / 2.0)], "velocity": speed}

    def invoke(self, cap_id: str, args: dict) -> dict:
        if cap_id == "safety.stop":
            self.stop()
            return {"stopped": True}
        raise ValueError(f"WonderDuck 不支持命令 {cap_id}")

    def start_action(self, cap_id: str, args: dict) -> ActionHandle:
        if cap_id != POLICY:
            raise ValueError(f"WonderDuck 不支持动作 {cap_id}")
        name = args.get("name")
        if name not in POLICIES:
            return Refused("这台机器人没有这个技能模型")
        with self._jobs:
            if self._job is not None and not self._job.poll().done:
                return Refused("这台机器人正在做另一个动作，请等它结束或先停止")
            job = self._job = Job(self, name)
        threading.Thread(target=self._perform, args=(job,), name="nx-wonderduck-run", daemon=True).start()
        return job

    def stop(self) -> None:
        with self._jobs:
            job = self._job
        if job is not None:
            job.cancelled.set()
        state = self.robotd.state
        if state is None or not powered_down(state):     # joints already without a policy: nothing to stop
            self.robotd.halt()

    def status(self) -> dict:
        state = self.robotd.fresh()
        if state is None:
            return {"simulated": False, "robotd": "offline"}
        out = {"simulated": False, "robotd": "online", "policy": policy_of(state), "fallen": fallen(state),
               "battery_v": battery_v(state), "hottest_servo_c": hottest_c(state), "shows_ready": self.shows_ready(),
               "voice_lines": self.voice.count() if self.voice.player else 0}
        if self.voice.error:
            out["voice"] = self.voice.error
        if self._bias is not None:
            out["gyro_bias_rad_s"] = round(self._bias[0], 5)
        blocked = self._blocked(state)
        if blocked:
            out["blocked"] = blocked
        if self.slot.error:
            out["slot"] = self.slot.error
        return out

    def close(self) -> None:
        self._closed.set()
        self.stop()
        self.voice.stop()
        if self._robot.acquire(timeout=CLOSE_WAIT_S):
            try:
                self._sit_down()
            except (Problem, Stopped, OSError):
                pass
            finally:
                self._robot.release()
        elif self._ours:                             # an action is still winding down: do not leave the duck standing
            try:
                self.robotd.request("robot.rest")
            except (Problem, OSError):
                pass
        self.robotd.close()

    # ------------------------------------------------------------------------------- show files
    def _index(self) -> dict:
        try:
            index = json.loads((self.folder / "shows" / "index.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return index if isinstance(index, dict) else {}

    def shows_ready(self) -> list:
        index = self._index()
        return [name for name in SHOWS if isinstance(index.get(name), dict) and (self.folder / "shows" / f"{name}.onnx").is_file()]

    def _show_file(self, name: str) -> str:
        """The checked file of a show. Raises :class:`Problem` when it is not there or is not the one delivered."""
        path = self.folder / "shows" / f"{name}.onnx"
        entry = self._index().get(name)
        wanted = entry.get("sha256") if isinstance(entry, dict) else None
        if not isinstance(wanted, str) or not path.is_file():
            raise Problem(f"这台机器人上还没有这个技能模型的文件：{name}（在控制台重新连接这台机器人会补上）")
        if hashlib.sha256(path.read_bytes()).hexdigest() != wanted:
            raise Problem(f"机器人上的技能模型文件和交付的不一样：{name}，没有运行")
        return str(path)

    # ------------------------------------------------------------------------------- checks
    def _state(self) -> dict:
        state = self.robotd.fresh()
        if state is None:
            raise Problem("连不上机器人自己的控制程序（robotd）")
        return state

    @staticmethod
    def _blocked(state: dict):
        """Why the robot should not start moving now, or ``None``."""
        voltage, hottest = battery_v(state), hottest_c(state)
        if voltage is None or hottest is None:
            return "机器人没有报告舵机的电压和温度"
        if voltage < MIN_BATTERY_V:
            return f"电量不足：{voltage:.2f} V，低于 {MIN_BATTERY_V:.1f} V，先充电"
        if hottest >= MAX_START_TEMPERATURE_C:
            return f"舵机太热：{hottest:.0f} °C，等降到 {MAX_START_TEMPERATURE_C:.0f} °C 以下再动"
        return None

    @staticmethod
    def _too_hot(state: dict) -> bool:
        """Only the heat keeps it from moving (a rest does not help a low battery)."""
        voltage, hottest = battery_v(state), hottest_c(state)
        return (voltage is not None and hottest is not None and voltage >= MIN_BATTERY_V
                and hottest >= MAX_START_TEMPERATURE_C)

    def _cool(self, job: Job) -> None:
        """Too hot to start (issue #105): sit, let the joints go (``robot.rest``, never a drop) and wait until
        the hottest servo is below ``COOL_TO_C``, or until what is left of the step's time is what the action
        still needs. Below the start limit by then, the action goes on; otherwise it fails saying how long it
        waited and how hot the servo still is."""
        job.phase("舵机太热，坐下降温")
        began, from_c = time.monotonic(), hottest_c(self._state())
        if not let_go(self._state()) and not self._power_down(job):
            raise Problem(f"舵机太热（{from_c:.0f} °C），机器人没有在规定时间内坐下休息")
        needs = (SHOWS[job.name].latest_s if job.name in SHOWS else EXPECTED_S.get(job.name, 20)) + AFTER_COOLING_S
        until = job.started + self.timing.of(RUN_LIMIT_S - needs)
        hottest = hottest_c(self._state())
        while hottest is not None and hottest >= COOL_TO_C and time.monotonic() < until:
            self._sleep(job, self.timing.cool_poll_s)
            hottest = hottest_c(self._state())
        if hottest is None:
            return                                   # the check after this says the robot reports no temperature
        waited = (time.monotonic() - began) / self.timing.scale
        if hottest >= MAX_START_TEMPERATURE_C:
            raise Problem(f"舵机太热：坐下降温等了 {waited:.0f} 秒，最热的舵机还是 {hottest:.0f} °C，"
                          f"要低于 {MAX_START_TEMPERATURE_C:.0f} °C 才能动，这一步的时间不够再等")
        job.cooled = {"from_c": from_c, "to_c": hottest, "waited_s": round(waited, 1)}

    def _sleep(self, job: Job | None, seconds: float) -> None:
        end = time.monotonic() + self.timing.of(seconds)
        while time.monotonic() < end:
            if job is not None and job.cancelled.is_set():
                raise Stopped()
            time.sleep(min(self.timing.tick, max(0.0, end - time.monotonic())))

    def _measure_bias(self, job: Job | None) -> float:
        """The largest |mean gyro| over a few seconds of the duck lying or sitting still, joints let go."""
        samples, end = [], time.monotonic() + self.timing.of(self.timing.gyro_check_s)
        while time.monotonic() < end:
            gyro = (self._state().get("imu") or {}).get("gyro")
            if isinstance(gyro, list) and len(gyro) == 3:
                samples.append(gyro)
            self._sleep(job, 1.0 / self.timing.rate_hz)
        if not samples:
            raise Problem("机器人没有报告陀螺仪读数，没有运行")
        bias = max(abs(sum(sample[axis] for sample in samples) / len(samples)) for axis in range(3))
        self._bias = (bias, time.monotonic())
        return bias

    def _bias_for(self, job: Job, limit: float) -> None:
        """The gyro bias is within ``limit``; measured now when the duck is at rest, else the last value
        measured at rest. A duck that is up and was never measured sits down for the measurement."""
        state = self._state()
        known = self._bias is not None and time.monotonic() - self._bias[1] <= self.timing.of(self.timing.gyro_valid_s)
        if powered_down(state):
            bias = self._measure_bias(job)
        elif known:
            bias = self._bias[0]
        else:
            job.phase("坐下量陀螺仪零偏")
            if not self._power_down(job):
                raise Problem("机器人没有在规定时间内坐下，量不了陀螺仪零偏")
            bias = self._measure_bias(job)
        if bias > limit:
            raise Problem(f"陀螺仪零偏 {bias:.4f} rad/s，超过这个表演能承受的 {limit:.3f} rad/s，需要先校准陀螺仪")

    # ------------------------------------------------------------------------------- moving
    def _segment(self, job: Job, seconds: float, move=None, head=None, pose=None, until=None, tip_over_s: float = 0.0) -> float:
        """Send the intents for ``seconds`` (each of move/head/pose is a function of the time in the segment);
        returns how long it took. A fall after the first ``tip_over_s`` stops the robot and raises."""
        start, scale = time.monotonic(), self.timing.scale
        while True:
            now = (time.monotonic() - start) / scale
            state = self._state()
            job.saw(state)
            if fallen(state) and now >= tip_over_s:
                self.robotd.halt()
                at = (time.monotonic() - job.phase_started) / scale
                kept = self._keep_fall(job)
                raise Fell(f"机器人摔倒了，已经停下（「{job.phase_name or '准备'}」开始后 {at:.1f} 秒"
                           + (f"；摔倒前 {TRACE_S:.0f} 秒的姿态记在机器人上的 {kept}" if kept else "") + "）")
            if job.cancelled.is_set():
                self.robotd.halt()
                raise Stopped()
            if now >= seconds or (until is not None and until(now, state)):
                return now
            vx, vy, wz = move(now) if move else (0.0, 0.0, 0.0)
            self.robotd.notify("robot.move", {"vx": vx, "vy": vy, "vyaw": wz})
            if head:
                neck, pitch, yaw, roll = head(now)
                self.robotd.notify("robot.head", {"neck_pitch": neck, "head_pitch": pitch, "head_yaw": yaw, "head_roll": roll})
            if pose:
                z, roll, pitch = pose(now)
                self.robotd.notify("robot.pose", {"z": z, "roll": roll, "pitch": pitch, "active": True})
            time.sleep(self.timing.tick)

    def _keep_fall(self, job: Job):
        """Write what the robot reported before it fell next to the show files; the file's name, or None."""
        try:
            folder = self.folder / "falls"
            folder.mkdir(parents=True, exist_ok=True)
            for old in sorted(folder.glob("*.jsonl"))[:-FALLS_KEPT + 1]:
                old.unlink()
            name = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{job.name}.jsonl"
            (folder / name).write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in job.trace), encoding="utf-8")
            return f"falls/{name}"
        except OSError:
            return None

    def _one_shot(self, job: Job, skill: str, seconds: float, tip_over_s: float = 0.0, seen_running: bool = False) -> float:
        """Ask for a one-shot skill and watch until the robot is back on its standing or walking policy.
        ``seen_running``: the robot must have been seen leaving that policy, or the action did not happen."""
        result = self.robotd.request("robot.do", {"skill": skill})
        if not result.get("accepted", False):
            raise Problem(f"机器人没有接受这个动作：{str(result.get('reason') or '没有说明原因')[:200]}")
        seen = {"other": False}
        start_s, least_s = self.timing.skill_start_s, self.timing.skill_least_s

        def done(now, state):
            if policy_of(state) not in STANDING:
                seen["other"] = True
            return (seen["other"] or now > start_s) and policy_of(state) in STANDING and now > least_s

        took = self._segment(job, seconds, until=done, tip_over_s=tip_over_s)
        if seen_running and not seen["other"]:
            raise Problem("机器人接受了这个动作，但没有看到它做")
        return took

    def _power_down(self, job: Job | None) -> bool:
        """Sit first, then let the joints go (``robot.rest``). True once the robot has let go."""
        self.robotd.request("robot.rest")
        started = changed = time.monotonic()
        last = policy_of(self._state())
        while True:
            state = self._state()
            if policy_of(state) != last:
                last, changed = policy_of(state), time.monotonic()
            if powered_down(state) and time.monotonic() - changed >= self.timing.of(self.timing.limp_settle_s):
                self._ours = False
                return True
            if time.monotonic() - started > self.timing.of(self.timing.power_down_timeout_s):
                return False
            time.sleep(self.timing.tick)

    def _wake(self, job: Job) -> bool:
        """Power the joints and hand the robot to its standing policy, which gets it up from any pose."""
        self._ours = True
        self.robotd.request("robot.enable", {"on": True}, timeout_s=self.timing.power_down_timeout_s)
        started, steady = time.monotonic(), None
        while True:
            if job.cancelled.is_set():
                self.robotd.halt()
                raise Stopped()
            now = time.monotonic()
            steady = (steady if steady is not None else now) if standing(self._state()) else None
            if steady is not None and now - steady >= self.timing.of(self.timing.standing_for_s):
                return True
            if now - started > self.timing.of(self.timing.wake_timeout_s):
                return False
            time.sleep(self.timing.tick)

    def _stand(self, job: Job) -> None:
        if standing(self._state()):
            self._ours = True                   # it moves for us from here on: we sit it down afterwards
            return
        job.phase("起身")
        if not self._wake(job):
            self._power_down(job)
            raise Problem("机器人没能站起来，已经让它坐下休息")

    def _say(self, job: Job, name: str) -> None:
        """Let the line still playing end, start one of ``name``, and wait until it is heard, so the move starts
        with the voice. Silence (no lines, no player) is never a reason to stop."""
        if not self.voice.has(name):
            return
        self.voice.wait(self.timing.of(LINE_FINISH_MAX_S), job.cancelled)
        line = self.voice.start(name)
        if line is not None:
            job.said = line["text"]
            self._sleep(job, SPEECH_LAG_S)

    def _ensure_slot(self, job: Job, path: str) -> None:
        if self.slot.file() == path:
            return
        self.slot.remember()
        if policy_of(self._state()) == SHOW_SLOT:        # never swap the network that is running
            self.robotd.halt()
            self._segment(job, 1.0)
        job.phase("换上这个表演")
        if not self.slot.load(path):
            raise Problem("这个表演没能换进机器人的技能槽位")
        self._sleep(job, self.timing.slot_settle_s)

    def _sit_down(self) -> None:
        """What ends a session of ours: the duck rests and the borrowed slot gets its own file back."""
        state = self.robotd.fresh()
        if state is None:
            return
        if self._ours and not powered_down(state) and not self._power_down(None):
            return                                   # still up: asked again at the next look, the slot waits
        state = self.robotd.fresh()
        if state is not None and policy_of(state) != SHOW_SLOT:
            self.slot.restore()

    # ------------------------------------------------------------------------------- one action
    def _do(self, job: Job) -> None:
        name = job.name
        if name == "rest":
            if not let_go(self._state()):
                self._say(job, name)
            if not let_go(self._state()) and not self._power_down(job):
                raise Problem("机器人没有在规定时间内坐下并松开关节")
            if policy_of(self._state()) != SHOW_SLOT and not self.slot.restore():
                raise Problem(f"机器人已经坐下，但{self.slot.error}")
            return
        if self._too_hot(self._state()):
            self._cool(job)
        blocked = self._blocked(self._state())
        if blocked:
            raise Problem(blocked)
        if name == "get_up":
            if not standing(self._state()):
                self._say(job, name)
            self._stand(job)
            return
        show = SHOWS.get(name)
        if show is not None:
            path = self._show_file(name)
            self._bias_for(job, show.gyro_limit)
            self._ensure_slot(job, path)
            self._stand(job)
            self._segment(job, self.timing.show_settle_s)
            self._say(job, name)
            job.phase("表演")
            took = self._one_shot(job, SHOW_SLOT, show.latest_s, show.tip_over_s)
            if policy_of(self._state()) == SHOW_SLOT:
                self.robotd.halt()
                raise Problem(f"超过 {show.latest_s:.0f} 秒还没结束，已经叫停")
            if took < show.shortest_s:
                raise Problem(f"只跑了 {took:.1f} 秒，不像是做完了整段表演")
            self._segment(job, self.timing.show_settle_s)
            return
        self._stand(job)
        self._say(job, name)
        job.phase("动作")
        if name == "look_around":
            wave = lambda amplitude: (lambda t: amplitude * math.sin(math.tau * t / 2.0))      # noqa: E731
            yaw, pitch, roll = wave(HEAD_YAW), wave(BODY_PITCH), wave(BODY_ROLL)
            self._segment(job, 2.0, head=lambda t: (0.0, 0.0, yaw(t), 0.0))
            self._segment(job, 2.0, pose=lambda t: (0.0, 0.0, pitch(t)))
            self._segment(job, 2.0, pose=lambda t: (0.0, roll(t), 0.0))
            self.robotd.notify("robot.pose", {"z": 0.0, "roll": 0.0, "pitch": 0.0, "active": False})
            self._segment(job, 1.5)
        elif name == "walk_forward":
            self._segment(job, WALK_S, move=lambda t: (WALK_VX, 0.0, 0.0))
            self._segment(job, 1.5)
        elif name in ("turn_left", "turn_right"):
            direction = 1.0 if name == "turn_left" else -1.0
            self._segment(job, TURN_S, move=lambda t: (0.0, 0.0, direction * TURN_WZ))
            self._segment(job, 2.0)
        elif name == "sit_and_stand":
            self._one_shot(job, "sit_toggle", 5.0, seen_running=True)
            self._segment(job, 2.0)
            self._one_shot(job, "sit_toggle", 6.0)
            if not standing(self._state()):
                raise Problem("机器人坐下后没有再站起来")
            self._segment(job, 2.0)
        elif name == "kick_right":
            self._one_shot(job, "kick_right", 4.0, seen_running=True)
            self._segment(job, 2.0)
        elif name == "ground_pick":
            self._one_shot(job, "ground_pick", 8.0, seen_running=True)
            self._segment(job, 3.0)

    def _perform(self, job: Job) -> None:
        with self._robot:
            self._recovered = True               # from here on the slot is this session's own business
            try:
                if job.cancelled.is_set():
                    raise Stopped()
                self._do(job)
                took = (time.monotonic() - job.started) / self.timing.scale
                job.end("succeeded", result={"completed": True, "name": job.name, "duration_s": round(took, 2),
                                             **({"said": job.said} if job.said else {})})
            except Stopped:
                self.voice.stop()
                job.end("cancelled", error="已停止")
            except Fell as exc:
                self.voice.stop()
                try:                                 # the action ends when the duck is down and safe, not before
                    job.phase("摔倒了，坐下断电")
                    self._sit_down()
                except (Problem, Stopped, OSError):
                    pass
                job.end("failed", error=f"这个动作没有做完：{exc}")
            except Problem as exc:
                job.end("failed", error=f"这个动作没有做完：{exc}")
            except Exception as exc:                 # the body keeps answering; the action says what went wrong
                self.robotd.halt()
                job.end("failed", error=f"这个动作没有做完：{type(exc).__name__}: {str(exc)[:200]}")
            finally:
                self._idle_since = time.monotonic()

    # ------------------------------------------------------------------------------- nobody is asking
    def _watch(self) -> None:
        """After the last action: sit the duck down and give the slot back. Once after a start: a show
        left in the slot by a run that was cut off is taken out again."""
        while not self._closed.wait(self.timing.of(self.timing.watch_s)):
            with self._jobs:
                busy = self._job is not None and not self._job.poll().done
            if busy or self.robotd.fresh() is None:
                continue
            due = self._ours and time.monotonic() - self._idle_since >= self.timing.of(self.timing.idle_rest_s)
            if not due and self._recovered:
                continue
            if not self._robot.acquire(blocking=False):
                continue
            try:
                with self._jobs:
                    if self._job is not None and not self._job.poll().done:
                        continue
                if due:
                    self._sit_down()
                elif not self._recovered:
                    state = self.robotd.fresh()
                    if state is not None and policy_of(state) != SHOW_SLOT:
                        self.slot.restore()
                self._recovered = True
            except (Problem, Stopped, OSError):
                self._recovered = True
            finally:
                self._robot.release()

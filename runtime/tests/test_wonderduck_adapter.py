"""Issue #104: the real WonderDuck as a body (``neuxmind_runtime/adapters/wonderduck.py``).

Everything here talks to a stand-in for the robot's own program: a unix socket that answers the same
newline JSON-RPC (``robot.subscribe`` / ``robot.state``, ``robot.enable``, ``robot.rest``, ``robot.do``,
``robot.stop``, the 25 Hz intents) and a stand-in ``robotctl`` (``policy list`` / ``policy load``). No
robot is moved by these tests.

Rules under test:

* nothing moves when the battery is low, a show's file is missing or is not the delivered one, or the gyro
  bias is above what the show stands; a hot servo sits the duck down until it has cooled (issue #105);
* a show rides in the ``kick_left`` slot and the shipped file and robotd.toml are put back when the duck rests;
* a fall, a show that does not end, a show that ends too early: stopped and said;
* a stop goes out on a connection of its own; the duck this adapter got up is sat down again when nobody asks.
"""
import hashlib
import json
import math
import os
import socket
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import _support  # noqa: F401
from _support import wait_until

from neuxmind_runtime.adapters import BUILTIN, load_adapter, wonderduck
from neuxmind_runtime.adapters.wonderduck import Timing, WonderDuck
from neuxmind_spec.manifest import validate_manifest_v2

SCALE = 0.02
ROBOTCTL = '''#!{python}
import pathlib, sys
here = pathlib.Path(__file__).parent
slot, toml, args = here / "slot.txt", here / "robotd.toml", sys.argv[1:]
if args[:2] == ["policy", "list"]:
    print("mode: walk\\n\\n   SLOT         ORIGIN     POLICY")
    print(" * walk         local      /x/velocity.onnx")
    print(" * kick_left    local      " + slot.read_text().strip())
    print(" * roulade      off        switched off")
    print("\\n   SKILL        RUNS FOR  POLICY")
    print("   kick_left       0.5 s  /x/policies/ball_kick_left.onnx")
elif args[:3] == ["policy", "load", "kick_left"]:
    slot.write_text(args[3])
    toml.write_text(toml.read_text() + "kick_left = changed\\n")
    with (here / "loads.txt").open("a") as log:
        log.write(args[3] + "\\n")
'''


class FakeRobotd:
    """The robot program, as far as this adapter uses it."""

    SKILLS = ("kick_left", "kick_right", "ground_pick")

    def __init__(self, folder: Path):
        self.path = str(folder / "s")
        self.lock = threading.RLock()
        self.policy, self.fallen, self.gravity = "held", False, [0.0, 0.0, -1.0]
        self.voltage, self.temperature, self.load, self.gyro = 7.9, 40.0, 0.0, [0.0, 0.0, 0.0]
        self.cools = 0.0                             # issue #105: degrees per robot second while the joints are let go
        self._last = time.monotonic()
        self.requests, self.notes, self.stop_peers = [], [], set()
        self.skill_s = {"kick_left": 20.0, "kick_right": 1.0, "ground_pick": 3.0}
        self.fall_at = self.fall_clears = self.refuse = None
        self.ignores = False                         # says yes to a skill and does nothing
        self.stands = True
        self._until = self._started = self._then = None
        self._closed = threading.Event()
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(self.path)
        self.server.listen(8)
        self.conns = []
        threading.Thread(target=self._accept, daemon=True).start()

    # ---- what the robot is doing -----------------------------------------------------------------
    def _advance(self):
        now = time.monotonic()
        if self.cools and self.policy == "held":
            self.temperature = max(30.0, self.temperature - self.cools * (now - self._last) / SCALE)
        self._last = now
        if self._until is not None and now >= self._until:
            self.policy, self._until = self._then or "stand", None
        if self._started is not None and self.policy in self.SKILLS:
            elapsed = (now - self._started) / SCALE
            if self.fall_at is not None and elapsed >= self.fall_at:
                self.fallen = self.fall_clears is None or elapsed < self.fall_clears

    def cool_at(self, rate):
        """Cool at ``rate`` degrees per robot second from now on (the time before is not counted)."""
        with self.lock:
            self._advance()
            self.cools = rate

    def state(self):
        with self.lock:
            self._advance()
            servo = {"temperature": self.temperature, "voltage": self.voltage, "load_percent": self.load}
            return {"policy": self.policy, "safety": {"fallen": self.fallen, "gravity": list(self.gravity)},
                    "imu": {"gyro": list(self.gyro)}, "servo_status": [dict(servo) for _ in range(15)],
                    "odom": getattr(self, "odom", {"position": [0.0, 0.0, 0.0], "yaw": 0.0}), "move": {"limited_by": []}}

    def _go(self, policy, seconds=None, then=None):
        self.policy, self._started = policy, time.monotonic()
        self._until = None if seconds is None else self._started + seconds * SCALE
        self._then = then

    def _answer(self, method, params, peer):
        with self.lock:
            self._advance()
            self.requests.append((method, params))
            if method == "robot.subscribe":
                return {"accepted": True}
            if method == "robot.enable":
                if self.stands:
                    self.fallen, self.load = False, 20.0
                    self._go("stand")
                return {"accepted": True}
            if method == "robot.rest":
                self.load = 0.0
                self._go("sit", 0.5, then="held") if self.policy != "held" else None
                return {"accepted": True}
            if method == "robot.stop":
                self.stop_peers.add(peer)
                if self.policy in self.SKILLS:
                    self._go("stand")
                return {"accepted": True}
            if method == "robot.do":
                skill = params.get("skill")
                if self.refuse:
                    return {"accepted": False, "reason": self.refuse}
                if self.ignores:
                    return {"accepted": True}
                if skill == "sit_toggle":
                    self._go("rise", 1.0) if self.policy == "sit" else self._go("sit")
                else:
                    self._go(skill, self.skill_s[skill])
                return {"accepted": True}
            return {}

    # ---- the socket ----------------------------------------------------------------------------------
    def _accept(self):
        while not self._closed.is_set():
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            self.conns.append(conn)
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        send = threading.Lock()

        def write(message):
            with send:
                conn.sendall((json.dumps(message) + "\n").encode())

        def push():
            try:
                while not self._closed.is_set():
                    write({"jsonrpc": "2.0", "method": "robot.state", "params": self.state()})
                    time.sleep(0.001)
            except OSError:
                pass

        try:
            for line in conn.makefile("r", encoding="utf-8"):
                message = json.loads(line)
                if "id" not in message:
                    with self.lock:
                        self.notes.append((message["method"], message.get("params")))
                    continue
                result = self._answer(message["method"], message.get("params") or {}, id(conn))
                write({"jsonrpc": "2.0", "id": message["id"], "result": result})
                if message["method"] == "robot.subscribe":
                    threading.Thread(target=push, daemon=True).start()
        except (OSError, ValueError):
            pass

    def asked(self, method):
        with self.lock:
            return [params for name, params in self.requests if name == method]

    def sent(self, method):
        with self.lock:
            return [params for name, params in self.notes if name == method]

    def close(self):
        self._closed.set()
        for conn in [self.server, *self.conns]:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            conn.close()


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wd"))
        self.addCleanup(self._wipe)
        self.robot = FakeRobotd(self.dir)
        self.addCleanup(self.robot.close)
        self.original = self.dir / "model-current" / "kick_left_shipped.onnx"
        self.original.parent.mkdir()
        self.original.write_bytes(b"shipped")
        (self.dir / "slot.txt").write_text(str(self.original))
        self.toml = self.dir / "robotd.toml"
        self.toml.write_text("mode = 1\n")
        self.robotctl = self.dir / "robotctl"
        self.robotctl.write_text(ROBOTCTL.format(python=sys.executable))
        self.robotctl.chmod(self.robotctl.stat().st_mode | stat.S_IXUSR)
        self.folder = self.dir / "nx"

    def _wipe(self):
        for root, dirs, files in os.walk(self.dir, topdown=False):
            for name in files:
                os.unlink(os.path.join(root, name))
            for name in dirs:
                os.rmdir(os.path.join(root, name))
        os.rmdir(self.dir)

    def body(self, **timing):
        timing = {"stale_s": 200.0, "idle_rest_s": 5000.0, "watch_s": 1.0, **timing}
        made = WonderDuck(socket_path=self.robot.path, folder=self.folder, robotctl=str(self.robotctl), toml=self.toml,
                          timing=Timing(scale=SCALE, **timing), identity="wonderduck-test")
        self.addCleanup(made.robotd.close)
        self.addCleanup(made._closed.set)
        wait_until(lambda: made.robotd.fresh() is not None)
        return made

    def deliver(self, name, data=None, sha256=None):
        shows = self.folder / "shows"
        shows.mkdir(parents=True, exist_ok=True)
        data = data if data is not None else b"onnx of " + name.encode()
        (shows / f"{name}.onnx").write_bytes(data)
        index = json.loads((shows / "index.json").read_text()) if (shows / "index.json").exists() else {}
        index[name] = {"sha256": sha256 or hashlib.sha256(data).hexdigest()}
        (shows / "index.json").write_text(json.dumps(index))
        return str(shows / f"{name}.onnx")

    def run_policy(self, body, name, timeout=20.0):
        handle = body.start_action("policy.run", {"name": name})
        wait_until(lambda: handle.poll().done, timeout=timeout)
        return handle.poll()

    def seen(self, body):
        """The adapter has the state the stand-in reports now (a state is pushed every millisecond)."""
        def same():
            servo = body.robotd.state["servo_status"][0]
            return ((servo["voltage"], servo["temperature"]) == (self.robot.voltage, self.robot.temperature)
                    and body.robotd.state["imu"]["gyro"] == self.robot.gyro)
        wait_until(same)

    def slot(self):
        return (self.dir / "slot.txt").read_text()

    def loads(self):
        log = self.dir / "loads.txt"
        return log.read_text().split() if log.exists() else []


class Manifest(Case):
    def test_it_is_a_real_body_with_the_names_of_the_simulated_duck_and_never_changes(self):
        body = self.body()

        manifest = validate_manifest_v2(body.manifest())

        self.assertIs(manifest["simulated"], False)
        self.assertEqual((manifest["vendor"], manifest["model"], manifest["family"]), ("幻尔科技", "WonderDuck", "humanoid"))
        run = next(cap for cap in manifest["capabilities"] if cap["id"] == "policy.run")
        self.assertEqual(set(run["params"]["policies"]), {
            "get_up", "rest", "look_around", "walk_forward", "turn_left", "turn_right", "sit_and_stand", "kick_right",
            "ground_pick", "penalty", "water", "floor_spin", "recharge", "drunk_circle", "flash_step", "bow_roll"})
        self.assertIn("base.odometry", [cap["id"] for cap in manifest["capabilities"]])
        self.robot.odom = {"position": [0.5, -0.25, 0.02], "yaw": math.pi / 2}
        wait_until(lambda: body.read("base.odometry")["pose"][0] == 0.5)
        pose = body.read("base.odometry")["pose"]
        self.assertEqual(pose[:3], [0.5, -0.25, 0.02])
        self.assertAlmostEqual(pose[5], math.sin(math.pi / 4))
        self.assertEqual(len(body.read("base.odometry")["velocity"]), 3)
        self.deliver("penalty")
        self.assertEqual(body.manifest(), manifest and body.manifest())
        self.assertEqual(body.status()["shows_ready"], ["penalty"])

    def test_it_is_loaded_by_its_short_name(self):
        self.assertIn("wonderduck", BUILTIN)
        os.environ.update({wonderduck.SOCKET_ENV: self.robot.path, wonderduck.DIR_ENV: str(self.folder),
                           wonderduck.ROBOTCTL_ENV: str(self.robotctl), wonderduck.TOML_ENV: str(self.toml)})
        self.addCleanup(lambda: [os.environ.pop(key, None) for key in (wonderduck.SOCKET_ENV, wonderduck.DIR_ENV,
                                                                         wonderduck.ROBOTCTL_ENV, wonderduck.TOML_ENV)])
        body = load_adapter("wonderduck")
        self.addCleanup(body.close)

        self.assertIsInstance(body, WonderDuck)
        self.assertTrue(body.manifest()["instance_id"].startswith("wonderduck-"))
        with self.assertRaises(ValueError):
            load_adapter("wonderduck", time_scale=5.0)          # only a simulated body can be sped up

    def test_health_says_when_the_robot_program_is_not_there(self):
        body = self.body(stale_s=5.0)
        self.assertEqual(body.read("system.health"), {"ok": True, "mode": "robotd:held", "errors": {}})

        self.robot.close()

        wait_until(lambda: body.read("system.health")["ok"] is False)
        self.assertEqual(body.read("system.health")["mode"], "robotd:offline")
        answer = self.run_policy(body, "get_up")
        self.assertEqual(answer.state, "failed")
        self.assertIn("robotd", answer.error)


class BeforeAnythingMoves(Case):
    def refused(self, body, name, words):
        answer = self.run_policy(body, name)
        self.assertEqual(answer.state, "failed")
        self.assertIn(words, answer.error)
        self.assertEqual(self.robot.asked("robot.enable"), [])
        self.assertEqual(self.robot.asked("robot.do"), [])
        self.assertEqual(self.loads(), [])

    def test_a_low_battery_refuses_at_once_even_with_a_hot_servo(self):
        body = self.body()
        self.robot.voltage, self.robot.temperature = 7.0, 80.0
        self.seen(body)
        started = time.monotonic()

        self.refused(body, "walk_forward", "电量不足")

        self.assertLess(time.monotonic() - started, 1.0)          # no cooling wait: a rest does not charge it
        self.assertEqual(self.robot.asked("robot.rest"), [])

    def test_a_show_whose_file_has_not_arrived_or_is_another_file_refuses(self):
        body = self.body()
        self.refused(body, "penalty", "还没有这个技能模型的文件")
        self.deliver("penalty", sha256="0" * 64)
        self.refused(body, "penalty", "和交付的不一样")

    def test_a_show_that_integrates_the_gyro_refuses_a_drifted_gyro(self):
        body = self.body()
        self.deliver("drunk_circle")
        self.deliver("penalty")
        self.robot.gyro = [0.001, 0.0102, -0.006]
        self.seen(body)

        self.refused(body, "drunk_circle", "陀螺仪零偏 0.0102")

        self.assertEqual(self.run_policy(body, "penalty").state, "succeeded")       # this one stands it

    def test_an_unknown_name_and_a_second_action_are_refused(self):
        body = self.body()
        self.assertIn("没有这个技能模型", body.start_action("policy.run", {"name": "moonwalk"}).poll().error)
        first = body.start_action("policy.run", {"name": "walk_forward"})

        second = body.start_action("policy.run", {"name": "turn_left"})

        self.assertEqual(second.poll().state, "failed")
        self.assertIn("正在做另一个动作", second.poll().error)
        wait_until(lambda: first.poll().done, timeout=20.0)
        self.assertEqual(first.poll().state, "succeeded")


class Cooling(Case):
    """Issue #105: a servo at the start limit sits the duck down to cool instead of failing the action."""

    def hot(self, body, cools):
        self.robot.temperature = 75.0
        self.seen(body)
        self.robot.cool_at(cools)

    def test_a_hot_duck_sits_down_cools_below_50_and_then_does_the_show(self):
        body = self.body()
        path = self.deliver("recharge")
        self.assertEqual(self.run_policy(body, "get_up").state, "succeeded")
        self.hot(body, cools=1.0)

        answer = self.run_policy(body, "recharge", timeout=30.0)

        self.assertEqual(answer.state, "succeeded", answer.error)
        methods = [name for name, _ in self.robot.requests]
        self.assertEqual(len(self.robot.asked("robot.rest")), 1)                    # sat down before letting go
        self.assertEqual(len(self.robot.asked("robot.enable")), 2)                  # and up again afterwards
        self.assertLess(methods.index("robot.rest"), len(methods) - 1 - methods[::-1].index("robot.enable"))
        self.assertEqual(self.loads(), [path])
        cooled = answer.result["cooled"]
        self.assertEqual(cooled["from_c"], 75.0)
        self.assertLess(cooled["to_c"], 50.0)
        self.assertGreaterEqual(cooled["waited_s"], 20.0)

    def test_cooling_cut_short_by_the_time_of_the_step_goes_on_once_below_the_start_limit(self):
        body = self.body()
        self.hot(body, cools=0.0)
        handle = body.start_action("policy.run", {"name": "kick_right"})
        # The duck lies with its joints let go and would cool before the kick is asked for: cooling starts
        # once the adapter has decided to wait. About 9 degrees in the time a kick leaves for cooling.
        wait_until(lambda: handle.poll().feedback.get("phase") == "舵机太热，坐下降温")
        self.robot.cool_at(0.1)

        wait_until(lambda: handle.poll().done, timeout=30.0)
        answer = handle.poll()

        self.assertEqual(answer.state, "succeeded", answer.error)
        cooled = answer.result["cooled"]
        self.assertEqual(cooled["from_c"], 75.0)
        self.assertTrue(50.0 <= cooled["to_c"] < 75.0, cooled)
        # It cooled until only what the kick (6 s) and getting up again (25 s) take was left of the step's 120 s
        # (counted from the start of the step, so a slow start leaves less time to cool), then kicked in time.
        self.assertLess(cooled["waited_s"], 120 - 6 - 20)
        self.assertTrue(120 - 6 - 25 <= answer.result["duration_s"] < 120, answer.result)

    def test_a_servo_that_stays_hot_for_the_time_of_the_step_fails_and_says_how_long_it_waited(self):
        body = self.body()
        self.hot(body, cools=0.0)

        answer = self.run_policy(body, "get_up", timeout=30.0)

        self.assertEqual(answer.state, "failed")
        self.assertIn("舵机太热", answer.error)
        self.assertRegex(answer.error, r"等了 \d+ 秒")
        self.assertIn("75 °C", answer.error)
        self.assertEqual(self.robot.asked("robot.enable"), [])
        self.assertEqual(self.robot.asked("robot.rest"), [])                        # its joints were let go already
        self.assertEqual(body.status()["blocked"], "舵机太热：75 °C，等降到 75 °C 以下再动")

    def test_a_stop_while_it_cools_ends_the_action_at_once(self):
        body = self.body()
        self.hot(body, cools=0.0)
        handle = body.start_action("policy.run", {"name": "walk_forward"})
        wait_until(lambda: handle.poll().feedback.get("phase") == "舵机太热，坐下降温")

        handle.cancel()

        wait_until(lambda: handle.poll().done, timeout=2.0)
        self.assertEqual(handle.poll().state, "cancelled")
        self.assertEqual(self.robot.asked("robot.enable"), [])


class Actions(Case):
    def test_getting_up_and_resting(self):
        body = self.body()

        up = self.run_policy(body, "get_up")

        self.assertEqual(up.state, "succeeded")
        self.assertEqual(up.result["completed"], True)
        self.assertEqual(up.result["name"], "get_up")
        self.assertEqual(self.robot.asked("robot.enable"), [{"on": True}])
        self.assertEqual(self.robot.policy, "stand")
        self.assertEqual(self.run_policy(body, "get_up").state, "succeeded")         # already up: nothing is asked again
        self.assertEqual(len(self.robot.asked("robot.enable")), 1)

        down = self.run_policy(body, "rest")

        self.assertEqual(down.state, "succeeded")
        self.assertEqual(self.robot.state()["policy"], "held")
        self.assertEqual(len(self.robot.asked("robot.rest")), 1)
        self.assertEqual(self.robot.asked("robot.relax"), [])
        self.run_policy(body, "rest")                                                # let go already
        self.assertEqual(len(self.robot.asked("robot.rest")), 1)

    def test_joints_held_under_power_are_let_go_by_rest(self):
        self.robot.load = 12.4                      # 2026-12-04: "held", lying on its side, a servo at 89 C under load
        self.robot.temperature = 89.0
        body = self.body()

        self.assertEqual(self.run_policy(body, "rest").state, "succeeded")           # resting is never refused

        self.assertEqual(len(self.robot.asked("robot.rest")), 1)

    def test_walking_sends_the_speed_and_then_stands_still(self):
        body = self.body()

        answer = self.run_policy(body, "walk_forward")

        self.assertEqual(answer.state, "succeeded")
        moves = self.robot.sent("robot.move")
        self.assertEqual(moves[0], {"vx": 0.15, "vy": 0.0, "vyaw": 0.0})
        self.assertEqual(moves[-1], {"vx": 0.0, "vy": 0.0, "vyaw": 0.0})
        self.assertGreaterEqual(answer.result["duration_s"], 5.5)

    def test_turning_looking_around_and_the_one_shot_skills(self):
        body = self.body()

        for name in ("turn_left", "turn_right", "look_around", "sit_and_stand", "kick_right", "ground_pick"):
            self.assertEqual(self.run_policy(body, name).state, "succeeded", name)

        turns = {move["vyaw"] for move in self.robot.sent("robot.move")}
        self.assertEqual(turns, {0.8, -0.8, 0.0})
        self.assertTrue(any(abs(head["head_yaw"]) > 0.4 for head in self.robot.sent("robot.head")))
        self.assertEqual(self.robot.sent("robot.pose")[-1], {"z": 0.0, "roll": 0.0, "pitch": 0.0, "active": False})
        self.assertEqual([call["skill"] for call in self.robot.asked("robot.do")], ["sit_toggle", "sit_toggle", "kick_right", "ground_pick"])

    def test_a_skill_the_robot_does_not_accept_is_said(self):
        body = self.body()
        self.robot.refuse = "busy"

        answer = self.run_policy(body, "kick_right")

        self.assertEqual(answer.state, "failed")
        self.assertIn("没有接受这个动作：busy", answer.error)

    def test_a_skill_the_robot_accepts_and_does_not_do_is_not_a_success(self):
        body = self.body()
        self.robot.ignores = True

        for name in ("kick_right", "ground_pick", "sit_and_stand"):
            answer = self.run_policy(body, name)

            self.assertEqual(answer.state, "failed", name)
            self.assertIn("没有看到它做", answer.error)


class Shows(Case):
    def test_a_show_rides_in_the_slot_and_the_shipped_file_comes_back_at_rest(self):
        body = self.body()
        penalty, water = self.deliver("penalty"), self.deliver("water")
        before = self.toml.read_bytes()

        first = self.run_policy(body, "penalty")

        self.assertEqual(first.state, "succeeded", first.error)
        self.assertEqual(self.slot(), penalty)
        self.assertEqual(self.robot.asked("robot.do"), [{"skill": "kick_left"}])
        self.assertGreaterEqual(first.result["duration_s"], 20.0)
        self.assertNotEqual(self.toml.read_bytes(), before)
        self.assertEqual(self.run_policy(body, "water").state, "succeeded")          # the next show: swapped where it stands
        self.assertEqual(self.loads(), [penalty, water])
        self.assertEqual(len(self.robot.asked("robot.rest")), 0)

        self.assertEqual(self.run_policy(body, "rest").state, "succeeded")

        self.assertEqual(self.slot(), str(self.original))
        self.assertEqual(self.toml.read_bytes(), before)
        self.assertNotIn("slot", body.status())

    def test_resting_says_when_the_shipped_file_did_not_come_back(self):
        body = self.body()
        self.deliver("penalty")
        self.assertEqual(self.run_policy(body, "penalty").state, "succeeded")
        working = self.robotctl.read_text()
        self.robotctl.write_text(working.replace('["policy", "load", "kick_left"]', '["never"]'))      # loads nothing any more

        answer = self.run_policy(body, "rest")

        self.assertEqual(answer.state, "failed")
        self.assertIn("已经坐下，但出厂的技能文件没有换回槽位", answer.error)
        self.assertEqual(self.robot.state()["policy"], "held")
        self.assertIn("slot", body.status())

        self.robotctl.write_text("#!/bin/sh\nexit 1\n")                             # and now it cannot even be read
        self.assertIn("读不到机器人的技能槽位", self.run_policy(body, "rest").error)

        self.robotctl.write_text(working)
        self.assertEqual(self.run_policy(body, "rest").state, "succeeded")
        self.assertEqual(self.slot(), str(self.original))

    def test_a_file_another_program_put_into_the_slot_is_never_taken_for_the_shipped_one(self):
        body = self.body()
        self.deliver("penalty")
        theirs = self.dir / "someone-elses-show" / "theirs.onnx"
        theirs.parent.mkdir()
        theirs.write_bytes(b"theirs")
        (self.dir / "slot.txt").write_text(str(theirs))

        answer = self.run_policy(body, "penalty")

        self.assertEqual(answer.state, "failed")
        self.assertIn("别的程序", answer.error)
        self.assertEqual((self.loads(), self.slot()), ([], str(theirs)))
        self.assertEqual(self.robot.asked("robot.do"), [])
        self.assertFalse((self.folder / "slot.json").exists())

    def test_a_settings_file_robotd_rewrote_itself_counts_as_put_back_only_when_it_says_the_same(self):
        body = self.body()
        twin = self.dir / "policies" / "kick_left.onnx"                      # the same network under the name the file had
        twin.parent.mkdir()
        twin.write_bytes(self.original.read_bytes())
        other = self.dir / "policies" / "other.onnx"
        other.write_bytes(b"another network")
        slot, line = body.slot, 'mode = 1\nkick_left = "{}"\nkick_right = "/x/right.onnx"\n'
        self.folder.mkdir(parents=True, exist_ok=True)
        slot.toml_copy.write_text(line.format(twin))

        self.toml.write_text(line.format(self.original))
        self.assertTrue(slot._same_setting(str(self.original)))
        slot.toml_copy.write_text(line.format(other))                         # it named another network before
        self.assertFalse(slot._same_setting(str(self.original)))
        slot.toml_copy.write_text(line.format(twin))
        self.toml.write_text(line.format(self.original).replace("mode = 1", "mode = 2"))     # something else changed too
        self.assertFalse(slot._same_setting(str(self.original)))
        self.toml.write_text(line.format(self.original) + "extra = 1\n")
        self.assertFalse(slot._same_setting(str(self.original)))

    def test_a_show_that_ends_too_early_or_does_not_end(self):
        body = self.body()
        self.deliver("penalty")
        self.robot.skill_s["kick_left"] = 3.0

        early = self.run_policy(body, "penalty")

        self.assertEqual(early.state, "failed")
        self.assertIn("不像是做完了整段表演", early.error)
        self.robot.skill_s["kick_left"] = 500.0
        late = self.run_policy(body, "penalty")
        self.assertEqual(late.state, "failed")
        self.assertIn("超过 35 秒还没结束，已经叫停", late.error)
        wait_until(lambda: self.robot.asked("robot.stop"))
        wait_until(lambda: self.robot.state()["policy"] == "stand")

    def test_a_fall_stops_the_show_sits_the_duck_down_and_gives_the_slot_back(self):
        body = self.body()
        self.deliver("flash_step")
        self.robot.fall_at = 10.0

        answer = self.run_policy(body, "flash_step")

        self.assertEqual(answer.state, "failed")
        self.assertIn("摔倒了", answer.error)
        self.assertRegex(answer.error, r"「表演」开始后 \d+\.\d 秒")
        kept = list((self.folder / "falls").glob("*-flash_step.jsonl"))            # what it reported before it fell
        self.assertEqual(len(kept), 1)
        self.assertIn("falls/" + kept[0].name, answer.error)
        self.assertEqual(self.robot.state()["policy"], "held")                      # the answer comes when the duck is down
        self.assertEqual(self.slot(), str(self.original))
        rows = [json.loads(line) for line in kept[0].read_text().splitlines()]
        self.assertTrue(rows[-1]["fallen"] and not rows[0]["fallen"])
        self.assertEqual({"t", "phase", "policy", "fallen", "gravity", "max_load_percent"}, set(rows[-1]))
        wait_until(lambda: self.robot.asked("robot.stop"))
        wait_until(lambda: self.robot.asked("robot.rest"))
        wait_until(lambda: self.slot() == str(self.original), timeout=10.0)

    def test_a_show_that_rolls_over_on_purpose_is_not_stopped_while_it_rolls(self):
        body = self.body()
        self.deliver("bow_roll")
        self.robot.fall_at, self.robot.fall_clears = 0.6, 4.3

        answer = self.run_policy(body, "bow_roll")

        self.assertEqual(answer.state, "succeeded", answer.error)
        self.assertEqual(self.robot.asked("robot.stop"), [])

    def test_a_duck_that_is_up_sits_down_once_to_have_its_gyro_measured(self):
        self.robot._go("stand")
        self.robot.load = 20.0
        body = self.body()
        self.deliver("drunk_circle")
        self.robot.skill_s["kick_left"] = 27.0

        answer = self.run_policy(body, "drunk_circle")

        self.assertEqual(answer.state, "succeeded", answer.error)
        self.assertEqual(len(self.robot.asked("robot.rest")), 1)
        self.assertLess(body.status()["gyro_bias_rad_s"], 0.005)
        self.assertEqual(self.run_policy(body, "drunk_circle").state, "succeeded")   # measured a moment ago: not again
        self.assertEqual(len(self.robot.asked("robot.rest")), 1)

    def test_a_show_left_in_the_slot_by_a_run_that_was_cut_off_is_taken_out_at_the_next_start(self):
        first = self.body()
        self.deliver("penalty")
        self.assertEqual(self.run_policy(first, "penalty").state, "succeeded")
        first._closed.set()                                     # the runtime is killed: nothing is put back
        first.robotd.close()
        self.assertNotEqual(self.slot(), str(self.original))
        self.robot._go("held")

        self.body()

        wait_until(lambda: self.slot() == str(self.original), timeout=10.0)
        wait_until(lambda: self.toml.read_bytes() == b"mode = 1\n")


class Stopping(Case):
    def test_a_stop_ends_the_action_on_a_connection_of_its_own(self):
        body = self.body()
        self.deliver("penalty")
        handle = body.start_action("policy.run", {"name": "penalty"})
        wait_until(lambda: self.robot.asked("robot.do"))

        body.stop()

        wait_until(lambda: handle.poll().done)
        self.assertEqual(handle.poll().state, "cancelled")
        self.assertEqual(self.robot.state()["policy"], "stand")
        main = {id(conn) for conn in self.robot.conns[:1]}
        self.assertTrue(self.robot.stop_peers - main)           # not the connection the state comes on

    def test_every_stop_is_sent_while_the_duck_is_up_and_none_when_its_joints_are_let_go(self):
        body = self.body()
        body.stop()
        time.sleep(0.05)
        self.assertEqual(self.robot.asked("robot.stop"), [])
        self.run_policy(body, "get_up")

        for _ in range(3):
            body.invoke("safety.stop", {})

        wait_until(lambda: len(self.robot.asked("robot.stop")) == 3)

    def test_cancelling_the_handle_stops_only_while_it_runs(self):
        body = self.body()
        handle = body.start_action("policy.run", {"name": "walk_forward"})
        wait_until(lambda: self.robot.sent("robot.move"))

        handle.cancel()

        wait_until(lambda: handle.poll().done)
        self.assertEqual(handle.poll().state, "cancelled")
        stops = len(self.robot.asked("robot.stop"))
        handle.cancel()
        time.sleep(0.05)
        self.assertEqual(len(self.robot.asked("robot.stop")), stops)


class NobodyAsks(Case):
    def test_the_duck_this_adapter_got_up_is_sat_down_again(self):
        body = self.body(idle_rest_s=5.0, watch_s=0.5)
        penalty = self.deliver("penalty")
        self.assertEqual(self.run_policy(body, "penalty").state, "succeeded")
        self.assertEqual(self.slot(), penalty)

        wait_until(lambda: self.robot.asked("robot.rest"), timeout=10.0)

        wait_until(lambda: self.robot.state()["policy"] == "held")
        wait_until(lambda: self.slot() == str(self.original), timeout=10.0)

    def test_a_duck_somebody_else_stood_up_is_left_alone(self):
        self.robot._go("stand")
        self.robot.load = 20.0
        self.body(idle_rest_s=1.0, watch_s=0.5)

        time.sleep(0.5)

        self.assertEqual(self.robot.asked("robot.rest"), [])
        self.assertEqual(self.robot.state()["policy"], "stand")

    def test_closing_sits_it_down(self):
        body = self.body()
        self.run_policy(body, "get_up")

        body.close()

        self.assertEqual(len(self.robot.asked("robot.rest")), 1)


class Reconnecting(Case):
    def test_it_finds_the_robot_program_again_after_a_restart(self):
        body = self.body(stale_s=5.0, reconnect_s=1.0)
        self.robot.close()
        os.unlink(self.robot.path)
        wait_until(lambda: body.read("system.health")["ok"] is False)

        self.robot = FakeRobotd(self.dir)
        self.addCleanup(self.robot.close)

        wait_until(lambda: body.read("system.health")["ok"] is True)
        self.assertEqual(self.run_policy(body, "get_up").state, "succeeded")


if __name__ == "__main__":
    unittest.main()

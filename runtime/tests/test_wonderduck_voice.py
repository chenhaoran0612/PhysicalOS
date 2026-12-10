"""The WonderDuck says a line as a skill starts (issue #104 follow-up): ``adapters/wonderduck_voice.py`` through
the adapter, against the stand-in robot program of ``test_wonderduck_adapter`` and a stand-in player that
keeps what it was given to play."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
import time
import unittest
import zipfile

from test_wonderduck_adapter import Case, wait_until

from neuxmind_runtime.adapters import wonderduck_voice

PLAYER = '''#!{python}
import os, pathlib, sys, time
here = pathlib.Path(__file__).parent
data = sys.stdin.buffer.read()
count = len(list(here.glob("played-*.pcm")))
(here / ("played-%d.pcm" % count)).write_bytes(data)
(here / "player-args.txt").write_text(" ".join(sys.argv[1:]))
time.sleep(float((here / "hold.txt").read_text()) if (here / "hold.txt").exists() else 0)
'''
LINES = {"penalty": ["看我这假动作点球", "点球大战"], "get_up": ["本鸭要起身啦"], "rest": ["坐下歇会"],
         "kick_right": ["右脚射门"]}


class Voice(Case):
    def setUp(self):
        super().setUp()
        self.player = self.dir / "player"
        self.player.write_text(PLAYER.format(python=sys.executable))
        self.player.chmod(self.player.stat().st_mode | stat.S_IXUSR)
        os.environ[wonderduck_voice.PLAYER_ENV] = str(self.player)
        self.addCleanup(os.environ.pop, wonderduck_voice.PLAYER_ENV, None)

    def deliver_voice(self, lines=LINES, sha256=None):
        folder = self.folder / "voice"
        folder.mkdir(parents=True, exist_ok=True)
        index, self.sounds = {}, {}
        with zipfile.ZipFile(folder / "voice.zip", "w", zipfile.ZIP_STORED) as archive:
            for skill, texts in lines.items():
                index[skill] = []
                for number, text in enumerate(texts, 1):
                    name, data = f"{skill}_{number}.pcm", (skill + str(number)).encode() * 64
                    archive.writestr(name, data)
                    index[skill].append({"text": text, "file": name, "seconds": 1.0})
                    self.sounds[data] = text
            archive.writestr("narration.json", json.dumps({"rate": 24000, "lines": index}, ensure_ascii=False))
        digest = sha256 or hashlib.sha256((folder / "voice.zip").read_bytes()).hexdigest()
        (folder / "index.json").write_text(json.dumps({"file": "voice.zip", "sha256": digest}))

    def played(self):
        return [path.read_bytes() for path in sorted(self.dir.glob("played-*.pcm"))]

    def test_a_show_says_one_of_its_lines_through_the_robots_player_before_it_moves(self):
        self.deliver("penalty")
        self.deliver_voice()
        body = self.body()

        answer = self.run_policy(body, "penalty")

        self.assertEqual(answer.state, "succeeded", answer.error)
        wait_until(lambda: self.played())
        said = [self.sounds[data] for data in self.played()]
        self.assertEqual(said[-1], answer.result["said"])
        self.assertIn(answer.result["said"], LINES["penalty"])
        args = (self.dir / "player-args.txt").read_text().split()
        self.assertEqual(args, ["-q", "-D", "plughw:aic3104", "-t", "raw", "-f", "S16_LE", "-r", "24000", "-c", "1"])
        self.assertEqual(body.status()["voice_lines"], 5)

    def test_getting_up_and_resting_speak_only_when_they_move_the_duck(self):
        self.deliver_voice()
        body = self.body()

        self.assertEqual(self.run_policy(body, "rest").state, "succeeded")              # already down: nothing to say
        self.assertEqual(self.played(), [])
        first = self.run_policy(body, "get_up")
        again = self.run_policy(body, "get_up")                                          # already up: nothing to say
        down = self.run_policy(body, "rest")

        self.assertEqual(first.result.get("said"), "本鸭要起身啦")
        self.assertNotIn("said", again.result)
        self.assertEqual(down.result.get("said"), "坐下歇会")

    def test_a_line_is_not_said_twice_in_a_row_when_there_is_another(self):
        self.deliver("penalty")
        self.deliver_voice()
        body = self.body()

        said = [self.run_policy(body, "penalty").result["said"] for _ in range(3)]

        self.assertNotEqual(said[0], said[1])
        self.assertNotEqual(said[1], said[2])

    def test_without_its_lines_a_file_that_is_not_the_listed_one_or_a_player_the_skill_runs_silent(self):
        body = self.body()
        self.assertEqual(self.run_policy(body, "kick_right").state, "succeeded")         # nothing delivered
        self.assertEqual(body.status()["voice_lines"], 0)

        self.deliver_voice(sha256="0" * 64)
        answer = self.run_policy(body, "kick_right")

        self.assertEqual(answer.state, "succeeded")
        self.assertNotIn("said", answer.result)
        self.assertIn("不是同一份", body.status()["voice"])
        self.assertEqual(self.played(), [])

        self.deliver_voice()
        self.player.unlink()
        os.environ[wonderduck_voice.PLAYER_ENV] = str(self.dir / "gone")
        silent = self.body()
        self.assertEqual(self.run_policy(silent, "kick_right").state, "succeeded")
        self.assertIn("播放没有开始", silent.status()["voice"])

    def test_stopping_the_skill_stops_its_line(self):
        self.deliver("penalty")
        self.deliver_voice()
        (self.dir / "hold.txt").write_text("30")
        body = self.body()

        handle = body.start_action("policy.run", {"name": "penalty"})
        wait_until(lambda: body.voice.busy(), timeout=10.0)
        handle.cancel()

        wait_until(lambda: handle.poll().done, timeout=10.0)
        self.assertEqual(handle.poll().state, "cancelled")
        wait_until(lambda: not body.voice.busy(), timeout=5.0)


class FindPlayer(unittest.TestCase):
    def test_the_player_robotd_names_is_used(self):
        import tempfile
        from pathlib import Path
        folder = Path(tempfile.mkdtemp(prefix="wdp"))
        self.addCleanup(lambda: [p.unlink() for p in folder.iterdir()] and folder.rmdir())
        toml = folder / "robotd.toml"
        toml.write_text('[robot]\nplayer = "/not/this"\n[audio]\ndevice = "x"\nplayer = "/opt/vendor/audio-output.py"\n')
        os.environ.pop(wonderduck_voice.PLAYER_ENV, None)

        self.assertEqual(wonderduck_voice.find_player(toml), "/opt/vendor/audio-output.py")


if __name__ == "__main__":
    unittest.main()

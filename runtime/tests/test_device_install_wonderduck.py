"""``device_install.sh remove`` on a WonderDuck (issue #104): the install is not deleted while the robot's
``kick_left`` slot runs, or may run, a show file out of it.

Only the function that decides this is run here (cut out of the script), so the check works wherever bash
does; the whole script is tested on Linux in ``test_device_install.py``.
"""
from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from _support import RUNTIME_DIR

SCRIPT = RUNTIME_DIR / "deploy" / "device_install.sh"
FUNCTION = re.compile(r"^wonderduck_slot_free\(\) \{.*?^\}\n", re.S | re.M)


@unittest.skipIf(shutil.which("bash") is None, "没有 bash")
class SlotFree(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wd-remove"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.root = self.dir / "neuxmind"
        (self.root / "wonderduck" / "shows").mkdir(parents=True)
        (self.root / "adapter").write_text("wonderduck\n")
        self.toml = self.dir / "robotd.toml"
        self.toml.write_text('kick_left = "/opt/model-current/kick_left.onnx"\n')
        self.ctl = self.dir / "robotctl"
        self.show = f"{self.root}/wonderduck/shows/penalty.onnx"

    def robotctl(self, body: str) -> None:
        self.ctl.write_text("#!/bin/sh\n" + body + "\n")
        self.ctl.chmod(self.ctl.stat().st_mode | stat.S_IXUSR)

    def free(self) -> bool:
        function = FUNCTION.search(SCRIPT.read_text(encoding="utf-8")).group(0)
        text = (f'ADAPTER_FILE="{self.root}/adapter"\nWONDERDUCK_DIR="{self.root}/wonderduck"\n{function}wonderduck_slot_free\n')
        env = {**os.environ, "NEUXMIND_WONDERDUCK_ROBOTCTL": str(self.ctl), "NEUXMIND_WONDERDUCK_TOML": str(self.toml)}
        return subprocess.run(["bash", "-c", text], env=env, timeout=30).returncode == 0

    def test_the_shipped_file_in_the_slot_lets_the_install_go(self):
        self.robotctl('echo " * kick_left    local      /opt/model-current/kick_left.onnx"')

        self.assertTrue(self.free())

    def test_a_show_file_in_the_slot_keeps_the_install(self):
        self.robotctl(f'echo " * kick_left    local      {self.show}"')

        self.assertFalse(self.free())

    def test_a_robot_program_that_does_not_answer_is_judged_by_what_it_will_load(self):
        self.robotctl("exit 1")

        self.assertTrue(self.free())

        self.toml.write_text(f'kick_left = "{self.show}"\n')
        self.assertFalse(self.free())

        self.toml.unlink()                                   # nothing can be read: counts as in use
        self.assertFalse(self.free())

    def test_another_body_and_a_robot_without_the_program_are_not_asked(self):
        self.robotctl(f'echo " * kick_left    local      {self.show}"')
        (self.root / "adapter").write_text("sim_quadruped\n")

        self.assertTrue(self.free())

        (self.root / "adapter").write_text("wonderduck\n")
        self.ctl.unlink()
        self.assertTrue(self.free())


if __name__ == "__main__":
    unittest.main()

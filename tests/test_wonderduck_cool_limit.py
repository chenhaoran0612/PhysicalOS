"""Issue #105: the real WonderDuck waits for a hot servo to cool only as long as the step's time allows.
The adapter cannot ask the console for that time, so it keeps its own copy; this test keeps the copies equal."""
import unittest

from brainos import duck_real, duck_skills
from neuxmind_runtime.adapters import wonderduck


class CoolingFitsTheStepTime(unittest.TestCase):
    def test_the_adapter_counts_on_the_time_the_console_gives_a_step(self):
        self.assertEqual(wonderduck.RUN_LIMIT_S, duck_skills.TIMEOUT_S)
        self.assertEqual(wonderduck.RUN_LIMIT_S, duck_real.STEP_TIMEOUT_S)

    def test_the_longest_show_still_leaves_time_to_cool(self):
        longest = max(show.latest_s for show in wonderduck.SHOWS.values())
        self.assertGreater(wonderduck.RUN_LIMIT_S - longest - wonderduck.AFTER_COOLING_S, 10)


if __name__ == '__main__':
    unittest.main()

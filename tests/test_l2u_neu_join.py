import hashlib
from pathlib import Path
import subprocess
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "l2u_join_neu.sh"
SAMPLE_PHRASE = "test-only-phrase"


class Control:
    def __init__(self, fail=()):
        self.fail = fail
        self.calls = []

    def __call__(self, command):
        self.calls.append(command)
        if any(command.startswith(prefix) for prefix in self.fail):
            return "FAIL"
        if command == "ADD_NETWORK":
            return "17"
        if command == "LIST_NETWORKS":
            return "network id / ssid / bssid / flags\n3\told\tany\t[CURRENT]"
        if command.startswith("GET_NETWORK") and command.endswith(" priority"):
            return "0"
        return "OK"


class JoinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = SCRIPT.read_text()
        payload = source.split("<<'L2U_JOIN_NEU'", 1)[1].split("\n", 1)[1]
        payload = payload.split("\nL2U_JOIN_NEU", 1)[0]
        cls.api = {"__name__": "offline_test"}
        exec(compile(payload, str(SCRIPT), "exec"), cls.api)

    def test_success_enables_only_new_profile_using_derived_key(self):
        control = Control()
        self.api["join_wpa"](control, SAMPLE_PHRASE, lambda net: net == "17")
        calls = control.calls
        self.assertEqual(calls.count("ADD_NETWORK"), 1)
        self.assertTrue(any(x in calls for x in (
            'SET_NETWORK 17 ssid "Neu"', "SET_NETWORK 17 ssid 4e6575",
            "SET_NETWORK 17 ssid 4E6575",
        )))
        psk = hashlib.pbkdf2_hmac("sha1", SAMPLE_PHRASE.encode(), b"Neu", 4096, 32).hex()
        self.assertIn("SET_NETWORK 17 psk " + psk, calls)
        self.assertIn("ENABLE_NETWORK 17", calls)
        self.assertFalse(any(x.startswith(("REMOVE_NETWORK", "SELECT_NETWORK", "DISABLE_NETWORK",
                                           "SAVE_CONFIG")) for x in calls))
        self.assertNotIn(SAMPLE_PHRASE, "\n".join(calls))

    def test_failures_remove_only_our_profile_and_raise(self):
        for failing, associated in [((), False), (("SET_NETWORK",), True),
                                    (("ENABLE_NETWORK",), True), (("REMOVE_NETWORK",), False)]:
            with self.subTest(failing=failing, associated=associated):
                control = Control(failing)
                with self.assertRaises(RuntimeError):
                    self.api["join_wpa"](control, SAMPLE_PHRASE, lambda _: associated)
                removals = [x for x in control.calls if x.startswith("REMOVE_NETWORK")]
                self.assertEqual(removals, ["REMOVE_NETWORK 17"])
                self.assertFalse(any(x.startswith(("SELECT_NETWORK", "DISABLE_NETWORK",
                                                   "SAVE_CONFIG")) for x in control.calls))

    def test_address_must_be_usable_on_the_station(self):
        rows = "\n".join((
            "7: wlan1    inet 198.51.100.1/24 scope global wlan1",
            "6: wlan0    inet 169.254.1.1/16 scope link wlan0",
            "6: wlan0    inet 192.0.2.4/24 scope global deprecated wlan0",
            "6: wlan0    inet 192.0.2.5/24 scope global dynamic wlan0",
        ))
        self.assertEqual(list(self.api["ipv4s"](rows)), ["192.0.2.5"])

    def test_requires_completed_handshake_for_new_profile(self):
        confirmed = self.api["confirmed"]
        for state, ssid, profile, expected in [
            ("4WAY_HANDSHAKE", "Neu", "17", False),
            ("COMPLETED", "Neu", "3", False),
            ("COMPLETED", "Neu_guest", "17", False),
            ("COMPLETED", "Neu", "17", True),
        ]:
            status = f"wpa_state={state}\nssid={ssid}\nid={profile}\n"
            with self.subTest(status=status):
                self.assertEqual(confirmed(lambda _: status, "17"), expected)

    def test_shell_heredoc_can_be_pasted(self):
        subprocess.run(["sh", "-n", str(SCRIPT)], check=True)


if __name__ == "__main__":
    unittest.main()

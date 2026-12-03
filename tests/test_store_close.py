"""Closing the store while another thread writes (the app quitting while simulated robots are brought back).

``Store.close`` used to close SQLite under a ``put`` running in another thread and Python died with SIGSEGV.
"""
import os
import subprocess
import sys
import tempfile
import textwrap
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from brainos import sim_robots
from brainos.store import Store, StoreClosed

ROOT = Path(__file__).resolve().parents[1]
RACE_ROUNDS = 200
RACE_TIMEOUT_S = 120

# Runs in a child process: before the fix this crashed the interpreter (rc -11) within a few rounds.
RACE = textwrap.dedent('''
    import sys, tempfile, threading
    from brainos.store import Store, StoreClosed
    rounds, stopped = int(sys.argv[1]), 0
    for _ in range(rounds):
        store = Store(tempfile.mkdtemp())
        writing = threading.Event()
        seen = []
        def write():
            n = 0
            try:
                while True:
                    store.put('robots', {'id': f'r{n % 5}', 'note': 'x' * 2000})
                    n += 1
                    writing.set()
            except StoreClosed:
                seen.append('closed')
            except BaseException as exc:
                seen.append(repr(exc))
        thread = threading.Thread(target=write)
        thread.start()
        writing.wait()
        store.close()
        thread.join()
        assert seen == ['closed'], seen
        stopped += 1
    print('stopped', stopped)
''')


class StoreCloseRace(unittest.TestCase):
    def test_closing_while_another_thread_puts_never_crashes(self):
        env = {**os.environ, 'PYTHONPATH': os.pathsep.join([str(ROOT), os.environ.get('PYTHONPATH', '')])}
        result = subprocess.run([sys.executable, '-X', 'faulthandler', '-c', RACE, str(RACE_ROUNDS)], cwd=ROOT, env=env,
                                capture_output=True, text=True, timeout=RACE_TIMEOUT_S)
        self.assertEqual(result.returncode, 0, result.stderr[-3000:])
        self.assertEqual(result.stdout.strip(), f'stopped {RACE_ROUNDS}')


class StoreClose(unittest.TestCase):
    def setUp(self):
        self.store = Store(tempfile.mkdtemp())
        self.store.put('robots', {'id': 'r1'})

    def test_close_waits_for_the_thread_inside_the_store(self):
        inside, release, closed = threading.Event(), threading.Event(), threading.Event()

        def hold():
            with self.store.atomic():
                inside.set()
                release.wait(5)
                self.store.put('robots', {'id': 'r2'})     # still works: close has not happened yet

        holder = threading.Thread(target=hold)
        holder.start()
        inside.wait(5)
        closer = threading.Thread(target=lambda: (self.store.close(), closed.set()))
        closer.start()
        self.assertFalse(closed.wait(0.3), 'close did not wait for the store lock')
        release.set()
        holder.join(5)
        closer.join(5)
        self.assertTrue(closed.is_set())
        self.assertTrue(self.store.closed)

    def test_every_use_after_close_raises_store_closed(self):
        self.store.close()
        calls = [lambda: self.store.list('robots'), lambda: self.store.kinds(), lambda: self.store.get('robots', 'r1'),
                 lambda: self.store.put('robots', {'id': 'r3'}), lambda: self.store.delete('robots', 'r1')]
        for call in calls:
            with self.assertRaises(StoreClosed):
                call()

    def test_store_closed_is_not_a_value_error(self):
        # Callers read ValueError as "record not found / bad input"; a closed store must not pass for that.
        self.assertFalse(issubclass(StoreClosed, ValueError))

    def test_closing_twice_is_harmless(self):
        self.store.close()
        self.store.close()
        self.assertTrue(self.store.closed)


class FakeProcess:
    """A SimProcess whose start returns when the test says so (the app quits meanwhile)."""
    instances = []
    first_started = threading.Event()

    def __init__(self, robot_id, *args):
        self.robot_id, self.stopped = robot_id, False
        self.started, self.release = threading.Event(), threading.Event()
        FakeProcess.instances.append(self)

    def start(self, timeout):
        self.started.set()
        FakeProcess.first_started.set()
        self.release.wait(5)
        return 'http://127.0.0.1:1'

    def stop(self):
        self.stopped = True


class ResumeWhileQuitting(unittest.TestCase):
    """The app quits while the simulated robots of last time are still being brought back."""

    def setUp(self):
        FakeProcess.instances = []
        FakeProcess.first_started = threading.Event()
        self.store = Store(tempfile.mkdtemp())
        for rid in ('s1', 's2'):
            self.store.put('robots', {'id': rid, 'token': 't', 'sim': {'enabled': True, 'adapter': 'sim'}})
        self.platform = SimpleNamespace(store=self.store, redact=lambda r: r, connect_robot=lambda p: None)
        self.sims = sim_robots.SimRobots(self.platform, tempfile.mkdtemp())
        patcher = mock.patch.object(sim_robots, 'SimProcess', FakeProcess)
        patcher.start()
        self.addCleanup(patcher.stop)

    def resume_and_quit(self):
        errors = []
        hook = threading.excepthook
        threading.excepthook = lambda args: errors.append(args.exc_value)
        self.addCleanup(setattr, threading, 'excepthook', hook)
        self.sims.resume_all()
        resume = next(t for t in threading.enumerate() if t.name == 'nx-sim-resume')
        self.assertTrue(FakeProcess.first_started.wait(5))
        self.sims.close()               # what the app's close does, in its order
        self.store.close()
        FakeProcess.instances[0].release.set()
        resume.join(5)
        self.assertFalse(resume.is_alive())
        return errors

    def test_the_resume_thread_ends_without_an_error(self):
        self.assertEqual(self.resume_and_quit(), [])

    def test_a_robot_started_after_close_is_stopped_and_the_rest_are_not_started(self):
        self.resume_and_quit()
        self.assertEqual(len(FakeProcess.instances), 1)    # the second robot is never started
        self.assertTrue(FakeProcess.instances[0].stopped)  # nobody else would stop its child
        self.assertEqual(self.sims.procs, {})


if __name__ == '__main__':
    unittest.main()

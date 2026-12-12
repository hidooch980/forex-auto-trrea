import signal
import sys
import threading
import time
import unittest

from asi_core.worker_runtime import BoundedProcessRunner, ProcessKillSwitch


class WorkerRuntimeTests(unittest.TestCase):
    def make_runner(self, switch, *prefixes):
        return BoundedProcessRunner(
            {sys.executable: tuple(prefixes)},
            kill_switch=switch,
        )

    def test_allowlisted_worker_runs_with_bounded_output(self):
        switch = ProcessKillSwitch()
        runner = self.make_runner(switch, ("-c", "print('safe-worker')"))
        result = runner.run((sys.executable, "-c", "print('safe-worker')"))
        self.assertEqual(result.status, "COMPLETED")
        self.assertEqual(result.stdout.strip(), "safe-worker")
        self.assertTrue(result.hard_limits_enforced)

    def test_unlisted_command_is_never_started(self):
        switch = ProcessKillSwitch()
        runner = self.make_runner(switch, ("-c", "print('safe-worker')"))
        result = runner.run((sys.executable, "-c", "print('not-allowed')"))
        self.assertEqual(result.status, "COMMAND_NOT_ALLOWLISTED")

    def test_timeout_and_output_limit_terminate_worker(self):
        switch = ProcessKillSwitch()
        runner = self.make_runner(
            switch,
            ("-c", "import time; time.sleep(2)"),
            ("-c", "print('x' * 10000)"),
        )
        timed = runner.run(
            (sys.executable, "-c", "import time; time.sleep(2)"),
            timeout_seconds=0.1,
        )
        self.assertEqual(timed.status, "TIMED_OUT")
        noisy = runner.run(
            (sys.executable, "-c", "print('x' * 10000)"),
            max_output_bytes=100,
        )
        self.assertEqual(noisy.status, "OUTPUT_LIMIT_EXCEEDED")
        self.assertLessEqual(len(noisy.stdout.encode()), 100)

    @unittest.skipUnless(__import__("os").name == "posix", "POSIX signal timer required")
    def test_kill_switch_stops_active_and_future_workers(self):
        switch = ProcessKillSwitch()
        runner = self.make_runner(switch, ("-c", "import time; time.sleep(5)"))
        previous_handler = signal.getsignal(signal.SIGALRM)
        signal.signal(signal.SIGALRM, lambda signum, frame: switch.trip())
        try:
            signal.setitimer(signal.ITIMER_REAL, 0.1)
            active = runner.run(
                (sys.executable, "-c", "import time; time.sleep(5)"),
                timeout_seconds=10,
            )
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous_handler)
        self.assertEqual(active.status, "KILL_SWITCH_TRIPPED")
        blocked = runner.run((sys.executable, "-c", "import time; time.sleep(5)"))
        self.assertEqual(blocked.status, "KILL_SWITCH_TRIPPED")

    def test_hard_limits_refuse_multithreaded_parent(self):
        switch = ProcessKillSwitch()
        runner = self.make_runner(switch, ("-c", "print('must-not-run')"))
        results = []
        thread = threading.Thread(target=lambda: results.append(
            runner.run((sys.executable, "-c", "print('must-not-run')"))
        ))
        thread.start()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(
            results[0].status,
            "HARD_LIMIT_BACKEND_UNSAFE_IN_THREADED_PARENT",
        )

    def test_failed_process_start_does_not_claim_hard_limits(self):
        from unittest.mock import patch
        switch = ProcessKillSwitch()
        runner = self.make_runner(switch, ("-c", "print('safe-worker')"))
        with patch("asi_core.worker_runtime.subprocess.Popen",
                   side_effect=__import__("subprocess").SubprocessError("preexec failed")):
            result = runner.run((sys.executable, "-c", "print('safe-worker')"))
        self.assertEqual(result.status, "WORKER_START_FAILED")
        self.assertFalse(result.hard_limits_enforced)

    def test_invalid_resource_budgets_are_rejected(self):
        switch = ProcessKillSwitch()
        runner = self.make_runner(switch, ("-c", "print('safe-worker')"))
        with self.assertRaises(ValueError):
            runner.run((sys.executable, "-c", "print('safe-worker')"),
                       max_output_bytes=1.5)
        with self.assertRaises(ValueError):
            runner.run((sys.executable, "-c", "print('safe-worker')"),
                       timeout_seconds=float("nan"))


    @unittest.skipUnless(__import__("os").name == "posix", "POSIX process groups required")
    def test_normal_worker_exit_does_not_leave_orphan_descendants(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            marker = str(Path(directory) / "orphan-survived.txt")
            child_code = (
                "import signal,time,pathlib; "
                "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                "time.sleep(1.5); "
                f"pathlib.Path({marker!r}).write_text('survived')"
            )
            parent_code = (
                "import subprocess,sys; "
                f"subprocess.Popen([sys.executable, '-c', {child_code!r}]); "
                "print('parent-exited')"
            )
            switch = ProcessKillSwitch()
            runner = self.make_runner(switch, ("-c", parent_code))
            result = runner.run((sys.executable, "-c", parent_code), timeout_seconds=3)
            self.assertEqual(result.status, "COMPLETED")
            self.assertIn("parent-exited", result.stdout)
            time.sleep(1.7)
            self.assertFalse(Path(marker).exists())


if __name__ == "__main__":
    unittest.main()

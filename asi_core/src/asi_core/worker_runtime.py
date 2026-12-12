"""Fail-closed subprocess containment with POSIX resource limits and a kill switch.

This is not a filesystem/network sandbox. Windows Job Objects/AppContainer and
Android-specific process isolation are not implemented; hard-limit mode refuses
to launch on platforms without the POSIX resource backend.
"""
from dataclasses import dataclass
import os
import signal
import math
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from collections.abc import Mapping


@dataclass(frozen=True)
class WorkerResult:
    status: str
    return_code: int | None
    stdout: str
    stderr: str
    elapsed_seconds: float
    hard_limits_enforced: bool


class ProcessKillSwitch:
    """One-way, thread-safe stop latch that terminates all registered workers."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.RLock()
        self._active: set[subprocess.Popen] = set()

    @property
    def tripped(self) -> bool:
        return self._event.is_set()

    def register(self, process: subprocess.Popen) -> bool:
        with self._lock:
            if self._event.is_set():
                return False
            self._active.add(process)
            return True

    def unregister(self, process: subprocess.Popen) -> None:
        with self._lock:
            self._active.discard(process)

    def trip(self) -> None:
        self._event.set()
        with self._lock:
            active = tuple(self._active)
        for process in active:
            _terminate_tree(process)

    def wait(self, timeout: float | None = None) -> bool:
        return self._event.wait(timeout)


def _terminate_tree(process: subprocess.Popen) -> None:
    # On POSIX, kill the process group even if its leader has already exited:
    # a worker may have left descendants running in the same session.
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGTERM)
        elif process.poll() is None:
            process.terminate()
    except (ProcessLookupError, PermissionError, OSError):
        pass
    try:
        process.wait(timeout=1.0)
    except subprocess.TimeoutExpired:
        pass
    # SIGKILL the remaining POSIX group after the grace period. Waiting only
    # for the leader is insufficient because descendants are not its children.
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        elif process.poll() is None:
            process.kill()
    except (ProcessLookupError, PermissionError, OSError):
        pass
    try:
        process.wait(timeout=1.0)
    except subprocess.TimeoutExpired:
        pass


class BoundedProcessRunner:
    """Run only explicitly allowlisted argv prefixes in a disposable work directory."""

    def __init__(
        self,
        allowed_commands: Mapping[str, tuple[tuple[str, ...], ...]],
        *,
        kill_switch: ProcessKillSwitch,
        require_hard_limits: bool = True,
    ) -> None:
        if not isinstance(allowed_commands, Mapping) or not allowed_commands:
            raise ValueError("allowed_commands must be a non-empty mapping")
        if not isinstance(kill_switch, ProcessKillSwitch):
            raise TypeError("kill_switch must be a ProcessKillSwitch")
        normalized = {}
        for executable, prefixes in allowed_commands.items():
            resolved = str(Path(executable).resolve())
            if not Path(resolved).is_file():
                raise ValueError("allowlisted executable must be an existing file")
            if not isinstance(prefixes, tuple) or not prefixes:
                raise ValueError("each executable needs immutable argv-prefix allowlists")
            for prefix in prefixes:
                if (not isinstance(prefix, tuple)
                        or any(not isinstance(arg, str) or "\x00" in arg for arg in prefix)):
                    raise ValueError("argv prefixes must be immutable text tuples")
            normalized[resolved] = prefixes
        if not isinstance(require_hard_limits, bool):
            raise TypeError("require_hard_limits must be boolean")
        self._allowed = normalized
        self._kill_switch = kill_switch
        self._require_hard_limits = require_hard_limits

    @staticmethod
    def _resource_limiter(cpu_seconds: int, memory_bytes: int, output_bytes: int):
        def apply_limits():
            import resource
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
            resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
            resource.setrlimit(resource.RLIMIT_FSIZE, (output_bytes, output_bytes))
            resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        return apply_limits

    def run(
        self,
        argv: tuple[str, ...],
        *,
        timeout_seconds: float = 30.0,
        max_output_bytes: int = 65536,
        cpu_seconds: int = 30,
        memory_bytes: int = 512 * 1024 * 1024,
        environment: Mapping[str, str] | None = None,
    ) -> WorkerResult:
        started = time.monotonic()
        def result(status, code=None, stdout=b"", stderr=b"", hard=False):
            return WorkerResult(
                status, code, stdout.decode("utf-8", "replace"),
                stderr.decode("utf-8", "replace"),
                max(0.0, time.monotonic() - started), hard,
            )
        if not isinstance(argv, tuple) or not argv or any(
            not isinstance(arg, str) or "\x00" in arg for arg in argv
        ):
            raise ValueError("argv must be a non-empty immutable tuple of strings")
        if not argv[0]:
            raise ValueError("argv executable must be non-empty")
        executable = str(Path(argv[0]).resolve())
        prefixes = self._allowed.get(executable)
        if prefixes is None or not any(
            argv[1:1 + len(prefix)] == prefix and (bool(prefix) or len(argv) == 1)
            for prefix in prefixes
        ):
            return result("COMMAND_NOT_ALLOWLISTED")
        if (isinstance(timeout_seconds, bool)
                or not isinstance(timeout_seconds, (int, float))
                or not math.isfinite(timeout_seconds) or timeout_seconds <= 0):
            raise ValueError("timeout_seconds must be finite and positive")
        for name, value in (
            ("max_output_bytes", max_output_bytes),
            ("cpu_seconds", cpu_seconds),
            ("memory_bytes", memory_bytes),
        ):
            if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        if (max_output_bytes > 4 * 1024 * 1024
                or memory_bytes < 16 * 1024 * 1024
                or memory_bytes > 8 * 1024 * 1024 * 1024
                or cpu_seconds > 3600 or timeout_seconds > 3600):
            raise ValueError("output, CPU, memory, or timeout limit is outside safe configured bounds")
        if os.name != "posix" and self._require_hard_limits:
            return result("HARD_LIMIT_BACKEND_UNAVAILABLE")
        # Python documents preexec_fn as unsafe when the parent process has
        # multiple threads: a forked child can inherit locks held by vanished
        # threads and deadlock before exec. Refuse rather than claim hard
        # limits are safe in a threaded host. Reader threads are created only
        # after Popen, so a single-threaded caller remains valid.
        if os.name == "posix" and threading.active_count() > 1:
            return result("HARD_LIMIT_BACKEND_UNSAFE_IN_THREADED_PARENT")
        if self._kill_switch.tripped:
            return result("KILL_SWITCH_TRIPPED")

        env = {"PATH": os.defpath, "LANG": "C.UTF-8"}
        if environment is not None:
            if not isinstance(environment, Mapping):
                raise TypeError("environment must be a mapping")
            for key, value in environment.items():
                if (not isinstance(key, str) or not key or "=" in key or "\x00" in key
                        or not (key.startswith("ASI_") or key in {"LANG", "LC_ALL", "TZ"})
                        or not isinstance(value, str) or "\x00" in value):
                    raise ValueError("environment contains invalid or non-allowlisted entries")
                env[key] = value

        hard_limits = os.name == "posix"
        with tempfile.TemporaryDirectory(prefix="asi-worker-") as workdir:
            try:
                command = (executable, *argv[1:])
                process = subprocess.Popen(
                    command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, cwd=workdir, env=env, shell=False,
                    close_fds=True, start_new_session=(os.name == "posix"),
                    creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0),
                    preexec_fn=(self._resource_limiter(
                        int(cpu_seconds), memory_bytes, max_output_bytes,
                    ) if hard_limits else None),
                )
            except (OSError, ValueError, subprocess.SubprocessError):
                # No worker survived Popen, so no runtime limit can be claimed
                # as enforced even when the POSIX backend was requested.
                return result("WORKER_START_FAILED", hard=False)
            if not self._kill_switch.register(process):
                _terminate_tree(process)
                return result("KILL_SWITCH_TRIPPED", process.poll(), hard=hard_limits)

            output_lock = threading.Lock()
            output_total = [0]
            overflow = threading.Event()
            stdout_buffer = bytearray()
            stderr_buffer = bytearray()

            def drain(pipe, buffer):
                while True:
                    chunk = pipe.read(4096)
                    if not chunk:
                        return
                    with output_lock:
                        remaining = max_output_bytes - output_total[0]
                        if len(chunk) > remaining:
                            overflow.set()
                        if remaining > 0:
                            kept = chunk[:remaining]
                            buffer.extend(kept)
                            output_total[0] += len(kept)

            readers = [
                threading.Thread(target=drain, args=(process.stdout, stdout_buffer), daemon=True),
                threading.Thread(target=drain, args=(process.stderr, stderr_buffer), daemon=True),
            ]
            for reader in readers:
                reader.start()
            status = "COMPLETED"
            deadline = started + float(timeout_seconds)
            try:
                while process.poll() is None:
                    if self._kill_switch.tripped:
                        status = "KILL_SWITCH_TRIPPED"
                        _terminate_tree(process)
                        break
                    if overflow.is_set():
                        status = "OUTPUT_LIMIT_EXCEEDED"
                        _terminate_tree(process)
                        break
                    if time.monotonic() >= deadline:
                        status = "TIMED_OUT"
                        _terminate_tree(process)
                        break
                    time.sleep(0.01)
                process.wait(timeout=2.0)
                # Reap orphaned descendants from a worker that exited normally.
                _terminate_tree(process)
            except subprocess.TimeoutExpired:
                status = "TERMINATION_FAILED"
                _terminate_tree(process)
            finally:
                for reader in readers:
                    reader.join(timeout=2.0)
                self._kill_switch.unregister(process)
                for pipe in (process.stdout, process.stderr):
                    if pipe:
                        pipe.close()
            if overflow.is_set() and status == "COMPLETED":
                status = "OUTPUT_LIMIT_EXCEEDED"
            if self._kill_switch.tripped and status == "COMPLETED":
                status = "KILL_SWITCH_TRIPPED"
            return result(
                status, process.returncode, bytes(stdout_buffer),
                bytes(stderr_buffer), hard_limits,
            )

"""Management of child processes for command-backed servers.

When a server in ``mcph.yaml`` has a ``command``, mcph starts the process with
its environment and working directory, waits for it to become ready (for an HTTP
server), and stops it when the task or proxy session finishes.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from pathlib import Path

import anyio
import httpx2

from mcph.config import HttpServerConfig
from mcph.environment import EnvError, process_environment
from mcph.mcp_client import DEFAULT_TIMEOUT_SECONDS, ServerError, _STDERR_TAIL_LINES
from mcph.trace.storage import ignore_in_version_control

_LOG_CHUNK_SIZE = 64 * 1024


def _tail_file(path: Path, max_lines: int = _STDERR_TAIL_LINES) -> str:
    """Read the last lines without loading a potentially large process log."""
    try:
        with path.open("rb") as log:
            end = log.seek(0, os.SEEK_END)
            log.seek(max(0, end - _LOG_CHUNK_SIZE))
            lines = log.read(_LOG_CHUNK_SIZE).decode("utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max_lines:])
    except OSError:
        return ""


def _mirror_log(path: Path, done: threading.Event) -> None:
    """Follow the saved log on stderr without tying the child to the terminal's speed."""
    try:
        with path.open("rb", buffering=0) as log:
            while True:
                finished = done.is_set()
                chunk = log.read(_LOG_CHUNK_SIZE)
                if chunk:
                    remaining = memoryview(chunk)
                    while remaining:
                        remaining = remaining[os.write(2, remaining):]
                elif finished:
                    return
                else:
                    done.wait(0.05)
    except OSError:
        # A closed stderr (e.g. a disconnected reader) must not affect capture.
        pass


class ServerProcess:
    """A managed child process for a server of ``mcph.yaml``."""

    def __init__(
        self,
        server: HttpServerConfig,
        base_dir: Path,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        stream_logs: bool = False,
    ) -> None:
        self.server = server
        self.base_dir = base_dir
        self.timeout = timeout
        self.stream_logs = stream_logs
        self._child: subprocess.Popen[bytes] | None = None
        self._log_done = threading.Event()
        self._log_thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the server process and wait until it is ready."""
        if self.server.command is None:
            return
        try:
            env = process_environment(self.server, self.base_dir)
        except EnvError as exc:
            raise ServerError(str(exc)) from exc

        log_dir = self.base_dir / ".mcph" / "logs" / self.server.name
        try:
            ignore_in_version_control(log_dir)
            log_dir.mkdir(parents=True, exist_ok=True)
            log = tempfile.NamedTemporaryFile(
                mode="wb", prefix=f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-",
                suffix=".log", dir=log_dir, delete=False,
            )
        except OSError as exc:
            raise ServerError(f"cannot create server log in {log_dir}: {exc.strerror or exc}") from exc

        log_path = Path(log.name)
        try:
            with log:
                print(f"Server log ({self.server.name}): {log_path}", file=sys.stderr, flush=True)
                try:
                    self._child = subprocess.Popen(
                        [self.server.command, *self.server.args],
                        cwd=self.base_dir,
                        env=env,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        process_group=0 if os.name == "posix" else None,
                    )
                except OSError as exc:
                    raise ServerError(f"cannot start {self.server.command!r}: {exc.strerror or exc}") from exc
            if self.stream_logs:
                thread = threading.Thread(target=_mirror_log, args=(log_path, self._log_done), daemon=True)
                thread.start()
                self._log_thread = thread
            self._wait_ready()
        except BaseException as exc:
            self.stop()
            if isinstance(exc, ServerError) and not self.stream_logs:
                exc.stderr_tail = _tail_file(log_path)
            raise

    def _wait_ready(self) -> None:
        """Poll the server URL until it responds, or fail if the process exits."""
        deadline = time.monotonic() + self.timeout
        with httpx2.Client(timeout=0.5) as client:
            while time.monotonic() < deadline:
                if self._child is not None and self._child.poll() is not None:
                    raise ServerError(
                        f"server process exited with code {self._child.returncode} before becoming ready"
                    )
                try:
                    client.get(self.server.url)
                    return
                except (httpx2.HTTPError, OSError):
                    pass
                time.sleep(0.05)

        raise ServerError(
            f"server did not become ready at {self.server.url} within {self.timeout}s",
            timed_out=True,
        )

    def poll(self) -> int | None:
        """Check if the process has exited, returning its returncode or None."""
        return self._child.poll() if self._child is not None else None

    def stop(self) -> int:
        """Terminate the server process and finish mirroring its log, if enabled."""
        code = 0
        if self._child is not None:
            if self._child.poll() is None:
                try:
                    if hasattr(os, "killpg") and hasattr(os, "getpgid"):
                        try:
                            pgid = os.getpgid(self._child.pid)
                            os.killpg(pgid, signal.SIGTERM)
                        except OSError:
                            self._child.terminate()
                    else:
                        self._child.terminate()
                except OSError:
                    pass
                try:
                    self._child.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    try:
                        if hasattr(os, "killpg") and hasattr(os, "getpgid"):
                            try:
                                pgid = os.getpgid(self._child.pid)
                                os.killpg(pgid, signal.SIGKILL)
                            except OSError:
                                self._child.kill()
                        else:
                            self._child.kill()
                    except OSError:
                        pass
                    try:
                        self._child.wait(timeout=2.0)
                    except subprocess.TimeoutExpired:
                        pass
            code = self._child.returncode if self._child.returncode is not None else 0

        self._log_done.set()
        if self._log_thread is not None:
            # Stderr may be blocked; the complete output is already in the file.
            self._log_thread.join(timeout=1.0)
        return code


@contextlib.asynccontextmanager
async def managed_server_process(
    server: HttpServerConfig,
    base_dir: Path,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    stream_logs: bool = False,
) -> AsyncIterator[ServerProcess | None]:
    """Start an HTTP server's process (if it has ``command``), wait for ready, and stop it on exit."""
    if server.command is None:
        yield None
        return
    proc = ServerProcess(server, base_dir, timeout=timeout, stream_logs=stream_logs)
    await anyio.to_thread.run_sync(proc.start)
    try:
        yield proc
    finally:
        await anyio.to_thread.run_sync(proc.stop)


@contextlib.contextmanager
def sync_managed_server_process(
    server: HttpServerConfig,
    base_dir: Path,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    stream_logs: bool = False,
) -> Iterator[ServerProcess | None]:
    """Synchronous context manager: start an HTTP server's process, wait for ready, and stop it on exit."""
    if server.command is None:
        yield None
        return
    proc = ServerProcess(server, base_dir, timeout=timeout, stream_logs=stream_logs)
    proc.start()
    try:
        yield proc
    finally:
        proc.stop()

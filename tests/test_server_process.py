import asyncio
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from mcph.config import HttpServerConfig
from mcph.mcp_client import ServerError
from mcph.server_process import (
    ServerProcess,
    _tail_file,
    managed_server_process,
    sync_managed_server_process,
)


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_tail_file_handles_missing_and_existing_files(tmp_path: Path):
    assert _tail_file(tmp_path / "nonexistent.log") == ""

    log = tmp_path / "test.log"
    log.write_text("line 1\nline 2\nline 3\nline 4\nline 5\n")

    assert _tail_file(log, max_lines=2) == "line 4\nline 5"
    assert _tail_file(log, max_lines=10) == "line 1\nline 2\nline 3\nline 4\nline 5"


def test_server_process_noop_when_no_command(tmp_path: Path):
    port = free_port()
    server = HttpServerConfig(name="remote", transport="http", url=f"http://127.0.0.1:{port}/mcp")
    proc = ServerProcess(server, tmp_path)
    proc.start()
    assert proc.poll() is None
    assert proc.stop() == 0

    with sync_managed_server_process(server, tmp_path) as p:
        assert p is None

    async def run_async():
        async with managed_server_process(server, tmp_path) as p:
            assert p is None

    asyncio.run(run_async())
    assert not (tmp_path / ".mcph").exists()


def test_server_process_invalid_environment_raises_server_error(tmp_path: Path):
    port = free_port()
    server = HttpServerConfig(
        name="local",
        transport="http",
        url=f"http://127.0.0.1:{port}/mcp",
        command="python",
        env={"SECRET": "${MISSING_ENV_VAR}"},
    )
    proc = ServerProcess(server, tmp_path)
    with pytest.raises(ServerError, match="MISSING_ENV_VAR"):
        proc.start()


def test_server_process_fails_to_start_nonexistent_command(tmp_path: Path):
    port = free_port()
    server = HttpServerConfig(
        name="local",
        transport="http",
        url=f"http://127.0.0.1:{port}/mcp",
        command="non_existent_binary_xyz_123",
    )
    proc = ServerProcess(server, tmp_path)
    with pytest.raises(ServerError, match="cannot start 'non_existent_binary_xyz_123'"):
        proc.start()


def test_server_process_early_crash_saves_a_separate_log_for_each_attempt(tmp_path: Path, capsys):
    server = HttpServerConfig(
        name="local",
        transport="http",
        url=f"http://127.0.0.1:{free_port()}/mcp",
        command=sys.executable,
        args=["-u", "-c", "import sys; print('starting'); print('fatal error', file=sys.stderr); sys.exit(42)"],
    )

    for _ in range(2):
        with pytest.raises(ServerError) as excinfo:
            ServerProcess(server, tmp_path, timeout=5.0).start()
        assert "server process exited with code 42 before becoming ready" in excinfo.value.message
        assert excinfo.value.stderr_tail == "starting\nfatal error"

    logs = list((tmp_path / ".mcph" / "logs" / "local").glob("*.log"))
    assert len(logs) == 2
    stderr = capsys.readouterr().err
    for path in logs:
        assert str(path) in stderr
        assert path.read_text() == "starting\nfatal error\n"
        if os.name == "posix":
            assert path.stat().st_mode & 0o077 == 0
    assert (tmp_path / ".mcph" / ".gitignore").read_text() == "*\n"


def test_server_process_timeout_when_server_does_not_respond(tmp_path: Path):
    port = free_port()
    # A script that sleeps forever without listening on the port
    server = HttpServerConfig(
        name="local",
        transport="http",
        url=f"http://127.0.0.1:{port}/mcp",
        command=sys.executable,
        args=["-c", "import time; time.sleep(10)"],
    )
    proc = ServerProcess(server, tmp_path, timeout=0.2)
    with pytest.raises(ServerError) as excinfo:
        proc.start()

    assert excinfo.value.timed_out
    assert f"server did not become ready at http://127.0.0.1:{port}/mcp within 0.2s" in excinfo.value.message


def test_server_process_successful_start_and_stop(tmp_path: Path):
    port = free_port()
    # A minimal python HTTP server that responds 200 on /mcp
    code = (
        "import http.server, socketserver\n"
        "class Handler(http.server.BaseHTTPRequestHandler):\n"
        "    def do_GET(self):\n"
        "        self.send_response(200)\n"
        "        self.end_headers()\n"
        "        self.wfile.write(b'OK')\n"
        f"with socketserver.TCPServer(('127.0.0.1', {port}), Handler) as httpd:\n"
        "    httpd.serve_forever()\n"
    )
    script = tmp_path / "server.py"
    script.write_text(code)

    server = HttpServerConfig(
        name="local",
        transport="http",
        url=f"http://127.0.0.1:{port}/mcp",
        command=sys.executable,
        args=[str(script)],
    )

    with sync_managed_server_process(server, tmp_path, timeout=5.0) as proc:
        assert proc is not None
        assert proc.poll() is None

    # After exiting context, process should be terminated
    assert proc.poll() is not None


def test_async_managed_server_process_context(tmp_path: Path):
    port = free_port()
    code = (
        "import http.server, socketserver\n"
        "class Handler(http.server.BaseHTTPRequestHandler):\n"
        "    def do_GET(self):\n"
        "        self.send_response(200)\n"
        "        self.end_headers()\n"
        f"with socketserver.TCPServer(('127.0.0.1', {port}), Handler) as httpd:\n"
        "    httpd.serve_forever()\n"
    )
    script = tmp_path / "server.py"
    script.write_text(code)

    server = HttpServerConfig(
        name="local",
        transport="http",
        url=f"http://127.0.0.1:{port}/mcp",
        command=sys.executable,
        args=[str(script)],
    )

    async def run_test():
        async with managed_server_process(server, tmp_path, timeout=5.0) as proc:
            assert proc is not None
            assert proc.poll() is None
        assert proc.poll() is not None

    asyncio.run(run_test())


def test_tail_file_keeps_last_lines_of_a_large_log(tmp_path: Path):
    log = tmp_path / "large.log"
    log.write_bytes(b"x" * 100_000 + b"\nlast line\n")
    assert _tail_file(log, max_lines=1) == "last line"


def test_server_process_stop_handles_timeout_and_fallback_to_kill(tmp_path: Path):
    server = HttpServerConfig(
        name="local",
        transport="http",
        url="http://127.0.0.1:8080/mcp",
        command="python",
    )
    proc = ServerProcess(server, tmp_path)

    # Mock a child process that times out on terminate and waits on kill
    fake_child = MagicMock()
    fake_child.poll.side_effect = [None, None, 0]
    fake_child.pid = 12345
    fake_child.returncode = 0
    fake_child.wait.side_effect = [subprocess.TimeoutExpired(cmd="python", timeout=3.0), 0]
    proc._child = fake_child

    assert proc.stop() == 0
    fake_child.kill.assert_called()


def test_server_process_stop_killpg_oserror_falls_back_to_terminate_and_kill(tmp_path: Path, monkeypatch):
    server = HttpServerConfig(
        name="local",
        transport="http",
        url="http://127.0.0.1:8080/mcp",
        command="python",
    )
    proc = ServerProcess(server, tmp_path)

    fake_child = MagicMock()
    fake_child.poll.side_effect = [None, None, 0]
    fake_child.pid = 12345
    fake_child.returncode = 0
    fake_child.wait.side_effect = [
        subprocess.TimeoutExpired(cmd="python", timeout=3.0),
        subprocess.TimeoutExpired(cmd="python", timeout=2.0),
    ]
    proc._child = fake_child

    monkeypatch.setattr(os, "killpg", MagicMock(side_effect=OSError("permission denied")))

    assert proc.stop() == 0
    fake_child.terminate.assert_called()
    fake_child.kill.assert_called()


def test_server_process_reports_log_creation_error(tmp_path: Path):
    server = HttpServerConfig(
        name="local",
        transport="http",
        url="http://127.0.0.1:8080/mcp",
        command=sys.executable,
    )
    (tmp_path / ".mcph").mkdir()
    (tmp_path / ".mcph" / "logs").touch()
    with pytest.raises(ServerError, match="cannot create server log in"):
        ServerProcess(server, tmp_path).start()


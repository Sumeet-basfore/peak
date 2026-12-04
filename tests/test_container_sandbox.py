"""Container backend (ADR-0007). Needs a running Docker daemon and the python/node images. Skipped otherwise."""

import json
import shutil
import subprocess

import pytest

from peak.adapters import go_toolchain, python, typescript
from peak.sandbox import MIB, Limits, Mount, run_in_container

PY_IMAGE = "python:3.14-slim"
ROOM = Limits(wall_seconds=60, cpu_seconds=30, address_space_bytes=4096 * MIB, resident_bytes=512 * MIB)


def _docker_ready(image: str) -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        probe = subprocess.run(["docker", "image", "inspect", image], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return probe.returncode == 0


needs_docker = pytest.mark.skipif(not _docker_ready(PY_IMAGE), reason="Docker or python:3.14-slim not available")


@needs_docker
def test_container_has_no_network():
    code = (
        "import socket\n"
        "try:\n"
        "    socket.create_connection(('registry.npmjs.org', 443), timeout=3); print('connected')\n"
        "except OSError as e: print('blocked', e)\n"
    )
    result = run_in_container(PY_IMAGE, ["python", "-c", code], [], "", ROOM)
    assert result.stdout.startswith("blocked"), result.stderr


@needs_docker
def test_root_filesystem_is_read_only_and_user_is_unprivileged():
    code = (
        "import os\n"
        "print(os.getuid())\n"
        "try:\n"
        "    open('/etc/peak-write-test', 'w'); print('wrote')\n"
        "except OSError as e: print('readonly', e.errno)\n"
    )
    result = run_in_container(PY_IMAGE, ["python", "-c", code], [], "", ROOM)
    lines = result.stdout.split()
    assert lines[0] == "65534"
    assert lines[1] == "readonly"


@needs_docker
def test_memory_cap_is_enforced_by_the_cgroup():
    result = run_in_container(
        PY_IMAGE, ["python", "-c", "x = bytearray(600 * 1024 * 1024); print('survived')"], [], "",
        Limits(wall_seconds=60, resident_bytes=128 * MIB),
    )
    assert result.killed_for_memory
    assert "survived" not in result.stdout


@needs_docker
def test_wall_clock_timeout_kills_the_container():
    result = run_in_container(PY_IMAGE, ["python", "-c", "while True: pass"], [], "", Limits(wall_seconds=2))
    assert result.timed_out


@needs_docker
def test_container_python_gives_the_same_analysis_as_in_process(monkeypatch):
    monkeypatch.setenv("PEAK_SANDBOX", "docker")
    source = 'def f(a):\n    return a * 2\nprint(f("x"))\n'
    import re

    def norm(d):
        return re.sub(r"at 0x[0-9a-f]+", "at 0x…", json.dumps(d, sort_keys=True))

    assert norm(python.run_isolated(source).to_dict()) == norm(python.run(source).to_dict())


@needs_docker
def test_container_python_does_not_execute_the_source(tmp_path, monkeypatch):
    monkeypatch.setenv("PEAK_SANDBOX", "docker")
    marker = tmp_path / "pwned"
    result = python.run_isolated(f'import os\nos.system("touch {marker}")\n')
    assert result.ok
    assert not marker.exists()


@pytest.mark.skipif(
    not _docker_ready("node:26-slim"), reason="node:26-slim not available"
)
def test_container_typescript_gives_checker_results(monkeypatch):
    monkeypatch.setenv("PEAK_SANDBOX", "docker")
    result = typescript.run('const x: number = "hi";\n')
    assert any("not assignable" in d.message for d in result.diagnostics)


@pytest.mark.skipif(not _docker_ready("golang:1.25-alpine") or not go_toolchain.BINARY.is_file(),
                    reason="golang:1.25-alpine or the built Go helper is not available")
def test_container_go_gives_go_types_results(monkeypatch):
    monkeypatch.setenv("PEAK_SANDBOX", "docker")
    result = go_toolchain.run('package main\nfunc main() {\n\tvar s string = 1\n\t_ = s\n}\n')
    assert any(d.stage == "semantic" for d in result.diagnostics)

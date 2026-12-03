import json
import os
import re
import subprocess
import sys
import time

import pytest

from peak import sandbox
from peak.adapters import python
from peak.sandbox import MIB, Limits, run_sandboxed

PY = [sys.executable, "-I", "-c"]
ROOM = Limits(wall_seconds=10, cpu_seconds=10, address_space_bytes=4 * 1024 * MIB, resident_bytes=512 * MIB)


def test_wall_clock_timeout_kills_the_process_group():
    start = time.monotonic()
    result = run_sandboxed(PY + ["while True: pass"], "", Limits(wall_seconds=1))
    assert result.timed_out
    assert time.monotonic() - start < 6


def test_resident_memory_watchdog_kills_a_memory_hog():
    result = run_sandboxed(PY + ["x = bytearray(400 * 1024 * 1024); import time; time.sleep(5)"], "",
                           Limits(wall_seconds=10, resident_bytes=120 * MIB))
    assert result.killed_for_memory
    assert result.returncode != 0


def test_output_is_capped():
    result = run_sandboxed(PY + ["import sys; sys.stdout.write('a' * 3_000_000)"], "", ROOM)
    assert result.output_truncated
    assert len(result.stdout) == sandbox.MAX_OUTPUT_BYTES


def test_server_secrets_are_not_inherited(monkeypatch):
    monkeypatch.setenv("PEAK_TEST_SECRET", "must-not-leak")
    result = run_sandboxed(PY + ["import os; print(os.environ.get('PEAK_TEST_SECRET'))"], "", ROOM)
    assert result.stdout.strip() == "None"


def test_working_directory_is_fresh_and_removed_afterwards():
    result = run_sandboxed(PY + ["import os; print(os.getcwd())"], "", ROOM)
    path = result.stdout.strip()
    assert os.path.basename(path).startswith("peak-sandbox-")
    assert not os.path.exists(path)


@pytest.mark.skipif(not sandbox.network_isolation_available(), reason="no unprivileged network namespaces here")
def test_network_is_blocked_inside_the_sandbox():
    code = (
        "import socket\n"
        "try:\n"
        "    socket.create_connection(('registry.npmjs.org', 443), timeout=3); print('connected')\n"
        "except OSError as e: print('blocked', e)\n"
    )
    # Control: the same code outside any sandbox, so a "blocked" result cannot come from a host without network.
    control = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    if control.stdout.startswith("blocked"):
        pytest.skip("no outbound network on the host, so the control cannot show a difference")
    assert control.stdout.startswith("connected")
    sandboxed = run_sandboxed([sys.executable, "-c", code], "", ROOM)
    assert sandboxed.network_isolated
    assert sandboxed.stdout.startswith("blocked")


def _normalise(d):
    # Known gap D2 (see verification/REPORT.md): code-object reprs carry memory addresses. Compare without them.
    text = json.dumps(d, sort_keys=True)
    return re.sub(r"at 0x[0-9a-f]+", "at 0x…", text)


def test_isolated_python_matches_in_process_analysis():
    source = 'def f(a):\n    return a * 2\nprint(f("x"))\n'
    direct = python.run(source).to_dict()
    isolated = python.run_isolated(source).to_dict()
    assert _normalise(isolated) == _normalise(direct)


def test_isolated_python_does_not_execute_the_source(tmp_path):
    marker = tmp_path / "pwned"
    source = f'import os\nos.system("touch {marker}")\n'
    result = python.run_isolated(source)
    assert result.ok
    assert not marker.exists()


def test_isolated_python_reports_timeout_as_toolchain_error(monkeypatch):
    monkeypatch.setattr(python, "PYTHON_LIMITS", Limits(wall_seconds=0.01))
    with pytest.raises(sandbox.ToolchainError, match="timed out"):
        python.run_isolated("x = 1\n")

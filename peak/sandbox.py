"""Limits for every toolchain process (PRD R4, ADR-0002).

Each toolchain runs as a separate process with:
- a wall-clock timeout that kills the whole process group,
- a CPU-seconds limit and an address-space limit (rlimits),
- a resident-memory watchdog, which is the real memory cap (V8 reserves about 2 GB of address space,
  so an address-space limit alone would stop Node from starting),
- no network, through a user and network namespace (`unshare -rn`) when the kernel allows it,
- a fresh temporary working directory, deleted afterwards,
- a minimal environment, so no server secrets leak in,
- capped output.

NOT enforced: filesystem isolation. A toolchain can read any file its server user can read. That is open
until a container or microVM is chosen (PRD §10).
"""

from __future__ import annotations

import os
import resource
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass

KIB = 1024
MIB = 1024 * KIB
GIB = 1024 * MIB
MAX_OUTPUT_BYTES = 2 * MIB


class ToolchainError(RuntimeError):
    """The toolchain could not run: not installed, crashed, timed out, or over its limits."""


@dataclass(frozen=True)
class Limits:
    wall_seconds: float = 20.0
    cpu_seconds: int = 15
    address_space_bytes: int = 4 * GIB
    resident_bytes: int = 512 * MIB
    open_files: int = 64


@dataclass
class SandboxResult:
    stdout: str
    stderr: str
    returncode: int | None
    timed_out: bool
    killed_for_memory: bool
    output_truncated: bool
    network_isolated: bool


_NETWORK_AVAILABLE: bool | None = None


def network_isolation_available() -> bool:
    """True if `unshare -rn` works here (needs unprivileged user namespaces). Probed once."""
    global _NETWORK_AVAILABLE
    if _NETWORK_AVAILABLE is None:
        try:
            subprocess.run(["unshare", "-rn", "true"], capture_output=True, timeout=5, check=True)
            _NETWORK_AVAILABLE = True
        except (OSError, subprocess.SubprocessError):
            _NETWORK_AVAILABLE = False
    return _NETWORK_AVAILABLE


def _resident_bytes(pid: int) -> int:
    try:
        with open(f"/proc/{pid}/statm") as f:
            pages = int(f.read().split()[1])
        return pages * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError):
        return 0


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def run_sandboxed(
    argv: list[str], stdin_text: str, limits: Limits = Limits(), env: dict[str, str] | None = None
) -> SandboxResult:
    network = network_isolation_available()
    command = (["unshare", "-rn", "--"] if network else []) + argv
    process_env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", **(env or {})}
    workdir = tempfile.mkdtemp(prefix="peak-sandbox-")

    def apply_rlimits() -> None:
        resource.setrlimit(resource.RLIMIT_CPU, (limits.cpu_seconds, limits.cpu_seconds + 1))
        resource.setrlimit(resource.RLIMIT_AS, (limits.address_space_bytes, limits.address_space_bytes))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_NOFILE, (limits.open_files, limits.open_files))

    try:
        proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=workdir,
            env=process_env,
            start_new_session=True,
            preexec_fn=apply_rlimits,
        )
        stop = threading.Event()
        flags = {"memory": False}

        def watchdog() -> None:
            while not stop.is_set() and proc.poll() is None:
                if _resident_bytes(proc.pid) > limits.resident_bytes:
                    flags["memory"] = True
                    _kill_group(proc)
                    return
                time.sleep(0.02)

        thread = threading.Thread(target=watchdog, daemon=True)
        thread.start()
        timed_out = False
        try:
            out, err = proc.communicate(stdin_text, timeout=limits.wall_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_group(proc)
            out, err = proc.communicate()
        finally:
            stop.set()
            thread.join()
        truncated = len(out) > MAX_OUTPUT_BYTES
        return SandboxResult(
            stdout=out[:MAX_OUTPUT_BYTES],
            stderr=err[:MAX_OUTPUT_BYTES],
            returncode=proc.returncode,
            timed_out=timed_out,
            killed_for_memory=flags["memory"],
            output_truncated=truncated,
            network_isolated=network,
        )
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


# ---- Container backend (ADR-0007): one Docker container per check, for the Hosted Service. ----

BACKEND_ENV = "PEAK_SANDBOX"


def backend() -> str:
    """'process' (default, local development) or 'docker' (hosted; ADR-0007)."""
    value = os.environ.get(BACKEND_ENV, "process")
    if value not in ("process", "docker"):
        raise ToolchainError(f"{BACKEND_ENV} must be 'process' or 'docker', not {value!r}.")
    return value


@dataclass(frozen=True)
class Mount:
    host: str  # absolute host path, mounted read-only
    container: str  # absolute path inside the container


def run_toolchain(
    *,
    local_argv: list[str],
    image: str,
    container_argv: list[str],
    mounts: list[Mount],
    stdin_text: str,
    limits: Limits = Limits(),
    env: dict[str, str] | None = None,
) -> SandboxResult:
    """Run a toolchain with the configured backend. The adapters call only this."""
    if backend() == "docker":
        return run_in_container(image, container_argv, mounts, stdin_text, limits, env)
    return run_sandboxed(local_argv, stdin_text, limits, env)


def run_in_container(
    image: str,
    argv: list[str],
    mounts: list[Mount],
    stdin_text: str,
    limits: Limits = Limits(),
    env: dict[str, str] | None = None,
) -> SandboxResult:
    """One container per check: no network, read-only root, non-root user, cgroup memory cap, no capabilities."""
    if shutil.which("docker") is None:
        raise ToolchainError("Docker is not installed, so the container sandbox cannot run.")
    name = f"peak-{uuid.uuid4().hex[:16]}"
    mem = f"{max(limits.resident_bytes // MIB, 16)}m"
    cmd = [
        "docker", "run", "-i", "--name", name,
        "--network", "none",
        "--read-only",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
        "--memory", mem, "--memory-swap", mem,
        "--cpus", "1",
        "--pids-limit", "64",
        "--ulimit", f"cpu={limits.cpu_seconds}",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--user", "65534:65534",
        "--workdir", "/tmp",
        "--env", "PATH=/usr/local/bin:/usr/bin:/bin",
    ]
    for key, value in (env or {}).items():
        cmd += ["--env", f"{key}={value}"]
    for m in mounts:
        cmd += ["-v", f"{m.host}:{m.container}:ro"]
    cmd += [image] + argv
    try:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        timed_out = False
        try:
            out, err = proc.communicate(stdin_text, timeout=limits.wall_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            subprocess.run(["docker", "kill", name], capture_output=True, timeout=30)
            out, err = proc.communicate()
        inspect = subprocess.run(
            ["docker", "inspect", "--format", "{{.State.OOMKilled}}", name],
            capture_output=True, text=True, timeout=30,
        )
        oom = inspect.stdout.strip() == "true"
        return SandboxResult(
            stdout=out[:MAX_OUTPUT_BYTES],
            stderr=err[:MAX_OUTPUT_BYTES],
            returncode=proc.returncode,
            timed_out=timed_out,
            killed_for_memory=oom,
            output_truncated=len(out) > MAX_OUTPUT_BYTES,
            network_isolated=True,
        )
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=30)

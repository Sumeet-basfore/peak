"""Toolchain Adapter for Go (ADR-0001: the real go/parser and go/types).

The helper in `go_toolchain/check` is compiled once to a static binary (`go build`, CGO off), then run per check
in the sandbox. The binary parses and type-checks; it never runs the user's program (ADR-0002).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from peak.narration import STAGE_LABEL, STAGE_NARRATION, diagnostic_narration
from peak.sandbox import Limits, Mount, ToolchainError, backend, run_toolchain
from peak.stages import Diagnostic, PipelineResult, Stage

LANGUAGE = "go"
GO_DIR = Path(__file__).resolve().parent / "go_toolchain"
BINARY = GO_DIR / "bin" / "peak-go-check"
GO_IMAGE = "golang:1.25-alpine"  # the importer runs `go list`, so the image needs the Go tool
# The source importer opens many standard-library files, so the open-file limit is higher than the default.
GO_LIMITS = Limits(
    wall_seconds=20, cpu_seconds=15, address_space_bytes=4 * 1024 * 1024 * 1024,
    resident_bytes=512 * 1024 * 1024, open_files=512,
)
GO_ENV = {
    "LANG": "C.UTF-8", "HOME": "/tmp", "GOCACHE": "/tmp/gocache", "GOPATH": "/tmp/gopath",
    "GOFLAGS": "-buildvcs=false", "GOTOOLCHAIN": "local",
}

IR_NARRATION = "The compiler lowers the checked code to a lower-level form. This slice does not show it for Go yet."


def _ensure_binary() -> None:
    if BINARY.is_file():
        return
    go = shutil.which("go")
    if go is None:
        raise ToolchainError("The Go check helper is not built, and Go is not installed to build it.")
    BINARY.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [go, "build", "-o", str(BINARY), "./check"],
        cwd=GO_DIR,
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "HOME": str(Path.home()), "CGO_ENABLED": "0", "GOFLAGS": "-buildvcs=false"},
        timeout=300,
    )
    if proc.returncode != 0 or not BINARY.is_file():
        raise ToolchainError(f"Building the Go check helper failed: {proc.stderr.strip()[:300]}")


def run(source: str) -> PipelineResult:
    _ensure_binary()
    local_argv = [str(BINARY)]
    # The helper's standard-library lookup uses GOROOT; inside the image Go lives at /usr/local/go.
    env = {**GO_ENV, "GOROOT": "/usr/local/go"} if backend() == "docker" else GO_ENV
    result = run_toolchain(
        local_argv=local_argv,
        image=GO_IMAGE,
        container_argv=["/app/go_toolchain/bin/peak-go-check"],
        mounts=[Mount(host=str(GO_DIR / "bin"), container="/app/go_toolchain/bin")],
        stdin_text=json.dumps({"source": source}),
        limits=GO_LIMITS,
        env=env,
    )
    if result.timed_out:
        raise ToolchainError("The Go check timed out.")
    if result.killed_for_memory:
        raise ToolchainError("The Go check used more memory than allowed.")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise ToolchainError(f"The Go check returned no result: {result.stderr.strip()[:300]}") from e
    if "error" in data:
        raise ToolchainError(f"The Go check failed: {data['error']}")
    return _to_result(data)


def _to_result(data: dict[str, Any]) -> PipelineResult:
    syntax = [_diag(d, "syntax") for d in data["syntaxDiagnostics"]]
    semantic = [_diag(d, "semantic") for d in data["semanticDiagnostics"]]
    diagnostics = syntax + semantic
    parsed = not data["parseFailed"]

    stages = [
        _stage("tokens", "ok", data["tokens"]),
        _stage("syntax_tree", "error" if syntax else "ok", data["syntaxTree"],
               note="The parser recovered and built a tree with error nodes." if syntax else None)
        if data["syntaxTree"] is not None
        else _stage("syntax_tree", "error", note="The parser could not build a tree."),
        _stage("diagnostics", "error" if diagnostics else "ok", [d.to_dict() for d in diagnostics]),
        _stage("semantic_info", "ok", data["semanticInfo"],
               note="Types come from go/types. Imports are checked from the Go standard library source.")
        if parsed
        else _stage("semantic_info", "unavailable", note="Not reached: the code did not parse."),
        _stage("intermediate_form", "unavailable", note="Not shown for Go in this slice.", narration=IR_NARRATION),
    ]
    return PipelineResult(language=LANGUAGE, stages=stages, diagnostics=diagnostics)


def _stage(stage_id: str, status: str, data: Any = None, note: str | None = None, narration: str | None = None) -> Stage:
    return Stage(
        id=stage_id,
        label=STAGE_LABEL[stage_id],
        status=status,  # type: ignore[arg-type]
        narration=narration or STAGE_NARRATION[stage_id],
        data=data,
        note=note,
    )


def _diag(d: dict[str, Any], stage: str) -> Diagnostic:
    return Diagnostic(
        message=d["message"],
        line=d.get("line"),
        column=d.get("column"),
        stage=stage,
        narration=diagnostic_narration(stage, d.get("line"), d["message"]),
    )

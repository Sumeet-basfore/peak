"""Toolchain Adapter for TypeScript (ADR-0001: wraps the real toolchain).

The Python server starts `node check.mjs`, which uses the official `typescript`
package to parse, type-check, and emit. Nothing here runs the user's code: the
emitted JavaScript is returned as text only (ADR-0002).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from peak.narration import STAGE_LABEL, STAGE_NARRATION, diagnostic_narration
from peak.sandbox import MIB, Limits, Mount, ToolchainError, backend, run_toolchain
from peak.stages import Diagnostic, PipelineResult, Stage

LANGUAGE = "typescript"

TOOLCHAIN_DIR = Path(__file__).resolve().parent / "ts_toolchain"
CHECK_SCRIPT = TOOLCHAIN_DIR / "check.mjs"
# V8 needs about 2 GB of address space to start, so the address-space limit is generous; the resident cap is real.
# TypeScript has no bytecode: its intermediate form is the emitted JavaScript.
EMITTED_JS_NARRATION = "The compiler strips the types and emits plain JavaScript. That JavaScript is what actually runs."
TS_IMAGE = "node:26-slim"
TS_LIMITS = Limits(wall_seconds=20, cpu_seconds=15, address_space_bytes=4 * 1024 * MIB, resident_bytes=768 * MIB)


def run(source: str) -> PipelineResult:
    data = _invoke(source)
    if "error" in data:
        raise ToolchainError(f"TypeScript toolchain failed: {data['error']}")

    syntax_diags = [_diag(d, "syntax") for d in data["syntaxDiagnostics"]]
    semantic_diags = [_diag(d, "semantic") for d in data["semanticDiagnostics"]]
    diagnostics = syntax_diags + semantic_diags

    tokens_stage = _stage("tokens", "ok", data["tokens"])
    if syntax_diags:
        tree_stage = _stage(
            "syntax_tree",
            "error",
            data["syntaxTree"],
            note="The parser recovered and built a tree with error nodes.",
        )
    else:
        tree_stage = _stage("syntax_tree", "ok", data["syntaxTree"])
    diagnostics_stage = _stage("diagnostics", "error" if diagnostics else "ok", [d.to_dict() for d in diagnostics])
    semantic_stage = _stage(
        "semantic_info",
        "ok",
        data["semanticInfo"],
        note="Types come from the TypeScript checker. Imports are unresolved in v1 (single file).",
    )
    emitted = data.get("emittedJs")
    if emitted is not None:
        bytecode_stage = _stage(
            "intermediate_form",
            "ok",
            {"kind": "emitted_javascript", "text": emitted},
            note="TypeScript compiles to JavaScript, so the emitted JavaScript stands in for bytecode.",
            narration=EMITTED_JS_NARRATION,
        )
    else:
        bytecode_stage = _stage(
            "intermediate_form",
            "unavailable",
            note="The compiler emitted no JavaScript.",
            narration=EMITTED_JS_NARRATION,
        )

    stages = [tokens_stage, tree_stage, diagnostics_stage, semantic_stage, bytecode_stage]
    return PipelineResult(language=LANGUAGE, stages=stages, diagnostics=diagnostics)


def _invoke(source: str) -> dict[str, Any]:
    if backend() == "process":
        node = shutil.which("node")
        if node is None:
            raise ToolchainError("Node.js is not installed, so the TypeScript toolchain cannot run.")
        local_argv = [node, str(CHECK_SCRIPT)]
    else:
        local_argv = []  # unused: the container backend runs node from the image
    if not (TOOLCHAIN_DIR / "node_modules" / "typescript").is_dir():
        raise ToolchainError("The TypeScript toolchain is not installed. Run `npm install` in peak/adapters/ts_toolchain.")
    result = run_toolchain(
        local_argv=local_argv,
        image=TS_IMAGE,
        container_argv=["node", "/app/ts_toolchain/check.mjs"],
        mounts=[Mount(host=str(TOOLCHAIN_DIR), container="/app/ts_toolchain")],
        stdin_text=json.dumps({"source": source}),
        limits=TS_LIMITS,
    )
    if result.timed_out:
        raise ToolchainError(f"TypeScript check timed out after {TS_LIMITS.wall_seconds:g} seconds.")
    if result.killed_for_memory:
        raise ToolchainError("The TypeScript check used more memory than allowed.")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise ToolchainError(f"TypeScript toolchain returned no result: {result.stderr.strip()[:300]}") from e


def _stage(
    stage_id: str, status: str, data: Any = None, note: str | None = None, narration: str | None = None
) -> Stage:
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
        line=d["line"],
        column=d["column"],
        stage=stage,
        narration=diagnostic_narration(stage, d["line"], d["message"]),
    )

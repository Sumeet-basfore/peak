"""Toolchain Adapter for Python (ADR-0001: wraps the real toolchain).

Uses only the standard library: the tokenizer, the parser (ast.parse), and the
compiler (compile). Nothing here executes the user's code (ADR-0002).
ast.parse and compile() of an AST do not run it, and dis only reads the code
objects that compile() produced.
"""

from __future__ import annotations

import ast
import dis
import io
import tokenize
import types
from typing import Any

import json
import re
import sys
from pathlib import Path

from peak.narration import STAGE_LABEL, STAGE_NARRATION, diagnostic_narration
from peak.sandbox import GIB, MIB, Limits, Mount, ToolchainError, run_toolchain
from peak.stages import Diagnostic, PipelineResult, Stage

LANGUAGE = "python"
PACKAGE_DIR = Path(__file__).resolve().parents[1]  # the `peak` package
WORKER = PACKAGE_DIR / "workers" / "python_check.py"
PYTHON_IMAGE = "python:3.14-slim"
PYTHON_LIMITS = Limits(wall_seconds=10, cpu_seconds=10, address_space_bytes=4 * GIB, resident_bytes=256 * MIB)

# AST nodes that only describe context or operators. They carry no source location
# and would clutter the tree, so the Pipeline View leaves them out.
_SKIPPED_NODES = (ast.expr_context, ast.operator, ast.boolop, ast.unaryop, ast.cmpop)


def run_isolated(source: str) -> PipelineResult:
    """Full Check entry point: the same analysis as run(), in a sandboxed child process (PRD R4)."""
    result = run_toolchain(
        local_argv=[sys.executable, "-I", str(WORKER)],
        image=PYTHON_IMAGE,
        container_argv=["python", "-I", "/app/peak/workers/python_check.py"],
        mounts=[Mount(host=str(PACKAGE_DIR), container="/app/peak")],
        stdin_text=json.dumps({"source": source}),
        limits=PYTHON_LIMITS,
    )
    if result.timed_out:
        raise ToolchainError("The Python check timed out.")
    if result.killed_for_memory:
        raise ToolchainError("The Python check used more memory than allowed.")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise ToolchainError(f"The Python check returned no result: {result.stderr.strip()[:300]}") from e
    if "error" in data:
        raise ToolchainError(f"The Python check failed: {data['error']}")
    return PipelineResult.from_dict(data)


def run(source: str, filename: str = "snippet.py") -> PipelineResult:
    lines = source.splitlines() or [""]
    diagnostics: list[Diagnostic] = []

    tokens_stage = _tokens(source)
    tree, syntax_stage = _syntax_tree(source, filename, lines, diagnostics)
    semantic_stage = _semantic_info()
    if tree is not None:
        bytecode_stage = _intermediate_form(tree, filename, diagnostics)
    else:
        bytecode_stage = _skipped("intermediate_form", "Not reached: the code did not parse.")
    # Built last, so compile-stage diagnostics are included.
    diagnostics_stage = _diagnostics_stage(diagnostics)

    stages = [tokens_stage, syntax_stage, diagnostics_stage, semantic_stage, bytecode_stage]
    return PipelineResult(language=LANGUAGE, stages=stages, diagnostics=diagnostics)


def _stage(stage_id: str, status: str, data: Any = None, note: str | None = None) -> Stage:
    return Stage(
        id=stage_id,
        label=STAGE_LABEL[stage_id],
        status=status,  # type: ignore[arg-type]
        narration=STAGE_NARRATION[stage_id],
        data=data,
        note=note,
    )


def _skipped(stage_id: str, note: str) -> Stage:
    return _stage(stage_id, "unavailable", note=note)


def _tokens(source: str) -> Stage:
    out: list[dict[str, Any]] = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type == tokenize.ENDMARKER:
                continue
            out.append(
                {
                    "type": tokenize.tok_name[tok.type],
                    "text": tok.string,
                    "line": tok.start[0],
                    "column": tok.start[1] + 1,
                    "endLine": tok.end[0],
                    "endColumn": tok.end[1] + 1,
                }
            )
    except tokenize.TokenError as e:
        # The parser reports the same problem as a diagnostic, so this is only a note here.
        message, _pos = e.args
        return _stage("tokens", "error", data=out, note=f"Tokenizing stopped early: {message}.")
    except SyntaxError as e:  # IndentationError is a subclass
        return _stage("tokens", "error", data=out, note=f"Tokenizing stopped early: {e.msg}.")
    return _stage("tokens", "ok", data=out)


def _char_col(lines: list[str], lineno: int, byte_offset: int) -> int:
    """ast column offsets are UTF-8 byte offsets. Return a 1-based character column."""
    line = lines[lineno - 1] if 0 < lineno <= len(lines) else ""
    return len(line.encode("utf-8")[:byte_offset].decode("utf-8", errors="ignore")) + 1


def _label(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant):
        return repr(node.value)[:30]
    for attr in ("id", "name", "attr", "arg", "module"):
        value = getattr(node, attr, None)
        if isinstance(value, str):
            return value
    return None


def _tree_node(node: ast.AST, lines: list[str], field_name: str | None) -> dict[str, Any]:
    entry: dict[str, Any] = {"kind": type(node).__name__, "field": field_name, "label": _label(node)}
    if hasattr(node, "lineno"):
        entry["line"] = node.lineno
        entry["column"] = _char_col(lines, node.lineno, node.col_offset)
        entry["endLine"] = node.end_lineno
        entry["endColumn"] = _char_col(lines, node.end_lineno, node.end_col_offset)
    children: list[dict[str, Any]] = []
    for name, value in ast.iter_fields(node):
        items = value if isinstance(value, list) else [value]
        for item in items:
            if isinstance(item, ast.AST) and not isinstance(item, _SKIPPED_NODES):
                children.append(_tree_node(item, lines, name))
    entry["children"] = children
    return entry


def _syntax_tree(
    source: str, filename: str, lines: list[str], diagnostics: list[Diagnostic]
) -> tuple[ast.Module | None, Stage]:
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as e:
        diagnostics.append(
            Diagnostic(
                message=e.msg,
                line=e.lineno,
                column=e.offset,
                stage="syntax",
                narration=diagnostic_narration("syntax", e.lineno, e.msg),
            )
        )
        return None, _stage("syntax_tree", "error", note="The parser could not build a tree.")
    except ValueError as e:  # e.g. null bytes, depending on the Python version
        diagnostics.append(
            Diagnostic(
                message=str(e),
                line=None,
                column=None,
                stage="syntax",
                narration=diagnostic_narration("syntax", None, str(e)),
            )
        )
        return None, _stage("syntax_tree", "error", note="The parser could not build a tree.")
    return tree, _stage("syntax_tree", "ok", data=_tree_node(tree, lines, None))


def _diagnostics_stage(diagnostics: list[Diagnostic]) -> Stage:
    data = [d.to_dict() for d in diagnostics]
    return _stage("diagnostics", "error" if diagnostics else "ok", data=data)


def _semantic_info() -> Stage:
    return _skipped(
        "semantic_info",
        "Python's standard library has no type or name checker. A checker such as mypy could supply this later.",
    )


def _code_info(code: types.CodeType) -> dict[str, Any]:
    instructions = []
    for ins in dis.get_instructions(code):
        line = ins.positions.lineno if ins.positions is not None else None
        # A code object's repr includes its memory address, which changes between runs. Drop the address.
        argrepr = re.sub(r" at 0x[0-9a-fA-F]+", "", ins.argrepr)
        instructions.append({"offset": ins.offset, "opname": ins.opname, "argrepr": argrepr, "line": line})
    functions = [_code_info(c) for c in code.co_consts if isinstance(c, types.CodeType)]
    return {"name": code.co_name, "instructions": instructions, "functions": functions}


def _intermediate_form(tree: ast.Module, filename: str, diagnostics: list[Diagnostic]) -> Stage:
    try:
        code = compile(tree, filename, "exec")
    except SyntaxError as e:
        diagnostics.append(
            Diagnostic(
                message=e.msg,
                line=e.lineno,
                column=e.offset,
                stage="compile",
                narration=diagnostic_narration("compile", e.lineno, e.msg),
            )
        )
        return _stage("intermediate_form", "error", note="The compiler rejected the tree.")
    except ValueError as e:
        diagnostics.append(
            Diagnostic(
                message=str(e),
                line=None,
                column=None,
                stage="compile",
                narration=diagnostic_narration("compile", None, str(e)),
            )
        )
        return _stage("intermediate_form", "error", note="The compiler rejected the tree.")
    return _stage("intermediate_form", "ok", data=_code_info(code))

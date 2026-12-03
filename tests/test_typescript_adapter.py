import shutil

import pytest

from peak.adapters import typescript
from peak.adapters.typescript import ToolchainError
from peak.stages import PipelineResult

TOOLCHAIN_READY = shutil.which("node") is not None and (
    typescript.TOOLCHAIN_DIR / "node_modules" / "typescript"
).is_dir()

needs_toolchain = pytest.mark.skipif(not TOOLCHAIN_READY, reason="Node.js or the typescript package is missing")


def stage(result: PipelineResult, stage_id: str):
    return next(s for s in result.stages if s.id == stage_id)


@needs_toolchain
def test_valid_code_has_all_stages_and_no_diagnostics():
    result = typescript.run("const x: number = 1;\n")
    assert result.ok
    assert [s.id for s in result.stages] == [
        "tokens",
        "syntax_tree",
        "diagnostics",
        "semantic_info",
        "intermediate_form",
    ]
    assert stage(result, "tokens").status == "ok"
    assert stage(result, "syntax_tree").data["kind"] == "SourceFile"


@needs_toolchain
def test_tokens_are_classified_by_category():
    tokens = stage(typescript.run("const x = 1;"), "tokens").data
    by_text = {t["text"]: t["type"] for t in tokens}
    assert by_text["const"] == "KEYWORD"
    assert by_text["x"] == "NAME"
    assert by_text["1"] == "NUMBER"
    assert by_text["="] == "OP"


@needs_toolchain
def test_syntax_error_is_a_syntax_diagnostic_with_position():
    result = typescript.run("function f( {\n")
    assert not result.ok
    assert all(d.stage == "syntax" for d in result.diagnostics)
    # TypeScript reports the missing brace at the end of the file, where it realises it is missing.
    assert result.diagnostics[0].line == 2 and result.diagnostics[0].column == 1
    assert stage(result, "syntax_tree").status == "error"


@needs_toolchain
def test_type_error_is_a_semantic_diagnostic_from_the_real_checker():
    result = typescript.run('const x: number = "hi";\n')
    assert not result.ok
    diag = result.diagnostics[0]
    assert diag.stage == "semantic"
    assert "Type 'string' is not assignable to type 'number'" in diag.message
    assert diag.line == 1 and diag.column == 7
    assert "type checker" in diag.narration


@needs_toolchain
def test_semantic_info_lists_declarations_with_checker_types():
    semantic = stage(typescript.run("const x: number = 1;\nfunction f(a: string) { return a.length }\n"), "semantic_info")
    assert semantic.status == "ok"
    types = {item["name"]: item["type"] for item in semantic.data}
    assert types["x"] == "number"
    assert types["f"] == "(a: string) => number"
    assert types["a"] == "string"


@needs_toolchain
def test_emitted_javascript_is_returned_as_text_and_not_run():
    # If this code were executed, it would throw and the request would fail.
    result = typescript.run('throw new Error("must not run");\n')
    assert result.ok
    emitted = stage(result, "intermediate_form").data
    assert emitted["kind"] == "emitted_javascript"
    assert 'throw new Error("must not run");' in emitted["text"]


@needs_toolchain
def test_checks_are_isolated_from_each_other():
    typescript.run("const leak: number = 1;\n")
    result = typescript.run("leak;\n")
    assert any("Cannot find name 'leak'" in d.message for d in result.diagnostics)


@pytest.mark.skipif(typescript.backend() == "docker", reason="the container backend does not need host node")
def test_missing_node_raises_toolchain_error(monkeypatch):
    monkeypatch.setattr(typescript.shutil, "which", lambda name: None)
    with pytest.raises(ToolchainError, match="Node.js is not installed"):
        typescript.run("const x = 1;")


@needs_toolchain
def test_intermediate_form_narration_is_not_bytecode_for_typescript():
    result = typescript.run("const x = 1;\n")
    narration = stage(result, "intermediate_form").narration
    assert "bytecode" not in narration.lower()
    assert "JavaScript" in narration

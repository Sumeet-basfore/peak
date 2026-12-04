import pytest

from peak.adapters import go_toolchain
from peak.sandbox import ToolchainError


def stage(result, stage_id):
    return next(s for s in result.stages if s.id == stage_id)


def test_valid_program_has_stages_and_no_diagnostics():
    result = go_toolchain.run('package main\nimport "fmt"\nfunc main() {\n\tfmt.Println("hi")\n}\n')
    assert result.ok
    assert stage(result, "tokens").status == "ok"
    assert stage(result, "syntax_tree").data["kind"] == "File"
    assert stage(result, "semantic_info").status == "ok"


def test_tokens_are_classified_and_automatic_semicolons_hidden():
    tokens = stage(go_toolchain.run("package main\n"), "tokens").data
    assert tokens[0]["type"] == "KEYWORD"
    assert tokens[0]["text"] == "package"
    assert (tokens[0]["line"], tokens[0]["column"]) == (1, 1)
    assert all(t["text"] != "\n" for t in tokens)


def test_type_error_is_a_semantic_diagnostic_from_go_types():
    result = go_toolchain.run('package main\nfunc main() {\n\tvar s string = 1\n\t_ = s\n}\n')
    assert not result.ok
    diag = result.diagnostics[0]
    assert diag.stage == "semantic"
    assert diag.line == 3
    assert "cannot use 1" in diag.message


def test_syntax_error_is_a_syntax_diagnostic_and_hides_later_stages():
    result = go_toolchain.run("package main\nfunc main( {\n")
    assert not result.ok
    assert all(d.stage == "syntax" for d in result.diagnostics)
    assert stage(result, "semantic_info").status == "unavailable"


def test_snippet_without_package_clause_keeps_learner_line_numbers():
    result = go_toolchain.run('func main() {\n\tvar s string = 1\n\t_ = s\n}\n')
    assert result.diagnostics[0].line == 2


def test_intermediate_form_is_honestly_unavailable_for_go():
    result = go_toolchain.run("package main\nfunc main() {}\n")
    ir = stage(result, "intermediate_form")
    assert ir.status == "unavailable"
    assert "bytecode" not in ir.narration.lower()


def test_init_that_panics_is_not_executed():
    result = go_toolchain.run('package main\nfunc init() { panic("must not run") }\nfunc main() {}\n')
    assert result.ok


def test_missing_go_and_binary_raises_toolchain_error(monkeypatch, tmp_path):
    monkeypatch.setattr(go_toolchain, "BINARY", tmp_path / "absent")
    monkeypatch.setattr(go_toolchain.shutil, "which", lambda name: None)
    with pytest.raises(ToolchainError):
        go_toolchain.run("package main\n")

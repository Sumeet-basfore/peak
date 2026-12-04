from peak.adapters import python
from peak.stages import PipelineResult


def stage(result: PipelineResult, stage_id: str):
    return next(s for s in result.stages if s.id == stage_id)


def test_valid_code_has_core_stages_ok():
    result = python.run("x = 1 + 2\nprint(x)\n")
    assert result.ok
    assert stage(result, "tokens").status == "ok"
    assert stage(result, "syntax_tree").status == "ok"
    assert stage(result, "diagnostics").status == "ok"


def test_tokens_have_positions_and_types():
    result = python.run("x = 1")
    tokens = stage(result, "tokens").data
    names = [t for t in tokens if t["type"] == "NAME"]
    assert names[0]["text"] == "x"
    assert names[0]["line"] == 1 and names[0]["column"] == 1
    assert any(t["type"] == "NUMBER" and t["text"] == "1" for t in tokens)


def test_syntax_tree_root_is_module_with_nested_assignment():
    result = python.run("x = 1")
    root = stage(result, "syntax_tree").data
    assert root["kind"] == "Module"
    assign = root["children"][0]
    assert assign["kind"] == "Assign"
    assert assign["line"] == 1


def test_syntax_error_is_a_parser_diagnostic_with_line():
    result = python.run("def f(:\n    pass\n")
    assert not result.ok
    diag = result.diagnostics[0]
    assert diag.stage == "syntax"
    assert diag.line == 1
    assert "parser" in diag.narration
    assert stage(result, "syntax_tree").status == "error"
    assert stage(result, "intermediate_form").status == "unavailable"


def test_compile_stage_error_is_reported_after_parsing():
    # `return` outside a function parses fine but the compiler rejects it.
    result = python.run("return 1\n")
    assert not result.ok
    assert result.diagnostics[0].stage == "compile"
    assert stage(result, "syntax_tree").status == "ok"
    assert stage(result, "intermediate_form").status == "error"


def test_bytecode_lists_instructions_and_nested_functions():
    result = python.run("def f():\n    return 1\n")
    code = stage(result, "intermediate_form").data
    assert code["name"] == "<module>"
    assert any(i["opname"] == "MAKE_FUNCTION" or i["opname"] == "LOAD_CONST" for i in code["instructions"])
    assert code["functions"][0]["name"] == "f"


def test_semantic_info_is_honestly_unavailable():
    result = python.run("x = 1")
    semantic = stage(result, "semantic_info")
    assert semantic.status == "unavailable"
    assert semantic.note


def test_columns_are_character_based_after_multibyte_text():
    # "é" is two bytes in UTF-8; the Name node's column must count characters.
    result = python.run('s = "é"; y = 2\n')
    tree = stage(result, "syntax_tree").data
    assign_y = [c for c in tree["children"] if c["kind"] == "Assign"][1]
    assert assign_y["column"] == 10


def test_unterminated_string_reports_a_diagnostic_and_does_not_raise():
    result = python.run('s = """never closed\n')
    assert not result.ok
    assert stage(result, "tokens").status == "error"


def test_empty_source_is_valid():
    result = python.run("")
    assert result.ok


def test_narration_does_not_repeat_the_message():
    result = python.run("return 1\n")
    diag = result.diagnostics[0]
    assert diag.message not in diag.narration
    assert diag.narration.endswith(".")


def test_bytecode_arguments_do_not_contain_memory_addresses():
    code = stage(python.run("def f():\n    pass\n"), "intermediate_form").data
    argreprs = [i["argrepr"] for i in code["instructions"]]
    assert any("code object" in a for a in argreprs)
    assert not any(" at 0x" in a for a in argreprs)

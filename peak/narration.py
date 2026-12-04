"""Template narration for Stages and Diagnostics.

Narration describes structure that came from compiler data. It never invents
structure. LLM-written narration (PRD R9) comes later and must be labelled.
"""

STAGE_NARRATION: dict[str, str] = {
    "tokens": "The lexer splits the source into tokens: names, numbers, strings, and operators.",
    "syntax_tree": "The parser arranges those tokens into a tree that shows how the code is nested.",
    "diagnostics": "The compiler reports every place where the code breaks its rules.",
    "semantic_info": "The meaning of names and types, checked after parsing.",
    "intermediate_form": "The compiler turns the tree into bytecode, the instructions the interpreter runs.",
}

STAGE_LABEL: dict[str, str] = {
    "tokens": "Tokens",
    "syntax_tree": "Syntax tree",
    "diagnostics": "Diagnostics",
    "semantic_info": "Semantic info",
    "intermediate_form": "Intermediate form",
}


def diagnostic_narration(stage: str, line: int | None, message: str) -> str:
    """Says which step rejected the code and where. The message itself is shown separately, so it is not repeated."""
    where = f"line {line}" if line is not None else "an unknown location"
    if stage == "syntax":
        return f"The parser could not read this at {where}."
    if stage == "semantic":
        return f"The type checker rejected this at {where}."
    return f"The compiler rejected this at {where}, after parsing."

"""The shared Stage schema every Toolchain Adapter maps its output into.

See CONTEXT.md: Stage, Core Stages, Optional Stages, Diagnostic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

CORE_STAGES = ("tokens", "syntax_tree", "diagnostics")
OPTIONAL_STAGES = ("semantic_info", "intermediate_form")
ALL_STAGES = CORE_STAGES + OPTIONAL_STAGES

StageStatus = Literal["ok", "error", "unavailable"]


@dataclass
class Diagnostic:
    message: str
    line: int | None
    column: int | None
    stage: str  # which compiler step rejected the code, e.g. "syntax" or "compile"
    narration: str = ""

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Diagnostic":
        return cls(d["message"], d["line"], d["column"], d["stage"], d.get("narration", ""))

    def to_dict(self) -> dict[str, Any]:
        return {
            "message": self.message,
            "line": self.line,
            "column": self.column,
            "stage": self.stage,
            "narration": self.narration,
        }


@dataclass
class Stage:
    id: str
    label: str
    status: StageStatus
    narration: str
    data: Any = None
    note: str | None = None  # why a stage is unavailable

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Stage":
        return cls(d["id"], d["label"], d["status"], d["narration"], d.get("data"), d.get("note"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "status": self.status,
            "narration": self.narration,
            "data": self.data,
            "note": self.note,
        }


@dataclass
class PipelineResult:
    language: str
    stages: list[Stage]
    diagnostics: list[Diagnostic] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "PipelineResult":
        return cls(
            language=d["language"],
            stages=[Stage.from_dict(s) for s in d["stages"]],
            diagnostics=[Diagnostic.from_dict(x) for x in d["diagnostics"]],
        )

    @property
    def ok(self) -> bool:
        return not self.diagnostics

    def to_dict(self) -> dict[str, Any]:
        return {
            "language": self.language,
            "ok": self.ok,
            "stages": [s.to_dict() for s in self.stages],
            "diagnostics": [d.to_dict() for d in self.diagnostics],
        }

"""Registry of Toolchain Adapters, keyed by language id."""

from collections.abc import Callable

from peak.adapters import go_toolchain, python, typescript
from peak.stages import PipelineResult

Adapter = Callable[[str], PipelineResult]

ADAPTERS: dict[str, Adapter] = {
    python.LANGUAGE: python.run_isolated,
    typescript.LANGUAGE: typescript.run,
    go_toolchain.LANGUAGE: go_toolchain.run,
}

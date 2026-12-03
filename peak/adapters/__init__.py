"""Registry of Toolchain Adapters, keyed by language id."""

from collections.abc import Callable

from peak.adapters import python, typescript
from peak.stages import PipelineResult

Adapter = Callable[[str], PipelineResult]

ADAPTERS: dict[str, Adapter] = {
    python.LANGUAGE: python.run_isolated,
    typescript.LANGUAGE: typescript.run,
}

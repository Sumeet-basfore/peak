"""Sandboxed entry point for the Python adapter. Run as `python -I peak/workers/python_check.py`.

Reads {"source": "..."} on stdin and writes the PipelineResult as JSON on stdout. The adapter only parses
and compiles; it never executes the source (ADR-0002).
"""

import json
import sys
from pathlib import Path

# Make the `peak` package importable: `-I` ignores PYTHONPATH and the script's directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from peak.adapters import python  # noqa: E402


def main() -> None:
    try:
        source = json.loads(sys.stdin.read())["source"]
        result = python.run(source)
        sys.stdout.write(json.dumps(result.to_dict()))
    except Exception as e:  # report, do not show a traceback
        sys.stdout.write(json.dumps({"error": f"{type(e).__name__}: {e}"}))
        sys.exit(1)


if __name__ == "__main__":
    main()

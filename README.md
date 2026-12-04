# Peak

A web code editor that explains what the compiler does, visually, next to the code.

Status: **milestone 2 in progress**. Python, TypeScript and Go. See [docs/PRD.md](docs/PRD.md) for the product, [CONTEXT.md](CONTEXT.md) for terms, and [docs/adr/](docs/adr/) for decisions.

## Run

Requires Python 3.11+, [uv](https://docs.astral.sh/uv/), Node.js (for the TypeScript adapter), and Go (to build the Go helper once; ADR-0008).

```sh
uv sync
(cd peak/adapters/ts_toolchain && npm install)
uv run uvicorn peak.server:app --reload
```

Open http://127.0.0.1:8000. Type in the editor; the Pipeline View updates after you pause.

## Test

```sh
uv run pytest
```

## Layout

- `peak/stages.py`: the shared Stage and Diagnostic schema
- `peak/narration.py`: template narration for stages and diagnostics
- `peak/adapters/`: Toolchain Adapters, keyed by language id. `python.py` uses the standard library. `typescript.py` runs `ts_toolchain/check.mjs` (the official `typescript` package) in Node. `go_toolchain.py` runs the `go/parser` and `go/types` helper in `go_toolchain/check` (ADR-0008).
- `peak/sandbox.py`: resource and network limits for every toolchain process, with a process backend and a Docker backend
- `peak/workers/`: the sandboxed entry point for the Python adapter
- `peak/server.py`: `POST /api/check` (Full Check) and the static page
- `web/`: the editor page (Monaco from a CDN, no build step)

## Not yet built

- Instant Check (browser tree-sitter WASM); the slice checks on pause instead.
- Language Servers for completions, hover, and squiggles from LSP.
- Hosted Service sandbox: set `PEAK_SANDBOX=docker` to run each check in its own container (ADR-0007). Local development uses the process sandbox by default (ADR-0006). Image digests are not pinned yet.
- The other two v1 languages: Rust, C.
- Narration by LLM.
- The Hosted Service and license choice (PRD §10).

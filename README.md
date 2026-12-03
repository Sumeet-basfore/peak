# Peak

A web code editor that explains what the compiler does, visually, next to the code.

Status: **milestone 1 slice**. Python only. See [docs/PRD.md](docs/PRD.md) for the product, [CONTEXT.md](CONTEXT.md) for terms, and [docs/adr/](docs/adr/) for decisions.

## Run

```sh
uv sync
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
- `peak/adapters/`: Toolchain Adapters, keyed by language id
- `peak/server.py`: `POST /api/check` (Full Check) and the static page
- `web/`: the editor page (Monaco from a CDN, no build step)

## Not yet built

- Instant Check (browser tree-sitter WASM); the slice checks on pause instead.
- Language Servers for completions, hover, and squiggles from LSP.
- Sandbox for adapters that run toolchains. The Python adapter never executes code (ADR-0002).
- The other four v1 languages.
- Narration by LLM.
- The Hosted Service and license choice (PRD §10).

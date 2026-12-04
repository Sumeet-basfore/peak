# Peak — Agent Rules

Peak is a web code editor that explains what the compiler does, visually, next to the code. Read [docs/PRD.md](docs/PRD.md) before any change.

## Priorities

1. **Git first.** The repo is initialised on `main`. Commit early and often.
   - Commit after every logical change, even a small one. Don't batch unrelated work.
   - Keep commits small and reviewable. One concern per commit.
   - Commit messages use Conventional Commits: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`.
   - Never `git reset --hard`, force-push, or delete branches you didn't create.
2. **Terms before code.** Use the words in [CONTEXT.md](CONTEXT.md) exactly. If a term is missing or fuzzy, ask before inventing one. Add resolved terms to CONTEXT.md as they're settled.
3. **Decisions are recorded.** Read [docs/adr/](docs/adr/) before changing architecture. A decision that changes an ADR needs a new ADR that supersedes it.

## Hard rules (from ADRs)

- **Full Check never executes user code**, including build scripts, macros, and install hooks (ADR-0002).
- **Toolchain Adapters wrap real toolchains.** Do not write a hand-made parser for a language that has a real one (ADR-0001).
- **No server-side code retention.** Code sent for a check is discarded after it (PRD §6).
- **Open-source core runs without the Hosted Service** (ADR-0003). Don't add a hard dependency on it.

## Working rules

- **Read a file before editing it.** Match the surrounding code.
- **Smallest change that works.** No new dependency, abstraction, or file unless the task needs it.
- **No secrets in the repo.** Don't commit `.env` files, keys, or tokens.
- **Explanations come from compiler data.** Narration describes structure, never invents it.
- **Label AI-written text** as AI-generated wherever it appears in the UI or docs.
- **Run the checks** after changing code: `uv run pytest`. Report plainly if they fail.
- **v1 is single-file.** Don't add multi-file or project-level features unless the PRD scope changes.

## Stack

Python 3.11+, FastAPI, uv, pytest, and a no-build browser front end with Monaco from a CDN (ADR-0004). TypeScript adapter: Node.js with the pinned `typescript` package in `peak/adapters/ts_toolchain` (ADR-0005). Go adapter: a `go/parser` and `go/types` helper built once (ADR-0008). Still open: license (PRD §10). Sandbox choices are in ADR-0006 and ADR-0007. Record each choice in `docs/adr/` before it's relied on.

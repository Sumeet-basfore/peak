# Peak

A web-based, multi-language code editor that explains what the code is doing, visually, next to the source. Working title; this glossary is still tentative.

## Language

**Pipeline View**:
A visual of the static stages a compiler or interpreter runs on source text (tokens, syntax tree, semantic info, diagnostics, intermediate form). Shows the same stages whether the code is valid or broken. Does not execute the program.
_Avoid_: Compile view, AST view

**Runtime Trace**:
A step-by-step visual of an executing program: control flow, call stack, and variable/heap state. Only available for languages where Peak can run the code safely.
_Avoid_: Debugger, execution view

**Toolchain Adapter**:
The per-language component that runs that language's own parser or compiler and converts its output into the shared Pipeline View stages. Each language gets one. Tree-sitter serves as a fallback where no usable toolchain output exists.
_Avoid_: Plugin, parser

**Instant Check**:
The browser-side pass that runs while the user types. Uses a WASM grammar (tree-sitter) for sub-100ms syntax feedback. Covers syntax only, not full compiler diagnostics.
_Avoid_: Linting, live compile

**Full Check**:
The server-side pass that runs each language's Toolchain Adapter inside an isolated sandbox, on save or pause. Produces the authoritative compiler diagnostics and Pipeline View stages. Never executes the user's code, including build scripts and macros.
_Avoid_: Build, compile job

**Stage**:
One named step in a Pipeline View. Every Toolchain Adapter maps its output into the same Stages. Core Stages, shown for every language: Tokens, Syntax Tree, Diagnostics. Optional Stages, shown when the adapter provides them and marked unavailable otherwise: Semantic Info (types, symbols), Intermediate Form (IR or bytecode).
_Avoid_: Phase, pass

**Narration**:
The prose text attached to a Stage or node in an Explanation. Templates write it for common cases; an LLM writes it for unusual cases. Always labelled as AI-generated when the LLM wrote it.
_Avoid_: Description, summary

**Language Server**:
The standard per-language service (LSP) that provides editing features: completions, hover info, and squiggles. Peak uses existing language servers rather than building its own.
_Avoid_: Analyzer, intellisense

**Learner**:
The primary v1 user: a student or beginner who wants to understand what their code does. Explanations are written for this user first.
_Avoid_: Student, beginner, user

**Hosted Service**:
The managed, sandboxed version of Peak, run by the project. Adds the managed Full Check servers on top of the open-source core, which self-hosters can also run. Keeps no user code after a Full Check. v1 has no accounts; files live in the browser.
_Avoid_: Cloud, SaaS

**Explanation**:
The visual plus text Peak produces for one piece of code, either a Pipeline View or a Runtime Trace step, tied to the syntax the user just wrote.
_Avoid_: Tooltip, hint

## Relationships

- Every language gets a **Pipeline View** first.
- A **Runtime Trace** is added per language later, on top of its **Pipeline View**.
- Each language's **Pipeline View** comes from one **Toolchain Adapter** that wraps the real toolchain, not a hand-written parser.
- v1 handles one file at a time. The **Toolchain Adapter** contract must allow project-level input (multi-file, build configs) to be added later without rewriting adapters.
- Editing features come from a **Language Server**. Explanations come from **Full Check**. Where they disagree, the Explanation panel shows the Full Check error and links it to the matching squiggle.
- The structure of an **Explanation** always comes from compiler data; a **Narration** only describes that structure.
- An **Instant Check** gives immediate syntax feedback in the browser; a **Full Check** on the server supplies the authoritative diagnostics and Pipeline View.

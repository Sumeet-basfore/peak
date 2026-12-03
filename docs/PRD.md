# Peak — Product Requirements

Status: draft v1. Terms in **bold** follow [CONTEXT.md](../CONTEXT.md). Decisions are recorded in [docs/adr/](adr/).

## 1. Problem

Learners writing code in a new language can see that something fails, but not why. Compiler and runtime messages assume the reader already knows the pipeline: how text becomes tokens, then a tree, then checked meaning. Learners copy fixes they don't understand, so the gap never closes.

## 2. Product

A web code editor for almost every language, with a **Pipeline View** beside the source. As the user types, the panel shows what the compiler does with that exact syntax: the **Stages** it passes through, what each one produced, and what happens when a step fails. Successful code is explained the same way: what was understood, not only what was accepted.

## 3. Users

- **Primary (v1):** **Learners**, students and beginners who want to understand what their code does.
- **Later:** working developers who need concise diagnostics. Depth settings are deferred.

## 4. Goals (v1)

1. A learner can paste a single file in one of the five v1 languages and see the core Stages for it.
2. Syntax errors appear within the **Instant Check** window (sub-100ms target) in the browser.
3. The **Full Check** returns authoritative diagnostics and Stages from the real toolchain on save or pause.
4. Every explanation's structure comes from compiler data. Any AI-written text is labelled as such.
5. Completions, hover, and squiggles work through existing **Language Servers**.
6. The open-source core runs without the **Hosted Service**.

## 5. Non-goals (v1)

- Runtime execution or **Runtime Trace**. Planned per language after Pipeline View is stable.
- Multi-file projects, imports across files, and build configs. The adapter contract must allow them later.
- Accounts, saved cloud files, sharing, and history.
- Executing user code on the server, including build scripts and macros. See ADR-0002.
- Languages beyond the v1 five.

## 6. Scope (v1)

**Languages:** Python, TypeScript/JavaScript, Go, Rust, C. Phased: each language is added through the same **Toolchain Adapter** contract.

**Stages shown for every language:** Tokens, Syntax Tree, Diagnostics.
**Optional Stages, shown when available and marked unavailable otherwise:** Semantic Info, Intermediate Form.

**Checks:**
- **Instant Check:** browser, tree-sitter (WASM), syntax only.
- **Full Check:** server, per-language **Toolchain Adapter** in a sandbox, on save or pause. No user code executed. CPU, memory, time, and no-network limits apply.

**Editor:** Monaco, with existing Language Server clients.

**Explanations:** Structure from compiler data. **Narration** from templates for common cases, and from an LLM for long-tail cases, labelled as AI-generated.

**Persistence:** none server-side. Files live in the browser and can be downloaded. The Hosted Service keeps no code after a check.

## 7. Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| R1 | Single-file editing with a Monaco editor and syntax highlighting for the five languages | Must |
| R2 | Instant Check: syntax errors in the browser via tree-sitter WASM | Must |
| R3 | Full Check: per-language Toolchain Adapter runs in a sandbox, returns normalized Stages and Diagnostics | Must |
| R4 | Sandbox: no user code execution, no network, CPU/memory/time limits | Must |
| R5 | Pipeline View: core Stages rendered side by side with the source, linked to source ranges | Must |
| R6 | Optional Stages: shown when the adapter provides them, marked unavailable otherwise | Should |
| R7 | Language Server integration: completions, hover, squiggles | Must |
| R8 | Explanation panel shows the Full Check error and links it to the matching squiggle when they disagree | Should |
| R9 | Narration: template text for common cases, labelled LLM text for the long tail | Should |
| R10 | Toolchain Adapter contract supports project-level input without changing adapters | Must (design), Could (implementation) |
| R11 | Open-source core runs self-hosted with no Hosted Service dependency | Must |
| R12 | Download a file from the browser; no code retained server-side after a check | Must |

## 8. Success measures

To be set once a first working vertical slice exists. Candidates: share of learners who open the Pipeline View after an error, and time from a syntax error to its explanation on screen.

## 9. Risks

- **Toolchain coverage varies.** Some languages expose fewer Stages. Mitigation: optional Stages, shown as unavailable.
- **Sandbox escape.** A compiler bug could compromise the host. Mitigation: no user code execution (ADR-0002), sandbox limits, and treating the sandbox as the security boundary.
- **LSP and Full Check disagree.** Mitigation: R8, Full Check is the source for explanations.
- **LLM Narration errors.** Mitigation: labelling, and structure never comes from the LLM.
- **Cost of Full Check.** Mitigation: Hosted Service boundary and self-hosting path (ADR-0003).

## 10. Open questions

- Which sandbox technology (e.g. microVM, gVisor, container isolation)?
- Which open-source license for the core?
- Exact Instant Check latency budget and Full Check trigger timing (save vs pause)?
- Runtime Trace: order of languages after v1.
- Depth settings for explanations: when, and how?
- Accounts and sharing: when to add them?

## 11. Milestones (proposed, not committed)

1. **Adapter contract and one vertical slice:** Python through Instant Check, Full Check, Pipeline View.
2. **Remaining v1 languages** through the same contract.
3. **Narration and Language Server integration**, then the R8 reconciliation.
4. **Hosted Service** with managed sandboxes.

# Verification checks for the milestone 2 slice

Written before the run. Requirement sources: `docs/PRD.md` §4, §6, §7 (R1, R3, R4, R5, R7 partly, R12), and the
adapter docstrings. Surfaces: HTTP API (`references/http.md`) and the browser page (`references/browser.md`).
No CLI surface exists for Peak; the CLI reference does not apply.

Availability: Python 3.14 + uv; Node v26 + the pinned `typescript` package; Google Chrome at
`/usr/bin/google-chrome-stable`; Playwright via `uv run --with playwright` (not in pyproject).

## HTTP

| id | check | expected |
| --- | --- | --- |
| H1 | GET /api/languages | 200, `{"languages": ["go", "python", "typescript"]}` (Go added in milestone 2) |
| H2 | POST python `x = 1\n` | 200, ok true, stages in order tokens, syntax_tree, diagnostics, semantic_info, intermediate_form |
| H3 | POST python `def f(:\n` | 200, ok false, one diagnostic stage `syntax`, line 1 |
| H4 | POST python `return 1\n` | 200, ok false, diagnostic stage `compile` |
| H5 | POST ts `const x: number = 1;\n` | 200, ok true, semantic_info includes x: number |
| H6 | POST ts `const x: number = "hi";\n` | 200, ok false, diagnostic stage `semantic`, message "not assignable" |
| H7 | POST ts `function f( {\n` | 200, only `syntax` diagnostics (no semantic) |
| H8 | POST language `cobol` | 400, detail.supported lists go, python and typescript |
| H9 | POST source of 100001 bytes | 413 |
| H10 | POST empty source, both languages | 200, ok true |
| H11 | POST malformed JSON | 422, body without traceback |
| H12 | POST without `language` field | 422 |
| H13 | Execution safety: python `import os; os.system("touch /tmp/peak-verify-pwned")` and ts `throw new Error("x")` | 200, the marker file is NOT created; ts ok true (emitted, not run) |
| H14 | TypeScript unavailable (node not on PATH) | 503, body error `toolchain_unavailable`, no traceback |
| H15 | Determinism: same request twice | identical bodies |
| H16 | Concurrency: 12 parallel mixed requests | each response matches its own input (no cross-talk) |
| H17 | Latency of a TS check | recorded, not pass/fail (budget informed by the 1s claim in ADR-0005) |

## Browser (http://127.0.0.1:<port>/)

| id | check | expected |
| --- | --- | --- |
| B1 | Page loads; Monaco editor mounts | `.monaco-editor` present; no console errors |
| B2 | Default python sample checks | status text "no problems"; five stage cards with labels |
| B3 | Tokens render as chips; clicking a chip selects its range in the editor | selection equals token range |
| B4 | Introduce a syntax error and pause | after ~1s, status "1 problem(s)"; a Diagnostics card lists it; Monaco marker exists |
| B5 | Switch language to typescript | Monaco model language is `typescript`; TS check runs |
| B6 | TS type error shows as semantic diagnostic and Semantic info table renders | table row for `x` with type number |
| B7 | Intermediate form shows emitted JavaScript as text for TS | `pre.emitted` contains `const x` |
| B8 | Typing burst (10 keystrokes fast) | exactly one /api/check request after the pause (debounce) |
| B9 | Failed request handling | a 503 or network failure shows "error" status, page not blank |
| B10 | 320px width reflow | no horizontal page overflow (scrollWidth <= clientWidth) |
| B11 | Console and failed requests during the whole flow | none, other than expected CDN noise, recorded verbatim |
| B12 | Keyboard path: Tab reaches the language select, Monaco is focusable | focus lands on the expected element |

## Not verified (listed in advance)

- Screen-reader announcements (no screen reader available; marked unverified).
- Slow-network behaviour (no throttling driver run).
- Full Check on save vs pause timing beyond the 800ms debounce.
- Cross-browser (Chrome only).

## Go slice (ADR-0008), written before the run

Script: `verification/go_checks.py <base-url>`. Same surfaces as above.

| id | check | expected |
| --- | --- | --- |
| G1 | GET /api/languages | includes "go" |
| G2 | POST go valid program with `package main`, `import "fmt"`, `fmt.Println` | 200, ok true, stages in order, intermediate_form `unavailable` with the Go narration |
| G3 | POST go `var s string = 1` inside main | ok false, one diagnostic stage `semantic`, line 3, message contains "cannot use" |
| G4 | POST go `func main( {` | ok false, only `syntax` diagnostics, semantic_info `unavailable` |
| G5 | Execution safety: go `init` and `main` both call `os.WriteFile("/tmp/peak-verify-go-pwned")` | 200, ok true, marker file NOT created |
| G6 | POST go snippet with no package clause, error on line 2 | diagnostic line 2 (learner line numbers kept) |
| G7 | Determinism: same Go request twice | identical bodies |
| G8 | Latency of a Go check | recorded, not pass/fail |
| G9 | Browser: choose go in the language select, then type a `var s string = 1` error and pause | Monaco model language `go`; status "1 problem(s)"; Diagnostics card lists "cannot use" |
| G10 | Browser: download button | a file named `snippet.go` with the editor text is downloaded |
| G11 | Browser: a valid Go program | status "no problems"; intermediate_form card says the form is not shown for Go |

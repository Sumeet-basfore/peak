# Verification report: milestone 2 slice at commit c584f1b

Checks were written first in `CHECKS.md`, then run with `http_checks.py` (HTTP) and `browser_checks.py`
(Chrome via Playwright). Raw output: `evidence-http.txt`, `evidence-browser.txt`. Screenshots: `screenshots/`.

Reproduce:
```sh
uv sync && (cd peak/adapters/ts_toolchain && npm install)
uv run uvicorn peak.server:app --port 8821 &
uv run python verification/http_checks.py http://127.0.0.1:8821
uv run --with playwright python verification/browser_checks.py http://127.0.0.1:8821
```

## Results

- HTTP: 15 PASS, 0 FAIL, 2 INFO (H14 not run over HTTP, H17 latency recorded).
- Browser: 9 PASS, 2 FAIL (B9, B10), and console and network noise recorded.

## Discrepancies

| # | Severity | Finding | Evidence |
|---|----------|---------|----------|
| D1 | Moderate | **A failed check shows nothing in the Pipeline View.** On a 503, the header reads "error 503" and the pane stays empty. The learner gets no reason and no next step. | B9 |
| D2 | Minor | **Python Intermediate Form is not reproducible.** `argrepr` includes the memory address (`<code object f at 0x7f…>`). Identical requests returned different bodies in 1 of 10 pairs. | H15 (failed once; 9/10 identical in a separate run) |
| D3 | Minor | **TypeScript's Intermediate Form narration says "bytecode".** The shared narration template is wrong for TypeScript, which shows emitted JavaScript. This is learner-facing text that is factually wrong. | Screenshot `B6-typescript-type-error.png` |
| D4 | Minor | **Diagnostic text repeats itself.** The compiler message appears, then the narration restates it verbatim. | B6 text, screenshot |
| D5 | Minor | **Not responsive at 320px.** Horizontal overflow is 353px. The PRD does not require small screens, so this is noted, not blocking. | B10, `screenshots/B10-320px.png` |
| D6 | Minor | **Favicon 404.** Requests for `/favicon.ico` return 404. | Console in `evidence-browser.txt` |
| D7 | Info | **One run timed out waiting for Monaco to mount** (30s). The run crashed before printing results. Two later full runs succeeded. Root cause not established; likely the CDN or the network. | Not reproduced in the final two runs |

## PRD requirements, against what was verified

| Req | Status | Basis |
|-----|--------|-------|
| R1 editor with highlighting for the languages | Partly verified | Monaco mounts; the language mode switches (B5). Highlighting not inspected pixel by pixel. |
| R2 Instant Check in the browser | **Not built** | No tree-sitter WASM. |
| R3 Full Check through a per-language adapter, normalized Stages | Verified for Python and TypeScript | H2–H7, H10, B2, B4–B7 |
| R4 sandbox with CPU, memory, time, and no-network limits | **Partly built, not complete** | Only the 100 KB size limit and the 20s TypeScript timeout exist. No memory, CPU, or network limits. No user code runs (H13). Required before public hosting (ADR-0004). |
| R5 Pipeline View beside the source, linked to ranges | Verified | B3, B4 |
| R6 optional Stages marked unavailable | Verified | H2 (`semantic_info` unavailable for Python) |
| R7 Language Server features | **Not built** | — |
| R8 Full Check error linked to the matching squiggle | Verified | B4 (marker exists), B6 |
| R9 Narration, labelled when from an LLM | Partly | Templates only (D3 is a wrong template). No LLM text. |
| R10 adapter contract supports project input later | Not verifiable from behavior | Design claim, not tested |
| R11 open-source core runs without the Hosted Service | Verified locally | Clone and run instructions were used. |
| R12 download a file; no server-side code kept | **Download not built.** No server-side storage exists (see H-series; the server keeps nothing). | — |

## Not tested

- H14 over HTTP: 503 mapping is covered only by a unit test that patches `shutil.which`.
- Screen-reader behaviour and slow-network behaviour: no driver available.
- Firefox and other browsers: Chrome only.
- Save-versus-pause timing beyond the 800 ms debounce.
- Resource limits (CPU, memory) under adversarial input: not implemented, so not tested.

## Harness changes made during the run (transparency)

1. H16: the first run's name extraction was wrong (it read the type, not the identifier). That was a bug in the
   check, not the product. Fixed, then re-run.
2. B8: the first run typed without focusing Monaco, and `time.sleep` blocked Playwright's event loop, so requests
   went unseen. Fixed, then re-run.
These two fixes changed the checks after their first run. The results above come from the fixed checks.

## Not fixed (per prosci-verify)

No product code was changed. D1–D7 belong to `prosci-fix`.

## After the fixes (D1 and D3)

Fixed: D1 (failed and unreachable checks now explain themselves in the Pipeline View) and D3 (TypeScript
intermediate-form narration describes emitted JavaScript). Verified against commit `d487bc6` with
`evidence-http-after-fix.txt` (15 PASS, 0 FAIL) and `evidence-browser-after-fix.txt` (13 PASS, 1 FAIL).
New checks: B13 (failure text in the pane), B14 (no "bytecode" for TypeScript), B15 (network failure).
Still open: D2 (non-deterministic Python bytecode), D4 (repeated diagnostic text), D5 (320px overflow),
D6 (favicon 404), D7 (intermittent Monaco load timeout, one run).

## After the sandbox (R4)

Added `peak/sandbox.py`: wall-clock timeout (process-group kill), CPU and address-space rlimits, a resident-memory
watchdog, network isolation via `unshare -rn`, a fresh temp dir, a minimal environment, and capped output. Python
and TypeScript now both run through it. Unit tests: `tests/test_sandbox.py` (35 passing in total).

Evidence: `evidence-http-sandbox.txt` (15 PASS, 1 FAIL: H15, the known D2 bytecode address; H14 now PASS by
running a second server with no node on PATH and getting a 503 with no traceback), and
`evidence-browser-sandbox.txt` (B10 fails as before, D5; the run stopped at the B9 page, the D7 Monaco
load timeout, the same intermittent failure seen before).

Still not verified: filesystem isolation (not implemented), a hosted-grade sandbox (open decision, ADR-0006), and
resource limits under adversarial input (only the unit tests exercise them).

D7 investigation: four fresh pages in a row loaded Monaco in 0.8 to 2.2 seconds. The failure appears only in the
long browser run, so the cause is still unestablished.

## Container backend (ADR-0007, PEAK_SANDBOX=docker)

Evidence: `evidence-http-docker.txt`: 14 PASS, 1 FAIL (H15, D2 again), 2 INFO (H14 needs a second server;
H17 shows 3.6 to 4.4 seconds per TypeScript check, up from about 1 second). No containers were left behind.
Container tests in `tests/test_container_sandbox.py` cover no network, a read-only root, uid 65534, the
cgroup memory cap, the timeout kill, and the non-execution of the source.
Not yet done: image digests pinned, gVisor, and a warm container pool to cut the 3 to 4 second overhead.

## Go slice (ADR-0008), after the D2, D4 and D6 fixes and the R12 download

Checks: `CHECKS.md` "Go slice" (G1–G11), run by `go_checks.py`. Also the existing suites, with H1 and H8 updated
to list Go (the language list changed, not the behaviour).

Evidence:
- `evidence-go-process.txt`: 10 PASS, 0 FAIL, 1 INFO (G8 latency about 0.8 to 1.8 s) on the process backend.
- `evidence-go-docker.txt`: the Go HTTP checks (G1–G8) pass under `PEAK_SANDBOX=docker`. The browser part of that run
  did not mount Monaco (D7, below), so G9–G11 were not observed there.
- `evidence-http-go.txt`: 15 PASS, 2 INFO on the process backend (the H1 and H8 expectations are updated to list Go).
- `evidence-browser-go.txt`: 13 PASS, 1 FAIL (B10, D5).
- Screenshots `G9-go-type-error.png` and `G11-go-valid.png`.

Defect found and fixed during this run: **the language select defaulted to Go** (the first option alphabetically),
so the Python sample was checked as Go on page load (B2 and B3 failed). Fixed by starting on Python
(commit "fix(web): start on Python ..."). Found by the browser suite, not by a unit test.

Harness changes (transparency; no product code): G9, G11 and B6 waited for a status that a previous check had
already set, so they could read an earlier result. Each now waits for its own result text. G11 also had a case
error ("not shown" vs "Not shown"). H1 and H8 expected the old two-language list.

Open after this run:
- D5 (320px overflow, 353px): still failing in B10, unchanged.
- D7 (Monaco load timeout): recurred. Three of about ten browser runs of the Go checks timed out at
  `wait_for_selector(".monaco-editor")` after 30 s. Not reproduced in 20+ isolated page loads (1.0–4.4 s) or in three
  instrumented runs. The failed run printed no request details, so the cause is still unknown. Treated as an open
  risk for the Hosted Service; the failure is visible in the scripts, not hidden by retries.
- Not verified for Go: Rust and C (not started), Go in the browser under the Docker backend (see above).

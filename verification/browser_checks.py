"""Browser verification for Peak (checks B1-B12 in CHECKS.md).

Usage: uv run --with playwright python verification/browser_checks.py http://127.0.0.1:8821
Uses the locally installed Chrome at /usr/bin/google-chrome-stable. Screenshots go to verification/screenshots/.
Prints one line per check: id, PASS/FAIL/INFO, evidence. Console and failed requests are printed at the end.
"""

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8821"
SHOTS = Path(__file__).parent / "screenshots"
SHOTS.mkdir(exist_ok=True)
CHROME = "/usr/bin/google-chrome-stable"
results = []
console, failed_requests, api_times = [], [], []


def record(cid, passed, evidence):
    label = "INFO" if passed is None else ("PASS" if passed else "FAIL")
    results.append((cid, label, evidence))
    print(f"{cid:4} {label:4} {evidence}")


def set_editor(page, text):
    page.evaluate("t => monaco.editor.getEditors()[0].setValue(t)", text)


def status(page):
    return page.locator("#status").text_content()


def wait_status(page, pattern, timeout=15000):
    page.wait_for_function(
        "re => new RegExp(re).test(document.getElementById('status').textContent)", arg=pattern, timeout=timeout
    )


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME, headless=True, args=["--no-sandbox"])
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.on("console", lambda m: console.append((m.type, m.text)) if m.type in ("error", "warning") else None)
    page.on("response", lambda r: failed_requests.append((r.url, f"HTTP {r.status}")) if r.status >= 400 else None)
    page.on("pageerror", lambda e: console.append(("pageerror", str(e))))
    page.on("requestfailed", lambda r: failed_requests.append((r.url, r.failure)))
    page.on("request", lambda r: api_times.append(time.time()) if "/api/check" in r.url else None)

    # B1
    page.goto(BASE)
    page.wait_for_selector(".monaco-editor", timeout=30000)
    record("B1", page.locator(".monaco-editor").count() >= 1, "Monaco editor mounted")

    # B2
    wait_status(page, "^(no problems|\\d+ problem)")
    labels = page.locator(".stage h3 span:first-child").all_text_contents()
    record("B2", status(page) == "no problems" and len(labels) == 5,
           f"status={status(page)!r} stage cards={labels}")
    page.screenshot(path=str(SHOTS / "B2-python-default.png"), full_page=True)

    # B3
    page.locator(".token").nth(1).click()
    sel = page.evaluate("() => { const s = monaco.editor.getEditors()[0].getSelection(); return [s.startLineNumber, s.startColumn, s.endLineNumber, s.endColumn]; }")
    record("B3", sel == [1, 5, 1, 10], f"clicked token 'greet' -> editor selection {sel} (expected [1, 5, 1, 10])")

    # B4
    set_editor(page, "x = (1\n")
    wait_status(page, "problem")
    markers = page.evaluate("() => monaco.editor.getModelMarkers({owner: 'peak'}).length")
    diag_text = page.locator(".stage", has_text="Diagnostics").text_content()
    record("B4", "problem" in status(page) and markers >= 1 and "line" in diag_text,
           f"status={status(page)!r} markers={markers} diagnostics card has line info={'line' in diag_text}")
    page.screenshot(path=str(SHOTS / "B4-python-syntax-error.png"), full_page=True)

    # B8 — typing burst, measure requests in a window after the burst
    # Harness fix (after the first run): focus Monaco by clicking its text area, not the hidden textarea.
    set_editor(page, "")
    page.click("#editor .view-lines")
    before = len(api_times)
    page.keyboard.type("abcdefghij", delay=30)
    typed = page.evaluate("monaco.editor.getEditors()[0].getValue()")
    # Harness fix (after the second run): time.sleep blocks Playwright's event loop, so requests went unseen.
    page.wait_for_timeout(2500)
    burst_calls = len(api_times) - before
    record("B8", burst_calls == 1 and typed == "abcdefghij",
           f"typed={typed!r}; checks triggered by a 10-key burst: {burst_calls} (debounce expects 1)")

    # B5 + B6 + B7
    page.select_option("#language", "typescript")
    lang_id = page.evaluate("() => monaco.editor.getEditors()[0].getModel().getLanguageId()")
    set_editor(page, 'const x: number = "hi";\n')
    # Harness fix (after the third run): wait for this source's own result; an earlier TypeScript result also says "problem".
    page.wait_for_function("() => document.querySelector('.diag') !== null && document.querySelector('.diag').textContent.includes('not assignable')", timeout=20000)
    wait_status(page, "problem")
    record("B5", lang_id == "typescript", f"Monaco language={lang_id}")
    page.screenshot(path=str(SHOTS / "B6-typescript-type-error.png"), full_page=True)
    semantic_row = page.locator("table td", has_text="number").first
    has_semantic = semantic_row.count() >= 1 and semantic_row.is_visible()
    diag = page.locator(".diag").first.text_content() if page.locator(".diag").count() else ""
    record("B6", has_semantic and "not assignable" in diag,
           f"semantic table visible={has_semantic}; first diagnostic={diag[:90]!r}")

    set_editor(page, "const x: number = 1;\n")
    wait_status(page, "no problems")
    emitted = page.locator("pre.emitted").text_content() if page.locator("pre.emitted").count() else ""
    record("B7", "const x" in emitted, f"emitted JavaScript shown: {emitted.strip()[:60]!r}")

    # B10 — 320px reflow on the same page
    page.set_viewport_size({"width": 320, "height": 800})
    page.wait_for_timeout(500)
    overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
    page.screenshot(path=str(SHOTS / "B10-320px.png"), full_page=True)
    record("B10", overflow <= 0, f"horizontal overflow at 320px = {overflow}px")
    page.set_viewport_size({"width": 1280, "height": 800})

    # B12 — keyboard path
    page.click("body", position={"x": 5, "y": 5})
    page.keyboard.press("Tab")
    focused = page.evaluate("() => document.activeElement && document.activeElement.id")
    record("B12", focused == "language", f"first Tab focuses #{focused!r}")

    # B9 — a failed check shows "error"
    fail_page = browser.new_page(viewport={"width": 1280, "height": 800})
    fail_page.route("**/api/check", lambda route: route.fulfill(status=503, content_type="application/json",
                                                              body='{"detail":{"error":"toolchain_unavailable"}}'))
    fail_page.goto(BASE)
    fail_page.wait_for_selector(".monaco-editor", timeout=30000)
    wait_status(fail_page, "^error")
    shown = fail_page.locator("#status").text_content()
    record("B9", shown == "error 503" and fail_page.locator("#pipeline").is_visible(),
           f"status on a 503 response = {shown!r}; page still usable={fail_page.locator('#editor').is_visible()}")
    # B13 — (added after the D1 fix) the failure is explained in the Pipeline View, not just the header.
    pipeline_text = fail_page.locator("#pipeline").text_content()
    record("B13", "Check failed" in pipeline_text and "not available on the server" in pipeline_text,
           f"pipeline pane on failure says: {pipeline_text[:110]!r}")
    fail_page.close()

    # B14 — (added after the D3 fix) TypeScript's intermediate-form narration does not say bytecode.
    set_editor(page, "const x: number = 1;\n")
    wait_status(page, "no problems")
    ir_narration = page.locator(".stage", has_text="Intermediate form").locator("p.narration").first.text_content()
    record("B14", "bytecode" not in ir_narration.lower() and "JavaScript" in ir_narration,
           f"TypeScript intermediate form narration: {ir_narration!r}")

    # B15 — (added after the D1 fix) a network failure is explained too.
    net_page = browser.new_page(viewport={"width": 1280, "height": 800})
    net_page.route("**/api/check", lambda route: route.abort())
    net_page.goto(BASE)
    net_page.wait_for_selector(".monaco-editor", timeout=30000)
    net_page.wait_for_function("() => document.getElementById('pipeline').textContent.includes('Check failed')", timeout=15000)
    record("B15", "could not be reached" in net_page.locator("#pipeline").text_content(),
           f"status={net_page.locator('#status').text_content()!r}")
    net_page.close()

    browser.close()

print("\nConsole errors/warnings during the flow:")
for kind, text in console:
    print(f"  [{kind}] {text[:200]}")
print("Failed requests:")
for url, reason in failed_requests:
    print(f"  {url} -> {reason}")
passed = [c for c, l, _ in results if l == "PASS"]
failed = [c for c, l, _ in results if l == "FAIL"]
print(f"\nSummary: {len(passed)} PASS, {len(failed)} FAIL {failed}")

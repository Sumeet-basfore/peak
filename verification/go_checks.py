"""Go slice verification (checks G1-G11 in CHECKS.md).

Usage: uv run --with playwright python verification/go_checks.py http://127.0.0.1:8831
Prints one line per check: id, PASS/FAIL/INFO, and the observed evidence.
"""

import sys
import time
from pathlib import Path

import httpx

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8831"
MARKER = "/tmp/peak-verify-go-pwned"
SHOTS = Path(__file__).parent / "screenshots"
CHROME = "/usr/bin/google-chrome-stable"
results: list[tuple[str, str, str]] = []

VALID = 'package main\nimport "fmt"\nfunc main() {\n\tfmt.Println("hi")\n}\n'
TYPE_ERROR = "package main\nfunc main() {\n\tvar s string = 1\n\t_ = s\n}\n"
SYNTAX_ERROR = "package main\nfunc main( {\n"
EXEC = (
    'package main\nimport "os"\n'
    f'func init() {{ os.WriteFile("{MARKER}", nil, 0644) }}\n'
    f'func main() {{ os.WriteFile("{MARKER}", nil, 0644) }}\n'
)
NO_PACKAGE = 'func main() {\n\tvar s string = 1\n\t_ = s\n}\n'


def record(check_id: str, passed: bool | None, evidence: str) -> None:
    label = "INFO" if passed is None else ("PASS" if passed else "FAIL")
    results.append((check_id, label, evidence))
    print(f"{check_id:4} {label:4} {evidence}")


def check(source: str):
    t0 = time.perf_counter()
    resp = httpx.post(f"{BASE}/api/check", json={"language": "go", "source": source}, timeout=90)
    return resp, time.perf_counter() - t0


def stage(body, stage_id):
    return next(s for s in body["stages"] if s["id"] == stage_id)


# G1
langs = httpx.get(f"{BASE}/api/languages", timeout=30).json()["languages"]
record("G1", "go" in langs, f"languages={langs}")

# G2
resp, _ = check(VALID)
body = resp.json()
order = [s["id"] for s in body["stages"]]
ir = stage(body, "intermediate_form")
record("G2", resp.status_code == 200 and body["ok"] and order == [
    "tokens", "syntax_tree", "diagnostics", "semantic_info", "intermediate_form"
] and ir["status"] == "unavailable" and "Go" in ir["narration"],
    f"status={resp.status_code} ok={body.get('ok')} order={order} ir={ir['status']}: {ir['narration'][:80]!r}")

# G3
resp, _ = check(TYPE_ERROR)
body = resp.json()
d = body["diagnostics"][0] if body.get("diagnostics") else {}
record("G3", resp.status_code == 200 and not body["ok"] and len(body["diagnostics"]) == 1
       and d.get("stage") == "semantic" and d.get("line") == 3 and "cannot use" in d.get("message", ""),
       f"status={resp.status_code} diagnostics={[(x['stage'], x['line'], x['message']) for x in body['diagnostics']]}")

# G4
resp, _ = check(SYNTAX_ERROR)
body = resp.json()
stages_of = {x["stage"] for x in body["diagnostics"]}
record("G4", resp.status_code == 200 and not body["ok"] and stages_of == {"syntax"}
       and stage(body, "semantic_info")["status"] == "unavailable",
       f"diagnostic stages={sorted(stages_of)} semantic_info={stage(body, 'semantic_info')['status']}")

# G5
Path(MARKER).unlink(missing_ok=True)
resp, _ = check(EXEC)
created = Path(MARKER).exists()
record("G5", resp.status_code == 200 and resp.json()["ok"] and not created,
       f"status={resp.status_code} ok={resp.json().get('ok')} marker_created={created}")

# G6
resp, _ = check(NO_PACKAGE)
lines = [x["line"] for x in resp.json()["diagnostics"]]
record("G6", lines == [2], f"diagnostic lines={lines}")

# G7 and G8
first, t1 = check(VALID)
second, t2 = check(VALID)
record("G7", first.text == second.text, "identical bodies for the same request" if first.text == second.text
       else "bodies differ")
record("G8", None, f"Go check seconds: first={t1:.2f} second={t2:.2f}")

# Browser checks G9-G11
from playwright.sync_api import sync_playwright  # noqa: E402


def wait_status(page, pattern, timeout=20000):
    page.wait_for_function(
        "re => new RegExp(re).test(document.getElementById('status').textContent)", arg=pattern, timeout=timeout
    )


def set_editor(page, text):
    page.evaluate("t => monaco.editor.getEditors()[0].setValue(t)", text)


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME, headless=True, args=["--no-sandbox"])
    page = browser.new_page(viewport={"width": 1280, "height": 800}, accept_downloads=True)
    page.goto(BASE)
    page.wait_for_selector(".monaco-editor", timeout=30000)
    page.select_option("#language", "go")
    page.wait_for_function("() => monaco.editor.getEditors()[0].getModel().getLanguageId() === 'go'", timeout=20000)
    set_editor(page, TYPE_ERROR)
    # Wait for the Go result itself: a status from an earlier check (the default Python sample) can match first.
    page.wait_for_function("() => document.getElementById('pipeline').textContent.includes('cannot use')", timeout=20000)
    diag_text = page.locator("#pipeline").text_content()
    model_lang = page.evaluate("() => monaco.editor.getEditors()[0].getModel().getLanguageId()")
    record("G9", model_lang == "go" and "cannot use" in diag_text,
           f"model language={model_lang} status={page.locator('#status').text_content()!r}")
    page.screenshot(path=str(SHOTS / "G9-go-type-error.png"), full_page=True)

    with page.expect_download() as dl:
        page.click("#download")
    download = dl.value
    saved = download.suggested_filename
    content = Path(download.path()).read_text()
    record("G10", saved == "snippet.go" and content == TYPE_ERROR,
           f"filename={saved!r} content_matches={content == TYPE_ERROR}")

    set_editor(page, VALID)
    # Wait for the valid program's result: the earlier type-error result also says "Not shown for Go".
    page.wait_for_function(
        "() => document.getElementById('status').textContent === 'no problems'"
        " && document.getElementById('pipeline').textContent.includes('No problems found.')",
        timeout=20000,
    )
    pipeline = page.locator("#pipeline").text_content()
    record("G11", "Not shown for Go" in pipeline, f"status={page.locator('#status').text_content()!r}")
    page.screenshot(path=str(SHOTS / "G11-go-valid.png"), full_page=True)
    browser.close()

passed = sum(1 for _, l, _ in results if l == "PASS")
failed = [c for c, l, _ in results if l == "FAIL"]
print(f"\nSummary: {passed} PASS, {len(failed)} FAIL {failed}, {sum(1 for _,l,_ in results if l=='INFO')} INFO")

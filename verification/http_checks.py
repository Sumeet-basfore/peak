"""HTTP verification for Peak (checks H1-H17 in CHECKS.md).

Usage: uv run python verification/http_checks.py http://127.0.0.1:8821
Prints one line per check: id, PASS/FAIL/INFO, and the observed evidence.
H14 needs the server started without node on PATH; it is skipped here and marked INFO.
"""

import concurrent.futures
import os
import re
import sys
import time

import httpx

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8821"
MARKER = "/tmp/peak-verify-pwned"
results: list[tuple[str, str, str]] = []


def record(check_id: str, passed: bool | None, evidence: str) -> None:
    label = "INFO" if passed is None else ("PASS" if passed else "FAIL")
    results.append((check_id, label, evidence))
    print(f"{check_id:4} {label:4} {evidence}")


def post(language, source=None, raw=None):
    if raw is not None:
        return httpx.post(f"{BASE}/api/check", content=raw, headers={"Content-Type": "application/json"}, timeout=60)
    body = {"language": language} if source is None else {"language": language, "source": source}
    return httpx.post(f"{BASE}/api/check", json=body, timeout=60)


def stage(body, stage_id):
    return next(s for s in body["stages"] if s["id"] == stage_id)


ORDER = ["tokens", "syntax_tree", "diagnostics", "semantic_info", "intermediate_form"]

# H1
r = httpx.get(f"{BASE}/api/languages", timeout=30)
record("H1", r.status_code == 200 and r.json() == {"languages": ["go", "python", "typescript"]}, f"{r.status_code} {r.text}")

# H2
r = post("python", "x = 1\n")
b = r.json()
record("H2", r.status_code == 200 and b["ok"] and [s["id"] for s in b["stages"]] == ORDER,
       f"{r.status_code} ok={b['ok']} stages={[s['status'] for s in b['stages']]}")

# H3
r = post("python", "def f(:\n")
b = r.json()
d = b["diagnostics"]
record("H3", r.status_code == 200 and not b["ok"] and d[0]["stage"] == "syntax" and d[0]["line"] == 1,
       f"{r.status_code} diagnostics={d}")

# H4
r = post("python", "return 1\n")
b = r.json()
record("H4", r.status_code == 200 and not b["ok"] and b["diagnostics"][0]["stage"] == "compile",
       f"{r.status_code} diagnostics={b['diagnostics']}")

# H5
r = post("typescript", "const x: number = 1;\n")
b = r.json()
types = {i["name"]: i["type"] for i in stage(b, "semantic_info")["data"]}
record("H5", r.status_code == 200 and b["ok"] and types.get("x") == "number",
       f"{r.status_code} ok={b['ok']} semantic={types}")

# H6
r = post("typescript", 'const x: number = "hi";\n')
b = r.json()
d = b["diagnostics"]
record("H6", r.status_code == 200 and not b["ok"] and d[0]["stage"] == "semantic" and "not assignable" in d[0]["message"],
       f"{r.status_code} diagnostics={d}")

# H7
r = post("typescript", "function f( {\n")
b = r.json()
stages_seen = {x["stage"] for x in b["diagnostics"]}
record("H7", r.status_code == 200 and stages_seen == {"syntax"}, f"{r.status_code} stages_seen={stages_seen} lines={[x['line'] for x in b['diagnostics']]}")

# H8
r = post("cobol", "")
record("H8", r.status_code == 400 and r.json()["detail"]["supported"] == ["go", "python", "typescript"], f"{r.status_code} {r.text}")

# H9
r = post("python", "a" * 100001)
record("H9", r.status_code == 413, f"{r.status_code} {r.text}")

# H10
r1, r2 = post("python", ""), post("typescript", "")
record("H10", r1.status_code == 200 and r1.json()["ok"] and r2.status_code == 200 and r2.json()["ok"],
       f"python={r1.status_code} typescript={r2.status_code} ok={r1.json()['ok']},{r2.json()['ok']}")

# H11
r = post(None, raw="{not json")
record("H11", r.status_code == 422 and "Traceback" not in r.text, f"{r.status_code} body={r.text[:120]}")

# H12
r = httpx.post(f"{BASE}/api/check", json={"source": "x = 1"}, timeout=30)
record("H12", r.status_code == 422, f"{r.status_code} {r.text[:120]}")

# H13 — execution safety
if os.path.exists(MARKER):
    os.remove(MARKER)
r1 = post("python", f'import os; os.system("touch {MARKER}")\n')
r2 = post("typescript", 'throw new Error("x");\n')
marker_created = os.path.exists(MARKER)
record("H13", r1.status_code == 200 and r2.status_code == 200 and r2.json()["ok"] and not marker_created,
       f"python={r1.status_code} ts={r2.status_code} ts_ok={r2.json()['ok']} marker_created={marker_created}")

# H14 — needs a second server started with no node on PATH; pass its base URL as the second argument.
if len(sys.argv) > 2:
    nonode = sys.argv[2].rstrip("/")
    r = httpx.post(f"{nonode}/api/check", json={"language": "typescript", "source": "const x = 1;"}, timeout=60)
    body = r.text
    record("H14", r.status_code == 503 and "toolchain_unavailable" in body and "Traceback" not in body,
           f"{r.status_code} {body[:160]}")
else:
    record("H14", None, "skipped: pass a second base URL for a server started without node on PATH")

# H15
src = "def f(a):\n    return a * 2\n"
a, b2 = post("python", src).json(), post("python", src).json()
record("H15", a == b2, f"identical={a == b2}")

# H16
cases = [("python", f"v{i} = {i}\n") if i % 2 == 0 else ("typescript", f"const v{i}: number = {i};\n") for i in range(12)]
with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
    outs = list(pool.map(lambda c: (c, post(c[0], c[1]).json()), cases))
mismatches = []
for (lang, src_i), body in outs:
    names = {s["name"] for s in stage(body, "semantic_info")["data"]} if lang == "typescript" else {s["id"] for s in body["stages"]}
    # Harness fix (after the first run): the name is the identifier after `const` or `=`'s left side, not the type.
    expected = re.search(r"(?:const |^)(v\d+)", src_i).group(1)
    if lang == "typescript" and expected not in names:
        mismatches.append((lang, src_i))
    if body["language"] != lang:
        mismatches.append((lang, src_i))
record("H16", not mismatches, f"12 parallel requests, mismatches={mismatches}")

# H17
timings = []
for _ in range(3):
    t0 = time.perf_counter()
    post("typescript", "const x: number = 1;\n")
    timings.append(round(time.perf_counter() - t0, 2))
record("H17", None, f"TypeScript check seconds (3 runs): {timings}")

passed = sum(1 for _, l, _ in results if l == "PASS")
failed = [c for c, l, _ in results if l == "FAIL"]
print(f"\nSummary: {passed} PASS, {len(failed)} FAIL {failed}, {sum(1 for _,l,_ in results if l=='INFO')} INFO")

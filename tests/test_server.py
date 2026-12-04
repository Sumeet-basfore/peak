from fastapi.testclient import TestClient

from peak.server import MAX_SOURCE_BYTES, app

client = TestClient(app)


def test_check_returns_stages_for_valid_python():
    resp = client.post("/api/check", json={"language": "python", "source": "x = 1\n"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["language"] == "python"
    assert body["ok"] is True
    assert [s["id"] for s in body["stages"]] == [
        "tokens",
        "syntax_tree",
        "diagnostics",
        "semantic_info",
        "intermediate_form",
    ]


def test_check_returns_diagnostics_for_syntax_error():
    resp = client.post("/api/check", json={"language": "python", "source": "def f(:\n"})
    body = resp.json()
    assert resp.status_code == 200
    assert body["ok"] is False
    assert body["diagnostics"][0]["line"] == 1


def test_unsupported_language_is_a_400_listing_supported_languages():
    resp = client.post("/api/check", json={"language": "cobol", "source": ""})
    assert resp.status_code == 400
    assert resp.json()["detail"]["supported"] == ["go", "python", "typescript"]


def test_oversized_source_is_rejected():
    resp = client.post("/api/check", json={"language": "python", "source": "a" * (MAX_SOURCE_BYTES + 1)})
    assert resp.status_code == 413


def test_languages_endpoint_lists_adapters():
    assert client.get("/api/languages").json() == {"languages": ["go", "python", "typescript"]}


def test_index_page_is_served():
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Peak" in resp.text

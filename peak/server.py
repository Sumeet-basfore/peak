"""HTTP server: the Full Check endpoint and the static editor page."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from peak.adapters import ADAPTERS
from peak.adapters.typescript import ToolchainError

MAX_SOURCE_BYTES = 100_000  # single-file v1: a snippet, not a project

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

app = FastAPI(title="Peak", version="0.1.0")


class CheckRequest(BaseModel):
    language: str = Field(..., examples=["python"])
    source: str


@app.post("/api/check")
def check(req: CheckRequest) -> dict:
    """Full Check: run the language's Toolchain Adapter and return its Stages."""
    adapter = ADAPTERS.get(req.language)
    if adapter is None:
        raise HTTPException(
            status_code=400,
            detail={"error": "unsupported_language", "supported": sorted(ADAPTERS)},
        )
    if len(req.source.encode("utf-8")) > MAX_SOURCE_BYTES:
        raise HTTPException(status_code=413, detail={"error": "source_too_large", "limit_bytes": MAX_SOURCE_BYTES})
    try:
        result = adapter(req.source)
    except ToolchainError as e:
        raise HTTPException(status_code=503, detail={"error": "toolchain_unavailable", "message": str(e)}) from e
    return result.to_dict()


@app.get("/api/languages")
def languages() -> dict:
    return {"languages": sorted(ADAPTERS)}


app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")

"""FastAPI app.

Mounts:
  GET  /search?q=...&limit=10   — JSON search endpoint
  GET  /healthz                 — readiness probe
  GET  /                        — vanilla HTML/JS demo UI
  GET  /docs                    — auto-generated OpenAPI docs
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .index import load_index
from .models import SearchResponse
from .search import search

UI_DIR = Path(__file__).resolve().parent.parent / "ui"

app = FastAPI(
    title="Fly Fairly Airport Search",
    description="Curated airport + metro search with multi-script, fuzzy, and region rollup.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

# Load the index once at startup. ~140 airports → ~5MB heap.
INDEX = load_index()


@app.get("/healthz")
def healthz() -> dict:
    return {
        "status": "ok",
        "airports": len(INDEX.airports),
        "metros": len(INDEX.metros),
    }


@app.get("/search", response_model=SearchResponse)
def search_endpoint(
    q: str = Query(..., description="Query string. Any script, any length."),
    limit: int = Query(10, ge=1, le=50),
) -> SearchResponse:
    return search(INDEX, q, limit=limit)


@app.get("/", include_in_schema=False)
def root() -> FileResponse:
    return FileResponse(UI_DIR / "index.html")

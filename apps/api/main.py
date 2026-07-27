"""Multiagent Video Studio — API principal."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from apps.api.routes import projects
from apps.api.state import ProjectStore

app = FastAPI(
    title="Multiagent Video Studio",
    description="Sistema multiagéntico de edición de video",
    version="0.1.0",
)

app.include_router(projects.router)

# Initialize project store storage on app startup
ProjectStore.setup(Path(os.getenv("MAVS_STORAGE_ROOT", "runtime")))


class HealthResponse(BaseModel):
    status: str
    version: str


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", version="0.1.0")


@app.get("/ready")
async def ready() -> dict[str, str]:
    return {"status": "ready"}


@app.get("/", response_class=HTMLResponse)
@app.get("/ui", response_class=HTMLResponse)
async def serve_ui() -> HTMLResponse:
    """Serve the minimal studio demonstration UI."""
    html_path = Path(__file__).resolve().parent.parent / "web" / "index.html"
    if html_path.exists():
        return HTMLResponse(content=html_path.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h1>UI Not Found</h1>", status_code=404)

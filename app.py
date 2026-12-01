"""FastAPI entrypoint. Vercel finds the FastAPI instance named `app` in app.py.

Run locally:   uvicorn app:app --reload        then open http://127.0.0.1:8000
On Vercel:     the files in public/ are served from the CDN; /api/* reaches this app.
"""
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from agent.graph import run_question
from agent.llm import MODEL, key_configured

app = FastAPI(title="Pfizer Assist")
ROOT = Path(__file__).resolve().parent


class Ask(BaseModel):
    question: str = Field(..., max_length=6000)


@app.get("/api/health")
def health():
    from agent.data import as_of
    return {"ok": True, "model": MODEL, "model_key_set": key_configured(), "as_of": as_of().isoformat()}


@app.get("/api/stats")
def stats():
    """Read-only headline numbers for the dashboard widgets."""
    from agent.rules import dashboard_stats
    return dashboard_stats()


@app.get("/api/stats/records")
def stats_records(key: str):
    """Records behind one widget, e.g. key=pending_no_invoice, batches:0-30, pending_cnf:CF-E01."""
    from agent.rules import dashboard_records
    out = dashboard_records(key)
    return out if out.get("found") else JSONResponse(out, status_code=404)


@app.post("/api/ask")
def ask(body: Ask):
    """Run one question through the Pfizer Assist graph."""
    try:
        return run_question(body.question)
    except ValueError as err:  # missing key or bad input
        return JSONResponse({"error": str(err)}, status_code=503)
    except Exception as err:  # never a bare 500 page
        return JSONResponse({"error": f"{type(err).__name__}: {err}"}, status_code=500)


@app.get("/")
def index():
    return FileResponse(ROOT / "public" / "index.html")


if not os.getenv("VERCEL"):
    from fastapi.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=ROOT / "public"), name="public")

import math
import os
import threading
import time
from pathlib import Path
from typing import Literal, Optional
from fastapi import FastAPI, Query, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel

import db
from verifier import verify_active_jobs
from main import load_config, run_monitoring_cycle

app = FastAPI(title="Job Radar Portal", version="1.0.0")

STATIC_DIR = Path(__file__).parent / "static"
PAGES = {"/": "overview", "/jobs": "jobs", "/applications": "applications",
         "/sources": "sources", "/tools": "tools"}


@app.middleware("http")
async def guard(request: Request, call_next):
    global request_count
    request_count += 1
    # Another website can send a plain POST to localhost, but cannot add this header
    if request.method not in ("GET", "HEAD") and request.headers.get("x-job-radar") != "1":
        return JSONResponse({"detail": "Missing X-Job-Radar header"}, status_code=403)
    response = await call_next(request)
    if not request.url.path.startswith(("/docs", "/redoc")):
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


# Blocks websites that point their own domain at this machine (DNS rebinding)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

request_count = 0
scan_in_progress = False
scan_error: Optional[str] = None


class StatusUpdateRequest(BaseModel):
    status: Literal["new", "applied", "interviewing", "archived", "expired"]


@app.on_event("startup")
def startup():
    db.init_db()


@app.get("/api/stats")
def get_stats():
    config = load_config()
    min_score = config.get("min_relevance_score", 45.0)
    return db.get_database_stats(min_score=min_score)


@app.get("/api/health")
def get_health():
    return {"problems": db.get_health_problems()}


@app.get("/api/companies")
def get_companies():
    return {"companies": db.get_companies()}


@app.get("/api/sources")
def get_sources():
    return {"sources": db.get_all_health()}


@app.get("/api/jobs")
def get_jobs(
    status: Optional[str] = Query("new"),
    company: Optional[str] = Query("all"),
    min_score: float = Query(45.0),
    sort_by: str = Query("score"),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=5, le=100)
):
    offset = (page - 1) * limit
    jobs, total_count = db.get_jobs_filtered(
        status=status,
        company=company,
        min_score=min_score,
        sort_by=sort_by,
        search=search,
        limit=limit,
        offset=offset
    )
    total_pages = max(1, math.ceil(total_count / limit))
    return {
        "jobs": jobs,
        "total": total_count,
        "page": page,
        "pages": total_pages,
        "limit": limit
    }


@app.post("/api/jobs/{dedupe_key:path}/status")
def update_status(dedupe_key: str, body: StatusUpdateRequest):
    success = db.update_job_status(dedupe_key, body.status)
    if not success:
        raise HTTPException(status_code=404, detail="Job not found")
    return {"status": "ok", "dedupe_key": dedupe_key, "new_status": body.status}


def _run_scan_thread():
    global scan_in_progress, scan_error
    try:
        config = load_config()
        run_monitoring_cycle(config, query="Java", location="India")
    except Exception as e:
        scan_error = type(e).__name__
        raise
    finally:
        scan_in_progress = False


@app.get("/api/scan")
def scan_status():
    return {"running": scan_in_progress, "error": scan_error}


@app.post("/api/scan")
def trigger_scan():
    global scan_in_progress, scan_error
    if scan_in_progress:
        return {"status": "busy", "message": "A scan is already in progress"}
    scan_in_progress, scan_error = True, None
    threading.Thread(target=_run_scan_thread, daemon=True).start()
    return {"status": "started", "message": "Background monitoring scan launched across all configured company portals"}


@app.post("/api/verify")
def trigger_verify():
    stats = verify_active_jobs(limit=100)
    return {"status": "ok", "stats": stats}


@app.post("/api/cleanup")
def trigger_cleanup(days: int = Query(90, ge=1)):
    deleted = db.cleanup_old_jobs(days=days)
    return {"status": "ok", "deleted_count": deleted}


def idle_watchdog(server, idle_minutes: int = 15, tick: float = 60):
    """Stop the server after idle_minutes without a request. An open page pings every minute."""
    seen, idle = -1, 0
    while idle < idle_minutes:
        time.sleep(tick)
        # Counting ticks, not clock time, so a sleeping PC does not count as idle
        idle = idle + 1 if request_count == seen and not scan_in_progress else 0
        seen = request_count
    server.should_exit = True


def _page(name: str):
    def serve():
        return FileResponse(STATIC_DIR / f"{name}.html")
    return serve


for _path, _name in PAGES.items():
    app.get(_path, include_in_schema=False)(_page(_name))

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

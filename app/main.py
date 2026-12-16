"""FastAPI entry point: mounts API routers and serves the PWA from /static."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config, db
from .routers import chat as chat_router
from .routers import jobs as jobs_router
from .routers import phase2 as phase2_router
from .routers import profile as profile_router
from .routers import share as share_router
from .routers import tracker as tracker_router

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
STATIC = config.ROOT / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    from . import ingest
    ingest.reembed_if_needed()  # embedding backend may have changed since last run
    yield


app = FastAPI(title="JobPilot", version="1.0", lifespan=lifespan)
app.include_router(profile_router.router)
app.include_router(jobs_router.router)
app.include_router(share_router.router)
app.include_router(chat_router.router)
app.include_router(tracker_router.router)
app.include_router(phase2_router.router)


@app.get("/api/health")
def health():
    return {"ok": True}


# PWA files must be served from the root scope
@app.get("/sw.js", include_in_schema=False)
def sw():
    return FileResponse(STATIC / "sw.js", media_type="application/javascript")


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/share-target", include_in_schema=False)
def share_target(title: str = "", text: str = "", url: str = ""):
    """Android share-sheet target (manifest share_target). Hands the text to the Home chat."""
    from urllib.parse import quote
    from fastapi.responses import RedirectResponse
    payload = "\n".join(x for x in (title, text, url) if x)
    return RedirectResponse("/?share=" + quote(payload), status_code=303)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")

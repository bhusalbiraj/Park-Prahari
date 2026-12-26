"""Park Prahari FastAPI entrypoint.

Run with:
    uvicorn backend.main:app --reload
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.db import PROJECT_ROOT, get_connection, init_db
from backend.routes import owners, parking, reports, telegram, video, violations, zones
from backend.services.telegram_bot import bot_worker
from data.seed import seed_database
from detection.model_preloader import start_background_preload

UPLOADS_DIR = PROJECT_ROOT / "uploads"
SAVED_FRAMES_DIR = PROJECT_ROOT / "data" / "saved_frames"
FRONTEND_DIR = PROJECT_ROOT / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure tables exist and seed initial rows on first boot
    db_path = init_db()
    conn = get_connection(db_path)
    try:
        zone_count = conn.execute("SELECT COUNT(*) FROM zones").fetchone()[0]
    finally:
        conn.close()
    if zone_count == 0:
        seed_database(reset=False)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    # Start Telegram bot poller only when TELEGRAM_BOT_TOKEN is configured
    bot_worker.start()
    # Warm up YOLO + ONNX plate detector + EasyOCR in the background
    start_background_preload()
    yield
    bot_worker.stop()


app = FastAPI(
    title="Park Prahari API",
    description=(
        "API for parking detection, warn-first alerts, "
        "legal parking guidance, officer review, and hotspot planning."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

# Allow local frontend access across ports
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_simple():
    return {"status": "ok"}


@app.get("/api/health")
def health():
    return {"status": "ok", "app": "Park Prahari", "mock_data": True}


app.include_router(zones.router)
app.include_router(owners.router)
app.include_router(parking.router)
app.include_router(violations.router)
app.include_router(video.router)
app.include_router(reports.router)
app.include_router(telegram.router)

# Serve saved violation snapshots and the plain HTML/CSS/JS frontend
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")

SAVED_FRAMES_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/saved_frames", StaticFiles(directory=str(SAVED_FRAMES_DIR)), name="saved_frames")

if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")

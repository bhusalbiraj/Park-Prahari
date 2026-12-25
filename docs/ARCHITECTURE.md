# Architecture

## Overview

```text
Video / Camera (OpenCV)
        |
        v
YOLO Vehicle Detection (yolov8n.pt)
        |
        v
Zone Check (point-in-polygon; full frame by default in Check a Video)
        |
        v
Plate Reading (ONNX plate detector / contour fallback + preprocessing + EasyOCR)
        |
        v
FastAPI Backend + SQLite
   - Looks up owner & prior approved count
   - Finds nearest free parking spots (Haversine distance)
   - Builds Nepali + English warning (5-minute move deadline)
   - Sends Telegram message if configured, else saves SMS preview
   - Auto-cancels if vehicle leaves within the warning window
   - Escalates to officer dashboard with photo proof
        |
        v
Static HTML/CSS/JS Frontend (served by FastAPI)
   - index.html        Landing page & destination parking finder
   - parking.html      Searchable parking map and list
   - check-video.html  7-step video check flow
   - officer.html      Officer review dashboard
   - heatmap.html      Leaflet + leaflet.heat hotspot map
   - report.html       Weekly summary report
   - telegram.html     Telegram linking & QR codes
```

## Folders

- `backend/` — FastAPI app, SQLite helpers, route modules, and services
- `detection/` — OpenCV, YOLO, zone checks, plate detection, OCR, and video pipeline
- `frontend/` — Static HTML/CSS/JS pages served by FastAPI
- `data/` — Seed script, zone config, and sample plate images
- `docs/` — Architecture, API, and optional plate training docs
- `tests/` — Unit tests for plate normalization, matching, and voting
- `uploads/` — Saved snapshots and uploaded clips (ignored by git)

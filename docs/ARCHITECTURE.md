# Architecture

Park Prahari keeps things deliberately simple so one student can run, debug, and explain every moving part during a hackathon demo.

## High-Level Flow

```text
Camera / Demo Video (OpenCV)
        |
        v
YOLO Vehicle Detection (pretrained yolov8n.pt)
        |
        v
Zone Check (polygon point-in-polygon + zone type)
   - no_parking: warn countdown (default 10s)
   - footpath: warn countdown (default 10s)
   - ambulance_lane: 0s grace period -> instant alert
        |
        v
Plate Reading (EasyOCR on vehicle crop, manual fallback)
        |
        v
FastAPI Backend + SQLite (mock DB)
   - Looks up mock owner & repeat offender count
   - Finds nearest FREE legal parking spot (Haversine distance)
   - Builds Nepali + English warning + SMS preview
   - Sends Telegram Bot message if chat_id + token configured
   - Auto-cancels if vehicle leaves before timer ends
   - Escalates to officer dashboard with photo proof
        |
        v
Plain HTML/CSS/JS Frontend (served by FastAPI)
   - index.html    (landing page + quick links + demo trigger)
   - officer.html  (pending queue, approve/reject, parking panel)
   - heatmap.html  (Leaflet + leaflet.heat hotspot map)
   - report.html   (weekly municipality summary)
```

## Folders

- `backend/` — FastAPI app, SQLite helpers, route modules, and service helpers (parking distance, warnings, Telegram)
- `detection/` — OpenCV + YOLO + zone polygon + EasyOCR scripts and CLI runner
- `frontend/` — Static HTML/CSS/JS pages served directly by FastAPI (no build step)
- `data/` — Seed script, zone config JSON, local SQLite DB (ignored), and demo videos (ignored)
- `uploads/` — Saved violation snapshot images (ignored by git)
- `docs/` — Architecture and API documentation

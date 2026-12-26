# Architecture

Park Prahari is organized into a small FastAPI backend, a Python detection pipeline, and a static HTML/CSS/JS frontend.

## Flow

```text
Camera / Uploaded Video (OpenCV)
        |
        v
YOLO Vehicle Detection (yolov8n.pt)
        |
        v
Zone Check (full frame on Check a Video; polygon zones in CLI)
        |
        v
Plate Reading (ONNX plate detector / contour / manual + EasyOCR)
        |
        v
FastAPI Backend + SQLite
   - Looks up owner and repeat offender count
   - Finds nearest free legal parking spots (Haversine distance)
   - Builds Nepali + English warning and SMS preview
   - Sends Telegram Bot message if configured and linked
   - Escalates to officer dashboard with photo proof
        |
        v
HTML/CSS/JS Frontend (served by FastAPI)
   - index.html        destination parking finder
   - parking.html      parking directory and map
   - check-video.html  upload and step-by-step video check
   - officer.html      review queue, approve/reject, parking status
   - heatmap.html      hotspot map
   - report.html       7-day summary report
   - telegram.html     bot status and QR linking
```

## Folders

- `backend/` — FastAPI app, SQLite schema, API routes, parking/notification/Telegram services
- `detection/` — YOLO, plate localization, preprocessing, OCR, voting, and video pipeline
- `frontend/` — Static HTML/CSS/JS pages and local vendor libraries served by FastAPI
- `data/` — Seed script, config files, and local SQLite database (gitignored)
- `uploads/` — Saved snapshots and uploaded clips (gitignored)
- `docs/` — Architecture, API, and training documentation

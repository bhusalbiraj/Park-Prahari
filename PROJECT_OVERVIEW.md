# Park Prahari — Project Overview & Pitch Guide

> **Note:** Every claim in this document is based directly on the current codebase in `Park-Prahari/`. Whenever a design reason is deduced rather than stated in code/docs, it is marked **(inference)**. Whenever a feature does not exist in the code, it is marked **not implemented**. No secret values from `.env` are included.

---

## 1. Summary

**What it does:**  
Park Prahari is a web-based e-governance prototype for **Kathmandu Valley** that helps drivers find nearby legal parking, detects vehicles parked in no-parking zones or on footpaths from video footage, reads their Nepali or English number plates, warns the vehicle owner politely first (in Nepali and English), and escalates unresolved cases to a traffic officer dashboard. Approved violations feed a hotspot heatmap and a weekly planning report with both **AD** (Gregorian) and **BS** (Bikram Sambat) dates. (`README.md`, `backend/main.py`, `backend/services/nepal.py`)

**What problem it solves:**  
Illegal curbside and footpath parking congests narrow Kathmandu roads (New Road, Thamel, Putalisadak, Ason, Baneshwor, Lagankhel), while drivers often lack quick information on the nearest open legal parking lot. Traditional enforcement jumps straight to ticketing or clamping without warning the driver first or generating structured hotspot data for city planners. (`README.md`, `data/seed.py`)

**Who uses it:**
1. **Drivers / Citizens** — find nearby free legal parking spots (`index.html`, `parking.html`), link their phone to receive warnings via Telegram (`telegram.html`).
2. **Traffic Officers / Operators** — upload video clips to scan for parked vehicles (`check-video.html`), review pending cases, approve/reject violations, check repeat offenders, and toggle parking lot free/full status (`officer.html`).
3. **City Planners / Municipality Officials** — view violation density heatmaps (`heatmap.html`) and print 7-day summary reports (`report.html`).

**Main features:**
- Destination parking finder on the home page with Kathmandu landmarks, current location, and map-tap support (`frontend/index.html`, `frontend/js/home-finder.js`, `frontend/js/kathmandu-places.js`).
- Searchable parking directory and map with area filter, free/full toggle, and OpenStreetMap directions (`frontend/parking.html`, `frontend/js/parking-page.js`).
- **Check a Video** 7-step flow: upload video → detect/track vehicles → locate & read plate (with manual plate-box drawing fallback) → fuzzy-match owner → preview bilingual warning (5-minute/configurable move deadline) → suggest nearest free parking → confirm violation (`frontend/check-video.html`, `detection/video_pipeline.py`, `backend/routes/video.py`).
- **Officer Dashboard** to review pending violations, approve/reject/cancel, view repeat history, toggle parking spots, and simulate test violations (`frontend/officer.html`, `frontend/js/officer.js`, `frontend/js/simulate.js`).
- **Hotspot Heatmap** using weighted violation points (`frontend/heatmap.html`, `frontend/js/heatmap.js`).
- **Weekly Summary Report** with AD and BS dates and repeat offenders (`frontend/report.html`, `frontend/js/report.js`).
- **Telegram Bot integration** for bilingual warnings with QR code linking, falling back to stored SMS preview cards when Telegram is not configured (`backend/services/telegram_bot.py`, `backend/services/notifications.py`, `frontend/telegram.html`).
- **English / Nepali language switcher** across the UI (`frontend/js/i18n.js`).

### 30-Second Spoken Explanation
> "Park Prahari is a warn-first smart parking platform built for Kathmandu. First, it helps drivers avoid tickets by guiding them to the nearest open legal parking lot using an interactive map. Second, when a vehicle parks illegally on a footpath or no-parking zone, our AI video pipeline detects the vehicle, reads its Nepali or English number plate, and sends a polite bilingual warning—in Nepali and English—giving the driver a chance to move and listing the five closest legal parking spots. If they don't move, the case goes to an officer dashboard with photo proof, and approved cases power a hotspot heatmap and weekly planning report for the municipality."

---

## 2. Tech Stack

*Technical terms are explained briefly on first use.*

| Layer | Technology | What It Is | Where Used | Why It Suits This Project | One Alternative |
|---|---|---|---|---|---|
| **Frontend** | HTML5, CSS3, Vanilla JavaScript | Plain browser markup, styling, and scripts with no build step | `frontend/*.html`, `frontend/css/styles.css`, `frontend/js/*.js` | Zero bundler/compile step, fast to edit and demo **(inference)** | React + Vite |
| **Mapping UI** | Leaflet + `leaflet.heat` + OpenStreetMap tiles | **Leaflet** is an open-source interactive map library; **leaflet.heat** renders heatmaps; **OpenStreetMap** provides free map tiles | `frontend/vendor/leaflet.js`, `frontend/vendor/leaflet-heat.js`, `frontend/js/map-utils.js`, `frontend/js/heatmap.js` | Free, local vendor files work offline except map tiles, no API key needed **(inference)** | Mapbox GL JS |
| **QR Codes** | `qrcode.min.js` | Client-side JavaScript QR code generator | `frontend/vendor/qrcode.min.js`, `frontend/js/telegram.js` | Lets drivers scan a link directly from the screen to open the Telegram bot | `api.qrserver.com` |
| **Backend** | Python + FastAPI + Uvicorn | **FastAPI** is a modern Python web **API** (Application Programming Interface — a way for programs to talk over HTTP) framework; **Uvicorn** is the **ASGI** (asynchronous server gateway interface) web server that runs it | `backend/main.py`, `backend/routes/*.py`, `requirements.txt` | Fast to write, automatic interactive docs at `/docs`, native **Pydantic** (data validation library) support, integrates cleanly with Python AI libraries **(inference)** | Django REST Framework or Flask |
| **Database** | SQLite | A lightweight, file-based **relational database** (data stored in tables linked by IDs) stored in `data/park_prahari.db` | `backend/db.py`, `data/seed.py`, all `backend/routes/*.py` | Zero setup or external server required—ideal for a local demo prototype **(inference)** | PostgreSQL |
| **AI: Vehicle Detection** | Ultralytics YOLO (`yolov8n.pt`) + ByteTrack | **YOLO** ("You Only Look Once") is a deep-learning object detector; **ByteTrack** tracks objects across video frames with persistent IDs | `detection/vehicle_detector.py`, `yolov8n.pt` | Lightweight "nano" model runs on CPU and detects cars, motorcycles/scooters, buses, and trucks | RT-DETR or YOLOv11n |
| **Computer Vision** | OpenCV (`opencv-python`), NumPy, Pillow | Libraries for reading video frames, cropping, resizing, deskewing, thresholding, and drawing boxes | `detection/video_pipeline.py`, `detection/plate_preprocess.py`, `detection/plate_locator.py` | Industry-standard tools for video & image preprocessing before OCR | scikit-image |
| **AI: Plate Detection** | `open-image-models` (**ONNX**) | **ONNX** (Open Neural Network Exchange) is a portable model runtime; here it runs `yolo-v9-t-384-license-plate-end2end` on CPU | `detection/plate_detector.py`, `requirements.txt` | Ready-made plate locator that works without needing to train custom weights first | Custom-trained `detection/models/plate.pt` |
| **AI: OCR** | EasyOCR (`en` and `ne`/`hi`) + legacy Nepali CNN wrapper | **OCR** (Optical Character Recognition) converts text inside images into machine-readable strings | `detection/plate_ocr_engine.py`, `detection/plate_ocr.py`, `detection/nepali_plate_ocr.py` | Supports both English and Devanagari (`ne`/`hi`) scripts out of the box | PaddleOCR or a Vision-Language Model (e.g., Gemini Flash / Qwen2.5-VL) |
| **Fuzzy Matching** | `rapidfuzz` (with `difflib` fallback) | Measures **edit distance** (how many character edits turn one string into another) to match slightly misread plates | `backend/services/plate_match.py` | Handles 1-character OCR errors like `O` vs `0` or `I` vs `1` | `thefuzz` or PostgreSQL `pg_trgm` |
| **External API** | Telegram Bot API (via `requests`) | Plain HTTP calls to `api.telegram.org` to send messages and poll `/start` updates | `backend/services/notifications.py`, `backend/services/telegram_bot.py` | Free, instant real-phone notifications without needing paid Nepali SMS gateways **(inference)** | Sparrow SMS / Twilio |
| **Config** | `python-dotenv` + `.env` | Loads **environment variables** (external settings kept out of source code) from a local `.env` file | `backend/db.py`, `backend/services/notifications.py`, `.env.example` | Keeps tokens and configurable thresholds (fine amount, timers, DB path) out of code | Pydantic `BaseSettings` |
| **Hardware** | Standard CPU laptop/PC | Runs YOLO, ONNX Runtime (`CPUExecutionProvider`), and EasyOCR with `gpu=False` | `detection/plate_detector.py`, `detection/plate_ocr_engine.py` | Works on any student/demo laptop without requiring an NVIDIA GPU **(inference)** | NVIDIA GPU / Jetson Orin |
| **Hosting** | **Not implemented** (local only) | Runs locally via `uvicorn backend.main:app --reload` on `http://127.0.0.1:8000` | `README.md`, `.env.example` | No `Dockerfile`, `render.yaml`, `Procfile`, or cloud deployment config exists in the repo | Docker + Render / Fly.io / Railway / AWS EC2 |

---

## 3. Architecture

### System Connection Diagram

```mermaid
flowchart TB
    subgraph Client["Browser (Frontend — Static HTML/CSS/JS)"]
        Home["index.html & parking.html<br/>(Driver Parking Finder)"]
        VideoUI["check-video.html<br/>(7-Step Video Check)"]
        OfficerUI["officer.html<br/>(Officer Review Dashboard)"]
        MapUI["heatmap.html & report.html<br/>(Analytics & Weekly Report)"]
        TG_UI["telegram.html<br/>(QR Linking & Test Alerts)"]
    end

    subgraph Server["FastAPI Backend (backend/main.py — Port 8000)"]
        Routes["Route Modules<br/>(owners, parking, zones,<br/>violations, video, reports, telegram)"]
        Services["Services<br/>(nepal.py, plate_match.py,<br/>parking.py, notifications.py)"]
        Bot["TelegramBotWorker<br/>(Background Daemon Thread)"]
        Preloader["Model Preloader & Cache<br/>(Background Daemon Thread)"]
    end

    subgraph AI["Detection & OCR Pipeline (detection/)"]
        YOLO["VehicleDetector<br/>(YOLOv8n + ByteTrack)"]
        ZoneChk["Zone Check<br/>(point-in-polygon)"]
        PlateLoc["Plate Locator<br/>(plate.pt → ONNX → contour → manual)"]
        Preproc["Plate Preprocessing<br/>(upscale, deskew, 4 variants)"]
        OCR["OCR Engine<br/>(EasyOCR en/ne + Nepali CNN*)"]
        Voter["PlateVoter<br/>(Multi-frame weighted vote)"]
    end

    subgraph Storage["Local Storage"]
        DB[("SQLite Database<br/>data/park_prahari.db")]
        Uploads["Snapshots & Videos<br/>uploads/"]
        JSON["Config & Presets<br/>data/*.json"]
    end

    subgraph External["External Services"]
        TG_API["Telegram Bot API<br/>api.telegram.org"]
        OSM["OpenStreetMap Tiles"]
    end

    Client <-->|"HTTP / JSON & Multipart"| Routes
    Home --> OSM
    MapUI --> OSM
    Routes --> Services
    Routes --> DB
    Routes --> Uploads
    Routes --> JSON
    Routes -->|"Background Thread"| YOLO
    YOLO --> ZoneChk --> PlateLoc --> Preproc --> OCR --> Voter
    Preloader -.->|"Warms up"| YOLO
    Preloader -.->|"Warms up"| PlateLoc
    Preloader -.->|"Warms up"| OCR
    Services -->|"sendMessage"| TG_API
    Bot <-->|"getUpdates polling"| TG_API
    Bot --> DB
```

*\*Note: `nepali_plate_ocr.py` is wired in, but its model weight files are missing from `model_files/pytorch_YOLOv4/` (see Section 9).*

### Step-by-Step Explanation

1. **Server Startup (`backend/main.py`):** When FastAPI boots, its **lifespan** (startup/shutdown hook) initializes the SQLite schema, seeds sample Kathmandu data if `zones` is empty, creates `uploads/`, starts the background **Telegram polling thread** (only if `TELEGRAM_BOT_TOKEN` is set), and starts a background **model preloader thread** to warm up YOLO, the ONNX plate detector, and EasyOCR.
2. **Static Serving:** FastAPI serves both the **REST API** (`/api/*`) and the static frontend files (`/` → `frontend/`, `/uploads` → `uploads/`), so the entire app runs on one port (`8000`) with zero CORS issues during local demos.
3. **The Central Glue (`backend/services/nepal.py`):** Every subsystem—OCR scoring, multi-frame voting, DB `owners.plate_key`, fuzzy matching, and Telegram chat linking—passes plates through `normalise_plate()`. That converts Devanagari digits/words (`बा १ प २३४५`), English embossed plates (`Ba 1 Pa 2345`), and OCR-noisy reads (`8A I P4 Z34S`) into one canonical key (e.g., `BA1PA2345`).
4. **AI Pipeline Isolation (`detection/`):** The heavy computer vision logic lives separately from HTTP routing. `backend/routes/video.py` runs `analyze_video_pipeline()` inside a **background thread** so the browser can poll `/api/video/analyze-status/{analysis_id}` for real progress and cancel mid-scan.
5. **External Notifications:** Warnings are always saved as bilingual text inside SQLite (`sms_preview`, `sms_preview_ne`, `sms_preview_en`). If `TELEGRAM_BOT_TOKEN` is configured and the owner has a saved `telegram_chat_id`, the same text is also sent via HTTP POST to Telegram.

---

## 4. Folder Structure

```text
Park-Prahari/
├── backend/                     # FastAPI web server, database helper, API routes & business logic
│   ├── main.py                  # App entrypoint, lifespan startup, CORS, routers, static mounts
│   ├── db.py                    # SQLite connection, schema SQL, lightweight column migrations
│   ├── routes/                  # HTTP endpoint modules
│   │   ├── owners.py            # Owner list, exact lookup, fuzzy match, Telegram chat_id update
│   │   ├── parking.py           # Parking spot list, areas, nearest-free Haversine lookup, toggle
│   │   ├── reports.py           # Public config, dashboard stats, heatmap data, weekly report
│   │   ├── telegram.py          # Telegram bot status, owner deep links, send test message
│   │   ├── video.py             # Video upload, background analysis, manual box OCR, confirm violation
│   │   ├── violations.py        # Full violation lifecycle (create, simulate, escalate, approve, reject, cancel, photo)
│   │   └── zones.py             # Enforcement zones list, get, update warn_seconds/active
│   └── services/                # Shared domain logic
│       ├── nepal.py             # Plate normalization, Devanagari<->Latin table, AD->BS date converter, default fine
│       ├── notifications.py     # Bilingual warning builder & Telegram sendMessage/getUpdates calls
│       ├── parking.py           # Haversine distance, walk-time estimate, repeat offender counter
│       ├── plate_match.py       # RapidFuzz (or difflib) fuzzy plate matching with 90/70 thresholds
│       └── telegram_bot.py      # Background polling worker handling /start <PLATE> linking
│
├── detection/                   # Computer vision, tracking, plate localization, preprocessing & OCR
│   ├── models/                  # Drop-in folder for optional custom plate.pt (currently only .gitkeep)
│   ├── debug_utils.py           # Saves intermediate crop/variant images when DEBUG_PLATES=1
│   ├── detector.py              # Small compatibility wrapper/re-export
│   ├── evaluate.py              # CLI accuracy evaluator on labeled plate images
│   ├── generate_test_plates.py  # Generates synthetic Nepali plate test images
│   ├── model_preloader.py       # Thread-safe singleton cache & background warmup for YOLO/ONNX/EasyOCR
│   ├── nepali_plate_ocr.py      # Legacy Darknet YOLOv4 char segmenter + LeNet CNN (weights currently missing)
│   ├── plate_detector.py        # ONNX plate detector wrapper (open-image-models, CPU-only)
│   ├── plate_locator.py         # Priority locator: custom plate.pt -> ONNX -> text_region -> contour -> manual
│   ├── plate_ocr.py             # Orchestrates preprocess -> EasyOCR -> Nepali CNN -> candidate scoring
│   ├── plate_ocr_engine.py      # Dual EasyOCR readers ('en' with allowlist + 'ne'/'hi'), 2-line bike plate splitter
│   ├── plate_preprocess.py      # Padding, upscale, Hough/perspective deskew, 4 grayscale/threshold variants
│   ├── plate_voter.py           # Quality- & confidence-weighted multi-frame vote + char consensus
│   ├── run_camera.py            # Standalone live camera/RTSP runner (CLI)
│   ├── train_plate.py           # Optional YOLOv8n training helper (requires --confirm-train)
│   ├── vehicle_detector.py      # Ultralytics YOLOv8n + ByteTrack wrapper (car, motorcycle, bus, truck)
│   ├── video_pipeline.py        # Main frame-sampling video analysis orchestrator
│   └── zones.py                 # Normalized polygon Zone class, point-in-polygon check, JSON loader
│
├── frontend/                    # Plain HTML/CSS/JS user interface (no build step)
│   ├── index.html               # Home page & destination parking finder
│   ├── parking.html             # Searchable parking directory & map
│   ├── check-video.html         # 7-step video check & plate confirmation flow
│   ├── officer.html             # Officer review dashboard & parking toggle
│   ├── heatmap.html             # Violation hotspot heatmap
│   ├── report.html              # Printable 7-day summary report (AD & BS dates)
│   ├── telegram.html            # Telegram QR linking & test message page
│   ├── css/styles.css           # Shared stylesheet
│   ├── js/                      # Page scripts & shared helpers (common.js, i18n.js, map-utils.js, etc.)
│   └── vendor/                  # Local copies of Leaflet, leaflet-heat, qrcode.min.js & icons
│
├── data/                        # Runtime DB, seed script, sample media & JSON config
│   ├── seed.py                  # Seeds 13 owners, 35 parking spots, 6 zones, and sample violations
│   ├── park_prahari.db          # SQLite database file (created/updated at runtime)
│   ├── zones_config.json        # Default normalized zone polygons (Z1, Z2)
│   ├── saved_zones.json         # User-saved zone presets
│   ├── saved_results.json       # Optional demo shortcut results (active only when SAVED_RESULTS=1)
│   ├── plate_samples/           # Sample plate images for evaluation
│   ├── synthetic_plates/        # Generated synthetic plate images
│   └── videos/                  # Optional sample videos for /check-video.html
│
├── docs/                        # Existing project docs
│   ├── API.md                   # API endpoint summary
│   ├── ARCHITECTURE.md          # Short architecture overview
│   └── TRAIN_PLATE_MODEL.md     # Optional custom plate detector training guide
│
├── model_files/                 # Vendored/legacy Django + YOLOv4 Nepali ANPR project (ANNPR)
│   ├── annpr/, frontend/, static/
│   └── pytorch_YOLOv4/          # Darknet->PyTorch code referenced by nepali_plate_ocr.py (weights missing)
│
├── tests/
│   └── test_plates.py           # Unit tests for plate normalization, fuzzy match, voting, preprocessing
│
├── uploads/                     # Runtime uploaded videos, frame previews, plate crops & evidence JPEGs
├── debug/                       # Runtime OCR debug dumps (when DEBUG_PLATES=1)
├── yolov8n.pt                   # Pretrained YOLOv8 nano vehicle detection weights
├── requirements.txt             # Python dependencies
├── .env.example                 # Template listing environment variable names (no secrets)
└── README.md                    # Quickstart guide
```

### Environment Variables (names only — no values printed)
From `.env.example` and code references:
- `TELEGRAM_BOT_TOKEN` — Telegram BotFather token for live alerts (optional; falls back to SMS preview).
- `OFFICER_TELEGRAM_CHAT_ID` — Optional officer alert chat ID (read in `notifications.py`, not actively sent to yet).
- `BACKEND_URL` — Backend URL (`http://127.0.0.1:8000` in example).
- `DB_PATH` — Path to SQLite database file (defaults to `data/park_prahari.db`).
- `DEFAULT_WARN_SECONDS` — Default zone warning countdown in seconds.
- `WARNING_MINUTES` — Move deadline shown in warning text / example config.
- `DEFAULT_FINE_NPR` — Configurable fine amount in NPR (defaults to `500`).
- `YOLO_MODEL` — Path to YOLO vehicle weights (`yolov8n.pt`).
- `YOLO_CONF` — Vehicle detection confidence threshold (defaults to `0.35`).
- `YOLO_TRACKER` — Tracker config (defaults to `bytetrack.yaml` in `vehicle_detector.py`).
- `PLATE_MODEL_PATH` — Optional path to custom `plate.pt`.
- `PLATE_ONNX_MODEL`, `PLATE_ONNX_SESSION_CONF`, `PLATE_ONNX_CONF`, `DISABLE_PLATE_DETECTOR` — ONNX plate detector tuning.
- `DISABLE_OCR`, `DEVANAGARI_OCR_LANG` — Toggle OCR or switch Devanagari language (`ne` vs `hi`).
- `DEBUG_PLATES` — Set to `1` to dump intermediate plate crop/variant images to `debug/`.
- `SAVED_RESULTS` — When `1`, `backend/routes/video.py` returns saved demo results from `data/saved_results.json` for matching filenames.

---

## 5. Backend

### How the Server Starts (`backend/main.py`)
Run command:
```bash
uvicorn backend.main:app --reload
```
During startup (`lifespan` async context manager):
1. Calls `init_db()` (`backend/db.py`) to create tables and apply lightweight `ALTER TABLE` column migrations (`plate_en`, `area`, `type`).
2. Checks if `zones` has 0 rows; if so, runs `seed_database(reset=False)` (`data/seed.py`).
3. Ensures `uploads/` exists.
4. Calls `bot_worker.start()` (`backend/services/telegram_bot.py`) to poll Telegram in a daemon thread if `TELEGRAM_BOT_TOKEN` is set.
5. Calls `start_background_preload()` (`detection/model_preloader.py`) to warm up YOLO, ONNX plate detector, and EasyOCR in a daemon thread.
6. Registers **CORS** (Cross-Origin Resource Sharing — browser rule controlling which sites can call the API) with `allow_origins=["*"]`, includes 7 route routers, and mounts `/uploads` and `/` (static frontend).

### Authentication & Authorization
**Not implemented.** There is no login system, session, JWT token, API key check, or role-based access control separating drivers from officers. Anyone who can reach port `8000` can call `/approve`, `/reject`, `/toggle`, or view owner phone numbers.

### Complete API Endpoint Reference

#### Health (`backend/main.py`)
| Method | Path | Input | Output | What It Does |
|---|---|---|---|---|
| `GET` | `/health` | None | `{"status": "ok"}` | Simple liveness check. |
| `GET` | `/api/health` | None | `{"status": "ok", "app": "Park Prahari", "mock_data": true}` | App health check flagging sample data. |

#### Zones (`backend/routes/zones.py`)
| Method | Path | Input | Output | What It Does |
|---|---|---|---|---|
| `GET` | `/api/zones` | None | Array of zone objects | Lists all enforcement zones ordered by `code`. |
| `GET` | `/api/zones/{zone_id}` | Path: `zone_id` | Zone object | Fetches one zone; `404` if missing. |
| `PATCH` | `/api/zones/{zone_id}` | Body: `warn_seconds` (0–300), `active` | Updated zone object | Updates warning countdown or active flag. |

#### Owners (`backend/routes/owners.py`)
| Method | Path | Input | Output | What It Does |
|---|---|---|---|---|
| `GET` | `/api/owners` | None | Array of owners + `approved_violations` | Lists all owners with count of approved violations. |
| `GET` | `/api/owners/match` | Query: `plate` | Fuzzy match dict + `repeat_count` | Compares plate using edit distance (>90% auto, 70–90% confirm, <70% not found). |
| `GET` | `/api/owners/lookup` | Query: `plate` | `{found, owner, repeat_count, fuzzy_match}` | Exact lookup by normalized `plate_key` plus fuzzy suggestion. |
| `GET` | `/api/owners/telegram/status` | None | `{configured, label}` | Checks if `TELEGRAM_BOT_TOKEN` is set (never returns token). |
| `GET` | `/api/owners/telegram/recent-chats` | None | `{configured, chats}` | Calls Telegram `getUpdates` to list recent users who pressed Start. |
| `PATCH` | `/api/owners/{owner_id}/telegram` | Body: `telegram_chat_id` | Updated owner object | Saves or clears Telegram `chat_id` for an owner. |

#### Parking Spots (`backend/routes/parking.py`)
| Method | Path | Input | Output | What It Does |
|---|---|---|---|---|
| `GET` | `/api/parking` | Query: `area`, `free_only`, `q` | Array of parking spot objects | Filters parking lots by area, free status, or keyword search. |
| `GET` | `/api/parking/areas` | None | Array of area strings | Returns distinct Kathmandu areas. |
| `GET` | `/api/parking/nearest` | Query: `lat`, `lng`, `zone_code`, `limit` (1–20), `include_full_fallback` | Nearest free spots, `nearest_free`, `nearest_free_5`, `all_nearby_full`, `all_ranked` | Ranks spots by **Haversine distance** (straight-line distance between two GPS coordinates) and walk-time estimate (~80 m/min). Defaults to New Road if no origin given. |
| `PATCH` | `/api/parking/{spot_id}` | Body: `{"is_free": bool}` | Updated spot object | Sets free/full status and recalculates `free_spots` (`capacity // 3` or `0`). |
| `POST` | `/api/parking/{spot_id}/toggle` | Path: `spot_id` | Updated spot object | Flips a spot between free and full. |

#### Violations (`backend/routes/violations.py`)
| Method | Path | Input | Output | What It Does |
|---|---|---|---|---|
| `GET` | `/api/violations` | Query: `status`, `zone_type`, `limit` (1–500) | Array of enriched violation rows | Lists violations newest-first with joined owner, zone, spot, and `current_repeat_count`. |
| `GET` | `/api/violations/{violation_id}` | Path: `violation_id` | Enriched violation object | Fetches single violation; `404` if missing. |
| `POST` | `/api/violations` | Body: `plate`, `zone_code`/`zone_id`, `track_id`, `source`, `note`, `escalate_immediately`, `warn_seconds` | Created violation object (`201`) | Normalizes plate, finds owner & repeat count, picks nearest free spots, builds bilingual warning, sends Telegram if possible, inserts row. |
| `POST` | `/api/violations/simulate` | Body: `plate`, `zone_code`, `escalate_immediately`, `note` | Created violation + generated snapshot URL (`201`) | Same as above plus draws a mock OpenCV snapshot JPEG in `uploads/`. |
| `POST` | `/api/violations/{violation_id}/escalate` | Optional `note` | Updated violation object | Moves `warning` → `pending` (no-op if already cancelled/approved/rejected). |
| `POST` | `/api/violations/{violation_id}/approve` | Optional `note` | Updated violation object | Moves `pending`/`warning` → `approved` (`409` otherwise). |
| `POST` | `/api/violations/{violation_id}/reject` | Optional `note` | Updated violation object | Moves `pending`/`warning` → `rejected` (`409` otherwise). |
| `POST` | `/api/violations/{violation_id}/cancel` | Optional `note` | Updated violation object | Moves `pending`/`warning` → `cancelled` (`409` otherwise). |
| `POST` | `/api/violations/cancel-by-track/{track_id}` | Path: `track_id` | `{track_id, cancelled_count}` | Cancels active `warning` violations linked to a YOLO `track_id`. |
| `POST` | `/api/violations/{violation_id}/photo` | Multipart `file` | Updated violation object | Saves uploaded JPEG/PNG/WebP to `uploads/` and sets `photo_path`. |

#### Video (`backend/routes/video.py`)
| Method | Path | Input | Output | What It Does |
|---|---|---|---|---|
| `GET` | `/api/video/models-status` | None | Preload status dict | Shows ready/loading/error state of YOLO, ONNX plate detector, and EasyOCR. |
| `GET` | `/api/video/samples` | None | Sample filenames, default polygons/zones, presets, models status, default fine | Lists videos in `data/videos/` and configuration for the UI. |
| `GET` | `/api/video/zone-presets` | Query: `source_key` | `{presets, matching_count}` | Lists saved zone presets (**has a `NameError` bug on line 312 — see Section 9**). |
| `POST` | `/api/video/zone-presets` | Body: `label`, `source_key`, `zones` | Saved preset object (`201`) | Saves polygon preset to `data/saved_zones.json`. |
| `DELETE` | `/api/video/zone-presets/{preset_id}` | Path: `preset_id` | `{deleted: true, id}` | Deletes a saved preset from JSON. |
| `POST` | `/api/video/upload` | Multipart `file` OR Form `sample_name` | `{job_id, filename, first_frame_url, metadata, default_polygons, matching_preset}` | Saves video to `uploads/videos/`, extracts frame 0 JPEG, records filename. |
| `POST` | `/api/video/analyze-start` | Body: `AnalyzeVideoRequest` | `{analysis_id, status: "running", message}` | Spawns background daemon thread running `_run_analysis_enriched()`. |
| `GET` | `/api/video/analyze-status/{analysis_id}` | Path: `analysis_id` | `{status, phase, current, total, percent, message, result, error}` | Polls progress and final analysis payload. |
| `POST` | `/api/video/analyze-cancel/{analysis_id}` | Path: `analysis_id` | `{analysis_id, cancelling: true}` | Sets thread `Event` to cancel running scan. |
| `POST` | `/api/video/analyze` | Body: `AnalyzeVideoRequest` | Full enriched analysis dict | Synchronous version kept for API compatibility. |
| `POST` | `/api/video/manual-plate` | Body: `job_id`, `box` (4 normalized floats), `frame_file`, `vehicle_bbox`, `track_id`, `debug` | Plate crop URL, OCR text, candidates, `fuzzy_match`, `locked_rel_box` | Runs OCR on a user-drawn box around a plate. |
| `POST` | `/api/video/confirm` | Body: `job_id`, `plate`, `zone_code`, `zone_type`, `photo_url`, `note`, `warn_seconds`, `ocr_confidence`, `match_confirmed`, `manual_override` | `{violation, owner, fuzzy_match, warning, telegram_sent, nearest_free, parking_options, date_bs, fine_npr}` (`201`) | Refuses unconfirmed low-confidence (<70%) or unmatched plates unless `match_confirmed`/`manual_override` is true; sends Telegram if linked; saves `pending` violation. |

#### Telegram (`backend/routes/telegram.py`)
| Method | Path | Input | Output | What It Does |
|---|---|---|---|---|
| `GET` | `/api/telegram/status` | Query: `refresh` | Bot state, username, URL, polling status | Validates `TELEGRAM_BOT_TOKEN` via `getMe` (cached 15s). |
| `GET` | `/api/telegram/links` | None | `{bot, owners}` | Returns per-owner `https://t.me/<bot>?start=<PLATE_KEY>` deep links. |
| `POST` | `/api/telegram/test` | Body: `owner_id` or `plate` | `{sent, status, message, sms_preview}` | Sends a bilingual test message via Telegram or returns SMS fallback preview. |

#### Reports & Config (`backend/routes/reports.py`)
| Method | Path | Input | Output | What It Does |
|---|---|---|---|---|
| `GET` | `/api/config` | None | `{default_fine_npr, fine_is_placeholder, date_ad, date_bs, demo_prototype}` | Public UI config with today's AD and BS dates. |
| `GET` | `/api/stats` | None | Counts per status, `footpath_pending`, free/total spots | Summary KPIs for officer dashboard. |
| `GET` | `/api/heatmap` | None | `{points, zones, mock_data}` | Weighted zone points (`approved` + `pending` counts) for `leaflet.heat`. |
| `GET` | `/api/report/weekly` | None | `{window_days: 7, totals, by_zone, by_type, repeat_offenders}` | Aggregates last 7 days of violations and repeat offenders (≥ 2 approved). |

### Key Business Logic & Error Handling
- **Repeat offender count:** Counts prior `approved` violations matching `plate_key` (`backend/services/parking.py`).
- **AD → BS date conversion:** Uses a table of Bikram Sambat month lengths covering **2080–2084 BS** (~April 2023 to ~April 2028 AD) in `backend/services/nepal.py`.
- **Error handling:** Uses FastAPI `HTTPException` (`400` bad input/unconfirmed match, `404` missing record, `409` invalid status transition). External network calls (Telegram) and AI steps (ONNX, EasyOCR, preprocessing) catch exceptions and gracefully degrade to SMS previews or `manual_needed` instead of crashing the server.

---

## 6. Database

**Database used:** **SQLite** (`data/park_prahari.db`), accessed via Python's built-in `sqlite3` module (`backend/db.py`).  
**Why it fits:** Zero installation, single portable file, supports foreign keys (`PRAGMA foreign_keys = ON;`), and handles demo-scale traffic cleanly **(inference)**. It does **not** have an ORM (like SQLAlchemy); all queries are handwritten parameterized SQL.

### Tables & Fields (`backend/db.py`)

#### `owners`
| Field | Type & Constraints | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Unique owner ID |
| `plate` | `TEXT NOT NULL UNIQUE` | Display plate (e.g., `Ba 1 Pa 2345`) |
| `plate_key` | `TEXT NOT NULL UNIQUE` | Canonical normalized key (`BA1PA2345`) — indexed |
| `plate_en` | `TEXT NOT NULL DEFAULT ''` | English display plate |
| `plate_ne` | `TEXT NOT NULL DEFAULT ''` | Devanagari display plate (`बा १ प २३४५`) |
| `full_name` | `TEXT NOT NULL` | Owner name (sample data) |
| `phone` | `TEXT NOT NULL` | Phone number (sample data) |
| `vehicle_type` | `TEXT NOT NULL DEFAULT 'bike'` | `bike`, `scooter`, or `car` |
| `telegram_chat_id` | `TEXT` | Linked Telegram chat ID (nullable) |
| `is_mock` | `INTEGER NOT NULL DEFAULT 1` | Flags mock record |
| `created_at` | `TEXT NOT NULL` | ISO-8601 timestamp (+05:45 NPT) |

#### `parking_spots`
| Field | Type & Constraints | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Unique spot ID |
| `code` | `TEXT NOT NULL UNIQUE` | Short code (`P01`–`P35`) |
| `name` | `TEXT NOT NULL` | Lot name |
| `area` | `TEXT NOT NULL DEFAULT ''` | Kathmandu area (e.g., `Thamel`, `New Road`) |
| `address` | `TEXT NOT NULL` | Street address |
| `type` | `TEXT NOT NULL DEFAULT 'open lot'` | `open lot`, `street bay`, `basement`, `mall` |
| `lat`, `lng` | `REAL NOT NULL` | GPS coordinates |
| `capacity` | `INTEGER NOT NULL DEFAULT 20` | Total spaces |
| `free_spots` | `INTEGER NOT NULL DEFAULT 10` | Available count |
| `is_free` | `INTEGER NOT NULL DEFAULT 1` | `1` = free, `0` = full |
| `fee_note` | `TEXT NOT NULL DEFAULT 'Demo rate'` | Example rate label |
| `updated_at` | `TEXT NOT NULL` | Last update timestamp |

#### `zones`
| Field | Type & Constraints | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Unique zone ID |
| `code` | `TEXT NOT NULL UNIQUE` | Short code (`Z1`–`Z6`) |
| `name` | `TEXT NOT NULL` | Zone name |
| `location` | `TEXT NOT NULL` | Area description |
| `zone_type` | `TEXT CHECK IN ('no_parking','footpath')` | Enforcement type |
| `warn_seconds` | `INTEGER NOT NULL DEFAULT 10` | Countdown threshold |
| `lat`, `lng` | `REAL NOT NULL` | GPS coordinates |
| `active` | `INTEGER NOT NULL DEFAULT 1` | Active toggle |

#### `violations`
| Field | Type & Constraints | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Unique violation ID |
| `track_id` | `TEXT` | YOLO track ID or video `job_id` — indexed |
| `plate` | `TEXT NOT NULL` | Display plate — indexed |
| `plate_key` | `TEXT NOT NULL DEFAULT ''` | Normalized lookup key — indexed |
| `owner_id` | `INTEGER REFERENCES owners(id) ON DELETE SET NULL` | Matched owner (nullable) |
| `zone_id` | `INTEGER NOT NULL REFERENCES zones(id) ON DELETE RESTRICT` | Enforcement zone |
| `zone_type` | `TEXT CHECK IN ('no_parking','footpath')` | Type copied at event time |
| `status` | `TEXT CHECK IN ('warning','pending','approved','rejected','cancelled')` | Lifecycle state — indexed |
| `warn_seconds` | `INTEGER NOT NULL DEFAULT 10` | Move deadline seconds |
| `fine_npr` | `INTEGER NOT NULL DEFAULT 500` | Fine snapshot |
| `photo_path` | `TEXT` | Relative `/uploads/...` URL |
| `suggested_spot_id` | `INTEGER REFERENCES parking_spots(id) ON DELETE SET NULL` | Closest free lot |
| `suggested_distance_m` | `REAL` | Distance in meters |
| `sms_preview`, `sms_preview_ne`, `sms_preview_en` | `TEXT` | Stored bilingual warning text |
| `telegram_sent` | `INTEGER NOT NULL DEFAULT 0` | Delivery flag |
| `telegram_status` | `TEXT NOT NULL DEFAULT 'pending'` | `sent`, `skipped_no_token`, etc. |
| `repeat_count` | `INTEGER NOT NULL DEFAULT 0` | Prior approved count at creation |
| `source` | `TEXT NOT NULL DEFAULT 'simulate'` | `video`, `simulate`, `camera` |
| `note` | `TEXT` | Optional note |
| `created_at`, `warned_at`, `escalated_at`, `resolved_at` | `TEXT` | Lifecycle timestamps — `created_at` indexed |
| `date_bs` | `TEXT NOT NULL DEFAULT ''` | Bikram Sambat date string |

### Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    OWNERS ||--o{ VIOLATIONS : "may own"
    ZONES ||--|{ VIOLATIONS : "occurred in"
    PARKING_SPOTS ||--o{ VIOLATIONS : "suggested for"

    OWNERS {
        int id PK
        text plate UK
        text plate_key UK
        text plate_en
        text plate_ne
        text full_name
        text phone
        text vehicle_type
        text telegram_chat_id
    }
    ZONES {
        int id PK
        text code UK
        text name
        text zone_type
        int warn_seconds
        real lat
        real lng
        int active
    }
    PARKING_SPOTS {
        int id PK
        text code UK
        text name
        text area
        text type
        real lat
        real lng
        int is_free
        int free_spots
    }
    VIOLATIONS {
        int id PK
        int owner_id FK
        int zone_id FK
        int suggested_spot_id FK
        text plate_key
        text status
        int fine_npr
        text photo_path
        int telegram_sent
        text date_bs
    }
```

### Where Code Reads and Writes Data
- **Schema & migrations:** `backend/db.py` (`init_db`, `_migrate_columns`).
- **Seeding:** `data/seed.py` (13 owners, 35 parking spots, 6 zones, sample violations).
- **Reads & writes:** Directly inside each route file in `backend/routes/*.py`, plus `backend/services/parking.py` (reads `parking_spots` and `violations`), `backend/services/plate_match.py` (reads `owners`), and `backend/services/telegram_bot.py` (reads/updates `owners.telegram_chat_id`).
- **Non-DB JSON files:** `data/zones_config.json`, `data/saved_zones.json`, and `data/saved_results.json`.

---

## 7. Frontend

The frontend is plain **HTML + CSS + vanilla JavaScript** served directly by FastAPI (`backend/main.py`). All pages share `frontend/css/styles.css`, `frontend/js/i18n.js` (EN/NE toggle), and `frontend/js/common.js` (`PP.api()` fetch wrapper + `/api/config`).

| Page | JS Modules Loaded | Purpose & Backend Endpoints Called |
|---|---|---|
| `frontend/index.html` | `leaflet.js`, `i18n.js`, `common.js`, `map-utils.js`, `kathmandu-places.js`, `home-finder.js` | Landing page & destination parking finder. Calls `GET /api/parking/nearest`. |
| `frontend/parking.html` | `leaflet.js`, `i18n.js`, `common.js`, `map-utils.js`, `parking-page.js` | Searchable list & map of 35 parking lots with area filter. Calls `GET /api/parking/areas`, `GET /api/parking`, `POST /api/parking/{id}/toggle`. |
| `frontend/check-video.html` | `i18n.js`, `common.js`, `plate-box.js`, `check-video.js` | 7-step video check flow, live progress bar, manual plate box drawing, fuzzy match confirmation. Calls `/api/video/models-status`, `/upload`, `/analyze-start`, `/analyze-status/{id}`, `/analyze-cancel/{id}`, `/manual-plate`, `/api/owners/match`, `/api/video/confirm`. |
| `frontend/officer.html` | `leaflet.js`, `i18n.js`, `common.js`, `map-utils.js`, `officer.js`, `parking.js`, `simulate.js` | Officer review dashboard, approve/reject/cancel queue, parking status toggles, simulate-violation form. Calls `/api/stats`, `/api/telegram/status`, `/api/violations`, `/api/violations/{id}/{action}`, `/api/violations/simulate`, `/api/owners`, `/api/zones`, `/api/parking`, `/api/parking/nearest`, `/api/parking/{id}/toggle`. |
| `frontend/heatmap.html` | `leaflet.js`, `leaflet-heat.js`, `i18n.js`, `common.js`, `map-utils.js`, `heatmap.js` | Hotspot heatmap overlaid with parking lots. Calls `GET /api/heatmap`, `GET /api/parking`. |
| `frontend/report.html` | `i18n.js`, `common.js`, `report.js` | Printable weekly municipality report with AD/BS dates. Calls `GET /api/report/weekly`, `GET /api/config`. |
| `frontend/telegram.html` | `qrcode.min.js`, `i18n.js`, `common.js`, `telegram.js` | Shows bot status, QR codes per owner deep link, and test-message sender. Calls `GET /api/telegram/links`, `POST /api/telegram/test`. |

*(Note: `frontend/js/zone-editor.js` exists in the folder and calls `/api/video/zone-presets`, but is not currently loaded by any of the 7 HTML pages.)*

---

## 8. End-to-End Flows

### Flow 1: Driver Finds Nearest Legal Parking
1. User opens `index.html`, picks a Kathmandu landmark (`kathmandu-places.js`), taps the map, or uses browser location.
2. `home-finder.js` calls `GET /api/parking/nearest?lat=...&lng=...&limit=5&include_full_fallback=true`.
3. `nearest_free_parking()` in `backend/routes/parking.py` calls `find_nearest_free_spots()` and `find_nearest_spots_with_fallback()` in `backend/services/parking.py`.
4. SQLite `parking_spots` rows are ranked using `haversine_meters()` and `estimate_walk_minutes()`.
5. JSON returns the top 5 free spots (or flags `all_nearby_full`). `home-finder.js` renders pins, distance, walk time, and OpenStreetMap direction links.

### Flow 2: Check a Video → Detect Plate → Confirm Violation
1. User uploads a video on `check-video.html`. `check-video.js` sends `POST /api/video/upload` → `upload_or_select_video()` saves the video to `uploads/videos/`, calls `inspect_video()` (`detection/video_pipeline.py`) to save frame 0 JPEG, and returns `job_id`.
2. User starts analysis → `POST /api/video/analyze-start` spawns a daemon thread calling `_run_analysis_enriched()` (`backend/routes/video.py`).
3. Inside the thread, `analyze_video_pipeline()` runs:
   - `VehicleDetector.detect_and_track()` (`detection/vehicle_detector.py`) — YOLOv8n + ByteTrack.
   - `Zone.contains_point()` (`detection/zones.py`) — bottom-center check (currently full-frame `no_parking` zone in `video.py`).
   - `locate_plate()` (`detection/plate_locator.py`) — tries `plate.pt` → ONNX `yolo-v9-t-384-license-plate-end2end` → text/contour fallback.
   - `preprocess_plate_variants()` (`detection/plate_preprocess.py`) — generates 4 enhanced variants.
   - `run_ocr_on_variants()` (`detection/plate_ocr_engine.py`) + `read_nepali_plate()` (`detection/nepali_plate_ocr.py`, currently skipped due to missing weights).
   - `PlateVoter.best_plate()` (`detection/plate_voter.py`) — quality/confidence weighted vote across top frames.
4. `check-video.js` polls `GET /api/video/analyze-status/{analysis_id}` until `status === "done"`, then displays the vehicle crop, plate crop, raw/normalized OCR, fuzzy match (`match_plate_in_db()`), 5 nearest free parking spots, and bilingual warning preview.
5. *(Optional manual fix)* If OCR missed or misread, the user draws a box (`plate-box.js`) → `POST /api/video/manual-plate` → `read_manual_plate_box()`, or edits the plate text → `GET /api/owners/match`.
6. User clicks confirm → `POST /api/video/confirm` → `confirm_video_violation()` verifies confirmation/override, calls `build_warning_parts()`, tries `send_telegram_message()` (`backend/services/notifications.py`), inserts the `pending` violation into SQLite, and returns the record.

### Flow 3: Officer Reviews a Pending Violation
1. Officer opens `officer.html`. `officer.js` calls `GET /api/stats`, `GET /api/telegram/status`, and `GET /api/violations?status=pending&limit=50`.
2. Clicking **Approve**, **Reject**, or **Cancel** calls `POST /api/violations/{id}/{action}` (`backend/routes/violations.py`).
3. The backend validates the current status (returning `409` on invalid transitions), updates `status` and `resolved_at` in SQLite, and returns the updated row.
4. Approved violations immediately update repeat-offender counts, `GET /api/heatmap`, and `GET /api/report/weekly`.

### Flow 4: Telegram Linking & Live Warning
1. Driver opens `telegram.html` → `telegram.js` calls `GET /api/telegram/links` → renders QR codes pointing to `https://t.me/<bot>?start=<PLATE_KEY>`.
2. Driver scans and taps **Start** on Telegram.
3. Background `TelegramBotWorker._poll_loop()` (`backend/services/telegram_bot.py`) receives the update via `getUpdates`, calls `handle_update()` → `_link_chat_to_plate()`, normalizes the plate, and saves `telegram_chat_id` in SQLite `owners`.
4. Future warnings for that plate automatically deliver to that phone via `send_telegram_message()`.

---

## 9. Honest Status

### What Fully Works
- FastAPI backend, SQLite auto-initialization, column migrations, and seeding (`data/seed.py`).
- All 7 frontend pages, EN/NE language switching, Leaflet maps, parking finder, officer queue, heatmap, and weekly report with AD/BS dates.
- Vehicle detection and tracking with `yolov8n.pt` + ByteTrack (`detection/vehicle_detector.py`).
- Plate normalization (`backend/services/nepal.py`), fuzzy matching (`backend/services/plate_match.py`), multi-frame voting (`detection/plate_voter.py`), and preprocessing (`detection/plate_preprocess.py`), backed by unit tests in `tests/test_plates.py`.
- Telegram bot polling, QR deep links, bilingual warning generation, and SMS preview fallback.
- Background video analysis job queue with progress polling and cancellation.

### What Is Partial, Hardcoded, or Mocked
- **All database records are sample data:** 13 mock owners, fake `+977-98000001xx` phone numbers, 35 parking spots with manually toggled free/full status, 6 zones, and placeholder fine amounts (`NPR 500`). Real owner lookup in Nepal requires official DoTM authorization (`README.md`, `data/seed.py`).
- **Real SMS sending is not implemented:** When Telegram is unconfigured or unlinked, the app stores and displays an SMS preview string instead.
- **No live CCTV/IoT parking sensors:** Parking lot availability is toggled manually by an officer, not read from physical sensors.
- **Full-frame zone override in Check a Video:** `_resolve_active_zones()` in `backend/routes/video.py` currently ignores custom drawn polygons and always treats the whole video frame as a single `no_parking` zone.
- **Saved-results demo shortcut:** When `SAVED_RESULTS=1` in `.env`, `backend/routes/video.py` bypasses live scanning for filenames listed in `data/saved_results.json` (`IMG_9887.MOV`, `VID-4534.mp4`, `video-8394.mp4`) and labels the output `"Saved result (not a live scan)"`.
- **Nepali OCR accuracy is limited:**
  - `detection/nepali_plate_ocr.py` expects legacy weights under `model_files/pytorch_YOLOv4/Own_cfg_and_weights/` and `cnn_weights/`, **which do not exist in the repo**, so it silently returns `None`. Even if present, it only has 13 classes (`०–९`, `बा`, `प`, `च`).
  - `detection/models/plate.pt` is not present, so plate localization relies on the generic pretrained ONNX detector (`yolo-v9-t-384-license-plate-end2end`), which was not trained specifically on Nepali 2-line bike plates.
  - EasyOCR (`en` / `ne`) struggles on small, angled, or hand-painted Devanagari plates.
- **AD → BS date table:** Covers 2080–2084 BS only (~April 2023 to ~April 2028 AD) in `backend/services/nepal.py`.

### What Is Missing (Not Implemented)
- **Authentication & role-based access control** (officer login, admin permissions).
- **Real payment / e-challan gateway** integration (eSewa/Khalti/ConnectIPS).
- **Hosting / containerization / CI/CD** (no `Dockerfile`, deployment config, or automated pipelines).
- **Automated background cleanup** of old files in `uploads/` and in-memory `_ANALYSIS_JOBS` dict.
- **Real-time officer Telegram notifications** (`OFFICER_TELEGRAM_CHAT_ID` is read in `notifications.py` but never sent to).
- **Rate limiting** and strict upload file-size limits.

### Bugs & Security Risks Found in Code
1. **Runtime `NameError` bug in `backend/routes/video.py`:** `GET /api/video/zone-presets` (around line 312) calls `_save_job_filename(job_id, display_name)`, where `job_id` and `display_name` are not defined in that function. Calling that endpoint will return a 500 error.
2. **No authentication on sensitive endpoints:** Any user on the network can approve/reject violations, change parking status, or view owner phone numbers (`GET /api/owners`).
3. **Permissive CORS:** `allow_origins=["*"]` with `allow_credentials=True` in `backend/main.py` is fine for localhost demos, but unsafe for public deployment.
4. **Unbounded file uploads:** `upload_or_select_video()` (`backend/routes/video.py`) and `upload_violation_photo()` (`backend/routes/violations.py`) stream/read files without checking max size.
5. **In-memory job state:** `_ANALYSIS_JOBS` in `backend/routes/video.py` is lost on server restart and grows unboundedly.
6. **Legacy license notice:** `detection/plate_detector.py` notes that the pretrained YOLOv9 ONNX weights carry GPL-3.0 lineage—verify licensing before commercial redistribution.
7. **Unused legacy folder:** `model_files/` contains a separate Django + YOLOv4 project that isn't run anywhere except being imported by the currently inactive `nepali_plate_ocr.py`.

---

## 10. Pitch Preparation

### 3-Minute Pitch Script
- **0:00–0:30 — Hook & Problem:**  
  "Every day in Kathmandu—from New Road to Putalisadak—footpaths and narrow roads get blocked by parked bikes and cars. Drivers often don't know where the nearest open parking lot is, and enforcement jumps straight to conflict or fines with no data trail for the city."
- **0:30–1:15 — Solution:**  
  "Park Prahari is a warn-first smart parking platform built specifically for Nepal. It connects three groups in one lightweight system: **drivers** who find legal parking in seconds, **officers** who review AI-flagged violations with photo proof, and **city planners** who see real hotspot data."
- **1:15–2:15 — How It Works (Tech & Demo Moment):**  
  "When we upload a street video, YOLOv8 and ByteTrack track every vehicle. Our plate pipeline locates the plate, preprocesses four enhanced views, runs dual English and Devanagari OCR, and votes across the sharpest frames. Everything passes through our Nepali normalization engine—turning Devanagari, English embossed plates, and minor OCR typos into one canonical key and fuzzy-matching with RapidFuzz. Instead of instantly fining the driver, we send a polite **Nepali + English warning** on Telegram showing the five closest legal parking spots and a move deadline."
- **2:15–2:45 — Transparency & Roadmap:**  
  "This prototype uses sample Kathmandu data, SQLite, and Telegram as an SMS-ready channel. Next steps to take it live are training a custom Nepali YOLOv8 plate detector, upgrading Devanagari OCR, adding officer authentication, and partnering with DoTM and municipalities for authorized registry access and real SMS gateways."
- **2:45–3:00 — Close:**  
  "Park Prahari reduces congestion by guiding drivers first, warning fairly second, and turning enforcement into planning data. Thank you—happy to take your questions."

### Suggested Slide Outline (8 Slides)
1. **Title:** Park Prahari — Warn-First Smart Parking for Kathmandu
2. **Problem:** Blocked footpaths, driver frustration, lack of parking discovery & hotspot data
3. **Our Approach:** Guide → Warn (NE/EN) → Escalate → Plan
4. **Live Product Walkthrough:** Parking Finder, Check a Video, Officer Dashboard, Heatmap & Report
5. **Architecture:** Browser UI → FastAPI + SQLite → YOLO/ONNX/OCR Pipeline → Telegram Bot
6. **Built for Nepal:** Devanagari + Latin normalization, AD & BS dates, 2-line bike plates, NPR fines
7. **Honest Status & Limitations:** Working prototype with sample data, CPU-ready, what needs DoTM/training next
8. **Roadmap & Ask:** Custom Nepali plate model, authentication, SMS gateway, municipality pilot

### Live Demo Sequence (3–4 Minutes)
1. **Home / Parking Finder (`/` & `/parking.html`):** Pick "New Road" or tap the map → show top 5 nearest legal parking spots with distance and walk time.
2. **Telegram Linking (`/telegram.html`):** Show bot status and QR code (or explain SMS preview fallback if offline).
3. **Check a Video (`/check-video.html`):** Upload a short clip → watch progress bar → show vehicle box, plate crop, OCR confidence, fuzzy match, bilingual warning preview, and confirm. *(Show manual plate box drawing as a neat backup!)*
4. **Officer Dashboard (`/officer.html`):** Show the newly created pending violation → click **Approve** → point out repeat-offender count.
5. **Heatmap & Weekly Report (`/heatmap.html` & `/report.html`):** Show the approved case reflected in the hotspot map and AD/BS weekly report.

### 20 Likely Judges' Questions & Short Answers

**Technical Questions**
1. **How does your system handle Nepali vs. English embossed plates?**  
   `backend/services/nepal.py` uses one shared lookup table (`DEV_LATIN_TOKEN_TABLE`) to convert Devanagari digits and words into a single canonical Latin `plate_key`, and applies position-aware OCR fixes (`O/0`, `I/1`, `8A→BA`).
2. **Why do you use fuzzy matching instead of exact SQL matching?**  
   OCR on real street video occasionally flips one character. `backend/services/plate_match.py` uses RapidFuzz edit distance: >90% auto-matches, 70–90% asks the officer to confirm, and <70% rejects it.
3. **Why SQLite instead of PostgreSQL?**  
   For a zero-setup local prototype, SQLite is fast and portable (`data/park_prahari.db`). For city-scale deployment, migrating to PostgreSQL would add concurrency and geospatial indexing.
4. **Does this require a GPU?**  
   No. YOLO nano (`yolov8n.pt`), ONNX Runtime (`CPUExecutionProvider`), and EasyOCR (`gpu=False`) are all configured to run on CPU.
5. **How do you pick the best frame for OCR in a video?**  
   `detection/video_pipeline.py` tracks each vehicle with ByteTrack, scores crops by sharpness (Laplacian variance) × size × detector confidence, reads up to the top 5 frames, and runs a weighted vote in `PlateVoter`.
6. **What happens if OCR completely fails on a blurry plate?**  
   It never crashes or silently guesses. It marks `manual_needed` and lets the operator draw a manual box around the plate (`POST /api/video/manual-plate`) or type the plate directly.
7. **Why isn't Nepali OCR 95%+ accurate yet?**  
   Generic EasyOCR wasn't trained on hand-painted Nepali plate fonts, and our legacy YOLOv4/LeNet weights are missing from `model_files/pytorch_YOLOv4/`. Training a custom `detection/models/plate.pt` (already wired into `plate_locator.py`) and upgrading the OCR stage will raise accuracy significantly.
8. **How does the server stay responsive while scanning a video?**  
   `POST /api/video/analyze-start` launches the scan in a background daemon thread; the frontend polls `/api/video/analyze-status/{id}` and can cancel via `/api/video/analyze-cancel/{id}`.
9. **How do you prevent false-positive violations on unconfirmed plates?**  
   `POST /api/video/confirm` refuses to create a violation if fuzzy match is not `auto_match` or OCR confidence is below 70%, unless the user explicitly sets `match_confirmed` or `manual_override`.
10. **Is there authentication for the Officer Dashboard?**  
    Not implemented yet in this prototype; adding JWT/session login with officer vs. admin roles is our top security item before any real deployment.

**Business, Legal & Product Questions**
11. **Why "warn first" instead of fining immediately?**  
    Many drivers block curbs simply because they can't find nearby parking. A 5-minute warning paired with 5 nearby open spots solves congestion faster and builds public trust.
12. **How would you get real owner phone numbers in Nepal?**  
    Real lookup requires formal authorization from the Department of Transport Management (DoTM) with strict privacy safeguards and audit logs. Right now all records are clearly marked sample data.
13. **Why Telegram instead of SMS?**  
    Telegram's Bot API is free for a prototype and delivers instant messages to real phones. Every violation already stores the bilingual SMS text, so plugging in a local SMS gateway (e.g., Sparrow SMS) is a drop-in swap.
14. **How does the city know if a parking lot is actually free?**  
    In this prototype, officers toggle status manually on `/officer.html` or `/parking.html`. In production, lot attendants or IoT/camera counters would update `is_free` and `free_spots`.
15. **What if a driver ignores the warning?**  
    The case escalates to `pending` on the Officer Dashboard with photo evidence. An officer—never the AI alone—approves or rejects the violation, keeping a human in the loop.
16. **How does the municipality benefit beyond enforcement?**  
    Approved violations feed the hotspot heatmap and 7-day summary report, showing planners *where* to add legal parking bays, signage, or footpath bollards.
17. **What about repeat offenders?**  
    Every lookup and warning counts prior `approved` violations for that `plate_key`, highlighting chronic offenders on the dashboard and weekly report.
18. **Who pays for this / what is the sustainability model?**  
    It is designed as a municipal e-governance tool (SaaS/licensing to local governments) where reduced congestion, better parking-fee collection, and fairer compliance offset hosting and maintenance costs.
19. **What are the biggest privacy risks?**  
    License plate images and owner contact info are personal data. Production deployment needs encryption, role-based access, photo retention limits, and DoTM compliance.
20. **How long would it take to pilot in one Kathmandu ward?**  
    After securing camera access and a ward agreement: ~2–4 weeks to train a Nepali `plate.pt` on local footage, add officer login, connect an SMS gateway, and deploy to a cloud server with PostgreSQL.

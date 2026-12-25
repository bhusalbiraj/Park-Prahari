# Park Prahari - Progress

Status tracker for the 13-step build plan.

## Next step
Optional user setup: add `TELEGRAM_BOT_TOKEN` in `.env`, drop a sample street video at `data/videos/demo.mp4`, and optionally replace `frontend/assets/logo.png` with a final logo.

## Checklist

- [x] **1. Project skeleton, .gitignore, README, PROGRESS.md, requirements.txt**
  - [x] Created `.gitignore` (ignores `.env`, venv, `*.pt`, `__pycache__`, uploads, local DB, large videos)
  - [x] Created `requirements.txt` and `.env.example`
  - [x] Created folder structure (`backend/`, `detection/`, `frontend/`, `data/`, `docs/`)
  - [x] Created initial `README.md`, `PROGRESS.md`, `docs/ARCHITECTURE.md`, `docs/API.md`
- [x] **2. Database schema and seed data**
  - [x] Created `backend/db.py` with `owners`, `parking_spots`, `zones`, and `violations` tables
  - [x] Created `data/seed.py` with mock owners, Kathmandu parking spots, zones (`no_parking`, `footpath`), and sample history
  - [x] Tested `python3 data/seed.py --reset`
- [x] **3. Backend API with real SQLite logic**
  - [x] Added routes for zones, owners, parking, violations, stats, heatmap, and weekly report
  - [x] Wired `backend/main.py` with auto-seed on empty DB and static file mounts
  - [x] Updated `docs/API.md` and smoke-tested all routes
- [x] **4. Parking suggestion logic and repeat offender count**
  - [x] Added Haversine nearest-free spot helper and repeat offender counter in `backend/services/parking.py`
  - [x] Added `GET /api/parking/nearest` endpoint
  - [x] Attached suggested spot, distance, and repeat offender count to violations and owner lookups
- [x] **5. Detection: YOLO on video, zone polygons, drawing zones, timer**
  - [x] Added normalized zone config `data/zones_config.json` (`no_parking`, `footpath`)
  - [x] Added `detection/zones.py` with polygon tests, overlay drawing, interactive `--draw` CLI, and `ZoneTimerManager`
  - [x] Added `detection/detector.py` wrapping pretrained Ultralytics YOLO with vehicle tracking
- [x] **6. OCR plate reading with manual fallback, save violation photos**
  - [x] Added `detection/plate_ocr.py` with EasyOCR support, plate text cleaner, manual prompt/mock fallback, and annotated JPEG snapshot saver
  - [x] Tested fallback flow and photo saving to `uploads/`
- [x] **7. Connect detection to backend (event + auto-cancel)**
  - [x] Added `detection/run_camera.py` connecting YOLO + zone timer + OCR + backend API
  - [x] Added `--simulate`, `--leave-early`, and `--instant` CLI options and tested end-to-end against uvicorn
- [x] **8. Telegram warning (Nepali + English) and SMS preview fallback**
  - [x] Added `backend/services/notifications.py` with bilingual Nepali + English warnings and Telegram Bot API sender
  - [x] Added `/api/owners/telegram/status` and `/api/owners/telegram/recent-chats` helpers
  - [x] Saved SMS preview fallback on every violation and tested graceful fallback without token
- [x] **9. Officer dashboard**
  - [x] Built shared Kathmandu-inspired stylesheet `frontend/css/styles.css` and `frontend/js/common.js`
  - [x] Built `frontend/officer.html` + `frontend/js/officer.js` with pending queue, repeat offender badges, Nepali/English SMS preview, Approve/Reject, and 5s auto-refresh
- [x] **10. Parking panel and demo flip button**
  - [x] Added `frontend/js/parking.js` with live Kathmandu parking spot list, nearest-free preview dropdown, and demo Flip Free/Full buttons
- [x] **11. Heatmap and weekly report page**
  - [x] Built `frontend/heatmap.html` + `frontend/js/heatmap.js` using Leaflet.js + `leaflet.heat` with zone & parking pins
  - [x] Built `frontend/report.html` + `frontend/js/report.js` with 7-day breakdown, bar charts, repeat offenders, takeaways, and print/PDF support
- [x] **12. Landing page and design polish**
  - [x] Built `frontend/index.html` with tagline, problem, three goals (Enforce Fairly, Guide Smartly, Plan with Data), enforcement modes, flow strip, and live stats
  - [x] Added print styles and responsive polish in `frontend/css/styles.css`
- [x] **13. Demo mode, simulate-detection button, README + demo script, final test**
  - [x] Added `POST /api/violations/simulate` with auto-generated mock JPEG photo proof
  - [x] Added Demo Mode **Simulate Detection** card (`frontend/js/simulate.js`) on the officer dashboard
  - [x] Updated `README.md` with setup, Telegram BotFather steps, video mode, and judge demo script
  - [x] Verified all Python files, all frontend pages, full detect -> warn -> auto-cancel -> flip parking -> approve -> heatmap -> report flow

### Round 2 polish
- [x] **Removed `ambulance_lane` everywhere** — only `no_parking` and `footpath` zones remain across DB, seed, backend, detection, frontend, and docs.
- [x] **Nepal context** — Devanagari/Latin plate normalization, bike/scooter icons, NPR placeholder fine, AD/BS dates, EN/नेपाली UI & warning toggle
- [x] **Kathmandu parking & heatmap** — updated demo parking spots (Thamel, New Road, Durbar Marg, Putalisadak, New Baneshwor, Lagankhel, Sundhara) and heatmap zones (Ason, New Road, Thamel, Putalisadak, Baneshwor, Lagankhel)
- [x] **Check a Video page** — upload/select video, 7-step animated pipeline, sampled YOLO frames, OCR crop + manual fallback, Telegram/SMS preview, optional polygon adjustment
- [x] **Nepal-inspired UI redesign + logo placeholder** — Himalayan blue, deep crimson, warm cream, gold accents, `frontend/assets/logo.png`
- [x] **Round 2 check & cleanup** — verified app imports and database schema, restored accidental README typo

### Round 3 tasks
- [x] Local Leaflet + free OpenStreetMap tiles (no API key) on heatmap, officer dashboard, parking page, and home page
- [x] Upgraded English/Devanagari `normalise_plate()`, EasyOCR `['en','ne']` + crop preprocessing, `tests/test_plates.py` (passing), bilingual not-found message with edit & retry
- [x] Working Telegram bot poller (`/start` deep link + plate reply), Link Telegram QR page (`/telegram.html`), `/api/telegram/status`, test message, SMS preview fallback
- [x] Fixed Telegram `RLock` deadlock + `_offset` bug and verified live polling with `@ParkPrahariBot`
- [x] Upgraded video plate detection: OpenCV plate-box localizer + dual EasyOCR readers (`en` + `ne+en`) + multi-frame clarity scoring for both English and Devanagari plates
- [x] 35 demo Kathmandu parking places across 25 areas, custom green/red markers, OSM directions, `/parking.html` search/filter page, nearest 5 free spots in warnings
- [x] "Where do you want to go?" destination search on home page with 62 built-in Kathmandu places, GPS, map click, 5 nearest spots + lines
- [x] Updated README (Telegram setup + demo script), verified tests & live app, pushed to `origin main`

### Round 4: Staged plate pipeline & multi-zone editor
- [x] **Part A — Modular plate reading pipeline** — split into `vehicle_detector.py` (YOLO + tracking), `plate_locator.py` (`plate.pt` -> contour -> manual), `plate_preprocess.py` (padding, grayscale, >=300px, CLAHE, denoise, adaptive threshold, deskew), `plate_ocr_engine.py` (EasyOCR `['en','ne']`, A-Z/0-9 English allowlist), `plate_voter.py` (confidence-weighted multi-frame voting), `debug_utils.py` (`debug/` output), improved `normalise_plate()` with position-aware OCR fixes, fuzzy DB matching (`backend/services/plate_match.py`), `/api/owners/match`, `/api/video/manual-plate`, and safety guard blocking unconfirmed low-confidence violations.
- [x] **Part B — Multi-zone drawing tool & live preview** — built touch-friendly `frontend/js/zone-editor.js` (click/tap to add points, drag points, undo, clear, close shape, semi-transparent red/orange fills), zone type picker (`No Parking` red / `Footpath Blocked` orange), name & minutes-allowed settings, multi-zone side panel (rename/edit/hide/delete), saved zone presets (`GET/POST/DELETE /api/video/zone-presets` -> `data/saved_zones.json`), "Load saved zone" dropdown, "Use default zone" button, bottom-centre wheel point zone checks, and live preview toggle with zone-coloured vehicle boxes & countdown labels.
- [x] **Part C — Plate tests, evaluate.py & sample folder** — added `tests/test_plates.py` (31 English/Nepali/mixed/OCR-typo cases, fuzzy match rescue tests, voter test, preprocessing & contour locator tests — all passing), `detection/evaluate.py` (accuracy, similarity, top mistakes, avg time/image, `--debug`), and `data/plate_samples/` synthetic sample folder + instructions. Measured result without EasyOCR installed: 0/5 (0.0%) at 20.4 ms/image (preprocessing only).
- [x] **Part D — Training guide & helper script** — added `docs/TRAIN_PLATE_MODEL.md` (beginner 4-step guide: 100–200 Nepali photos, Roboflow/Label Studio single `plate` class, YOLOv8 nano on Colab, save to `detection/models/plate.pt`, honest note on checking licences of pretrained models), `detection/train_plate.py` (never auto-starts without `--confirm-train`), and `debug/` + `*.pt` in `.gitignore`.
- [x] **Final README & verification** — documented honest accuracy limits, staged pipeline, multi-zone editor, tests, `evaluate.py`, and training guide.

### Round 5: Ready-made plate detector, 2-line plates & synthetic evaluation
- [x] Installed `open-image-models[onnx]` (v0.6.0, MIT package; YOLOv9-tiny ONNX weights GPL-3.0 architecture lineage) and `rapidfuzz` (v4.0.1) in conda env `parkprahari` (Python 3.11) and added both to `requirements.txt`.
- [x] Added `detection/plate_detector.py` and updated `detection/plate_locator.py` order: custom `plate.pt` → `open-image-models` ONNX (lower vehicle crop → full vehicle crop → full frame) → EasyOCR text regions → OpenCV contours → manual / locked box.
- [x] Added two-line plate splitting (`split_two_line_plate`, `is_two_line_crop`) and tuned candidate/voter scoring to prevent short digit-only fragments from beating full alphanumeric plates.
- [x] Added `detection/model_preloader.py` (background warmup on startup), `GET /api/video/models-status`, UI progress timer + 3-minute timeout message, and **Lock plate & re-scan vehicle** relative box reuse.
- [x] Added `detection/generate_test_plates.py` (24 synthetic Latin + Devanagari, 1-line & 2-line plates with blur/tilt/dim/bright/noise/combo) and upgraded `detection/evaluate.py` metrics. Measured on **synthetic** plates: `24/24 (100%)` found, `23/24 (95.8%)` exact, `98.8%` avg chars correct, `23/24 (95.8%)` DB auto-match, `24/24 (100%)` DB auto+confirm (`19.5s`/img on CPU).
- [x] Tested full pipeline on both uploaded real videos (`uploads/videos/vid_f14244e218.mp4` -> `detector`, voted `KMI77EV` 3/3 frames; `vid_c9bee58c7a.mp4` -> `detector`, dark/blurry `B AE 9000` correctly flagged low-confidence `58.4%`).

### Round 6: Copy cleanup, logo fallback, simpler video page & scan speed
- [x] Removed visible demo/mock/prototype/sample wording across all pages (EN & नेपाली) and backend warning/Telegram/report text; kept the mock-data honesty note only in `README.md`.
- [x] Removed placeholder `frontend/assets/logo.png`, kept `frontend/assets/logo.png` as the single navbar/hero/favicon path with graceful `"Park Prahari"` text fallback and square/wide sizing.
- [x] Decluttered all pages; simplified landing page to headline, destination finder, and 3 short goal cards.
- [x] Simplified Check a Video page (upload with ellipsis truncation, Run, progress bar + Cancel, results only) and treated the full frame as one no-parking zone by default in `backend/routes/video.py`.
- [x] Cached the loaded YOLO detector in `detection/model_preloader.py` (with tracker lock), reused byte-identical frames and crops without changing predictions or thresholds, avoided redundant frame copies and plate crop JPEG re-encoding, and fixed the fallback `Zone(...)` constructor args in `detection/video_pipeline.py`.

### Round 7: Restore 7-step video pipeline & 5-minute warning deadline
- [x] Restored the animated 7-step pipeline cards on `frontend/check-video.html` (lighting-up states, detection frame with bounding boxes, plate crop/meta, owner, bilingual message preview, nearby parking) while keeping the simpler upload/Run/progress/Cancel layout and no zone editor or debug controls.
- [x] Added single `WARNING_MINUTES = 5` (`WARNING_SECONDS = WARNING_MINUTES * 60`) config in `backend/services/notifications.py`, updated English/Nepali warning text and Telegram/SMS previews to say 5 minutes (`५ मिनेटभित्र`), exposed it in `/api/config`, and enforced the 5-minute auto-cancel window in `cancel_by_track` without changing the zone detection timer.

## Known issues
- EasyOCR's Nepali (`ne`) model weights download on first OCR run when online; if offline or slow, it falls back gracefully to `en` or manual plate entry (`DISABLE_OCR=1`).
- OpenStreetMap tiles need internet to show street map background imagery; pins, popups, distances, and all app flows still work with a friendly warning banner if offline.
- `data/videos/demo.mp4` is not included (user should add their own sample video for video mode; Simulate Detection works without any video).
- `TELEGRAM_BOT_TOKEN` in `.env` is currently blank (user adds their `@BotFather` token to send real Telegram alerts; SMS preview fallback works out of the box).
- On this Windows machine, the packages are installed in Python 3.13 (`C:\Users\baibh\AppData\Local\Programs\Python\Python313\python.exe`).

## How to run
Seed or reset the mock database (10 owners, 35 Kathmandu parking spots, 6 zones, 18 sample violations):
```bash
python data/seed.py --reset
```
Run the plate tests:
```bash
python -m unittest tests/test_plates.py -v
```
Start the backend API + frontend:
```bash
uvicorn backend.main:app --reload
```
Open `http://127.0.0.1:8000/` (API docs: `http://127.0.0.1:8000/docs`).

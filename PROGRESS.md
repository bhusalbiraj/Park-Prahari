# Park Prahari - Progress

Status tracker for the 13-step build plan.

## Next step
Fix the map to use local Leaflet + free OpenStreetMap tiles (no API key)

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
- [ ] Local Leaflet + free OpenStreetMap tiles (no API key) on heatmap, officer dashboard, and parking page
- [ ] Upgraded English/Devanagari plate normaliser, EasyOCR `['en','ne']` + preprocessing, `tests/test_plates.py`, bilingual not-found message
- [ ] Working Telegram bot (`/start` deep link + plate reply), Link Telegram QR page, `/api/telegram/status`, test message, SMS preview fallback
- [ ] 35 demo Kathmandu parking places, custom green/red markers, OSM directions, parking search/filter page, nearest 5 free spots
- [ ] "Where do you want to go?" destination search on home page with ~60 Kathmandu places, GPS, map click, 5 nearest spots + lines
- [ ] Final README, demo script, tests, verification, and push to `origin main`

## Known issues
- `easyocr` is not installed yet because `pip install easyocr` pulls in `opencv-python-headless` which can clash with your GUI `opencv-python`. Install with `pip install --no-deps easyocr && pip install shapely pyclipper python-bidi scikit-image ninja` if you want live OCR, or keep `DISABLE_OCR=1` / `--manual-plate`.
- `data/videos/demo.mp4` is not included (user needs to drop a sample street video there for video mode; `--simulate` works without any video).

## How to run
Seed or reset the mock database:
```bash
python3 data/seed.py --reset
```
Start the backend API:
```bash
uvicorn backend.main:app --reload
```
API docs: `http://127.0.0.1:8000/docs`

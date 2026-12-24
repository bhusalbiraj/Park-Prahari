# Park Prahari

> **Prototype - mock data.** All vehicle records, owners, phone numbers, parking spots/counts, NPR fine rates, and violation logs in this repository are completely fake. Real vehicle owner lookup in Nepal would require official government/DoTM permission, proper legal authorization, and privacy safeguards.

**Tagline:** *Warn first, fine only when it's fair.*

Park Prahari is a student hackathon prototype for the **E-Governance** category (Nepal). It detects illegal parking and footpath obstruction in Kathmandu, sends a polite bilingual (**Nepali + English**) warning pointing drivers to the nearest **5 free** legal parking spots, auto-cancels if they leave in time, and only escalates to the officer dashboard with photo proof when the vehicle stays.

## Three Goals

1. **Enforce Fairly** — warn drivers first with a configurable countdown (default 10s), auto-cancel if they move, and require human officer review (Approve / Reject).
2. **Guide Smartly** — help drivers find parking before they even leave (*"Where do you want to go?"*) and include the nearest **5 free** demo parking places by distance (Haversine) in every warning.
3. **Plan with Data** — feed approved violations into a live OpenStreetMap + Leaflet hotspot heatmap and a 7-day municipality planning report.

## Features Built

- **"Where do you want to go?"** parking finder on the home page (`/index.html`) — English & Nepali, autocomplete over 62 built-in Kathmandu landmarks (zero paid geocoding), "Use my location" button, click-on-map picker, 5 nearest parking cards with walking time estimates, connecting lines on the map, and a friendly fallback message if nearby spots are full.
- **35 demo Kathmandu parking places** (`/parking.html`) across 25 areas (Thamel, New Road, Durbar Marg, Ason, Indra Chowk, Putalisadak, Kamaladi, Baneshwor, Maitighar, Teku, Kalimati, Kalanki, Koteshwor, Balkhu, Lagankhel, Patan, Jawalakhel, Baluwatar, Lazimpat, Chabahil, Boudha, Maharajgunj, Bagbazar, Tripureshwor, Sundhara) with green/red markers, OSM **Directions** links, search, area filter, and **Free only** toggle.
- **Free OpenStreetMap maps (no API key)** — Leaflet JS/CSS, `leaflet.heat`, marker icons, and `qrcode.min.js` saved locally in `frontend/vendor/` so the app loads quickly even on slow internet, with friendly fallback messages if background tiles fail to load.
- **English & Devanagari number plates** — single `normalise_plate()` function handling Latin (`Ba 1 Pa 1234`, `BA-01-PA-1234`), Devanagari (`बा १ प १२३४`), mixed forms, and positional OCR fixes (`O/0`, `I/1`, `Z/2`, `S/5`, `G/6`, `T/7`, `B/8`, `8A->BA`, `P4->PA`). EasyOCR configured for `['en', 'ne']` with 3-variant crop preprocessing. Clear bilingual not-found message with **Edit plate and retry** instead of creating fake violations.
- **Working Telegram Bot + Link Telegram page (`/telegram.html`)** — deep links (`t.me/<bot>?start=<PLATE>`) and local QR codes for each demo owner, `/api/telegram/status`, **Send test message**, and automatic **SMS preview** fallback if unconfigured or offline.
- **Check a Video (`/check-video.html`)** — interactive multi-zone drawing tool on frame 1 (drag points, undo/clear/close shape, red **No Parking** / orange **Footpath Blocked**, minutes allowed, side panel, save/load presets, live preview with bottom-centre wheel checks) + staged plate reading + manual drag-box fallback + 3-tier fuzzy DB match confirmation.
- **Officer dashboard (`/officer.html`)** — live OSM mini-map, photo proof, Approve/Reject, repeat offender count, nearest 5 free spots, flip Free/Full demo buttons, Simulate Detection, and 5s auto-refresh.
- **Hotspot heatmap (`/heatmap.html`)** — Leaflet.js + `leaflet.heat` with OSM tiles, zone hotspot pins, and green/red parking pins.
- **Weekly municipality report (`/report.html`)** — 7-day summary with AD/BS dates and Print/PDF export.
- **Bilingual EN / नेपाली toggle** across the UI and warnings.

## Honest Note on Number Plate Reading Accuracy

> **Nepali number plate reading is imperfect.** Real Kathmandu footage mixes embossed Latin plates, Devanagari plates, steep angles, shadows, motion blur, and small bike/scooter plates. Park Prahari **never pretends to be 100% accurate**:
> - Every reading displays the **plate crop**, **raw OCR text**, **normalised plate**, **confidence score**, and which method found the plate (`model` / `contour` / `manual`).
> - Fuzzy database matching compares normalised readings against the database using edit distance (`rapidfuzz` or `difflib`):
>   - **Above 90%**: auto-match.
>   - **70–90%**: asks *"Did you mean ...?"* with **Confirm / Edit**.
>   - **Below 70%**: shows *"No vehicle found in the database for this number plate"* / *"यो नम्बर प्लेट डाटाबेसमा फेला परेन"* with an edit box.
> - **No violation is ever created automatically from an unconfirmed low-confidence match.**

### Staged Plate Reading Pipeline (`detection/`)

1. **Vehicle detection & tracking** (`detection/vehicle_detector.py`): pretrained YOLO (car, motorcycle, bus, truck) with Ultralytics built-in tracking IDs.
2. **Plate localisation** (`detection/plate_locator.py` + `detection/plate_detector.py`): tries custom `detection/models/plate.pt` (if present) → ready-made **`open-image-models` ONNX plate detector** (`yolo-v9-t-384-license-plate-end2end`, lower vehicle crop then full vehicle crop then full frame) → EasyOCR text-region finder → classical OpenCV contour fallback (`2:1` to `5:1` ratio) → manual drag box (with **Lock plate** relative box reuse across frames of that vehicle).
   - **Licence note:** `open-image-models` (v0.6.0) Python code is **MIT License**. Its pretrained YOLOv9-tiny ONNX weights originate from `WongKinYiu/yolov9` (**GPL-3.0** architecture lineage); review that before any commercial redistribution.
3. **Preprocessing & two-line plates** (`detection/plate_preprocess.py`): padding, grayscale, upscale ≥300px wide, safe Hough deskew, CLAHE contrast, denoise/sharpen (`denoised_sharp` runs first), and adaptive threshold (3 variants). Squarish bike/scooter plates are automatically split into overlapping top & bottom halves, read separately, and joined before normalising.
4. **OCR** (`detection/plate_ocr_engine.py`): EasyOCR `['en', 'ne']` run across preprocessed variants (`A-Z0-9 ` allowlist on the English pass). Candidate scoring favours full alphanumeric plates over short digit-only fragments.
5. **Multi-frame voting** (`detection/plate_voter.py`): confidence-weighted voting per tracked vehicle across frames (lightly down-weighting short digit-only fragments).
6. **Normalisation** (`backend/services/nepal.py`): `normalise_plate()` handles Latin, Devanagari, mixed scripts, Devanagari digits, and position-aware OCR typos.
7. **Fuzzy matching** (`backend/services/plate_match.py`): edit-distance matching (`rapidfuzz` with `difflib` fallback) with safe confirmation tiers (`>90%` auto-match, `70–90%` confirm/edit, `<70%` not found).
8. **Startup preload & debug** (`detection/model_preloader.py`, `detection/debug_utils.py`): warms up YOLO, ONNX plate detector, and EasyOCR in the background on server start so pages show live readiness status and never silently hang. Enable `--debug`, `DEBUG_PLATES=1`, or the UI checkbox to dump crops under `debug/` (gitignored).

### Tests & Synthetic Evaluation

```bash
# Run unit tests (normalisation, fuzzy match, voting, 2-line split, lock plate, deskew guard)
python -m unittest tests/test_plates.py -v

# Generate synthetic Latin + Devanagari plates (1-line & 2-line, blur/tilt/dim/bright/noise)
python detection/generate_test_plates.py --out data/synthetic_plates

# Measure accuracy (plate found, characters correct, DB match, top mistakes, timing)
python detection/evaluate.py --folder data/synthetic_plates
```

> **Honest note:** Synthetic PIL plates are much cleaner than real Kathmandu street photos. Measured accuracy on our 24 synthetic plates (`en`/`ne`, `1line`/`2line`) was **23/24 (95.8%) exact**, **98.8% avg characters correct**, **24/24 (100%) DB auto+confirm**; real-world accuracy on dark, blurry, or steep-angle footage will be lower.

To train an optional custom YOLO plate detector later, see [docs/TRAIN_PLATE_MODEL.md](docs/TRAIN_PLATE_MODEL.md).

## Tech Stack

- **Detection:** Python, Ultralytics YOLO (pretrained `yolov8n.pt`, no custom training), OpenCV, EasyOCR (`['en', 'ne']` with manual fallback)
- **Backend:** FastAPI + SQLite
- **Frontend:** Plain HTML, CSS, JS (no build step), local Leaflet.js + `leaflet.heat` + `qrcode.min.js` in `frontend/vendor/`, served directly by FastAPI
- **Maps:** OpenStreetMap tiles (`tile.openstreetmap.org`, no API key, no billing)
- **Notifications:** Plain-HTTP Telegram Bot API polling worker (token in `.env` only) + stored SMS preview fallback

## Quick Setup

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
   > **Note about EasyOCR:** On some setups `pip install easyocr` pulls in `opencv-python-headless`, which can conflict with `opencv-python` GUI windows (`cv2.imshow`). If needed:
   > ```bash
   > pip install --no-deps easyocr && pip install shapely pyclipper python-bidi scikit-image ninja
   > ```
   > Or set `DISABLE_OCR=1` in `.env` to use manual plate entry immediately.

2. **Configure environment (optional for Telegram live alerts):**
   ```bash
   cp .env.example .env
   ```
   Edit `.env` to add `TELEGRAM_BOT_TOKEN` (never commit `.env`).

3. **Seed mock data (10 owners, 35 Kathmandu parking spots, 6 zones, sample history):**
   ```bash
   python data/seed.py --reset
   ```

4. **Run plate normalisation tests:**
   ```bash
   python -m unittest tests/test_plates.py -v
   ```

5. **Start the server (serves both API and frontend — do NOT open HTML files directly):**
   ```bash
   uvicorn backend.main:app --reload
   ```
   Open:
   - Home & destination finder: `http://127.0.0.1:8000/`
   - Parking list & map: `http://127.0.0.1:8000/parking.html`
   - Check a Video: `http://127.0.0.1:8000/check-video.html`
   - Officer dashboard: `http://127.0.0.1:8000/officer.html`
   - Hotspot heatmap: `http://127.0.0.1:8000/heatmap.html`
   - Weekly report: `http://127.0.0.1:8000/report.html`
   - Link Telegram (QR codes): `http://127.0.0.1:8000/telegram.html`
   - API docs (Swagger): `http://127.0.0.1:8000/docs`

## How to set up Telegram

1. Open Telegram, search **@BotFather**, send `/newbot`, choose a name and a username ending in `bot`.
2. Copy the token BotFather gives you.
3. Copy `.env.example` to `.env` and paste `TELEGRAM_BOT_TOKEN=...`.
4. Restart the server (`uvicorn backend.main:app --reload`).
5. Open the **Link Telegram** page (`http://127.0.0.1:8000/telegram.html`) and press **Start** on the bot from the phone that should receive the demo message (via the bot link or QR code). You can also just send `/start` and reply with a plate like `Ba 1 Pa 2345` or `बा १ प २३४५`.
6. Click **Send test message**.

> **Good to know:** Your computer needs internet access to reach Telegram's servers, and a Telegram bot **cannot** message anyone who has not pressed **Start** first. If Telegram is not configured or fails for any reason, Park Prahari automatically falls back to the bilingual **SMS preview** card so your demo still works.

## Detection & Demo Video Mode

- **Option A — No video at all (fastest for stage demo):**
  Click **Simulate Detection** on `/officer.html`, OR run:
  ```bash
  # Normal no-parking warning that stays & escalates
  python detection/run_camera.py --simulate --plate "Ba 1 Pa 2345" --zone Z1

  # Vehicle leaves in time -> auto-cancels!
  python detection/run_camera.py --simulate --plate "Ba 2 Pa 4480" --zone Z3 --leave-early
  ```

- **Option B — Check a Video page (`/check-video.html`):**
  Upload any phone/street clip (or drop a sample clip at `data/videos/demo.mp4`, which is ignored by git) and step through the full 7-step UI.

## 3 Minute Judge Demo Script

1. **Home page (`/`) — "Where do you want to go?"**
   - Introduce *Park Prahari: Warn first, fine only when it's fair.* Point out the **Demo prototype** badge.
   - Switch between **EN** and **नेपाली** in the top bar.
   - Type **Ason** or click **Civil Mall** in the destination box (or click anywhere on the map) to show the **5 nearest parking spots**, walking time estimates, connecting lines, and OSM **Directions** link.
2. **Parking page (`/parking.html`)**
   - Show all **35 demo parking spots** across 25 Kathmandu areas (green = free, red = full). Filter by area or toggle **Free only**.
   - Click **Mark Full** on a free lot to show live updates.
3. **Check a Video (`/check-video.html`)**
   - Show the 7-step pipeline with Nepali (`बा १ प २३४५`) or English (`Ba 1 Pa 2345`) plates.
   - Try an unknown plate like `Ba 99 Pa 9999` to show the clear bilingual not-found message (*"No vehicle found in the database for this number plate"* / *"यो नम्बर प्लेट डाटाबेसमा फेला परेन"*) with **Edit plate and retry** — no fake violation created!
4. **Link Telegram (`/telegram.html`)**
   - Show the live bot status, QR codes, and **Send test message** button (or the automatic **SMS preview** fallback if no token is set).
5. **Officer Dashboard (`/officer.html`) -> Heatmap (`/heatmap.html`) -> Weekly Report (`/report.html`)**
   - Click **Simulate Detection** (or review a pending item), expand the Nepali + English warning showing the **nearest 5 free parking spots** with distances, and click **Approve**.
   - Open **Heatmap** to show OSM tiles + density + green/red parking pins, then **Weekly Report** with AD/BS dates and **Print / Save PDF**.

## Project Layout

```text
Park-Prahari/
  README.md, PROGRESS.md, requirements.txt, .env.example, .gitignore
  tests/       (test_plates.py)
  docs/        (ARCHITECTURE.md, API.md)
  backend/     (main.py, db.py, routes/, services/)
  detection/   (detector.py, zones.py, plate_ocr.py, video_pipeline.py, run_camera.py)
  frontend/    (index.html, parking.html, check-video.html, officer.html, heatmap.html, report.html, telegram.html, css/, js/, vendor/, assets/)
  data/        (seed.py, zones_config.json, videos/.gitkeep)
  uploads/     (ignored violation snapshots)
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/API.md](docs/API.md) for more detail.

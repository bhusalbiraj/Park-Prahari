# Park Prahari

> **Prototype - mock data.** All vehicle records, owners, phone numbers, parking counts, and violation logs in this repository are completely fake. Real vehicle owner lookup in Nepal would require official government/DoTM permission, proper legal authorization, and privacy safeguards.

**Tagline:** *Warn first, fine only when it's fair.*

Park Prahari is a student hackathon prototype for the **E-Governance** category (Nepal). It detects illegal parking, footpath obstruction, and blocked ambulance lanes in Kathmandu, sends a bilingual (**Nepali + English**) warning pointing drivers to the nearest **free** legal parking spot, auto-cancels if they leave in time, and only escalates to the officer dashboard with photo proof when the vehicle stays (or immediately for ambulance lanes).

## Three Goals

1. **Enforce Fairly** — warn drivers first with a configurable countdown (default 10s), auto-cancel if they move, and require human officer review (Approve / Reject).
2. **Guide Smartly** — calculate the nearest **free** legal parking lot in Kathmandu by distance (Haversine) instead of sending drivers to a full lot.
3. **Plan with Data** — feed approved violations into a live Leaflet hotspot heatmap and a 7-day municipality planning report.

## Features Built

- No-parking zones with warn-first countdown (default `10s`, configurable)
- **Footpath Mode** zone type for vehicles blocking pedestrian walkways
- **Ambulance Lane Alert** zone type with **0s grace period** (instant top-priority officer alert)
- Repeat offender count shown live on every violation card
- Bilingual **Nepali + English** warning text (sent via Telegram Bot API for demo; labelled **"SMS-ready"** in the UI, with SMS preview saved on every violation)
- Legal parking finder with Kathmandu coordinates and a **Flip Free / Full** demo button
- Officer dashboard (`/officer.html`) with photo proof, Approve/Reject, filters, and 5-second auto-refresh
- Hotspot heatmap (`/heatmap.html`) using Leaflet.js + `leaflet.heat`
- Weekly municipality report (`/report.html`) with print/PDF export
- Clean Kathmandu-inspired landing page (`/index.html`)
- **Demo Mode**: play any recorded video file, click **Simulate Detection** in the dashboard, or run `--simulate` from the CLI with zero video required

## Tech Stack

- **Detection:** Python, Ultralytics YOLO (pretrained `yolov8n.pt`, no custom training), OpenCV, EasyOCR (with manual plate fallback)
- **Backend:** FastAPI + SQLite
- **Frontend:** Plain HTML, CSS, JS (no build step), Leaflet.js + `leaflet.heat`, served directly by FastAPI
- **Notifications:** Telegram Bot API (token in `.env` only) + stored SMS preview fallback

## Quick Setup

1. **Install dependencies** (already preinstalled in most dev setups except `fastapi`, `python-multipart`, `httpx`):
   ```bash
   pip install -r requirements.txt
   ```
   > **Note about EasyOCR:** On macOS, `pip install easyocr` may pull in `opencv-python-headless`, which can conflict with `opencv-python` GUI windows (`cv2.imshow`). If you already have `opencv-python`, install EasyOCR with:
   > ```bash
   > pip install --no-deps easyocr && pip install shapely pyclipper python-bidi scikit-image ninja
   > ```
   > Or skip EasyOCR for now and set `DISABLE_OCR=1` in `.env` (or pass `--manual-plate` / use fallback plates).

2. **Configure environment (optional for Telegram live alerts):**
   ```bash
   cp .env.example .env
   ```
   Edit `.env` to add your `TELEGRAM_BOT_TOKEN` (never commit `.env`).

3. **Seed mock data (10 owners, 5 Kathmandu parking spots, 5 zones, sample history):**
   ```bash
   python3 data/seed.py --reset
   ```

4. **Start the server (serves both API and frontend):**
   ```bash
   uvicorn backend.main:app --reload
   ```
   Open:
   - Landing page: `http://127.0.0.1:8000/`
   - Officer dashboard: `http://127.0.0.1:8000/officer.html`
   - Hotspot heatmap: `http://127.0.0.1:8000/heatmap.html`
   - Weekly report: `http://127.0.0.1:8000/report.html`
   - API docs (Swagger): `http://127.0.0.1:8000/docs`

## Setting Up Telegram Bot Demo (Optional)

1. Open Telegram and message **@BotFather** -> send `/newbot` -> copy the token.
2. Paste it into `.env` as `TELEGRAM_BOT_TOKEN=your_token_here`.
3. Every owner who wants live messages must open your bot in Telegram and press **Start** first.
4. Visit `http://127.0.0.1:8000/api/owners/telegram/recent-chats` to see their `chat_id`.
5. Link that `chat_id` to a mock owner:
   ```bash
   curl -X PATCH http://127.0.0.1:8000/api/owners/1/telegram \
     -H "Content-Type: application/json" \
     -d '{"telegram_chat_id": "123456789"}'
   ```
6. Optional: set `OFFICER_TELEGRAM_CHAT_ID` in `.env` to copy urgent Ambulance Lane alerts to an officer phone.

If no token is set, the app keeps working cleanly and saves the full Nepali + English SMS preview on every violation.

## Detection & Demo Video Mode

- **Option A — No video at all (safest for stage demo):**
  Click **Simulate Detection** on `/officer.html`, OR run:
  ```bash
  # Normal no-parking warning that stays & escalates
  python3 detection/run_camera.py --simulate --plate "BA 01 PA 1001" --zone Z1

  # Vehicle leaves in time -> auto-cancels!
  python3 detection/run_camera.py --simulate --plate "BA 01 PA 1002" --zone Z3 --leave-early

  # Ambulance lane -> instant officer alert (0s grace)
  python3 detection/run_camera.py --simulate --plate "BA 02 CHA 2045" --zone Z2 --instant
  ```

- **Option B — Recorded video file:**
  1. Place a sample street traffic clip at `data/videos/demo.mp4` (ignored by git).
  2. (Optional) Redraw zone polygons on the first frame:
     ```bash
     python3 detection/zones.py --draw --video data/videos/demo.mp4 --code Z1 --type no_parking
     ```
  3. Run the detector (downloads `yolov8n.pt` automatically on first run if online):
     ```bash
     python3 detection/run_camera.py --source data/videos/demo.mp4 --loop
     ```
     If weights fail to download offline, place `yolov8n.pt` in the project root or point `YOLO_MODEL` in `.env` to a local `.pt` file.

## 2–3 Minute Judge Demo Script

1. **Landing page (`/`)** — Introduce *"Park Prahari: Warn first, fine only when it's fair."* Call out the **Prototype - mock data** banner, Kathmandu's problem, and the three goals: **Enforce Fairly, Guide Smartly, Plan with Data**.
2. **Officer Dashboard (`/officer.html`) — Fair Warn-First & Auto-Cancel**
   - In **Demo Mode: Simulate Detection**, select `BA 01 PA 1002`, zone `Z3` (Footpath Mode), **uncheck** instant escalation, and click **Simulate Detection**.
   - Switch to the **Warning Timer** tab, expand the **Nepali + English SMS preview** showing the nearest free lot (`Putalisadak Star Mall Lot ~126m`).
   - Click **Vehicle Left (Cancel)** (or run `--leave-early` from CLI) to show the system does *not* fine drivers who move promptly.
3. **Emergency Mode — Ambulance Lane (0s Grace)**
   - Select `BA 02 CHA 2045`, zone `Z2` (Bir Hospital Ambulance Lane), click **Simulate Detection**.
   - Point out that it skips the grace period completely, pins to the top in red, shows the **repeat offender badge**, and displays the mock snapshot.
4. **Smart Parking Flip**
   - In **Legal Parking Finder**, select `Z1` (New Road) — it recommends **P1 Dharahara Underground Parking (~257m)**.
   - Click **Flip Full** on `P1`. Watch it immediately re-route to the next nearest **free** spot (skipping `P3` which is already full).
5. **Approve -> Heatmap -> Weekly Report**
   - Click **Approve Violation** on one pending card.
   - Open **Heatmap (`/heatmap.html`)** to show Kathmandu's live density map and green/brick parking pins.
   - Open **Weekly Report (`/report.html`)** to show zone rankings, repeat offenders, planning takeaways, and **Print / Save PDF**.

## Project Layout

```text
Park-Prahari/
  README.md, PROGRESS.md, requirements.txt, .env.example, .gitignore
  docs/        (ARCHITECTURE.md, API.md)
  backend/     (main.py, db.py, routes/, services/)
  detection/   (detector.py, zones.py, plate_ocr.py, run_camera.py)
  frontend/    (index.html, officer.html, heatmap.html, report.html, css/, js/)
  data/        (seed.py, zones_config.json, videos/.gitkeep)
  uploads/     (ignored violation snapshots)
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/API.md](docs/API.md) for more detail.

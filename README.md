# Park Prahari

Park Prahari is an e-governance platform that guides drivers to nearby legal parking, detects vehicles in no-parking zones, warns owners first, and supports officer-verified fines, with heatmaps and weekly reports for planning.

## Features

- **Destination parking finder** (`/`): Search Kathmandu places in English or Nepali, use your location, or click on the map to see the 5 nearest parking spots with walking time and OpenStreetMap directions.
- **Parking directory** (`/parking.html`): Browse 35 parking spots across 25 areas with search, area filter, free-only toggle, and live free/full updates.
- **Check a Video** (`/check-video.html`): Upload a street clip to detect vehicles across the full frame, read the number plate (English and Devanagari), match the owner, preview the bilingual alert, and list nearby free parking.
- **Officer dashboard** (`/officer.html`): Review pending warnings with photo proof and repeat counts, approve or reject records, toggle parking status, and auto-refresh every 5 seconds.
- **Hotspot heatmap** (`/heatmap.html`): View no-parking and footpath hotspots alongside parking markers on OpenStreetMap.
- **Weekly report** (`/report.html`): 7-day summary with AD and BS dates and print/PDF export.
- **Link Telegram** (`/telegram.html`): Connect owners via bot links or QR codes, send test alerts, and fall back to an SMS preview when Telegram is not configured.
- **Bilingual UI**: Switch between English and Nepali across all pages and warning messages.

## Tech Stack

- **Detection & OCR**: Python, Ultralytics YOLO (`yolov8n.pt`), OpenCV, ONNX plate detector (`open-image-models`), EasyOCR
- **Backend**: FastAPI, SQLite
- **Frontend**: HTML, CSS, JavaScript, local Leaflet.js + `leaflet.heat` + `qrcode.min.js`
- **Maps**: OpenStreetMap tiles
- **Alerts**: Telegram Bot API polling worker with stored SMS preview fallback

## Install and Run

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
   If you want to skip OCR and enter plates manually, set `DISABLE_OCR=1` in `.env`.

2. Create your `.env` file (optional, needed for Telegram alerts):
   ```bash
   cp .env.example .env
   ```

3. Seed the local database:
   ```bash
   python data/seed.py --reset
   ```

4. Run the tests:
   ```bash
   python -m unittest tests/test_plates.py -v
   ```

5. Start the server:
   ```bash
   uvicorn backend.main:app --reload
   ```
   Open `http://127.0.0.1:8000/`. API docs are available at `http://127.0.0.1:8000/docs`.

## Telegram Setup

1. Open Telegram, search **@BotFather**, send `/newbot`, and copy the token.
2. Add `TELEGRAM_BOT_TOKEN=your_token` to `.env`.
3. Restart the server.
4. Open `http://127.0.0.1:8000/telegram.html`, scan a QR code or open the bot link on your phone, and tap **Start**.
5. Click **Send test message** to verify delivery. If Telegram is not configured or unreachable, warnings are still saved as an SMS preview.

## Project Structure

```text
Park-Prahari/
  README.md
  requirements.txt
  .env.example
  .gitignore
  backend/      FastAPI app, database helpers, routes, and services
  detection/    YOLO, plate detection, OCR, preprocessing, and video pipeline
  frontend/     HTML, CSS, JS, vendor libraries, and assets/logo.png
  data/         Seed script, config files, and local SQLite database
  docs/         API.md, ARCHITECTURE.md, TRAIN_PLATE_MODEL.md
  tests/        Unit tests for plate matching and preprocessing
  uploads/      Saved snapshots and uploaded clips (gitignored)
```

## Notes

- All vehicle owners, plates, parking spots, counts, and fine amounts in this repository are sample data.
- Set `SAVED_RESULTS=1` in `.env` to return pre-saved results from `data/saved_results.json` for matching test clips (off by default).
- See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/API.md](docs/API.md) for technical details.

# Park Prahari

Park Prahari is an e-governance platform for Kathmandu that guides drivers to nearby legal parking, detects vehicles parked in no-parking zones or on footpaths, and warns owners first before escalating to officer review. Approved violations feed into a hotspot map and weekly summary report to help plan better parking and street signage.

## Features

- Destination parking finder on the home page with Kathmandu landmarks, current location, and map tap support.
- Parking page with search, area filter, free/full status, and OpenStreetMap directions.
- Check a Video page with a 7-step progress view showing vehicle detection, plate reading, owner lookup, bilingual warning preview (5-minute move deadline), and nearby parking.
- Officer dashboard to review pending cases, approve or reject violations, check repeat history, and manage parking status.
- Hotspot heatmap and printable weekly summary report with AD and BS dates.
- Telegram bot integration for sending Nepali and English warnings, with SMS preview fallback when Telegram is not set up.
- English and Nepali language switch across the UI.

## Tech Stack

- **Backend:** FastAPI, SQLite, Python
- **Detection & OCR:** Ultralytics YOLO (`yolov8n.pt`), OpenCV, `open-image-models` (ONNX), EasyOCR (`en`, `ne`), `rapidfuzz`
- **Frontend:** HTML, CSS, vanilla JS, Leaflet + `leaflet.heat` + OpenStreetMap tiles, `qrcode.js`
- **Alerts:** Telegram Bot API (plain HTTP via `requests`) with stored SMS preview fallback

## Install and Run

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
   If EasyOCR's OpenCV dependency conflicts with `opencv-python`, install EasyOCR without deps:
   ```bash
   pip install --no-deps easyocr && pip install shapely pyclipper python-bidi scikit-image ninja
   ```

2. Create a local `.env` file (optional, needed only for live Telegram alerts):
   ```bash
   cp .env.example .env
   ```

3. Seed the local SQLite database:
   ```bash
   python data/seed.py --reset
   ```

4. Start the server:
   ```bash
   uvicorn backend.main:app --reload
   ```

5. Open `http://127.0.0.1:8000/`.
   - Parking list & map: `/parking.html`
   - Check a Video: `/check-video.html`
   - Officer dashboard: `/officer.html`
   - Hotspot heatmap: `/heatmap.html`
   - Weekly report: `/report.html`
   - Link Telegram: `/telegram.html`
   - API docs: `/docs`

Run tests:
```bash
python -m unittest tests/test_plates.py -v
```

## Telegram Setup

1. Open Telegram, search for `@BotFather`, send `/newbot`, and copy the token.
2. Add `TELEGRAM_BOT_TOKEN=your_token` to `.env` and restart the server.
3. Open `/telegram.html`, scan a QR code or open the bot link on your phone, and press **Start** (or send your plate number).
4. Click **Send test** to confirm delivery. Without a token, the app falls back to SMS preview cards.

## Project Structure

```text
Park-Prahari/
  backend/     FastAPI app, SQLite setup, routes, and services
  detection/   YOLO vehicle detection, plate reading, OCR, and video pipeline
  frontend/    HTML, CSS, JS, local Leaflet/QR assets, and logo folder
  data/        Seed script, zone config, and sample plate files
  docs/        API, architecture, and optional plate-model training notes
  tests/       Unit tests for plate normalization, matching, and voting
  uploads/     Runtime snapshots (ignored by git)
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/API.md](docs/API.md) for more details.

## Sample Data Note

All vehicle records, owner names, phone numbers, parking spots, fine amounts, and violation logs in this repository are sample data. Real vehicle owner lookup in Nepal would require official government/DoTM authorization and privacy safeguards.

# Park Prahari

> **Prototype - mock data.** All vehicle records, owners, phone numbers, and violation logs in this repository are completely fake. Real vehicle ownership data would require official government/DoTM permission and proper privacy controls.

**Tagline:** *Warn first, fine only when it's fair.*

Park Prahari is a student hackathon prototype for the E-Governance category (Nepal). It uses computer vision to detect vehicles parked inside no-parking zones, footpath corridors, and ambulance lanes in Kathmandu, sends a bilingual (Nepali + English) warning first with the nearest **free** legal parking spot, and only escalates to the traffic officer dashboard if the vehicle does not leave within the grace period. Ambulance lanes skip the grace period and alert officers immediately.

## Three Goals

1. **Enforce Fairly** — warn drivers first with a configurable countdown (default 10s), auto-cancel if they move, and always require a human officer to approve or reject.
2. **Guide Smartly** — point drivers to the nearest open legal parking spot instead of just issuing a penalty.
3. **Plan with Data** — turn confirmed violations into a Kathmandu hotspot heatmap and a weekly municipality report.

## Tech Stack

- **Detection:** Python, Ultralytics YOLO (pretrained `yolov8n.pt`), OpenCV, EasyOCR (with manual plate fallback)
- **Backend:** FastAPI + SQLite
- **Frontend:** Plain HTML, CSS, JS (no build step) + Leaflet.js + leaflet.heat, served directly by FastAPI
- **Notifications:** Telegram Bot API for live hackathon demo ("SMS-ready" in the UI), with an SMS preview string saved on every violation

## Setup & Demo

Full setup instructions, Telegram BotFather steps, video demo steps, and the judge demo script will be added as each step is completed. See [PROGRESS.md](PROGRESS.md) for current build status.

# Park Prahari - Progress

Status tracker for the 13-step build plan.

## Next step
Step 2: Database schema and seed data

## Checklist

- [x] **1. Project skeleton, .gitignore, README, PROGRESS.md, requirements.txt**
  - [x] Created `.gitignore` (ignores `.env`, venv, `*.pt`, `__pycache__`, uploads, local DB, large videos)
  - [x] Created `requirements.txt` and `.env.example`
  - [x] Created folder structure (`backend/`, `detection/`, `frontend/`, `data/`, `docs/`)
  - [x] Created initial `README.md`, `PROGRESS.md`, `docs/ARCHITECTURE.md`, `docs/API.md`
- [ ] **2. Database schema and seed data**
- [ ] **3. Backend API with real SQLite logic**
- [ ] **4. Parking suggestion logic and repeat offender count**
- [ ] **5. Detection: YOLO on video, zone polygons, drawing zones, timer**
- [ ] **6. OCR plate reading with manual fallback, save violation photos**
- [ ] **7. Connect detection to backend (event + auto-cancel)**
- [ ] **8. Telegram warning (Nepali + English) and SMS preview fallback**
- [ ] **9. Officer dashboard**
- [ ] **10. Parking panel and demo flip button**
- [ ] **11. Heatmap and weekly report page**
- [ ] **12. Landing page and design polish**
- [ ] **13. Demo mode, simulate-detection button, README + demo script, final test**

## Known issues
- None yet. (`fastapi` and `easyocr` still need to be installed in the local Python environment.)

## How to run
Coming in step 3 once the FastAPI app is wired up.

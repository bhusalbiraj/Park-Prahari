# API Reference

Base URL: `http://127.0.0.1:8000`

Interactive docs are available at `http://127.0.0.1:8000/docs` when the server is running.

## Health
- `GET /health` — Returns `{ "status": "ok" }`
- `GET /api/health` — Returns app status

## Zones
- `GET /api/zones` — List enforcement zones (`no_parking`, `footpath`)
- `GET /api/zones/{zone_id}` — Fetch one zone
- `PATCH /api/zones/{zone_id}` — Update `warn_seconds` (0–300) or `active`

## Owners
- `GET /api/owners` — List owners with `approved_violations` count
- `GET /api/owners/match?plate=...` — Fuzzy-match a plate against the database
- `GET /api/owners/lookup?plate=...` — Look up an owner by normalized plate
- `PATCH /api/owners/{owner_id}/telegram` — Save `telegram_chat_id`
- `GET /api/owners/telegram/status` — Check whether `TELEGRAM_BOT_TOKEN` is configured
- `GET /api/owners/telegram/recent-chats` — Fetch recent Telegram chat IDs that started the bot

## Parking Spots
- `GET /api/parking` — List parking spots (supports `area`, `free_only`, `q`)
- `GET /api/parking/areas` — List distinct areas
- `GET /api/parking/nearest?lat=..&lng=..` or `?zone_code=Z1` — Find nearest free parking spots by Haversine distance
- `PATCH /api/parking/{spot_id}` — Set `{"is_free": true | false}`
- `POST /api/parking/{spot_id}/toggle` — Toggle a spot between free and full

## Video
- `GET /api/video/models-status` — Preload status for YOLO, plate detector, and OCR
- `POST /api/video/upload` — Upload a video clip and extract the first frame
- `POST /api/video/analyze-start` — Start background analysis (full frame as a single no-parking zone)
- `GET /api/video/analyze-status/{analysis_id}` — Poll analysis progress and results
- `POST /api/video/analyze-cancel/{analysis_id}` — Cancel a running analysis job
- `POST /api/video/manual-plate` — Crop and OCR a user-selected plate box
- `POST /api/video/confirm` — Confirm the plate and create a pending violation with warning preview

## Violations
- `GET /api/violations?status=pending&zone_type=footpath&limit=100` — List violations (newest first)
- `GET /api/violations/{id}` — Get a single violation
- `POST /api/violations` — Create a warning or pending violation
- `POST /api/violations/simulate` — Create a violation entry with a generated snapshot image
- `POST /api/violations/{id}/escalate` — Move a `warning` into `pending`
- `POST /api/violations/{id}/approve` — Approve a violation
- `POST /api/violations/{id}/reject` — Reject a violation
- `POST /api/violations/{id}/cancel` — Cancel a violation
- `POST /api/violations/cancel-by-track/{track_id}` — Cancel active warnings for a track ID
- `POST /api/violations/{id}/photo` — Upload JPEG/PNG evidence snapshot (`multipart/form-data`, field `file`)

## Telegram
- `GET /api/telegram/status` — Bot connection status
- `GET /api/telegram/links` — Per-owner deep links for `/start`
- `POST /api/telegram/test` — Send a test message (or return SMS preview fallback)

## Reports & Heatmap
- `GET /api/config` — Public config (fine amount and AD/BS date)
- `GET /api/stats` — Summary counters
- `GET /api/heatmap` — Weighted zone points for `leaflet.heat`
- `GET /api/report/weekly` — 7-day summary by area, type, and repeat offenders

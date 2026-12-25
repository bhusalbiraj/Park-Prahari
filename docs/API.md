# API Reference

Base URL (local): `http://127.0.0.1:8000`

Swagger docs are available at `http://127.0.0.1:8000/docs` while the server is running.

## Health & Config
- `GET /health` — Basic health check
- `GET /api/health` — App health check
- `GET /api/config` — Public UI config (default fine amount, AD/BS date, `warning_minutes`, `warning_seconds`)

## Zones
- `GET /api/zones` — List enforcement zones (`no_parking`, `footpath`)
- `GET /api/zones/{zone_id}` — Fetch one zone
- `PATCH /api/zones/{zone_id}` — Update `warn_seconds` (0–300) or `active`

## Owners
- `GET /api/owners` — List owners with `approved_violations` count
- `GET /api/owners/match?plate=...` — Fuzzy match a plate against registered owners
- `GET /api/owners/lookup?plate=...` — Look up an owner by normalized plate
- `PATCH /api/owners/{owner_id}/telegram` — Save `telegram_chat_id`
- `GET /api/owners/telegram/status` — Check whether `TELEGRAM_BOT_TOKEN` is configured
- `GET /api/owners/telegram/recent-chats` — List recent Telegram chats that started the bot

## Parking Spots
- `GET /api/parking` — List Kathmandu parking spots (supports `q`, `area`, `free_only`)
- `GET /api/parking/areas` — List parking areas
- `PATCH /api/parking/{spot_id}` — Set `{"is_free": true | false}`
- `POST /api/parking/{spot_id}/toggle` — Toggle a spot between free and full
- `GET /api/parking/nearest?lat=..&lng=..` or `?zone_code=Z1` — Find nearest free parking spots by Haversine distance

## Violations
- `GET /api/violations?status=pending&zone_type=footpath&limit=100` — List violations (newest first)
- `GET /api/violations/{id}` — Get one violation with owner, zone, and suggested spot details
- `POST /api/violations` — Create a warning (or immediate pending violation if `escalate_immediately: true`)
- `POST /api/violations/simulate` — Create a test violation with a generated snapshot
- `POST /api/violations/{id}/escalate` — Move a `warning` into `pending`
- `POST /api/violations/{id}/approve` — Approve a violation
- `POST /api/violations/{id}/reject` — Reject a violation
- `POST /api/violations/{id}/cancel` — Cancel a violation
- `POST /api/violations/cancel-by-track/{track_id}` — Cancel active warnings for a track ID within the `WARNING_MINUTES` window
- `POST /api/violations/{id}/photo` — Upload JPEG/PNG evidence snapshot (`multipart/form-data`, field `file`)

## Video Analysis
- `GET /api/video/models-status` — Preload status for YOLO, plate detector, and EasyOCR
- `POST /api/video/upload` — Upload a video and extract frame 0
- `POST /api/video/analyze-start` — Start background video analysis job
- `GET /api/video/analyze-status/{analysis_id}` — Poll progress and results
- `POST /api/video/analyze-cancel/{analysis_id}` — Cancel a running analysis job
- `POST /api/video/analyze` — Synchronous video analysis endpoint
- `POST /api/video/confirm` — Confirm a plate and save a violation

## Telegram
- `GET /api/telegram/status` — Bot connection status
- `GET /api/telegram/links` — Deep links (`t.me/<bot>?start=<PLATE>`) for each owner
- `POST /api/telegram/test` — Send a test message (falls back to SMS preview if unconfigured)

## Reports & Heatmap
- `GET /api/stats` — Summary counters for dashboard cards
- `GET /api/heatmap` — Weighted zone points for `leaflet.heat`
- `GET /api/report/weekly` — 7-day summary by zone, type, and repeat offenders

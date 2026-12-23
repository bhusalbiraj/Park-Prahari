# API Reference

Base URL (local): `http://127.0.0.1:8000`

Interactive Swagger docs are also available at `http://127.0.0.1:8000/docs` when the server is running.

> **Prototype - mock data.** All vehicle records, owners, phone numbers, and violation logs returned here are fake.

## Health
- `GET /api/health` — Returns `{ "status": "ok", "app": "Park Prahari", "mock_data": true }`

## Zones
- `GET /api/zones` — List all 5 enforcement zones (`no_parking`, `footpath`, `ambulance_lane`)
- `GET /api/zones/{zone_id}` — Fetch one zone
- `PATCH /api/zones/{zone_id}` — Update `warn_seconds` (0–300, locked to `0` for `ambulance_lane`) or `active`

## Owners (Mock DB)
- `GET /api/owners` — List all mock owners with `approved_violations` count
- `GET /api/owners/lookup?plate=BA%2001%20PA%201001` — Look up a mock owner by normalized plate
- `PATCH /api/owners/{owner_id}/telegram` — Save `telegram_chat_id` after the user presses Start on the bot
- `GET /api/owners/telegram/status` — Check whether `TELEGRAM_BOT_TOKEN` is set in `.env` (never leaks the token)
- `GET /api/owners/telegram/recent-chats` — Fetch recent Telegram chat IDs that pressed Start on the bot

## Parking Spots
- `GET /api/parking` — List all 5 Kathmandu parking spots with `is_free` status
- `PATCH /api/parking/{spot_id}` — Set `{"is_free": true | false}`
- `POST /api/parking/{spot_id}/toggle` — Flip a spot between free and full (demo button)
- `GET /api/parking/nearest?lat=..&lng=..` or `?zone_code=Z1` — Find nearest **free** legal parking spot by Haversine distance, plus `all_ranked`

## Violations
- `GET /api/violations?status=pending&zone_type=footpath&limit=100` — List violations (urgent `ambulance_lane` pending items sorted first)
- `GET /api/violations/{id}` — Get a single violation with owner, zone, and suggested spot details
- `POST /api/violations` — Create a warning (or instant pending alert if `ambulance_lane` or `escalate_immediately: true`)
- `POST /api/violations/simulate` — Demo mode shortcut: create a violation with a generated mock JPEG photo snapshot
- `POST /api/violations/{id}/escalate` — Move a `warning` into `pending`
- `POST /api/violations/{id}/approve` — Officer approves violation (updates repeat count, heatmap, report)
- `POST /api/violations/{id}/reject` — Officer rejects violation
- `POST /api/violations/{id}/cancel` — Cancel a violation (e.g., vehicle left in time)
- `POST /api/violations/cancel-by-track/{track_id}` — Auto-cancel active warnings for a YOLO `track_id`
- `POST /api/violations/{id}/photo` — Upload JPEG/PNG evidence snapshot (`multipart/form-data`, field `file`)

## Reports & Heatmap
- `GET /api/stats` — Summary counters for dashboard cards
- `GET /api/heatmap` — Weighted zone points for Leaflet.heat
- `GET /api/report/weekly` — 7-day summary by zone, zone type, and repeat offenders

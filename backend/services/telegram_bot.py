"""Lightweight Telegram Bot API polling worker for Park Prahari.

Uses plain HTTP calls (`requests`) so no extra bot framework is required.
Runs as a background daemon thread inside FastAPI's lifespan when
`TELEGRAM_BOT_TOKEN` is set in `.env`.

Supported messages from drivers:
- `/start <PLATE>` (deep link: https://t.me/<bot>?start=BA1PA2345)
- `/start` (asks the driver to reply with their number plate)
- `<PLATE>` (any plain text message matching a demo owner plate)
"""

from __future__ import annotations

import threading
import time

import requests

from backend.db import get_connection
from backend.services.nepal import normalise_plate
from backend.services.notifications import get_bot_token, send_telegram_message

API_BASE = "https://api.telegram.org/bot"


class TelegramBotWorker:
    def __init__(self) -> None:
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._offset = 0
        self._bot_username: str | None = None
        self._bot_name: str | None = None
        self._state: str = "missing_token"  # missing_token | ready | invalid_token | network_error
        self._last_error: str | None = None
        self._last_checked: float = 0.0
        self._token_cache: str = ""

    def _set_state(self, state: str, error: str | None = None, username: str | None = None, name: str | None = None) -> None:
        with self._lock:
            self._state = state
            self._last_error = error
            if username is not None:
                self._bot_username = username
            if name is not None:
                self._bot_name = name
            self._last_checked = time.time()

    def check_token(self, force: bool = False) -> dict:
        """Verify TELEGRAM_BOT_TOKEN using Telegram's getMe endpoint (never exposes token)."""
        token = get_bot_token()
        if not token:
            self._token_cache = ""
            self._set_state("missing_token", "TELEGRAM_BOT_TOKEN is empty in .env. SMS preview fallback is active.", username="", name="")
            return self.get_status(refresh=False)

        with self._lock:
            recent = (time.time() - self._last_checked) < 15 and token == self._token_cache and not force
            if recent:
                return self._status_snapshot(token)

        self._token_cache = token
        try:
            res = requests.get(f"{API_BASE}{token}/getMe", timeout=6)
            data = res.json() if res.content else {}
            if res.status_code == 200 and data.get("ok"):
                info = data.get("result") or {}
                self._set_state(
                    "ready",
                    None,
                    username=info.get("username") or "",
                    name=info.get("first_name") or "Park Prahari Bot",
                )
            elif res.status_code in (401, 404):
                self._set_state(
                    "invalid_token",
                    "The Telegram bot token looks invalid or revoked. Copy a fresh token from @BotFather into .env and restart the server.",
                    username="",
                    name="",
                )
            else:
                desc = data.get("description") or f"HTTP {res.status_code}"
                self._set_state("network_error", f"Telegram replied with an error: {desc}")
        except requests.RequestException:
            self._set_state(
                "network_error",
                "Could not reach api.telegram.org. Check your computer's internet connection. SMS preview fallback is active.",
            )
        return self._status_snapshot(token)

    def _status_snapshot(self, token: str) -> dict:
        with self._lock:
            running = bool(self._thread and self._thread.is_alive())
            state = self._state
            username = self._bot_username or ""
            bot_name = self._bot_name or ""
            last_error = self._last_error

        messages = {
            "missing_token": "Telegram bot token is not set yet. Add TELEGRAM_BOT_TOKEN in .env and restart the server.",
            "invalid_token": last_error or "Telegram bot token is invalid.",
            "network_error": last_error or "Cannot reach Telegram right now.",
            "ready": f"Bot @{username} is connected and listening for /start messages." if username else "Telegram bot is connected.",
        }
        return {
            "configured": bool(token),
            "ok": state == "ready",
            "status": state,
            "message": messages.get(state, last_error or state),
            "bot_username": username,
            "bot_name": bot_name,
            "bot_url": f"https://t.me/{username}" if username else "",
            "polling_active": running,
            "label": "SMS-ready (Telegram demo bot)",
        }

    def get_status(self, refresh: bool = True) -> dict:
        if refresh:
            return self.check_token(force=False)
        return self._status_snapshot(get_bot_token())

    def _link_chat_to_plate(self, chat_id: str, raw_plate: str) -> tuple[bool, dict | None, str]:
        """Normalise `raw_plate`, link `chat_id` to matching owner in SQLite, return (linked, owner_dict, key)."""
        key = normalise_plate(raw_plate)
        if not key:
            return False, None, ""
        conn = get_connection()
        try:
            owner = conn.execute("SELECT * FROM owners WHERE plate_key = ?", (key,)).fetchone()
            if not owner:
                return False, None, key
            conn.execute(
                "UPDATE owners SET telegram_chat_id = ? WHERE id = ?",
                (str(chat_id), owner["id"]),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM owners WHERE id = ?", (owner["id"],)).fetchone()
            return True, dict(updated), key
        finally:
            conn.close()

    def handle_update(self, upd: dict) -> None:
        """Process one Telegram update dict (safe to call in unit tests)."""
        msg = upd.get("message") or upd.get("edited_message") or {}
        chat = msg.get("chat") or {}
        chat_id = chat.get("id")
        text = (msg.get("text") or "").strip()
        if chat_id is None or not text:
            return

        cid = str(chat_id)
        if text.lower().startswith("/start"):
            parts = text.split(maxsplit=1)
            if len(parts) > 1 and parts[1].strip():
                plate_arg = parts[1].strip()
                ok, owner, key = self._link_chat_to_plate(cid, plate_arg)
                if ok and owner:
                    send_telegram_message(
                        cid,
                        f"नमस्ते! पार्क प्रहरी डेमो अलर्ट सफलतापूर्वक जोडियो।\n"
                        f"सवारी नं.: {owner['plate']} ({owner.get('plate_ne', '')})\n\n"
                        f"Namaste! Your phone is now linked to {owner['plate']} ({owner['full_name']}) for Park Prahari demo warnings.",
                    )
                else:
                    send_telegram_message(
                        cid,
                        f"No vehicle found in the database for this number plate ({key or plate_arg}).\n"
                        f"यो नम्बर प्लेट डाटाबेसमा फेला परेन। कृपया सही नम्बर प्लेट पठाउनुहोस् (उदाहरण: Ba 1 Pa 2345)।",
                    )
            else:
                send_telegram_message(
                    cid,
                    "नमस्ते! पार्क प्रहरी (डेमो) मा स्वागत छ।\n"
                    "कृपया आफ्नो सवारीको नम्बर प्लेट पठाउनुहोस् (उदाहरण: Ba 1 Pa 2345 वा बा १ प २३४५)।\n\n"
                    "Namaste! Welcome to Park Prahari (Demo).\n"
                    "Please reply with your vehicle number plate to link alerts (e.g. Ba 1 Pa 2345).",
                )
            return

        # Plain text message after /start -> treat as a plate number
        if not text.startswith("/"):
            ok, owner, key = self._link_chat_to_plate(cid, text)
            if ok and owner:
                send_telegram_message(
                    cid,
                    f"जोडियो! {owner['plate']} ({owner.get('plate_ne', '')}) को लागि पार्क प्रहरी डेमो सूचना अब यहाँ आउनेछ।\n\n"
                    f"Linked! Demo warnings for {owner['plate']} will now arrive in this chat.",
                )
            else:
                send_telegram_message(
                    cid,
                    f"No vehicle found in the database for this number plate ({key or text}).\n"
                    f"यो नम्बर प्लेट डाटाबेसमा फेला परेन।",
                )

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            token = get_bot_token()
            if not token:
                self._set_state("missing_token", "TELEGRAM_BOT_TOKEN is empty in .env.")
                self._stop_event.wait(10)
                continue

            status = self.check_token(force=False)
            if not status["ok"]:
                # Back off gently when token is invalid or offline
                self._stop_event.wait(20)
                continue

            try:
                res = requests.get(
                    f"{API_BASE}{token}/getUpdates",
                    params={"offset": self._offset, "timeout": 15},
                    timeout=22,
                )
                if res.status_code != 200:
                    self._stop_event.wait(8)
                    continue
                data = res.json()
                if not data.get("ok"):
                    self._stop_event.wait(8)
                    continue
                for upd in data.get("result", []):
                    upd_id = upd.get("update_id")
                    if upd_id is not None:
                        self._offset = max(self._offset, int(upd_id) + 1)
                    try:
                        self.handle_update(upd)
                    except Exception:
                        pass
            except requests.RequestException:
                self._set_state(
                    "network_error",
                    "Lost connection to Telegram temporarily. Will retry automatically.",
                )
                self._stop_event.wait(10)

    def start(self) -> None:
        token = get_bot_token()
        if not token:
            self._set_state("missing_token", "TELEGRAM_BOT_TOKEN is empty in .env.")
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._poll_loop, name="telegram-bot-poller", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)


bot_worker = TelegramBotWorker()

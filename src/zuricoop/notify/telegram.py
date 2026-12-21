"""Telegram alerts with inline buttons, and reading the user's button presses."""

from __future__ import annotations

import html
import json
import logging
import os

import httpx

from ..models import Listing
from ..runner import Alert
from ..store import Store

log = logging.getLogger(__name__)
API = "https://api.telegram.org/bot{token}/{method}"


class Telegram:
    def __init__(self, token: str, chat_id: str):
        self.token = token
        self.chat_id = chat_id
        self.client = httpx.Client(timeout=30)

    @classmethod
    def from_env(cls) -> Telegram | None:
        token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
        return cls(token, chat) if token and chat else None

    def _call(self, method: str, payload: dict) -> dict:
        resp = self.client.post(API.format(token=self.token, method=method), json=payload)
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method} failed: {data.get('description')}")
        return data

    def send(self, text: str, buttons: list[list[dict]] | None = None) -> None:
        payload = {
            "chat_id": self.chat_id,
            "text": text[:4000],
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": buttons}
        self._call("sendMessage", payload)

    def send_alert(self, alert: Alert) -> None:
        if alert.kind == "listing" and alert.listing:
            text, buttons = format_listing(alert.listing)
            self.send(text, buttons)
        elif alert.kind == "project" and alert.project:
            p = alert.project
            bits = [f"🏗 <b>{html.escape(p.org_name)}</b>: {html.escape(p.name)}"]
            if p.flats:
                bits.append(f"{p.flats} flats")
            if p.letting_start:
                bits.append(f"letting: {html.escape(p.letting_start)}")
            if p.move_in:
                bits.append(f"move-in: {html.escape(p.move_in)}")
            self.send("\n".join(bits), [[{"text": "Open", "url": p.source_url}]])
        else:
            icon = "⚠️" if alert.kind == "health" else "🔔"
            buttons = [[{"text": "Open", "url": alert.url}]] if alert.url else None
            self.send(f"{icon} {html.escape(alert.text)}", buttons)

    def poll_callbacks(self, store: Store) -> list[tuple[str, str]]:
        """Read button presses since the last poll; returns (action, listing_id) pairs."""
        offset = store.meta.get("telegram_offset", 0)
        data = self._call("getUpdates", {"offset": offset, "timeout": 0,
                                         "allowed_updates": ["callback_query"]})
        actions: list[tuple[str, str]] = []
        for update in data.get("result", []):
            store.meta["telegram_offset"] = update["update_id"] + 1
            cq = update.get("callback_query")
            if not cq or str(cq.get("message", {}).get("chat", {}).get("id")) != str(self.chat_id):
                continue
            action, _, listing_id = (cq.get("data") or "").partition(":")
            listing = store.listings.get(listing_id)
            if listing is None:
                continue
            if action == "skip":
                listing.user_state = "skipped"
            elif action == "apply":
                listing.user_state = "apply_requested"
            actions.append((action, listing_id))
            try:
                self._call("answerCallbackQuery", {"callback_query_id": cq["id"],
                                                   "text": f"{action}: noted"})
            except RuntimeError as exc:  # stale callbacks cannot be answered; harmless
                log.info("%s", exc)
        return actions


def _chf(value: float | None) -> str:
    return f"CHF {value:,.0f}".replace(",", "'") if value else "?"


def format_listing(listing: Listing) -> tuple[str, list[list[dict]]]:
    e = html.escape
    head = f"🏠 <b>{e(listing.org_name)}</b>"
    if listing.score is not None:
        head += f"  ·  score {listing.score:g}"
    lines = [head]
    where = ", ".join(x for x in [listing.address, listing.municipality] if x)
    if where:
        lines.append(e(where))
    facts = []
    if listing.rooms:
        facts.append(f"{listing.rooms:g} rooms")
    if listing.area_m2:
        facts.append(f"{listing.area_m2:g} m²")
    if listing.rent_gross:
        facts.append(f"{_chf(listing.rent_gross)} gross")
    elif listing.rent_net:
        facts.append(f"{_chf(listing.rent_net)} net")
    if listing.subsidy != "unknown":
        facts.append(listing.subsidy)
    if facts:
        lines.append(" · ".join(facts))
    dates = []
    if listing.available_from:
        dates.append(f"from {e(listing.available_from)}")
    if listing.deadline:
        dates.append(f"<b>apply by {e(listing.deadline)}</b>")
    if listing.lottery:
        dates.append("lottery")
    if dates:
        lines.append(" · ".join(dates))
    if listing.notes:
        lines.append(f"<i>{e(listing.notes[:300])}</i>")
    warnings = [r[6:] for r in listing.reasons if r.startswith("warn: ")]
    if warnings:
        lines.append("⚠️ " + e("; ".join(warnings)))
    buttons = [[
        {"text": "Open", "url": listing.apply_url or listing.source_url},
        {"text": "Apply", "callback_data": f"apply:{listing.id}"[:64]},
        {"text": "Skip", "callback_data": f"skip:{listing.id}"[:64]},
    ]]
    return "\n".join(lines), buttons


def dump_alert(alert: Alert) -> str:
    """Plain-text rendering for dry runs and logs."""
    if alert.listing:
        text, _ = format_listing(alert.listing)
        return json.dumps({"kind": alert.kind, "text": text}, ensure_ascii=False)
    return json.dumps({"kind": alert.kind, "text": alert.text, "url": alert.url}, ensure_ascii=False)

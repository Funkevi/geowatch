"""Push alerts to the user: phone/desktop push, chat webhook (Slack/Teams/Discord/Google Chat)
and Telegram.

The dashboard itself also shows every alert live and can raise desktop notifications.
"""

from __future__ import annotations

import logging

import requests

from . import store
from .config import settings as env

log = logging.getLogger(__name__)

ICON = {"cyclone": "🌀", "storm": "⛈️", "flood": "🌊", "river_flood": "🌊", "heavy_rain": "🌧️",
        "windstorm": "💨", "earthquake": "📳", "volcano": "🌋",
        "wildfire": "🔥", "drought": "☀️", "landslide": "⛰️", "mining": "⛏️",
        "deforestation": "🌳", "flooding": "🌊", "burn_scar": "🔥"}
LEVEL_WORD = {"red": "SEVERE", "orange": "WARNING", "yellow": "WATCH", "green": "INFO"}


def should_notify(e: dict, prefs: dict) -> bool:
    lv = store.LEVELS
    threshold = prefs["area_min_level"] if e.get("aoi_id") else prefs["global_min_level"]
    if threshold == "off":
        return False
    return lv.index(e["level"]) >= lv.index(threshold)


def format_text(e: dict) -> str:
    head = f"{ICON.get(e['kind'], '⚠️')} [{LEVEL_WORD.get(e['level'], e['level'])}] {e['title']}"
    if e.get("escalated"):
        head += " (upgraded)"
    lines = [head]
    if e.get("details"):
        lines.append(e["details"])
    if e.get("url"):
        lines.append(e["url"])
    return "\n".join(lines)


def push_payload(e: dict) -> dict:
    """Phone/desktop notification for one event."""
    title = f"{ICON.get(e['kind'], '⚠️')} {LEVEL_WORD.get(e['level'], '')}: {e['title']}"
    if e.get("escalated"):
        title += " (upgraded)"
    body = e.get("details") or ""
    if e.get("aoi_name"):
        body = f"📍 {e['aoi_name']}. {body}"
    view = f"/?view=area&aoi={e['aoi_id']}" if e.get("aoi_id") else f"/?view=live&event={e['id']}"
    return {"title": title[:120], "body": body[:240], "tag": f"gw{e['id']}", "level": e["level"],
            "url": view}


def send(text: str, prefs: dict | None = None) -> dict:
    prefs = prefs or store.get_settings()
    result = {}
    hook = prefs.get("webhook_url") or env.alert_webhook
    if hook:
        try:
            r = requests.post(hook, json={"text": text, "content": text}, timeout=15)
            result["webhook"] = r.ok or f"HTTP {r.status_code}"
        except Exception as exc:
            result["webhook"] = str(exc)[:150]
    if prefs.get("telegram_token") and prefs.get("telegram_chat_id"):
        try:
            r = requests.post(f"https://api.telegram.org/bot{prefs['telegram_token']}/sendMessage",
                              json={"chat_id": prefs["telegram_chat_id"], "text": text,
                                    "disable_web_page_preview": True}, timeout=15)
            result["telegram"] = r.ok or f"HTTP {r.status_code}: {r.text[:120]}"
        except Exception as exc:
            result["telegram"] = str(exc)[:150]
    return result


def deliver(events: list[dict]):
    """Send push notifications for new/escalated events that pass the user's thresholds."""
    if not events:
        return
    prefs = store.get_settings()
    picked = [e for e in events if should_notify(e, prefs)]
    if not picked:
        return
    order = store.LEVELS
    picked.sort(key=lambda e: -order.index(e["level"]))
    has_channel = bool(prefs.get("webhook_url") or env.alert_webhook
                       or (prefs.get("telegram_token") and prefs.get("telegram_chat_id")))
    if has_channel:
        for e in picked[:10]:
            send(format_text(e), prefs)
        if len(picked) > 10:
            send(f"…and {len(picked) - 10} more alerts. Open GeoWatch to see them all.", prefs)
    subs = store.list_push_subs()
    if subs:
        from . import push
        for e in picked[:5]:
            push.send(push_payload(e), subs)
        if len(picked) > 5:
            push.send({"title": f"GeoWatch: {len(picked) - 5} more alerts", "tag": "gw-more",
                       "body": "Open GeoWatch to see them all.", "url": "/?view=live"}, subs)
    store.mark_notified([e["id"] for e in picked])

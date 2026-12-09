"""Web Push: notifications on phones and desktops where GeoWatch is installed as an app.

Works on Android (Chrome, Edge, Firefox, Samsung Internet), desktop browsers, and iPhone/iPad
(iOS 16.4+, only after "Add to Home Screen"). Browsers only allow push from pages served over
HTTPS or from localhost.

The VAPID key pair that identifies this server to the push services is created on first use
and kept in data/vapid_private.pem. Do not share that file; deleting it unsubscribes every device.
"""

from __future__ import annotations

import base64
import json
import logging
import threading

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from . import store
from .config import settings

log = logging.getLogger(__name__)
_lock = threading.Lock()
_vapid: Vapid | None = None


def _key() -> Vapid:
    global _vapid
    with _lock:
        if _vapid is None:
            path = settings.data_dir / "vapid_private.pem"
            if path.exists():
                _vapid = Vapid.from_file(str(path))
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                v = Vapid()
                v.generate_keys()
                v.save_key(str(path))
                _vapid = v
                log.info("Created a new Web Push key at %s", path)
        return _vapid


def public_key() -> str:
    """Base64url public key for the browser's PushManager.subscribe(applicationServerKey)."""
    raw = _key().public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def send(payload: dict, subs: list[dict] | None = None) -> dict:
    """Push one notification to every subscribed device. Returns {"sent": n, "failed": n}."""
    subs = store.list_push_subs() if subs is None else subs
    sent = failed = 0
    data = json.dumps(payload)
    for s in subs:
        info = {"endpoint": s["endpoint"], "keys": {"p256dh": s["p256dh"], "auth": s["auth"]}}
        try:
            webpush(info, data, vapid_private_key=_key(),
                    vapid_claims={"sub": settings.push_contact}, ttl=12 * 3600, timeout=15)
            sent += 1
        except WebPushException as exc:
            code = getattr(exc.response, "status_code", None)
            if code in (404, 410):  # the device unsubscribed or the app was removed
                store.remove_push_sub(s["endpoint"])
                log.info("Removed expired push subscription (%s)", code)
            else:
                failed += 1
                log.warning("Push failed (%s): %s", code, str(exc)[:200])
        except Exception as exc:  # network errors must never break the alert loop
            failed += 1
            log.warning("Push failed: %s", str(exc)[:200])
    return {"sent": sent, "failed": failed}

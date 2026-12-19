"""Opt-in, time-limited Render smoke diagnostic. Never consume the outbox."""
import re
import secrets
import time

from . import mail


def run(mode, url, secret, until):
    if mode != "smoke" or not re.fullmatch(r"[0-9]{10}", until):
        return
    if not 0 < int(until) - time.time() <= 900:
        return
    if len(secret) < 32 or not re.fullmatch(r"https://script\.google\.com/macros/s/[\w-]+/exec", url):
        return "configuration"
    try:
        result = mail.dispatch(url, secret, job=secrets.token_hex(16), kind="probe", email="", body="")
    except Exception:
        # A provider failure must not prevent startup or expose a request URL.
        return "unavailable"
    return result if result in ("ready", "quota") else "review"

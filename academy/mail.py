"""Send a signed, single-recipient message to REP's Apps Script over HTTPS."""
from hashlib import sha256
import hmac
import json
import time
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

def dispatch(url, secret, *, job, kind, email, body):
    payload = json.dumps({
        "id": job, "kind": kind, "to": email, "body": body, "timestamp": int(time.time())
    }, ensure_ascii=False, separators=(",", ":"))
    signature = hmac.new(secret.encode(), payload.encode(), sha256).hexdigest()
    request = Request(url, json.dumps({"payload": payload, "signature": signature}).encode(),
                      {"Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(request, timeout=22) as result:
            if urlsplit(result.url).hostname not in {"script.google.com", "script.googleusercontent.com"}:
                return "review"
            reply = json.loads(result.read(4097))
        if reply.get("id") == job:
            if kind == "probe":
                if reply.get("ok") is True and reply.get("probe") is True:
                    if reply.get("available") is True:
                        return "ready"
                    if reply.get("available") is False:
                        return "quota"
                return "review"
            if reply.get("ok") is True:
                return "accepted"
            if reply.get("error") in {"busy", "quota"}:
                return "queued"
    except (OSError, ValueError, AttributeError):
        pass
    return "review"

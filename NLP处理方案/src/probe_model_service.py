"""Check the configured provider without printing any credentials."""
import json
import os
import urllib.request
import urllib.error

token = os.environ.get("ANTHROPIC_AUTH_TOKEN", "")
request = urllib.request.Request(
    "https://api.deepseek.com/models",
    headers={"Authorization": "Bearer " + token},
)
try:
    with urllib.request.urlopen(request, timeout=25) as response:
        data = json.load(response)
    print(json.dumps({"ok": True, "models": [x.get("id") for x in data.get("data", [])]}))
except urllib.error.HTTPError as exc:
    body = exc.read().decode("utf-8", errors="replace")
    print(json.dumps({"ok": False, "status": exc.code, "detail": body.replace(token, "[redacted]")[:500]}))
except Exception as exc:
    print(json.dumps({"ok": False, "error": type(exc).__name__, "detail": str(exc).replace(token, "[redacted]")[:300]}))

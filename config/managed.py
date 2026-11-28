import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else (Path(__file__).resolve().parents[1])
)


def managed_cleanup(path=ROOT / "managed-cleanup.json"):
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
        endpoint, token = settings["endpoint"], settings["access_token"]
        url = urlsplit(endpoint)
        if (
            url.scheme == "https"
            and url.hostname
            and not url.username
            and not url.password
            and not url.query
            and not url.fragment
            and url.path == "/cleanup"
            and len(token) >= 32
            and token.isascii()
            and token.isalnum()
        ):
            return endpoint, token
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None

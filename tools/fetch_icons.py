#!/usr/bin/env python3
"""Fetch the app's icons from Icons8 (iOS line style, free PNG at 96 px) into web/icons8/.

    python tools/fetch_icons.py

Icons8's free license allows PNGs up to 100 px with a visible link to icons8.com (the sidebar shows one)
and does not allow redistributing the files, so web/icons8/ is git-ignored and each clone fetches its own.
Without the folder the app falls back to its built-in open-source icons."""
import json
import sys
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "web" / "icons8"
STYLE, SIZE = "ios", 96
ICONS = {  # app name -> Icons8 name
    "grid": "four-squares", "users": "user-group-man-man", "building": "company", "inbox": "inbox", "megaphone": "megaphone",
    "calendar": "calendar", "chart": "combo-chart", "heart": "like", "history": "time-machine", "bell": "bell", "clock": "clock",
    "message": "chat-message", "x": "multiply", "check": "checkmark", "alert": "error", "chevron": "forward", "send": "paper-plane",
    "pen": "edit", "shield": "shield", "shieldOff": "delete-shield", "reset": "refresh", "play": "play", "download": "download",
    "dollar": "us-dollar-circled", "mic": "microphone", "plus": "plus-math", "menu": "menu", "copy": "copy", "keyboard": "keyboard",
    "volume": "speaker", "stop": "stop", "search": "search",
}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    got = {}
    for app_name, i8 in ICONS.items():
        url = f"https://img.icons8.com/{STYLE}/{SIZE}/{i8}.png"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "qwell-hub-icon-fetch/1.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read()
            if not data.startswith(b"\x89PNG"):
                raise ValueError("not a PNG")
            (OUT / f"{app_name}.png").write_bytes(data)
            got[app_name] = f"{app_name}.png"
        except Exception as e:  # keep going: missing icons fall back to the built-in set
            print(f"skipped {app_name} ({i8}): {e}", file=sys.stderr)
    (OUT / "manifest.json").write_text(json.dumps({"source": "Icons8", "style": STYLE, "icons": got}, indent=1))
    print(f"Fetched {len(got)} of {len(ICONS)} icons into {OUT.relative_to(OUT.parent.parent)}")


if __name__ == "__main__":
    main()

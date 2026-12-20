#!/usr/bin/env python3
"""Poll the Cloudflare Worker for the newest uploaded image and show it on the frame.

Configuration comes from environment variables (see frame.env.example):
    FRAME_URL       base URL of the Worker, e.g. https://frame.wagli.workers.dev
    FRAME_TOKEN     device token (same value as the Worker's FRAME_TOKEN secret)
    POLL_INTERVAL   seconds between checks (default 60)
    PORTRAIT        "1" if the frame is mounted upright (default 0)
    STATE_DIR       where the current image is kept (default ~/.local/state/inky-frame)
"""

import json
import logging
import os
import pathlib
import sys
import time

import requests

import show_image

log = logging.getLogger("inky-frame")


class Poller:
    def __init__(self) -> None:
        self.base = os.environ["FRAME_URL"].rstrip("/")
        self.interval = int(os.environ.get("POLL_INTERVAL", "60"))
        self.portrait = os.environ.get("PORTRAIT", "0") == "1"
        self.state_dir = pathlib.Path(os.environ.get("STATE_DIR", "~/.local/state/inky-frame")).expanduser()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = self.state_dir / "state.json"
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {os.environ['FRAME_TOKEN']}"

    def current_key(self) -> str | None:
        try:
            return json.loads(self.state_file.read_text())["key"]
        except (FileNotFoundError, KeyError, ValueError):
            return None

    def check_once(self) -> None:
        r = self.session.get(f"{self.base}/api/latest", timeout=30)
        r.raise_for_status()
        latest = r.json()
        key = latest.get("key")
        if not key or key == self.current_key():
            return

        log.info("New image: %s", key)
        r = self.session.get(f"{self.base}/api/image/{key}", timeout=120)
        r.raise_for_status()
        tmp = self.state_dir / "download.tmp"
        tmp.write_bytes(r.content)

        img = show_image.prepare(tmp, portrait=self.portrait)
        tmp.replace(self.state_dir / "current")
        log.info("Refreshing display")
        show_image.show(img)
        # Only remember the key once the image is actually on screen.
        self.state_file.write_text(json.dumps(latest))
        log.info("Done")

    def run(self) -> None:
        log.info("Polling %s every %ds", self.base, self.interval)
        while True:
            try:
                self.check_once()
            except Exception:
                log.exception("Poll failed")
            time.sleep(self.interval)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stdout)
    Poller().run()
    return 0


if __name__ == "__main__":
    sys.exit(main())

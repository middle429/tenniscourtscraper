"""空き状況を取得し、一覧 HTML の更新と新しい空きの通知を行う。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import notifier
import render
import scraper

ROOT = Path(__file__).parent
STATE_PATH = ROOT / "data" / "state.json"
HTML_PATH = ROOT / "docs" / "index.html"


def main() -> int:
    prev = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.exists() else None
    curr = scraper.scrape()

    openings = notifier.find_new_openings(prev, curr)
    print(f"{curr['fetched_at']} slots={len(curr['slots'])} new_openings={len(openings)}")

    webhook = os.environ.get("DISCORD_WEBHOOK_URL")
    if openings:
        messages = notifier.format_message(openings, os.environ.get("PAGE_URL"))
        if webhook:
            notifier.send_discord(webhook, messages)
        else:
            print("DISCORD_WEBHOOK_URL が未設定のため通知を表示のみします:\n" + "\n".join(messages))

    STATE_PATH.parent.mkdir(exist_ok=True)
    STATE_PATH.write_text(json.dumps(curr, ensure_ascii=False, indent=1), encoding="utf-8")
    HTML_PATH.parent.mkdir(exist_ok=True)
    HTML_PATH.write_text(render.render(curr), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

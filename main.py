"""空き状況を取得し、一覧 HTML の更新と新しい空きの通知を行う。"""
from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import notifier
import render
import scraper

ROOT = Path(__file__).parent
STATE_PATH = ROOT / "data" / "state.json"
HTML_PATH = ROOT / "docs" / "index.html"
WATCH_PATH = ROOT / "watch_dates.txt"  # 重点監視日(watch_ui.py で編集、1 行 1 日)
WINDOW_DAYS = 7  # 予約サイトの 1 週間表示の範囲
NORMAL_INTERVAL = timedelta(minutes=25)  # 15 分おきのタスクのうち、通常時は約 30 分おきに取得する


def load_watch_dates(path: Path = WATCH_PATH) -> set[date]:
    if not path.exists():
        return set()
    dates = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            dates.add(date.fromisoformat(line.strip()))
        except ValueError:
            continue
    return dates


def focus_active(watch: set[date], today: date) -> bool:
    """重点監視日が今日から 1 週間の範囲に入っているか。"""
    return any(0 <= (d - today).days < WINDOW_DAYS for d in watch)


def should_skip(prev: dict | None, active: bool, now: datetime) -> bool:
    """重点監視中でなく、前回の取得から間もない回は取得を省く。"""
    if active or not prev:
        return False
    return now - datetime.fromisoformat(prev["fetched_at"]) < NORMAL_INTERVAL


def main() -> int:
    prev = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.exists() else None
    now = datetime.now(scraper.JST)
    watch = load_watch_dates()
    if should_skip(prev, focus_active(watch, now.date()), now):
        print(f"{now.isoformat(timespec='seconds')} skip (重点監視日なし)")
        return 0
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
    HTML_PATH.write_text(render.render(curr, {d.isoformat() for d in watch}), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

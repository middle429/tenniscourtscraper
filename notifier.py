"""前回取得分との差分から新しく空いた枠を検出し、Discord に通知する。"""
from __future__ import annotations

import json
import urllib.request
from datetime import date

BOOKABLE_DAY = {"○", "△", "×"}  # 申込期間内を示す日単位の記号
WEEKDAYS = "月火水木金土日"
DISCORD_LIMIT = 1900
RESERVE_URL = "https://www2.pf489.com/ichihara/web/"


def _open_keys(state: dict) -> set[tuple]:
    return {
        (s["facility"], s["date"], s["court"], s["time"])
        for s in state.get("slots", [])
        if s["status"] == "○"
    }


def find_new_openings(prev: dict | None, curr: dict) -> list[dict]:
    """前回は空いていなかったが今回空いた枠を返す。

    前回すでに申込期間内だった日だけを対象にする(初回実行や、
    表示期間に新しく入った日・受付開始直後の日を一斉に通知しないため)。
    """
    if not prev:
        return []
    watched = {
        (f["name"], d)
        for f in prev.get("facilities", [])
        for d, status in f["days"].items()
        if status in BOOKABLE_DAY
    }
    # 期間外(－)でも時間帯別の状況を取得済みの日(当日など)は対象にする
    watched |= {(s["facility"], s["date"]) for s in prev.get("slots", [])}
    before = _open_keys(prev)
    return [
        s
        for s in curr["slots"]
        if s["status"] == "○"
        and (s["facility"], s["date"]) in watched
        and (s["facility"], s["date"], s["court"], s["time"]) not in before
    ]


def _label_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.month}/{d.day}({WEEKDAYS[d.weekday()]})"


def format_message(openings: list[dict], page_url: str | None = None) -> list[str]:
    """Discord の文字数上限に収まるよう分割したメッセージを返す。"""
    grouped: dict[tuple, list[str]] = {}
    def start_minutes(time: str) -> int:
        h, m = time.split("～")[0].split(":")
        return int(h) * 60 + int(m)

    for s in sorted(openings, key=lambda s: (s["date"], s["facility"], start_minutes(s["time"]), s["court"])):
        grouped.setdefault((s["date"], s["facility"], s["time"]), []).append(s["court"].replace("コート", ""))

    lines = [f"🎾 テニスコートに空きが出ました ({len(openings)}枠)"]
    for (d, facility, time), courts in grouped.items():
        lines.append(f"・{_label_date(d)} {time} {facility} {'/'.join(courts)}コート")
    lines.append(f"予約: {RESERVE_URL}")
    if page_url:
        lines.append(f"一覧: {page_url}")

    messages, buf = [], ""
    for line in lines:
        if len(buf) + len(line) + 1 > DISCORD_LIMIT:
            messages.append(buf)
            buf = ""
        buf += line + "\n"
    messages.append(buf)
    return messages


def send_discord(webhook_url: str, messages: list[str]) -> None:
    for content in messages:
        req = urllib.request.Request(
            webhook_url,
            data=json.dumps({"content": content}).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "tennis-court-watcher"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30):
            pass

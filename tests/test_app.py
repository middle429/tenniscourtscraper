import sys
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import notifier
import render
import scraper

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def page():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page()
        pg.route("**/*", lambda route: route.abort())  # 外部へは通信しない
        yield pg
        browser.close()


def _load(page, name):
    page.set_content((FIXTURES / name).read_text(encoding="utf-8"), wait_until="domcontentloaded")


def test_parse_daily_only_tennis_rows(page):
    _load(page, "shisetsubetsu.html")
    rows = page.evaluate(scraper.PARSE_DAILY_JS, scraper.ROOM_KEYWORDS)
    names = [r["name"] for r in rows]
    assert names == ["臨海第１庭球場", "臨海第２庭球場", "八幡庭球場"]
    assert rows[0]["park"] == "市原緑地運動公園"
    days = rows[0]["days"]
    assert len(days) == 7
    assert days[0]["date"] == "2026-12-07" and days[0]["status"] == "－"
    assert all(d["status"] in {"○", "△", "×", "－"} for d in days)


def test_parse_slots(page):
    _load(page, "jikantai.html")
    slots = page.evaluate(scraper.PARSE_SLOTS_JS)
    first = [s for s in slots if s["facility"] == "臨海第１庭球場" and s["date"] == "2026-12-08"]
    assert len(first) == 36  # 6コート × 6枠
    a = {s["time"]: s["status"] for s in first if s["court"] == "Ａコート"}
    assert a["9:00～11:00"] == "×"
    assert a["17:00～19:00"] == "メンテ"
    b = {s["time"]: s["status"] for s in first if s["court"] == "Ｂコート"}
    assert b["11:00～13:00"] == "○"


def _state(days, slots):
    return {
        "fetched_at": "2026-12-07T20:00:00+09:00",
        "facilities": [{"park": "P", "name": "F", "days": days}],
        "slots": [
            {"park": "P", "facility": "F", "date": d, "time": t, "court": c, "status": st}
            for d, t, c, st in slots
        ],
    }


def test_no_notification_on_first_run():
    curr = _state({"2026-12-08": "○"}, [("2026-12-08", "9:00～11:00", "Ａコート", "○")])
    assert notifier.find_new_openings(None, curr) == []


def test_detects_newly_opened_slot():
    prev = _state({"2026-12-08": "△"}, [("2026-12-08", "9:00～11:00", "Ａコート", "×"),
                                         ("2026-12-08", "11:00～13:00", "Ａコート", "○")])
    curr = _state({"2026-12-08": "△"}, [("2026-12-08", "9:00～11:00", "Ａコート", "○"),
                                         ("2026-12-08", "11:00～13:00", "Ａコート", "○")])
    got = notifier.find_new_openings(prev, curr)
    assert [(s["time"], s["court"]) for s in got] == [("9:00～11:00", "Ａコート")]


def test_detects_opening_on_previously_full_day():
    prev = _state({"2026-12-08": "×"}, [])
    curr = _state({"2026-12-08": "△"}, [("2026-12-08", "9:00～11:00", "Ｂコート", "○")])
    assert len(notifier.find_new_openings(prev, curr)) == 1


def test_ignores_days_new_to_window_or_outside_period():
    prev = _state({"2026-12-08": "－"}, [])
    curr = _state({"2026-12-08": "○", "2026-12-14": "○"},
                  [("2026-12-08", "9:00～11:00", "Ａコート", "○"),
                   ("2026-12-14", "9:00～11:00", "Ａコート", "○")])
    assert notifier.find_new_openings(prev, curr) == []


def test_format_message_groups_and_splits():
    openings = [
        {"facility": "F", "date": "2026-12-12", "time": "9:00～11:00", "court": c, "status": "○"}
        for c in ("Ａコート", "Ｂコート")
    ]
    msgs = notifier.format_message(openings, "https://example.com/")
    assert len(msgs) == 1
    assert "12/12(土) 9:00～11:00 F Ａ/Ｂコート" in msgs[0]
    many = openings * 200
    assert all(len(m) <= 2000 for m in notifier.format_message(many))


def test_render_contains_facilities_and_open_cells():
    curr = _state({"2026-12-08": "△", "2026-12-09": "×"},
                  [("2026-12-08", "9:00～11:00", "Ａコート", "○"),
                   ("2026-12-08", "9:00～11:00", "Ｂコート", "×")])
    html = render.render(curr)
    assert html.startswith("<!DOCTYPE html>")
    assert "1面" in html and "満" in html and "12/9(水)" in html


def test_detects_opening_on_same_day_outside_period():
    prev = _state({"2026-12-08": "－"}, [("2026-12-08", "9:00～11:00", "Ａコート", "×")])
    curr = _state({"2026-12-08": "－"}, [("2026-12-08", "9:00～11:00", "Ａコート", "○")])
    assert len(notifier.find_new_openings(prev, curr)) == 1


def test_render_shows_slots_on_same_day_outside_period():
    curr = _state({"2026-12-08": "－", "2026-12-09": "－"},
                  [("2026-12-08", "9:00～11:00", "Ａコート", "○")])
    html = render.render(curr)
    assert '<td class="open">1面' in html
    assert '<span class="note">期間外</span>' in html
    assert 'colspan="1">期間外</td>' in html


def test_watch_dates_and_skip(tmp_path):
    from datetime import date, datetime

    import main

    path = tmp_path / "watch_dates.txt"
    path.write_text("2026-12-13\nbad\n\n", encoding="utf-8")
    watch = main.load_watch_dates(path)
    assert watch == {date(2026, 12, 13)}
    assert main.focus_active(watch, date(2026, 12, 8))
    assert not main.focus_active(watch, date(2026, 12, 6))  # まだ 1 週間の範囲外
    assert not main.focus_active(watch, date(2026, 12, 14))  # 過ぎた日

    prev = {"fetched_at": "2026-12-08T08:06:00+09:00"}
    soon = datetime.fromisoformat("2026-12-08T08:21:00+09:00")
    later = datetime.fromisoformat("2026-12-08T08:36:00+09:00")
    assert main.should_skip(prev, False, soon)
    assert not main.should_skip(prev, False, later)
    assert not main.should_skip(prev, True, soon)
    assert not main.should_skip(None, False, soon)


def test_render_marks_watch_dates():
    curr = _state({"2026-12-08": "×", "2026-12-09": "×"}, [])
    html = render.render(curr, {"2026-12-09"})
    assert "★12/9(水)" in html and "★12/8" not in html

import json
import sys
import threading
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app
import main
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


def test_watch_dates(tmp_path):
    path = tmp_path / "watch_dates.txt"
    path.write_text("2026-12-13\nbad\n\n", encoding="utf-8")
    watch = main.load_watch_dates(path)
    assert watch == {date(2026, 12, 13)}
    assert main.focus_active(watch, date(2026, 12, 8))
    assert not main.focus_active(watch, date(2026, 12, 6))  # まだ 1 週間の範囲外
    assert not main.focus_active(watch, date(2026, 12, 14))  # 過ぎた日

    main.save_watch_dates(watch | {date(2026, 12, 1)}, date(2026, 12, 8), path)
    assert main.load_watch_dates(path) == watch


NOW = datetime.fromisoformat("2026-12-08T09:00:00+09:00")


@pytest.fixture
def monitor(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "load_watch_dates", set)
    monkeypatch.setattr(app, "log", lambda message: None)
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"fetched_at": NOW.isoformat(), "facilities": [], "slots": []}), encoding="utf-8")
    calls = []
    m = app.Monitor(check=lambda: calls.append(1) or True, settings_path=tmp_path / "s.json", state_path=state)
    m.calls = calls
    return m


def test_monitor_interval(monitor, monkeypatch):
    assert not monitor.step(NOW + timedelta(minutes=29))
    assert monitor.step(NOW + timedelta(minutes=30))
    assert not monitor.step(NOW + timedelta(minutes=46))
    monkeypatch.setattr(app, "load_watch_dates", lambda: {date(2026, 12, 10)})
    assert monitor.step(NOW + timedelta(minutes=46))


def test_monitor_stop_is_remembered(monitor):
    monitor.set_enabled(False)
    assert not monitor.step(NOW + timedelta(hours=5))
    monitor.request_check()  # 停止中でも「今すぐ確認」はできる
    assert monitor.step(NOW + timedelta(hours=5))
    assert len(monitor.calls) == 1
    assert not app.Monitor(settings_path=monitor.settings_path, state_path=monitor.state_path).enabled


def test_monitor_continues_after_failure(monitor):
    def broken():
        raise OSError("x")

    monitor.check = broken
    assert monitor.step(NOW + timedelta(minutes=30)) and monitor.failed
    monitor.check = lambda: True
    assert not monitor.step(NOW + timedelta(minutes=31))
    assert monitor.step(NOW + timedelta(minutes=60)) and not monitor.failed


def test_server_rejects_other_sites(monitor):
    server = app.Server(("127.0.0.1", 0), BaseHTTPRequestHandler)
    port = server.server_address[1]
    server.RequestHandlerClass = app.make_handler(monitor, port)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def post(**headers):
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/enabled", data=b'{"enabled": false}',
                                     headers={"Content-Type": "application/json", **headers})
        try:
            with urllib.request.urlopen(req) as res:
                return res.status
        except urllib.error.HTTPError as e:
            return e.code

    try:
        assert post(Origin="https://example.com") == 403
        assert post(Host="example.com") == 403
        assert post(**{"Content-Type": "text/plain"}) == 403
        assert monitor.enabled
        assert post(Origin=f"http://127.0.0.1:{port}") == 200
        assert not monitor.enabled
    finally:
        server.shutdown()
        server.server_close()


def test_render_marks_watch_dates():
    curr = _state({"2026-12-08": "×", "2026-12-09": "×"}, [])
    html = render.render(curr, {"2026-12-09"})
    assert "★12/9(水)" in html and "★12/8" not in html

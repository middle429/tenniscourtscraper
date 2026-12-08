"""取得結果から 1 週間分の空き状況一覧 HTML を生成する。"""
from __future__ import annotations

from datetime import date, datetime
from html import escape

WEEKDAYS = "月火水木金土日"
DAY_LABEL = {"×": "満", "－": "期間外", "休館": "休館", "＊": "非公開"}

CSS = """
:root{--bg:#f6f7f9;--card:#fff;--text:#1d2330;--muted:#6b7280;--line:#e3e6eb;
--open:#d9f2e3;--open-text:#0f6b3a;--full:#f1f2f4;--full-text:#9aa1ab;--sat:#2563eb;--sun:#dc2626}
@media (prefers-color-scheme:dark){:root{--bg:#121417;--card:#1b1e23;--text:#e6e8eb;--muted:#9aa1ab;
--line:#2c3037;--open:#163b28;--open-text:#7ee0a7;--full:#202328;--full-text:#5f6670;--sat:#7aa7ff;--sun:#ff8080}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);
font-family:system-ui,-apple-system,"Hiragino Sans","Yu Gothic UI",sans-serif;line-height:1.5}
main{max-width:960px;margin:0 auto;padding:20px 16px 40px}
h1{font-size:1.35rem;margin:0 0 4px}
.meta{color:var(--muted);font-size:.85rem;margin:0 0 16px}
.meta a{color:inherit}
nav{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:16px}
nav a{font-size:.85rem;padding:4px 10px;border:1px solid var(--line);border-radius:999px;
color:var(--text);text-decoration:none;background:var(--card)}
section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;margin-bottom:16px}
h2{font-size:1.05rem;margin:0 0 2px}
.park{color:var(--muted);font-size:.8rem;margin:0 0 10px}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;min-width:520px;font-size:.85rem}
th,td{border:1px solid var(--line);padding:6px 4px;text-align:center;vertical-align:middle}
th{font-weight:600;background:var(--bg)}
th.date{white-space:nowrap;text-align:left;padding-left:8px;width:84px}
.sat{color:var(--sat)}.sun{color:var(--sun)}
td.open{background:var(--open);color:var(--open-text);font-weight:600}
td.full{background:var(--full);color:var(--full-text)}
td .courts{display:block;font-size:.72rem;font-weight:400}
th .note{display:block;font-size:.7rem;font-weight:400;color:var(--muted)}
.legend{color:var(--muted);font-size:.8rem;margin-top:8px}
"""


def _date_label(iso: str) -> tuple[str, str]:
    d = date.fromisoformat(iso)
    cls = "sat" if d.weekday() == 5 else "sun" if d.weekday() == 6 else ""
    return f"{d.month}/{d.day}({WEEKDAYS[d.weekday()]})", cls


def _short_court(court: str) -> str:
    return court.replace("コート", "")


def render(state: dict, watch: set[str] = frozenset()) -> str:
    fetched = datetime.fromisoformat(state["fetched_at"])
    slots_by_fac: dict[str, list[dict]] = {}
    for s in state["slots"]:
        slots_by_fac.setdefault(s["facility"], []).append(s)

    nav, sections = [], []
    for i, f in enumerate(state["facilities"]):
        name = f["name"]
        slots = slots_by_fac.get(name, [])
        times = list(dict.fromkeys(s["time"] for s in slots))
        courts = list(dict.fromkeys(s["court"] for s in slots))
        slot_days = {s["date"] for s in slots}
        cell: dict[tuple, list[str]] = {}
        for s in slots:
            if s["status"] == "○":
                cell.setdefault((s["date"], s["time"]), []).append(_short_court(s["court"]))

        head = "".join(f"<th>{escape(t.replace('～', '–'))}</th>" for t in times)
        rows = []
        for d, day_status in f["days"].items():
            label, cls = _date_label(d)
            if d in watch:
                label = "★" + label
            tds = []
            if day_status == "－" and d in slot_days:  # 期間外でも時間帯別の状況が取れた日(当日など)
                label += '<span class="note">期間外</span>'
            if (day_status in ("○", "△") or d in slot_days) and times:
                for t in times:
                    free = cell.get((d, t), [])
                    if free:
                        tds.append(
                            f'<td class="open">{len(free)}面<span class="courts">{escape(" ".join(free))}</span></td>'
                        )
                    else:
                        tds.append('<td class="full">×</td>')
            else:
                text = DAY_LABEL.get(day_status, day_status)
                tds.append(f'<td class="full" colspan="{max(len(times), 1)}">{escape(text)}</td>')
            rows.append(f'<tr><th class="date {cls}">{label}</th>{"".join(tds)}</tr>')

        anchor = f"f{i}"
        nav.append(f'<a href="#{anchor}">{escape(name)}</a>')
        court_note = f"コート: {escape(' '.join(_short_court(c) for c in courts))}" if courts else ""
        sections.append(
            f'<section id="{anchor}"><h2>{escape(name)}</h2>'
            f'<p class="park">{escape(f["park"])}　{court_note}</p>'
            f'<div class="scroll"><table><thead><tr><th class="date">日付</th>{head or "<th>状況</th>"}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div></section>'
        )

    return f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>市原市テニスコート空き状況</title>
<style>{CSS}</style></head>
<body><main>
<h1>市原市テニスコート空き状況（1週間）</h1>
<p class="meta">最終更新: {fetched:%Y/%m/%d %H:%M}　／
<a href="https://www2.pf489.com/ichihara/web/">予約サイトを開く</a></p>
<nav>{"".join(nav)}</nav>
{"".join(sections)}
<p class="legend">緑のマスは空きあり（面数と空いているコート名）。「満」はその日の空きなし、★は重点監視日（15分おきに確認）、「期間外」は申込期間外です（当日などで空きが表示される場合は、窓口・電話での予約になることがあります）。
予約が完了するまでの間に他の利用者に予約される場合があります。</p>
</main></body></html>
"""

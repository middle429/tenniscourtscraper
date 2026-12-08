"""市原市 公共施設予約システムからテニスコート(庭球場)の空き状況を取得する。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from playwright.sync_api import Page, sync_playwright

JST = timezone(timedelta(hours=9))
TOP_URL = "https://www2.pf489.com/ichihara/web/"
# テニスコートを持つ施設(カテゴリ → 施設選択画面のボタン名)
TARGETS = {
    "スポーツ施設": [
        "市原緑地運動公園", "八幡公園", "御影台公園", "ちはら台公園", "堂坂公園",
        "南総運動広場", "姉崎運動広場", "三和運動広場", "市津運動広場",
    ],
    "総合公園・文化の森・高滝湖畔公園": ["高滝湖畔公園"],
}
ROOM_KEYWORDS = ["庭球", "テニス"]
MAX_SELECT = 20  # サイト側の一度に選択できる上限
FORWARD = "input[name='ucPCFooter$btnForward']"
BACK = "input[name='ucPCFooter$btnBack']"

# 施設別空き状況(日単位)の表を読む
PARSE_DAILY_JS = r"""
(keywords) => {
  const clean = s => (s || '').replace(/ /g, ' ').trim();
  const out = [];
  document.querySelectorAll('table[id$="_dgTable"]').forEach(t => {
    const prefix = t.id.replace(/_dgTable$/, '');
    const park = clean(document.getElementById(prefix + '_lnkShisetsu')?.textContent);
    t.querySelectorAll('tr').forEach(tr => {
      let name = clean(tr.querySelector('span[id$="_lblShitsujou"]')?.textContent);
      if (!name || !keywords.some(k => name.includes(k))) return;
      if (name.startsWith('テニス')) name = park + name;  // 例: 高滝湖畔公園の「テニスコート」
      const days = [];
      tr.querySelectorAll('[id]').forEach(el => {
        const m = el.id.match(/_[bl](\d{4})(\d{2})(\d{2})$/);
        if (m) days.push({id: el.id, date: `${m[1]}-${m[2]}-${m[3]}`, status: clean(el.textContent)});
      });
      out.push({park, name, days});
    });
  });
  return out;
}
"""

# 時間帯別空き状況(コート×時間枠)の表を読む
PARSE_SLOTS_JS = r"""
() => {
  const clean = s => (s || '').replace(/ /g, ' ').replace(/\s+/g, '').trim();
  const out = [];
  document.querySelectorAll('table[id$="_dgTable"]').forEach(t => {
    const prefix = t.id.replace(/_dgTable$/, '');
    const park = clean(document.getElementById(prefix + '_lnkShisetsu')?.textContent);
    let facility = clean(document.getElementById(prefix + '_lblShitsujou')?.textContent);
    if (facility.startsWith('テニス')) facility = park + facility;
    const rows = [...t.rows];
    const head = [...rows[0].cells].map(c => clean(c.textContent));
    const m = head[0].match(/(\d{4})年(\d{1,2})月(\d{1,2})日/);
    if (!m) return;
    const date = `${m[1]}-${m[2].padStart(2, '0')}-${m[3].padStart(2, '0')}`;
    const times = head.slice(2);
    rows.slice(1).forEach(r => {
      const cells = [...r.cells].map(c => clean(c.textContent));
      const court = cells[0];
      cells.slice(2).forEach((status, i) => {
        out.push({park, facility, date, time: times[i], court, status});
      });
    });
  });
  return out;
}
"""


def _click(page: Page, selector: str) -> None:
    page.click(selector)
    page.wait_for_load_state()


def _open_daily_table(page: Page, category: str, parks: list[str]) -> None:
    page.goto(TOP_URL)
    _click(page, f"input[type=submit][value='{category}']")
    for park in parks:
        _click(page, f"input[type=submit][value='{park}']")
    _click(page, FORWARD)
    _click(page, "input[type=submit][value='1週間']")
    _click(page, "input[type=submit][value='全日']")
    _click(page, FORWARD)
    if "ShisetsubetsuAkiJoukyou" not in page.url:
        raise RuntimeError(f"施設別空き状況ページに到達できませんでした: {page.url}")


def _selected_count(page: Page) -> int:
    return page.evaluate(
        "() => [...document.querySelectorAll('table[id$=\"_dgTable\"] a')]"
        ".filter(a => a.textContent.includes('選択')).length"
    )


def _set_selection(page: Page, ids: list[str]) -> None:
    """選択状態を解除してから、指定セルだけを選択する。"""
    page.evaluate(
        "() => [...document.querySelectorAll('table[id$=\"_dgTable\"] a')]"
        ".filter(a => a.textContent.includes('選択')).forEach(a => DCC(a))"
    )
    page.evaluate("(ids) => ids.forEach(id => DCC(document.getElementById(id)))", ids)
    n = _selected_count(page)
    if n != len(ids):
        raise RuntimeError(f"セル選択に失敗しました (期待 {len(ids)} 件, 実際 {n} 件)")


def scrape() -> dict:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            facilities: list[dict] = []
            slots: list[dict] = []
            for category, parks in TARGETS.items():
                # 同じページで再度トップへ移動すると中断されるため、カテゴリごとに開き直す
                page = browser.new_page()
                page.on("dialog", lambda d: d.dismiss())
                _open_daily_table(page, category, parks)
                found = page.evaluate(PARSE_DAILY_JS, ROOM_KEYWORDS)
                facilities.extend(found)

                targets = [d["id"] for f in found for d in f["days"] if d["status"] in ("○", "△", "－")]
                for i in range(0, len(targets), MAX_SELECT):
                    _set_selection(page, targets[i : i + MAX_SELECT])
                    _click(page, FORWARD)
                    if "JikantaibetsuAkiJoukyou" not in page.url:
                        raise RuntimeError(f"時間帯別空き状況ページに到達できませんでした: {page.url}")
                    slots.extend(page.evaluate(PARSE_SLOTS_JS))
                    _click(page, BACK)
        finally:
            browser.close()

    return {
        "fetched_at": datetime.now(JST).isoformat(timespec="seconds"),
        "facilities": [
            {"park": f["park"], "name": f["name"], "days": {d["date"]: d["status"] for d in f["days"]}}
            for f in facilities
        ],
        "slots": slots,
    }

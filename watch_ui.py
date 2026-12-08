"""重点監視日を設定する小さなウィンドウ。チェックした日は 15 分おきに確認する。"""
from __future__ import annotations

import tkinter as tk
from datetime import date, datetime, timedelta

from main import WATCH_PATH, WINDOW_DAYS, load_watch_dates
from scraper import JST

SHOW_DAYS = 14
WEEKDAYS = "月火水木金土日"


def save_watch_dates(dates: set[date], today: date) -> list[date]:
    """過ぎた日を除いて保存し、保存した日付を返す。"""
    kept = sorted(d for d in dates if d >= today)
    WATCH_PATH.write_text("".join(f"{d.isoformat()}\n" for d in kept), encoding="utf-8")
    return kept


def main() -> None:
    today = datetime.now(JST).date()
    current = load_watch_dates()
    days = [today + timedelta(days=i) for i in range(SHOW_DAYS)]

    root = tk.Tk()
    root.title("重点監視日の設定")
    root.resizable(False, False)
    frame = tk.Frame(root, padx=16, pady=12)
    frame.pack()

    tk.Label(frame, text="15分おきに空きを確認する日にチェックしてください", font=("", 10, "bold")).pack(anchor="w")
    tk.Label(
        frame,
        text=f"※ 予約サイトの表示範囲のため、{WINDOW_DAYS}日以内に入った日から15分おきになります",
        fg="#6b7280",
    ).pack(anchor="w", pady=(0, 8))

    grid = tk.Frame(frame)
    grid.pack(anchor="w")
    vars_: dict[date, tk.BooleanVar] = {}
    for i, d in enumerate(days):
        var = tk.BooleanVar(value=d in current)
        vars_[d] = var
        color = "#2563eb" if d.weekday() == 5 else "#dc2626" if d.weekday() == 6 else "#1d2330"
        text = f"{d.month}/{d.day}({WEEKDAYS[d.weekday()]})" + ("  今日" if d == today else "")
        tk.Checkbutton(grid, text=text, variable=var, fg=color, anchor="w", width=14).grid(
            row=i % 7, column=i // 7, sticky="w", padx=(0, 16)
        )

    status = tk.Label(frame, text="", fg="#0f6b3a")
    status.pack(anchor="w", pady=(8, 0))

    def on_save() -> None:
        # 表示範囲外(15 日以上先)にすでに登録済みの日は残す
        selected = {d for d, v in vars_.items() if v.get()} | {d for d in current if d not in vars_}
        kept = save_watch_dates(selected, today)
        status.config(text="保存しました: " + ("、".join(f"{d.month}/{d.day}" for d in kept) or "なし"))

    buttons = tk.Frame(frame)
    buttons.pack(anchor="e", pady=(8, 0))
    tk.Button(buttons, text="保存", width=10, command=on_save).pack(side="left", padx=4)
    tk.Button(buttons, text="閉じる", width=10, command=root.destroy).pack(side="left")
    root.mainloop()


if __name__ == "__main__":
    main()

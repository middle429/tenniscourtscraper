# 市原市テニスコート空き状況ウォッチャー

[市原市 公共施設予約システム](https://www2.pf489.com/ichihara/web/) の「スポーツ施設」から、
テニスコート(庭球場)の 1 週間分の空き状況をコート × 2 時間枠単位で取得し、

- 一覧ページ (`docs/index.html`) を生成
- 前回から **新しく空いた枠** を Discord に通知

します。この PC で常駐アプリが 30 分ごと(重点監視日は 15 分ごと)に実行し、結果を GitHub に push して GitHub Pages で公開します。
(予約サイトが GitHub Actions の実行環境からの接続を受け付けないため、取得はローカルで行います)

対象: 臨海第１庭球場・臨海第２庭球場(市原緑地運動公園)、八幡庭球場、御影台庭球場、ちはら台庭球場、堂坂庭球場、
南総庭球場、姉崎庭球場、三和庭球場、市津庭球場(各運動広場)、高滝湖畔公園テニスコート

## 構成

| ファイル | 役割 |
| --- | --- |
| `scraper.py` | Playwright でサイトを操作して空き状況を取得 |
| `notifier.py` | 前回との差分検出と Discord 通知 |
| `render.py` | 一覧 HTML の生成 |
| `main.py` | 上記をまとめて実行し `data/state.json` と `docs/index.html` を更新 |
| `app.py` | 常駐アプリ。停止するまで定期確認を続け、操作画面を `http://127.0.0.1:8765/` で表示(この PC からのみ) |
| `ui.html` | 操作画面 |
| `tools/make_icon.py` | ショートカット用のテニスボールアイコン(`assets/`)を生成 |
| `run.ps1` | `app.py` から呼ぶ 1 回分の確認(取得 → コミット → push、ログは `logs/run.log`) |
| `.github/workflows/scrape.yml` | 手動実行用(GitHub 上からはサイトに接続できないため定時実行は無効) |

通知のルール:
- 初回実行時は通知しません(基準データの作成のみ)
- 前回すでに申込期間内だった日で、「×」から「○」に変わった枠だけ通知します
  (表示期間に新しく入った日や、受付開始直後の日は一斉通知しません)

## セットアップ

公開ページ: https://middle429.github.io/tenniscourtscraper/ (GitHub Pages、`main` ブランチの `/docs`)

1. **Discord Webhook を作成**: 通知したいサーバーのチャンネル設定 → 連携サービス → ウェブフック → 新しいウェブフック → URL をコピー
2. **Webhook URL をユーザー環境変数に登録** (PowerShell で実行。登録後にサインインし直すと確実に反映されます)

   ```powershell
   [Environment]::SetEnvironmentVariable("DISCORD_WEBHOOK_URL", "<コピーしたURL>", "User")
   ```

3. **常駐アプリをタスクスケジューラに登録して起動** (サインイン後 5 分以内に自動で起動し、落ちたときも 5 分以内に起動し直します)

   ```powershell
   $action = New-ScheduledTaskAction -Execute "C:\Users\cmonb\tenniscourtscraper\.venv\Scripts\pythonw.exe" -Argument "C:\Users\cmonb\tenniscourtscraper\app.py"
   $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)
   $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -MultipleInstances IgnoreNew
   Register-ScheduledTask -TaskName "TennisCourtWatcher" -Action $action -Trigger $trigger -Settings $settings -Force
   Start-ScheduledTask -TaskName "TennisCourtWatcher"
   ```

   アプリごと使うのをやめるとき: `Stop-ScheduledTask -TaskName "TennisCourtWatcher"; Unregister-ScheduledTask -TaskName "TennisCourtWatcher"`

4. **操作画面のショートカットをデスクトップに作成**

   ```powershell
   $s = (New-Object -ComObject WScript.Shell).CreateShortcut("$([Environment]::GetFolderPath('Desktop'))\市原市テニスコート空き監視.lnk")
   $s.TargetPath = "C:\Users\cmonb\tenniscourtscraper\.venv\Scripts\pythonw.exe"
   $s.Arguments = "app.py --open"
   $s.WorkingDirectory = "C:\Users\cmonb\tenniscourtscraper"
   $s.IconLocation = "C:\Users\cmonb\tenniscourtscraper\assets\tennis_ball.ico"
   $s.Save()
   ```

## 使い方

デスクトップの「市原市テニスコート空き監視」を開くと、操作画面がブラウザに表示されます。

- **監視を開始 / 停止する**: 停止するまで、画面を閉じても監視を続けます。状態は記憶され、PC の再起動後も引き継ぎます。
- **今すぐ確認**: 次の時刻を待たずに確認します(停止中でも使えます)。
- **日付**: 選んだ日の空きを、全施設まとめて表示します。
- **重点監視**: その日が 1 週間以内(予約サイトの表示範囲)にある間、15 分おきに確認します。公開ページの日付にも ★ が付きます。

PC のスリープ・シャットダウン中とサインアウト中は確認できません(復帰後に再開します)。

## ローカルで実行

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m playwright install chromium
.venv\Scripts\python main.py
```

`DISCORD_WEBHOOK_URL` が未設定のときは、通知内容をコンソールに表示するだけです。

テスト:

```powershell
.venv\Scripts\python -m pytest
```

## 注意

- サイトへの負荷を抑えるため、実行間隔は 30 分(重点監視日は 15 分)にしています。1 回の実行は数秒で終わります。
- サイトの画面構成が変わると取得に失敗します。その場合は操作画面に表示され、`logs/run.log` に `ERROR` が記録され、一覧ページの最終更新時刻が止まります。

# 市原市テニスコート空き状況ウォッチャー

[市原市 公共施設予約システム](https://www2.pf489.com/ichihara/web/) の「スポーツ施設」から、
テニスコート(庭球場)の 1 週間分の空き状況をコート × 2 時間枠単位で取得し、

- 一覧ページ (`docs/index.html`) を生成
- 前回から **新しく空いた枠** を Discord に通知

します。GitHub Actions で 30 分ごとに自動実行します。

対象: 臨海第１庭球場・臨海第２庭球場(市原緑地運動公園)、八幡庭球場、御影台庭球場、ちはら台庭球場、堂坂庭球場

## 構成

| ファイル | 役割 |
| --- | --- |
| `scraper.py` | Playwright でサイトを操作して空き状況を取得 |
| `notifier.py` | 前回との差分検出と Discord 通知 |
| `render.py` | 一覧 HTML の生成 |
| `main.py` | 上記をまとめて実行し `data/state.json` と `docs/index.html` を更新 |
| `.github/workflows/scrape.yml` | 30 分ごとの定時実行と結果のコミット |

通知のルール:
- 初回実行時は通知しません(基準データの作成のみ)
- 前回すでに申込期間内だった日で、「×」から「○」に変わった枠だけ通知します
  (表示期間に新しく入った日や、受付開始直後の日は一斉通知しません)

## セットアップ (GitHub Actions)

1. **Discord Webhook を作成**: 通知したいサーバーのチャンネル設定 → 連携サービス → ウェブフック → 新しいウェブフック → URL をコピー
2. **GitHub にリポジトリを作成** して、このフォルダを push
3. リポジトリの **Settings → Secrets and variables → Actions**
   - Secrets に `DISCORD_WEBHOOK_URL` = 1 の URL
   - Variables に `PAGE_URL` = 一覧ページの URL (例: `https://<ユーザー名>.github.io/<リポジトリ名>/`。通知に添えるリンク。任意)
4. **Settings → Pages** で Source を「Deploy from a branch」、Branch を `main` / `/docs` に設定
5. **Actions** タブで `scrape` ワークフローを有効化し、「Run workflow」で 1 回手動実行して動作確認

> GitHub Pages を無料プランで使う場合、リポジトリは public である必要があります。
> 取得するのは公開されている空き状況だけですが、気になる場合は private にして一覧ページは使わず通知だけ利用してください。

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

- サイトへの負荷を抑えるため、実行間隔は 30 分にしています。1 回の実行は数秒で終わります。
- GitHub の混雑状況によっては、定時実行が数分から十数分遅れることがあります。
- サイトの画面構成が変わると取得に失敗します。その場合は Actions の実行が失敗(赤)になります。

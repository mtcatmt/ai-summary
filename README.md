# AI Summary MVP

ChatGPT共有URLをプロジェクト単位で整理し、未処理URLだけをまとめて解析して Markdown 要約を保存・閲覧する Flask + SQLite の最小構成MVPです。

## 採用技術

- Python 3.11+
- Flask
- SQLite
- Jinja2 テンプレート
- OpenAI Responses API

依存は最小化のため `Flask` のみ追加しています。`.env` 読み込み、DB、HTTP 呼び出しは標準ライブラリで実装しています。

## ディレクトリ構成

```text
.
├─ app/
│  ├─ repositories/
│  ├─ services/
│  ├─ static/
│  ├─ templates/
│  ├─ __init__.py
│  ├─ config.py
│  ├─ db.py
│  └─ routes.py
├─ data/
├─ project_outputs/
├─ scripts/
│  └─ seed.py
├─ .env.example
├─ README.md
├─ requirements.txt
└─ run.py
```

## セットアップ

1. 仮想環境を作成します。

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

2. 依存をインストールします。

```powershell
pip install -r requirements.txt
```

3. 必要なら `.env.example` を `.env` にコピーして値を設定します。

```powershell
Copy-Item .env.example .env
```

`OPENAI_API_KEY` は未設定でもアプリは動作します。

## 起動方法

```powershell
python run.py
```

ブラウザで `http://127.0.0.1:5000` を開いてください。

## サンプルデータ投入

```powershell
python scripts/seed.py
```

## 主な挙動

- プロジェクトの作成、名前変更、削除
- プロジェクトごとの共有URL登録
- 重複URLの検知
- `pending` のみ対象にしたプロジェクト単位実行
- 全体実行時もプロジェクトごとに別々の Markdown ファイルを生成
- 失敗URLは `failed` と理由を保存
- `failed` URL を `pending` に戻して再試行可能
- 要約ファイル一覧表示と本文表示

## OpenAI APIキー未設定時の挙動

- UI、SQLite保存、Markdown出力はそのまま使えます。
- 要約生成はテンプレベースのフォールバックに切り替わります。
- 共有URL本文取得は現在モック実装です。
- URLに `fail` を含めると取得失敗を再現できます。

## OpenAI API利用時

- `OPENAI_API_KEY` を設定すると Responses API を呼びます。
- 既定モデルは `.env.example` のとおり `gpt-4.1-mini` です。
- 2026-04-14 時点で OpenAI公式ドキュメントでは `gpt-4.1-mini` が Responses API 対応モデルとして案内されています。
  参考: https://platform.openai.com/docs/models/gpt-4.1-mini
  参考: https://platform.openai.com/docs/api-reference/responses

## 保存先

- SQLite: `data/app.sqlite3`
- 要約ファイル: `project_outputs/project_{project_id}/`

ファイル名は `要約タイトル_MMDD.md` ベースで保存され、重複時は `_2`, `_3` を自動付与します。

## 差し替えポイント

- 共有URL本文取得: `app/services/url_fetcher.py`
- 要約生成: `app/services/summarizer.py`
- Markdown 保存: `app/services/file_writer.py`
- 実行オーケストレーション: `app/services/processor.py`

現在の実運用 fetcher は `app/services/shared_link_fetcher.py` を使っています。旧 `url_fetcher.py` はモック実装の履歴として残しています。

## 注意点

- 共有URLの本文取得は、公開された ChatGPT shared link の HTML を取得し、現在のページ構造に合わせて本文を復元する best-effort 実装です。
- 公開ページの構造が変わると取得できなくなる可能性があります。その場合は `app/services/shared_link_fetcher.py` の抽出ロジックを更新してください。
- OneDrive 配下での手動運用を安定させるため、SQLite は `journal_mode=MEMORY` で初期化しています。
- まずは手動テストしやすさを優先したMVPです。

## 安全運用メモ

- `.gitignore` で `.env` `data/` `project_outputs/` を除外しています。
- 認証を有効にするには `.env` に `APP_BASIC_AUTH_USER` と `APP_BASIC_AUTH_PASSWORD` の両方を設定してください。
- Basic認証を有効にすると、ブラウザでユーザー名とパスワードの入力が必要になります。
- `OPENAI_API_KEY` を設定して実行すると、要約対象本文が OpenAI API に送信されます。
- `OPENAI_API_KEY` 未設定時は外部送信を行わず、フォールバック要約のみを使います。

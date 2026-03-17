# OSちゃん

OSちゃんは、日本語で自然に会話しつつ、必要に応じて OS の仕組みへ自然につなげる対話アプリの最小プロトタイプです。

## 構成

- `backend/app.py`: FastAPI アプリと API ルート
- `backend/prompts.py`: OSちゃんの人格とプロンプト構築
- `backend/rag.py`: ローカル知識ファイルに対する軽量 RAG
- `backend/knowledge/`: OS に関する知識 Markdown
- `frontend/`: 最小の Web UI

## 起動

LM Studio 互換のチャット API が使える前提です。既定値はこの環境に合わせて `http://100.111.96.48:1234` を見にいきます。

```bash
uv sync
uv run oschan-dev
```

ブラウザで `http://127.0.0.1:8000` を開いてください。

`backend/` 以下を編集すると、自動で再起動されます。`frontend/` の静的ファイルはブラウザ再読み込みで反映されます。
ポートを変えたいときは `PORT=8001 uv run oschan-dev` のように起動できます。

`/api/health` では LM Studio への到達可否も確認できます。

接続先やモデルを変える場合は環境変数で上書きできます。`LM_STUDIO_MODEL` を指定しなければ、LM Studio で現在ロードされている LLM を優先して自動で使います。

```bash
LM_STUDIO_BASE_URL=http://127.0.0.1:1234 \
LM_STUDIO_MODEL=qwen/qwen3.5-9b \
uv run oschan-dev
```

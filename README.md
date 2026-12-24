# TTIF — AI学習支援アプリ

ローカルLLM（Ollama）を使った、あなた専属のAI家庭教師アプリ。
設計は [docs/design.md](docs/design.md) を参照。

## 必要なもの
- Python 3.11 以上
- Node.js 20 以上
- [Ollama](https://ollama.com/) と2つのモデル
  - 会話・解説用：`ollama pull gemma3:4b`
  - 正誤判定用（先生・添削モード）：`ollama pull qwen3.5:4b`（ない場合は会話用のモデルで判定する）

## はじめての準備
```powershell
# バックエンド
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# フロントエンド
cd ..\frontend
npm install
npm run build
```

## 起動
```powershell
cd backend
.\.venv\Scripts\python.exe run.py          # http://127.0.0.1:8000 を開く
.\.venv\Scripts\python.exe run.py --lan    # 同じWi-Fiのスマホからも使う
```

### 開発するとき（画面の変更がすぐ反映される）
```powershell
# ターミナル1
cd backend; .\.venv\Scripts\python.exe run.py --dev
# ターミナル2
cd frontend; npm run dev                    # http://localhost:5173 を開く
```

## テスト
```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest
cd frontend; npm run typecheck
```

## データの保存場所
`%LOCALAPPDATA%\TTIF\ttif.db`（OneDriveの同期と衝突しないよう、プロジェクトの外に保存）。
環境変数 `TTIF_DATA_DIR` で変更できる。

"""アプリ全体の設定。

値は環境変数で上書きできる（例: TTIF_MODEL=qwen3:4b）。
コードの中に設定値を直接書かず、ここに集めておくと変更が1か所で済む。
"""

import os
from dataclasses import dataclass, field
from pathlib import Path


def _default_data_dir() -> Path:
    # OneDrive の同期対象外（%LOCALAPPDATA%）に保存する。SQLite が同期と衝突して壊れるのを防ぐため。
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "TTIF"


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("TTIF_DATA_DIR") or _default_data_dir())
    )
    ollama_url: str = field(
        default_factory=lambda: os.environ.get("TTIF_OLLAMA_URL", "http://127.0.0.1:11434")
    )
    # 設定画面でモデルが未選択のときに使う既定モデル
    default_model: str = field(default_factory=lambda: os.environ.get("TTIF_MODEL", "gemma3:4b"))
    # 正誤判定用の既定モデル。scripts/eval_benchmark.py の12問で qwen3.5:4b 11/12、gemma3:4b 8/12。
    # gemma3 は「a>0 なら上に凸」のような誤りを正しいと判定したため、判定には qwen3.5 を使う。
    # インストールされていないときは、会話用のモデルで代わりに判定する（chat.py）
    default_eval_model: str = field(
        default_factory=lambda: os.environ.get("TTIF_EVAL_MODEL", "qwen3.5:4b")
    )

    @property
    def db_path(self) -> Path:
        return self.data_dir / "ttif.db"


settings = Settings()

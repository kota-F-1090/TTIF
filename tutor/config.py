"""設定。環境変数で上書きできる。"""
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Config:
    ollama_url: str = "http://localhost:11434"
    model: str = "qwen3:4b-instruct"   # 会話(説明・フィードバック・問題作成)に使うモデル
    grader_model: str = ""             # 採点に使うモデル。空なら model と同じ
    num_ctx: int = 8192                # 文脈長(Ollama の既定 4096 では履歴が切り捨てられやすい)
    db_path: str = str(ROOT / "data" / "tutor.db")

    @classmethod
    def from_env(cls) -> "Config":
        d = cls()
        return cls(
            ollama_url=os.environ.get("OLLAMA_URL", d.ollama_url),
            model=os.environ.get("LLM_MODEL", d.model),
            grader_model=os.environ.get("TUTOR_GRADER_MODEL", d.grader_model),
            num_ctx=_int_env("TUTOR_NUM_CTX", d.num_ctx),
            db_path=os.environ.get("TUTOR_DB", d.db_path),
        )

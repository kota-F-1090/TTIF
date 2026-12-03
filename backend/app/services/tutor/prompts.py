"""プロンプト本文（app/prompts/*.md）の読み込み。

プロンプトをコードと別ファイルにしておくと、AIのふるまいを調整するときに
Python を触らずに文章だけを直せる。
"""

from functools import lru_cache
from pathlib import Path

PROMPT_DIR = Path(__file__).resolve().parents[2] / "prompts"


@lru_cache
def load_prompt(name: str) -> str:
    path = PROMPT_DIR / f"{name}.md"
    return path.read_text(encoding="utf-8").strip()

"""学習モードの定義（サーバー側）。

新しいモード（例：小テスト）を足すときは、ここに1件追加し、
app/prompts/mode_<id>.md を作り、画面側の modes.ts にも追加する。
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModeConfig:
    id: str
    temperature: float  # 低いほど確実・一定な答え、高いほど多様な答えになる
    evaluates: str | None = None  # 理解度評価を行う場合、その記録元の名前


MODES: dict[str, ModeConfig] = {
    "question": ModeConfig("question", temperature=0.5),
    "explain": ModeConfig("explain", temperature=0.6),
    "review": ModeConfig("review", temperature=0.3, evaluates="review"),
    "teach": ModeConfig("teach", temperature=0.3, evaluates="teach"),
    "hint": ModeConfig("hint", temperature=0.5),
}

# ヒントモードの段階
HINT_STAGES = {1: "段階1", 2: "段階2", 3: "段階3", 4: "解答"}
MAX_HINT_STAGE = 4

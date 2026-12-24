"""理解度の採点ロジック v2(先生モード)。

同じ記録からは必ず同じ点数になる(乱数も LLM も使わない純粋な計算)。

■ 1問の点数(0〜100)
    点数 = 100 × 判定点 × 説明係数 × 再回答係数 × ヒント係数
    - 判定点: 最も良かった回答の判定。正解 1.0 / おしい 0.5 / それ以外 0
    - 説明係数: 説明を求める問題で、その回答の説明の正確さが 2→1.0 / 1→0.85 / 0→0.7
    - 再回答係数: 0.85 ^ (最も良い回答より前に数えた回答の数)
    - ヒント係数: 1 − 0.15 × 使ったヒントの数(3つ使うと 0.55)
    - 解答を表示した(/answer)問題は 0 点
    - 異議(/dispute)を申し立てた回答と、採点に失敗した回答は数えない

■ 1問の重み(信頼度)
    最も良い回答の採点の自信: high 1.0 / medium 0.75 / low 0.4

■ 単元の理解度(0〜100)
    過去の問題の点数の加重平均。重み = 信頼度 × 0.8 ^ (新しい方から数えた順番)
    → 過去の学習履歴を使いつつ、最近の結果ほど重く見る。
    問題数が3未満、または信頼度の合計が2未満のときは「暫定」とする。

旧方式(v1: 会話全体を LLM が採点した点数の移動平均)とは計算方法が違うため、点数は比較できない。
旧方式の記録は mastery テーブルにそのまま残し、表示でも区別する。
"""
from dataclasses import dataclass
from typing import Iterable

SCORING_VERSION = "v2"

VERDICT_POINTS = {"correct": 1.0, "partial": 0.5, "incorrect": 0.0,
                  "dont_know": 0.0, "off_topic": 0.0, "unclear": 0.0}
EXPLANATION_FACTORS = {2: 1.0, 1: 0.85, 0: 0.7}
RETRY_FACTOR = 0.85
HINT_PENALTY = 0.15
CONFIDENCE_WEIGHTS = {"high": 1.0, "medium": 0.75, "low": 0.4}
RECENCY_DECAY = 0.8
PROVISIONAL_MIN_PROBLEMS = 3
PROVISIONAL_MIN_WEIGHT = 2.0


@dataclass(frozen=True)
class ProblemScore:
    score: float   # 0〜100
    weight: float  # 信頼度


@dataclass(frozen=True)
class UnitMastery:
    subject: str
    unit: str
    score: float
    problems: int
    provisional: bool


def score_problem(attempts: Iterable, *, hints_used: int, revealed: bool,
                  requires_explanation: bool) -> ProblemScore | None:
    """attempts: verdict / confidence / explanation_quality / disputed を持つ回答(古い順)。
    数えられる回答がなければ None(点数をつけない)。"""
    counted = [a for a in attempts if a.verdict in VERDICT_POINTS and not a.disputed]
    if not counted:
        # 答えずに解答を見た場合は「解けなかった」ことが確かなので、重み 1.0 の 0 点とする
        return ProblemScore(0.0, CONFIDENCE_WEIGHTS["high"]) if revealed else None
    best_index = max(range(len(counted)), key=lambda i: (VERDICT_POINTS[counted[i].verdict], -i))
    best = counted[best_index]
    weight = CONFIDENCE_WEIGHTS.get(best.confidence, CONFIDENCE_WEIGHTS["low"])
    if revealed:
        return ProblemScore(0.0, weight)

    points = VERDICT_POINTS[best.verdict]
    if requires_explanation and points > 0 and best.explanation_quality in EXPLANATION_FACTORS:
        points *= EXPLANATION_FACTORS[best.explanation_quality]
    retry = RETRY_FACTOR ** best_index
    hint = max(0.0, 1 - HINT_PENALTY * hints_used)
    return ProblemScore(round(100 * points * retry * hint, 1), weight)


def unit_mastery(subject: str, unit: str, scores: list[ProblemScore]) -> UnitMastery | None:
    """scores: その単元の問題の点数(古い順)。"""
    if not scores:
        return None
    total = weight_sum = confidence_sum = 0.0
    for age, s in enumerate(reversed(scores)):  # age 0 が最新
        w = s.weight * RECENCY_DECAY ** age
        total += w * s.score
        weight_sum += w
        confidence_sum += s.weight
    score = round(total / weight_sum, 1) if weight_sum > 0 else 0.0
    provisional = len(scores) < PROVISIONAL_MIN_PROBLEMS or confidence_sum < PROVISIONAL_MIN_WEIGHT
    return UnitMastery(subject, unit, score, len(scores), provisional)


def next_difficulty(mastery: UnitMastery | None, last: ProblemScore | None, current: int) -> int:
    """次の問題の難易度(1〜3)。単元の理解度と直前の結果から決める。"""
    if last is not None:
        if last.score >= 85:
            return min(3, current + 1)
        if last.score < 40:
            return max(1, current - 1)
        return current
    if mastery is None:
        return 1
    return 1 if mastery.score < 50 else 2 if mastery.score < 80 else 3

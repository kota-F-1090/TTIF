"""AI に渡す文脈（メッセージ列）の組み立て。TTIF の家庭教師の「頭脳」にあたる部分。

LLM は過去の会話を覚えていないので、毎回、次の材料を組み立てて渡す：

  [system]  ① 基本方針  ② モードの指示  ③ 学習者プロフィール  ④ 会話の要約  ⑤ 参考資料（将来RAG）
  [過去の会話（新しいものから、文字数の予算に収まる分だけ）]
  [今回の学生の発言]
"""

from app.models import Message
from app.services.learner.profile import LEVEL_INSTRUCTIONS, LearnerProfile
from app.services.llm.base import ChatMessage
from app.services.retrieval.base import RetrievedChunk
from app.services.tutor.modes import HINT_STAGES
from app.services.tutor.prompts import load_prompt

# 過去の会話として渡す最大文字数。日本語はおよそ1文字≒1トークン。
# num_ctx(8192) から、system・今回の発言・AIの返答のぶんを残した量にしている。
HISTORY_CHAR_BUDGET = 5000


def learner_section(profile: LearnerProfile) -> str:
    lines = ["# 学習者の情報"]
    if profile.subject_name:
        unit = f" / 単元：{profile.unit_name}" if profile.unit_name else ""
        lines.append(f"- 教科：{profile.subject_name}{unit}")
    else:
        lines.append("- 教科・単元：未指定（話題から判断する）")
    if profile.mastery is not None:
        lines.append(f"- この単元の理解度：{round(profile.mastery)}/100（これまでの評価からの推定）")
    lines.append(f"- 説明のレベル：{LEVEL_INSTRUCTIONS[profile.level]}")
    if profile.weak_points:
        lines.append("- この学生が過去につまずいた内容（未解決）：")
        lines.extend(f"  - {w.description}" for w in profile.weak_points)
        lines.append(
            "  関係する話題になったら、さりげなく確認・補強する。ただし毎回持ち出す必要はない。"
        )
    return "\n".join(lines)


def build_system_prompt(
    mode: str,
    profile: LearnerProfile,
    *,
    summary: str | None = None,
    hint_stage: int | None = None,
    references: list[RetrievedChunk] | None = None,
    analysis: str | None = None,
) -> str:
    mode_prompt = load_prompt(f"mode_{mode}")
    if mode == "hint":
        mode_prompt = mode_prompt.replace("{stage_label}", HINT_STAGES[hint_stage or 1])

    parts = [load_prompt("base"), mode_prompt, learner_section(profile)]
    if summary:
        parts.append(f"# これまでの会話の要約\n{summary}")
    if references:
        refs = "\n\n".join(f"[{r.source}]\n{r.text}" for r in references)
        parts.append(
            "# 参考資料（学生が登録した教材）\n"
            "次の資料に関係する内容は、資料に沿って答え、どの資料に基づくかを示す。\n\n" + refs
        )
    if analysis:
        # 先生・添削モード：先に行った正誤判定の結果。解説がこれと食い違わないようにする
        parts.append(analysis)
    return "\n\n".join(parts)


def select_history(messages: list[Message], budget: int = HISTORY_CHAR_BUDGET) -> list[Message]:
    """新しいメッセージから順に、文字数の予算に収まるだけ選ぶ（古い順に並べて返す）。"""
    picked: list[Message] = []
    used = 0
    for m in reversed(messages):
        if used + len(m.content) > budget and picked:
            break
        picked.append(m)
        used += len(m.content)
    return list(reversed(picked))


def build_messages(
    mode: str,
    profile: LearnerProfile,
    history: list[Message],
    user_text: str,
    *,
    summary: str | None = None,
    hint_stage: int | None = None,
    references: list[RetrievedChunk] | None = None,
    analysis: str | None = None,
) -> list[ChatMessage]:
    system = build_system_prompt(
        mode,
        profile,
        summary=summary,
        hint_stage=hint_stage,
        references=references,
        analysis=analysis,
    )
    msgs = [ChatMessage("system", system)]
    msgs += [ChatMessage(m.role, m.content) for m in select_history(history)]
    msgs.append(ChatMessage("user", user_text))
    return msgs

"""先生モードのフィードバック(会話の生成)。採点とは別の処理。

この LLM 呼び出しには、正解・採点ポイント・解説を渡さない。
渡すのは「問題文・学習者の答え・判定・つまずきの見立て(正解を含まないことを確認済み)」だけ。
それでも LLM が自分で解いて答えを書くことがあるので、学習者に見せる前に漏えい検査を行い、
漏れていれば1回だけ書き直させ、それでもだめなら定型文に差し替える。
"""
from ..llm import LLMBackend, LLMError
from .grading import VERDICT_LABELS, Attempt
from .leak import judge_leak
from .problem import Problem

MAX_COMMENT_LEN = 300
MAX_REWRITES = 1

FEEDBACK_PROMPT = """あなたはやさしく誠実な先生です。学習者の答えに対する短いコメントを書きます。

ルール:
- 2文以内で書く。
- あなたには正解が知らされていません。正解・答えの値・式・語句を推測して書いてはいけません。
- 判定は別に表示されるので、「正解」「不正解」とは書かない。
- 判定が correct のとき: 良かった点を具体的に認める。
- 判定が partial のとき: 合っている部分を認め、見直すべき点の「方向」だけを伝える。
- 判定が incorrect のとき: 責めずに、どこを見直すとよいかの「方向」だけを伝える。
- 判定が off_topic のとき: 問題に戻るよう、やさしく促す。
- 判定が unclear のとき: 答えをはっきり書くよう促す。
- 新しい質問や問題は出さない。"""

REWRITE_NOTE = "前の案には答え(またはその一部)が含まれていました。答えの値・語句・式に一切触れずに、2文以内で書き直してください。"

FALLBACK_COMMENTS = {
    "correct": "よくできました。この調子で進めましょう。",
    "partial": "合っている部分があります。足りないところがないか、もう一度見直してみましょう。",
    "incorrect": "もう一度、問題の条件を一つずつ確かめながら考えてみましょう。",
    "dont_know": "大丈夫です。ヒントを手がかりに、一緒に考えていきましょう。",
    "off_topic": "問題に戻って、問われていることに答えてみましょう。",
    "unclear": "答えをもう少しはっきり書いてみてください。",
}


def build_feedback_messages(problem: Problem, attempt: Attempt, profile_text: str = "") -> list[dict]:
    system = FEEDBACK_PROMPT + (f"\n\n{profile_text}" if profile_text else "")
    lines = [
        f"問題: {problem.question}",
        f"学習者の答え: {attempt.answer}",
        f"判定: {attempt.verdict}({VERDICT_LABELS[attempt.verdict]})",
    ]
    if attempt.misconception:
        lines.append(f"つまずきの見立て: {attempt.misconception}")
    # 注意: problem.answer / key_points / explanation はここに入れない(正解を渡さない設計)
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(lines)}]


def _leaks(text: str, problem: Problem, attempt: Attempt, judge: LLMBackend | None) -> bool:
    if problem.leak_check(text, attempt.answer).leaked:
        return True
    if judge is None:
        return False
    # 文字列の検査を通っても、言い換えで答えを明かしている場合があるので LLM にも確かめさせる。
    # 判定できなかったとき(None)は、文字列の検査の結果に従う。
    return judge_leak(judge, text, answer=problem.answer, question=problem.question,
                      learner_answer=attempt.answer) is True


def generate_comment(backend: LLMBackend, problem: Problem, attempt: Attempt,
                     profile_text: str = "", judge: LLMBackend | None = None) -> tuple[str, int]:
    """(コメント, 漏えいを検出した回数) を返す。LLM が使えなくても定型文で必ず返す。
    judge: 正解を知る LLM(採点用)。渡すと、文字列の検査に加えて LLM でも漏えいを確かめる。"""
    fallback = FALLBACK_COMMENTS.get(attempt.verdict, FALLBACK_COMMENTS["incorrect"])
    if attempt.verdict in ("dont_know",):
        return fallback, 0
    messages = build_feedback_messages(problem, attempt, profile_text)
    leaks = 0
    for _ in range(MAX_REWRITES + 1):
        try:
            text = backend.chat(messages, temperature=0.5).strip()[:MAX_COMMENT_LEN]
        except LLMError:
            return fallback, leaks
        if not text:
            continue
        if attempt.verdict == "correct" or not _leaks(text, problem, attempt, judge):
            return text, leaks
        leaks += 1
        messages = messages + [{"role": "assistant", "content": text}, {"role": "user", "content": REWRITE_NOTE}]
    return fallback, leaks

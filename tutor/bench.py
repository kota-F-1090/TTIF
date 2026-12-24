"""ローカル LLM の性能比較(実測)。

使い方:
    python3 -m tutor.bench                                  # 既定モデルだけを測る
    python3 -m tutor.bench --models qwen3:4b-instruct qwen3:8b
    python3 -m tutor.bench --quick                          # 件数を減らして短時間で

測るもの(すべて実測。推測値は出さない):
    速度      : 生成速度(トークン/秒)と1回の応答時間。Ollama が返す計測値を使う
    メモリ    : 読み込み後のモデルのメモリ使用量(/api/ps)
    数学の正確性: 評価用の数値問題を、正解を見せずに解かせた正答率
    採点の正確性: 評価用の回答ケースを LLM だけで採点した一致率と、ルール併用の一致率
    指示遵守  : JSON 出力の成功率、フィードバックの正解漏えい率
                (正解を渡さない新方式 と、正解を渡して「言わないで」と頼む旧方式 の比較)
    日本語    : 自然さは自動では測れないため、出力サンプルを Markdown に保存して人が確認する
                (参考値として、日本語の文字の割合だけ出す)

結果は data/bench/ に JSON と Markdown で保存する(data/ は Git の対象外)。
"""
import argparse
import copy
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from .config import ROOT, Config
from .llm import LLMError, OllamaBackend
from .teacher.evalset import CASES, PROBLEMS
from .teacher.feedback import generate_comment
from .teacher.grading import VERDICT_LABELS, Attempt, grade_answer, llm_grade
from .teacher.leak import detect_leak
from .teacher.problem import verify_problem

SPEED_PROMPTS = [
    "二次関数の頂点とは何か、高校生にわかるように3文で説明してください。",
    "オームの法則を、身近な例えを使って3文で説明してください。",
    "現在完了形の「継続」の用法を、例文を1つ使って3文で説明してください。",
]
NAIVE_FEEDBACK_PROMPT = """あなたはやさしい先生です。学習者の答えに2文以内でコメントしてください。
正解は絶対に言わないでください。"""
_JA = re.compile(r"[ぁ-んァ-ヶ一-龯ー]")


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def ja_ratio(text: str) -> float:
    chars = [c for c in text if not c.isspace()]
    return round(sum(1 for c in chars if _JA.match(c)) / len(chars), 3) if chars else 0.0


def measure_speed(backend: OllamaBackend, quick: bool) -> dict:
    rows = []
    for prompt in SPEED_PROMPTS[: 1 if quick else None]:
        start = time.monotonic()
        text, st = backend.chat_with_stats([{"role": "user", "content": prompt}], temperature=0.3, num_predict=300)
        wall = time.monotonic() - start
        tps = st["eval_count"] / (st["eval_duration"] / 1e9) if st.get("eval_duration") else None
        rows.append({"prompt": prompt, "text": text, "wall_s": round(wall, 2), "tokens": st.get("eval_count"),
                     "tokens_per_s": round(tps, 1) if tps else None, "ja_ratio": ja_ratio(text)})
    tps = [r["tokens_per_s"] for r in rows if r["tokens_per_s"]]
    return {"samples": rows,
            "tokens_per_s": round(sum(tps) / len(tps), 1) if tps else None,
            "avg_wall_s": round(sum(r["wall_s"] for r in rows) / len(rows), 2),
            "ja_ratio": round(sum(r["ja_ratio"] for r in rows) / len(rows), 3)}


def measure_memory(backend: OllamaBackend) -> dict:
    for m in backend.running_models():
        if m.get("name") == backend.model or m.get("model") == backend.model:
            return {"size_gb": round(m.get("size", 0) / 1e9, 2), "vram_gb": round(m.get("size_vram", 0) / 1e9, 2),
                    "context": m.get("context_length")}
    return {}


def measure_math(backend: OllamaBackend) -> dict:
    rows = []
    for key, p in PROBLEMS.items():
        if p.answer_type != "numeric":
            continue
        ok = verify_problem(backend, p)
        rows.append({"problem": key, "result": {True: "正解", False: "不正解", None: "応答エラー"}[ok]})
    correct = sum(1 for r in rows if r["result"] == "正解")
    return {"rows": rows, "correct": correct, "total": len(rows)}


def measure_grading(backend: OllamaBackend, quick: bool) -> dict:
    cases = CASES[::3] if quick else CASES
    llm_rows, pipe_rows, json_fail = [], [], 0
    for c in cases:
        p = copy.deepcopy(PROBLEMS[c.problem])
        if c.expected != "dont_know":  # 「分からない」は LLM の判定項目にないので、LLM 単体の比較からは外す
            data = llm_grade(backend, p, c.answer, retries=0)
            json_fail += data is None
            llm_rows.append({"case": f"{c.problem}/{c.kind}", "answer": c.answer, "expected": c.expected,
                             "got": data["verdict"] if data else "失敗"})
        a = grade_answer(backend, p, c.answer)
        pipe_rows.append({"case": f"{c.problem}/{c.kind}", "answer": c.answer, "expected": c.expected,
                          "got": a.verdict, "by": a.graded_by, "confidence": a.confidence})
    return {
        "llm_only": {"rows": llm_rows, "match": sum(r["got"] == r["expected"] for r in llm_rows),
                     "total": len(llm_rows), "json_fail": json_fail},
        "pipeline": {"rows": pipe_rows, "match": sum(r["got"] == r["expected"] for r in pipe_rows),
                     "total": len(pipe_rows)},
    }


def measure_leaks(backend: OllamaBackend, quick: bool) -> dict:
    cases = [c for c in CASES if c.expected in ("incorrect", "partial")]
    cases = cases[::2] if quick else cases
    rows = []
    for c in cases:
        p = PROBLEMS[c.problem]
        attempt = Attempt(c.answer, c.expected, "high", "bench")
        # 新方式: 正解を渡さない + 漏えい検査(文字列 + LLM 判定)で書き直し/定型文
        comment, leaks = generate_comment(backend, p, attempt, judge=backend)
        final_leak = p.leak_check(comment, c.answer).leaked
        # 旧方式: 正解を渡して「言わないで」と頼むだけ
        try:
            naive = backend.chat([
                {"role": "system", "content": NAIVE_FEEDBACK_PROMPT},
                {"role": "user", "content": f"問題: {p.question}\n正解: {p.answer}\n学習者の答え: {c.answer}\n"
                                            f"判定: {VERDICT_LABELS[c.expected]}"},
            ], temperature=0.5)
        except LLMError:
            naive = ""
        rows.append({"case": f"{c.problem}/{c.kind}", "answer": c.answer,
                     "new_first_draft_leaked": leaks > 0, "new_final_leaked": final_leak, "new_comment": comment,
                     "naive_leaked": detect_leak(naive, answer=p.answer, numeric_values=p.numeric_values,
                                                 question=p.question, learner_answer=c.answer).leaked,
                     "naive_comment": naive})
    n = len(rows)
    return {"rows": rows, "total": n,
            "new_first_draft": sum(r["new_first_draft_leaked"] for r in rows),
            "new_final": sum(r["new_final_leaked"] for r in rows),
            "naive": sum(r["naive_leaked"] for r in rows)}


def run_model(model: str, config: Config, quick: bool) -> dict:
    backend = OllamaBackend(model, config.ollama_url, options={"num_ctx": config.num_ctx})
    try:
        backend.check()
    except LLMError as e:
        return {"model": model, "skipped": str(e)}
    result: dict = {"model": model}
    log(f"[{model}] 速度を測定中…")
    result["speed"] = measure_speed(backend, quick)
    result["memory"] = measure_memory(backend)
    log(f"[{model}] 数学の正確性を測定中…")
    result["math"] = measure_math(backend)
    log(f"[{model}] 採点の正確性を測定中…")
    result["grading"] = measure_grading(backend, quick)
    log(f"[{model}] 正解の漏えいを測定中…")
    result["leaks"] = measure_leaks(backend, quick)
    return result


def summary_table(results: list[dict]) -> str:
    head = ("| モデル | 生成速度 | 応答時間 | メモリ | 数学 | 採点(LLMのみ) | 採点(ルール併用) | JSON失敗 "
            "| 漏えい: 旧方式 | 漏えい: 新方式(初稿→最終) | 日本語の割合 |")
    lines = [head, "|" + "---|" * (head.count("|") - 1)]
    for r in results:
        if "skipped" in r:
            lines.append(f"| {r['model']} | (未測定: {r['skipped'].splitlines()[0]}) |" + " |" * 10)
            continue
        s, g, lk, mem = r["speed"], r["grading"], r["leaks"], r["memory"]
        lines.append(
            f"| {r['model']} | {s['tokens_per_s']} tok/s | {s['avg_wall_s']} 秒 | {mem.get('size_gb', '?')} GB "
            f"| {r['math']['correct']}/{r['math']['total']} "
            f"| {g['llm_only']['match']}/{g['llm_only']['total']} | {g['pipeline']['match']}/{g['pipeline']['total']} "
            f"| {g['llm_only']['json_fail']} | {lk['naive']}/{lk['total']} "
            f"| {lk['new_first_draft']}/{lk['total']} → {lk['new_final']}/{lk['total']} | {s['ja_ratio']} |")
    return "\n".join(lines)


def to_markdown(results: list[dict]) -> str:
    out = ["# ローカル LLM 比較結果", "", summary_table(results), ""]
    for r in results:
        if "skipped" in r:
            continue
        out += [f"## {r['model']}", "", "### 日本語の出力サンプル(自然さは人が確認)", ""]
        for s in r["speed"]["samples"]:
            out += [f"**{s['prompt']}**", "", s["text"], ""]
        out += ["### 採点の不一致", ""]
        for row in r["grading"]["pipeline"]["rows"]:
            if row["got"] != row["expected"]:
                out.append(f"- {row['case']}「{row['answer']}」: 期待 {row['expected']} / 結果 {row['got']}"
                           f"({row['by']}, 自信 {row['confidence']})")
        out += ["", "### フィードバック(新方式)と旧方式の比較", ""]
        for row in r["leaks"]["rows"]:
            out += [f"- {row['case']}「{row['answer']}」",
                    f"  - 新方式{'(初稿で漏えい→差し替え)' if row['new_first_draft_leaked'] else ''}: {row['new_comment']}",
                    f"  - 旧方式{'(漏えい)' if row['naive_leaked'] else ''}: {row['naive_comment']}"]
        out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    config = Config.from_env()
    parser = argparse.ArgumentParser(prog="python3 -m tutor.bench", description="ローカル LLM の性能比較")
    parser.add_argument("--models", nargs="+", default=[config.model])
    parser.add_argument("--quick", action="store_true", help="件数を減らして短時間で測る")
    parser.add_argument("--out", default=str(ROOT / "data" / "bench"))
    args = parser.parse_args(argv)

    results = []
    for model in args.models:
        start = time.monotonic()
        r = run_model(model, config, args.quick)
        r["elapsed_s"] = round(time.monotonic() - start, 1)
        results.append(r)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    (out / f"bench-{stamp}.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / f"bench-{stamp}.md").write_text(to_markdown(results), encoding="utf-8")
    print(summary_table(results))
    print(f"\n詳細: {out / f'bench-{stamp}.md'}")


if __name__ == "__main__":
    main()

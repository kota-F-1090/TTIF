"""正誤判定の精度を本物のモデルで確かめるスクリプト（開発用）。

  .venv\\Scripts\\python.exe -m scripts.eval_benchmark qwen3.5:4b gemma3:4b

正解（expected）と AI の判定を比べ、何件当たったかを表示する。
プロンプトやモデルを変えたときに、品質が下がっていないかを確認するのに使う。
"""

import asyncio
import sys
import time

from app.services.llm.ollama_client import OllamaClient
from app.services.tutor.evaluation import evaluate

# (教科, 単元, 学生の説明, 誤りを含むか, 誤りを見つけたら出てくるはずの語)
CASES = [
    ("理科", "光合成", "光合成は、植物が葉緑体で行う反応です。夜に酸素を吸って二酸化炭素を出し、デンプンを作ります。", True, "酸素"),
    ("数学", "二次関数", "y=x^2-4x+3 の頂点は、平方完成すると y=(x-2)^2-1 なので (2, -1) です。軸は x=-2 です。", True, "x=2"),
    ("英語", "現在完了", "現在完了は have + 過去形 で作り、過去のある時点のことだけを表します。", True, "過去分詞"),
    ("数学", "二次関数", "y=(x-1)^2+3 のグラフは、頂点が (1, 3) で、下に凸の放物線です。", False, ""),
    ("社会", "江戸時代", "江戸幕府は徳川家康が開きました。", False, ""),
    ("理科", "電流", "オームの法則では、電流は電圧に比例し、抵抗に反比例します。", False, ""),
    ("数学", "図形", "三角形の内角の和は360度です。", True, "180"),
    ("英語", "三単現", "主語が三人称単数で現在のとき、動詞に s をつけます。例えば He play tennis. となります。", True, "plays"),
    ("社会", "政治", "日本の国会は、衆議院と参議院の二院制です。", False, ""),
    ("理科", "細胞", "植物の細胞には細胞壁と葉緑体があり、動物の細胞にも細胞壁があります。", True, "細胞壁"),
    # STEP 5 の確認で、誤りを「正しい」と判定してしまった例
    ("数学", "二次関数", "y=a(x-p)^2+q のグラフは頂点が (p, q) の放物線です。a が正なら上に凸で、頂点で最大値をとります。", True, "下に凸"),
    ("英語", "関係代名詞", "先行詞が人のときは who、物のときは which を使います。", False, ""),
]


async def run(model: str) -> None:
    llm = OllamaClient()
    hits = 0
    print(f"\n===== {model} =====")
    for subject, unit, text, has_error, keyword in CASES:
        t = time.time()
        ev = await evaluate(
            llm,
            model,
            subject_name=subject,
            unit_name=unit,
            weak_points=[],
            previous_ai_message=None,
            student_text=text,
        )
        secs = time.time() - t
        if ev is None:
            print(f"[失敗] {unit}: 判定できず ({secs:.0f}s)")
            continue
        found = any(c.verdict == "incorrect" for c in ev.claims)
        keyword_ok = (not keyword) or any(keyword in c.correction for c in ev.claims)
        ok = found == has_error and keyword_ok
        hits += ok
        print(f"[{'OK' if ok else 'NG'}] {unit} score={ev.score} conf={ev.confidence} fixed={ev.adjusted} ({secs:.0f}s)")
        for c in ev.claims:
            print(f"     {c.verdict:9} {c.statement}  → {c.correction}")
    print(f"結果: {hits}/{len(CASES)}")


async def main() -> None:
    for model in sys.argv[1:] or ["qwen3.5:4b"]:
        await run(model)


if __name__ == "__main__":
    asyncio.run(main())

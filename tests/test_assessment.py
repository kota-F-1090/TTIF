import unittest

from tutor.assessment import (
    ASSESSOR_PROMPT,
    assess,
    blend_score,
    build_assessment_messages,
    compute_score,
    parse_assessment,
    Judgement,
)
from tutor.llm import FakeBackend, LLMError


def payload(verdicts, weaknesses=("平方完成",), **extra):
    data = {
        "subject": "数学",
        "unit": "二次関数",
        "items": [{"question": f"問{i}", "answer": f"答{i}", "verdict": v} for i, v in enumerate(verdicts)],
        "weaknesses": list(weaknesses),
        "rationale": "理由",
    }
    data.update(extra)
    return data


VALID = payload(["correct", "incorrect"])
HISTORY = [
    {"role": "user", "content": "二次関数を教えて"},
    {"role": "assistant", "content": "頂点の求め方は?"},
    {"role": "user", "content": "平方完成します"},
]


class ComputeScoreTest(unittest.TestCase):
    def test_points_per_verdict(self):
        def j(v):
            return Judgement("q", "a", v)
        self.assertEqual(compute_score([j("correct")]), 100)
        self.assertEqual(compute_score([j("correct"), j("partial")]), 75)
        self.assertEqual(compute_score([j("incorrect"), j("unclear")]), 0)

    def test_no_items(self):
        with self.assertRaises(ValueError):
            compute_score([])


class ParseAssessmentTest(unittest.TestCase):
    def test_score_is_computed_from_items_not_llm(self):
        r = parse_assessment({**VALID, "score": 95})  # LLM が点数を書いても無視する
        self.assertEqual(r.score, 50)
        self.assertEqual(r.correct_count, 1)
        self.assertEqual([j.verdict for j in r.items], ["correct", "incorrect"])

    def test_regression_lenient_log(self):
        """実際のログ: 6問中、正解3・不明1・不正解2 だったのに 95点がついた。"""
        r = parse_assessment(payload(["correct", "correct", "correct", "unclear", "incorrect", "incorrect"]))
        self.assertEqual(r.score, 50)

    def test_all_correct_records_no_weakness(self):
        r = parse_assessment(payload(["correct", "correct"], weaknesses=["負のx"]))
        self.assertEqual((r.score, r.weaknesses), (100, []))

    def test_invalid_items_are_skipped(self):
        data = {**VALID, "items": [{"verdict": "correct"}, {"verdict": "maybe"}, "x", {"question": "q"}]}
        r = parse_assessment(data)
        self.assertEqual(len(r.items), 1)
        self.assertEqual(r.items[0].question, "")

    def test_no_valid_items_is_an_error(self):
        for items in [[], [{"verdict": "maybe"}], None, "correct"]:
            with self.subTest(items=items), self.assertRaises(ValueError):
                parse_assessment({**VALID, "items": items})

    def test_empty_subject_or_unit(self):
        for field in ("subject", "unit"):
            for bad in ["", "  ", None, 3]:
                with self.subTest(field=field, value=bad), self.assertRaises(ValueError):
                    parse_assessment({**VALID, field: bad})

    def test_weaknesses_are_cleaned(self):
        data = {**VALID, "weaknesses": [" 符号 ", "符号", "", 5, "a" * 100, "b", "c", "d"]}
        r = parse_assessment(data)
        self.assertEqual(r.weaknesses, ["符号", "a" * 40, "b"])  # 重複・空・非文字列を除き、最大3つ

    def test_weaknesses_must_be_list(self):
        with self.assertRaises(ValueError):
            parse_assessment({**VALID, "weaknesses": "符号"})

    def test_missing_rationale_is_allowed(self):
        data = dict(VALID)
        del data["rationale"]
        self.assertEqual(parse_assessment(data).rationale, "")


class AssessTest(unittest.TestCase):
    def test_prompt_tells_assessor_not_to_trust_teacher(self):
        self.assertIn("信用しない", ASSESSOR_PROMPT)

    def test_transcript_contains_only_dialogue(self):
        msgs = build_assessment_messages([{"role": "system", "content": "秘密の指示"}, *HISTORY])
        self.assertEqual(msgs[0]["content"], ASSESSOR_PROMPT)
        self.assertNotIn("秘密の指示", msgs[1]["content"])
        self.assertIn("学習者: 平方完成します", msgs[1]["content"])
        self.assertIn("先生: 頂点の求め方は?", msgs[1]["content"])

    def test_success(self):
        backend = FakeBackend(json_replies=[VALID])
        result, raw = assess(backend, HISTORY)
        self.assertEqual(result.score, 50)
        self.assertEqual(raw, VALID)

    def test_retries_once_on_invalid_output(self):
        backend = FakeBackend(json_replies=[{"items": "bad"}, VALID])
        result, _ = assess(backend, HISTORY)
        self.assertEqual(result.unit, "二次関数")
        self.assertEqual(len(backend.json_calls), 2)

    def test_gives_up_after_retry(self):
        backend = FakeBackend(json_replies=[LLMError("x"), payload([]), VALID])
        self.assertIsNone(assess(backend, HISTORY))
        self.assertEqual(len(backend.json_calls), 2)

    def test_no_learner_message_means_no_call(self):
        backend = FakeBackend(json_replies=[VALID])
        self.assertIsNone(assess(backend, [{"role": "assistant", "content": "何を学びますか?"}]))
        self.assertEqual(backend.json_calls, [])


class BlendScoreTest(unittest.TestCase):
    def test_first_score_is_used_as_is(self):
        self.assertEqual(blend_score(None, 55), 55)

    def test_new_score_weighs_more(self):
        self.assertEqual(blend_score(40, 80), 64.0)  # 40*0.4 + 80*0.6

    def test_clamped(self):
        self.assertEqual(blend_score(None, 120), 100)
        self.assertEqual(blend_score(None, -5), 0)


if __name__ == "__main__":
    unittest.main()

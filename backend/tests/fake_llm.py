"""テスト用の偽 LLM。本物の Ollama を使わずに、決まった返答を返す。"""

from app.services.llm.base import ChatMessage, LLMError, LLMUnavailableError, ModelNotFoundError


class FakeLLM:
    def __init__(self, reply="### 伝わったこと\nよく説明できています。", evaluation=None, fail=False, plan_detail=None):
        self.reply = reply
        self.evaluation = evaluation
        self.plan_detail = plan_detail  # 学習計画の内容づくり（items を持つスキーマ）への返答
        self.fail = fail
        self.missing_models: set[str] = set()
        self.stream_calls: list[list[ChatMessage]] = []
        self.json_calls: list[tuple[str, list[ChatMessage]]] = []

    async def list_models(self):
        return ["gemma3:4b", "qwen3:4b"]

    async def chat_stream(self, model, messages, *, temperature=0.5):
        self.stream_calls.append(messages)
        if self.fail:
            raise LLMError("Ollama に接続できません。")
        for i in range(0, len(self.reply), 5):
            yield self.reply[i : i + 5]

    async def chat_json(self, model, messages, *, schema, temperature=0.1):
        self.json_calls.append((model, messages))
        if model in self.missing_models:
            raise ModelNotFoundError(f"{model} がありません")
        if "items" in schema.get("properties", {}):
            if self.fail:
                raise LLMUnavailableError("Ollama に接続できません。")
            return self.plan_detail(messages) if callable(self.plan_detail) else (self.plan_detail or {})
        if self.evaluation is None:
            raise LLMError("JSON ではありません")
        return self.evaluation

    async def chat_text(self, model, messages, *, temperature=0.3):
        return "要約です"

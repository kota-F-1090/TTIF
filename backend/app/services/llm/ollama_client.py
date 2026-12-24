"""Ollama 用の LLM クライアント。

Ollama の API（http://127.0.0.1:11434）：
  GET  /api/tags  … インストール済みモデルの一覧
  POST /api/chat  … 会話の生成。stream=true なら1行に1つの JSON が少しずつ届く（NDJSON）
"""

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.config import settings
from app.services.llm.base import (
    ChatMessage,
    LLMError,
    LLMTimeoutError,
    LLMUnavailableError,
    ModelNotFoundError,
)
from app.services.llm.output_filter import ThinkFilter, is_thinking_model, strip_thinking

# 会話の文脈として扱える最大トークン数。大きいほど長い会話を覚えられるが、メモリと時間を使う
NUM_CTX = 8192
# モデルをメモリに残しておく時間。2回目以降の「読み込み待ち（約8秒）」を省ける
KEEP_ALIVE = "30m"

_UNAVAILABLE = "Ollama に接続できません。Ollama アプリが起動しているか確認してください。"


def _timeout(read: float) -> httpx.Timeout:
    # 接続は5秒で諦めるが、生成（read）はモデルの読み込みを含めて長めに待つ
    return httpx.Timeout(connect=5, read=read, write=30, pool=5)


class OllamaClient:
    def __init__(self, base_url: str | None = None):
        self.base_url = (base_url or settings.ollama_url).rstrip("/")

    # ---------- モデル一覧 ----------
    async def list_models(self) -> list[str]:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                res = await client.get(f"{self.base_url}/api/tags")
                res.raise_for_status()
        except httpx.TimeoutException as e:
            raise LLMTimeoutError("Ollama の応答がありません。少し待ってから再度お試しください。") from e
        except httpx.HTTPError as e:
            raise LLMUnavailableError(_UNAVAILABLE) from e
        return sorted(m["name"] for m in res.json().get("models", []))

    # ---------- 共通 ----------
    def _payload(
        self, model: str, messages: list[ChatMessage], *, stream: bool, temperature: float
    ) -> dict[str, Any]:
        return {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": stream,
            "think": False,  # 推論モデルの思考を無効化（効かないモデルもあるので出力フィルタも併用）
            "keep_alive": KEEP_ALIVE,
            "options": {"temperature": temperature, "num_ctx": NUM_CTX},
        }

    @staticmethod
    async def _raise_for_status(res: httpx.Response, model: str) -> None:
        if res.status_code < 400:
            return
        body = (await res.aread()).decode("utf-8", "replace")
        if res.status_code == 404 or "not found" in body.lower():
            raise ModelNotFoundError(
                f"モデル「{model}」が見つかりません。設定画面で別のモデルを選ぶか、"
                f"ターミナルで `ollama pull {model}` を実行してください。"
            )
        raise LLMError(f"AI の呼び出しでエラーが発生しました（{res.status_code}）：{body[:200]}")

    # ---------- ストリーミング生成 ----------
    async def chat_stream(
        self, model: str, messages: list[ChatMessage], *, temperature: float = 0.5
    ) -> AsyncIterator[str]:
        payload = self._payload(model, messages, stream=True, temperature=temperature)
        think_filter = ThinkFilter(assume_thinking=is_thinking_model(model))
        try:
            async with httpx.AsyncClient(timeout=_timeout(read=180)) as client:
                async with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as res:
                    await self._raise_for_status(res, model)
                    async for line in res.aiter_lines():
                        if not line.strip():
                            continue
                        data = json.loads(line)
                        if "error" in data:
                            raise LLMError(f"AI の生成中にエラーが発生しました：{data['error']}")
                        text = think_filter.feed(data.get("message", {}).get("content", ""))
                        if text:
                            yield text
                        if data.get("done"):
                            break
        except httpx.TimeoutException as e:
            raise LLMTimeoutError("AI の応答が時間内に返ってきませんでした。もう一度お試しください。") from e
        except httpx.HTTPError as e:
            raise LLMUnavailableError(_UNAVAILABLE) from e
        rest = think_filter.flush()
        if rest:
            yield rest

    # ---------- JSON（構造化出力） ----------
    async def chat_json(
        self,
        model: str,
        messages: list[ChatMessage],
        *,
        schema: dict[str, Any],
        temperature: float = 0.1,
    ) -> dict[str, Any]:
        payload = self._payload(model, messages, stream=False, temperature=temperature)
        payload["format"] = schema  # 出力をこの JSON Schema の形に固定する
        try:
            async with httpx.AsyncClient(timeout=_timeout(read=180)) as client:
                res = await client.post(f"{self.base_url}/api/chat", json=payload)
                await self._raise_for_status(res, model)
        except httpx.TimeoutException as e:
            raise LLMTimeoutError("AI の応答が時間内に返ってきませんでした。") from e
        except httpx.HTTPError as e:
            raise LLMUnavailableError(_UNAVAILABLE) from e
        content = strip_thinking(res.json().get("message", {}).get("content", ""))
        try:
            data = json.loads(content)
        except json.JSONDecodeError as e:
            raise LLMError("AI の出力を読み取れませんでした（JSON形式ではありません）") from e
        if not isinstance(data, dict):
            raise LLMError("AI の出力の形が想定と違います")
        return data

    # ---------- 1回で全文を返す生成（要約などに使う） ----------
    async def chat_text(
        self, model: str, messages: list[ChatMessage], *, temperature: float = 0.3
    ) -> str:
        parts = [t async for t in self.chat_stream(model, messages, temperature=temperature)]
        return "".join(parts).strip()


def get_llm_client() -> OllamaClient:
    """FastAPI の Depends で使う。テスト時はここを差し替えれば偽の LLM を使える。"""
    return OllamaClient()

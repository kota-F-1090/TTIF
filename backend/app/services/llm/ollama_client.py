"""Ollama 用の LLM クライアント。

STEP 3 ではモデル一覧の取得（接続確認）だけを実装する。
会話の生成（chat_stream / chat_json）は STEP 4 で実装する。
"""

import httpx

from app.config import settings
from app.services.llm.base import LLMTimeoutError, LLMUnavailableError


class OllamaClient:
    def __init__(self, base_url: str | None = None):
        self.base_url = (base_url or settings.ollama_url).rstrip("/")

    async def list_models(self) -> list[str]:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                res = await client.get(f"{self.base_url}/api/tags")
                res.raise_for_status()
        except httpx.TimeoutException as e:
            raise LLMTimeoutError("Ollama の応答がありません。少し待ってから再度お試しください。") from e
        except httpx.HTTPError as e:
            raise LLMUnavailableError(
                "Ollama に接続できません。Ollama アプリが起動しているか確認してください。"
            ) from e
        return sorted(m["name"] for m in res.json().get("models", []))


def get_llm_client() -> OllamaClient:
    """FastAPI の Depends で使う。テスト時はここを差し替えれば偽の LLM を使える。"""
    return OllamaClient()

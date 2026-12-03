"""LLM クライアントの共通インターフェースとエラー型。

アプリの他の部分は「Ollama」を直接知らず、この LLMClient だけを使う。
こうしておくと、将来 LM Studio など別の実行基盤に変えるときも、
新しいクライアントクラスを1つ書くだけで済む。
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Protocol


class LLMError(Exception):
    """LLM 関連エラーの親クラス。message は画面にそのまま出せる日本語にする。"""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class LLMUnavailableError(LLMError):
    """Ollama に接続できない（起動していない等）。"""


class ModelNotFoundError(LLMError):
    """指定したモデルがインストールされていない。"""


class LLMTimeoutError(LLMError):
    """応答が時間内に返ってこなかった。"""


@dataclass
class ChatMessage:
    role: str  # "system" | "user" | "assistant"
    content: str


class LLMClient(Protocol):
    async def list_models(self) -> list[str]: ...

    async def chat_stream(
        self, model: str, messages: list[ChatMessage], *, temperature: float = 0.5
    ) -> AsyncIterator[str]:
        """生成された文字列を少しずつ返す。"""
        ...

    async def chat_json(
        self,
        model: str,
        messages: list[ChatMessage],
        *,
        schema: dict[str, Any],
        temperature: float = 0.1,
    ) -> dict[str, Any]:
        """JSON Schema の形に固定した出力を返す。"""
        ...

    async def chat_text(
        self, model: str, messages: list[ChatMessage], *, temperature: float = 0.3
    ) -> str:
        """全文をまとめて返す（要約などに使う）。"""
        ...

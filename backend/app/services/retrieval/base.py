"""教材検索（RAG）の受け口。

将来、授業資料や教科書を登録して AI が参照できるようにするときは、
Retriever を実装したクラス（例：ベクトル検索）を作り、get_retriever() で返すようにする。
今は何も返さない NullRetriever を使う。文脈の組み立て側はすでに「参考資料」を受け取れる。
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass
class RetrievedChunk:
    source: str  # 資料名（例：「数学プリント3 p.2」）
    text: str


class Retriever(Protocol):
    def retrieve(
        self, query: str, *, subject_id: int | None, unit_id: int | None, limit: int = 3
    ) -> list[RetrievedChunk]: ...


class NullRetriever:
    def retrieve(
        self, query: str, *, subject_id: int | None, unit_id: int | None, limit: int = 3
    ) -> list[RetrievedChunk]:
        return []


def get_retriever() -> Retriever:
    return NullRetriever()

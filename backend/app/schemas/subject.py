"""教科・単元 API の入出力の型。

Pydantic の型を書いておくと、FastAPI が入力を自動でチェックし、
おかしな値（空の名前、存在しない評価値など）は 422 エラーで弾いてくれる。
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SelfRating = Literal["strong", "normal", "weak"]
SubjectColor = Literal["pink", "lavender", "mint", "sky", "peach", "lemon"]


def _strip(v: str) -> str:
    return v.strip() if isinstance(v, str) else v


class UnitCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    self_rating: SelfRating = "normal"

    _strip_name = field_validator("name", mode="before")(_strip)


class UnitUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    self_rating: SelfRating | None = None

    _strip_name = field_validator("name", mode="before")(_strip)


class UnitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    subject_id: int
    name: str
    self_rating: SelfRating
    mastery: float | None


class SubjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=30)
    color: SubjectColor = "pink"
    self_rating: SelfRating = "normal"

    _strip_name = field_validator("name", mode="before")(_strip)


class SubjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=30)
    color: SubjectColor | None = None
    self_rating: SelfRating | None = None

    _strip_name = field_validator("name", mode="before")(_strip)


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    color: SubjectColor
    self_rating: SelfRating
    units: list[UnitOut]

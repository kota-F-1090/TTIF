"""動作確認・LLM の接続状態・設定の API。"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.services.app_settings import get_eval_model, get_model, set_setting
from app.services.llm.base import LLMError
from app.services.llm.ollama_client import OllamaClient, get_llm_client

router = APIRouter(tags=["system"])


@router.get("/health")
def health():
    return {"status": "ok", "db_path": str(settings.db_path)}


class LLMStatus(BaseModel):
    connected: bool
    model: str
    model_available: bool
    eval_model: str
    eval_model_available: bool
    models: list[str]
    error: str | None = None


@router.get("/llm/status", response_model=LLMStatus)
async def llm_status(db: Session = Depends(get_db), llm: OllamaClient = Depends(get_llm_client)):
    model, eval_model = get_model(db), get_eval_model(db)
    try:
        models = await llm.list_models()
    except LLMError as e:
        return LLMStatus(
            connected=False,
            model=model,
            model_available=False,
            eval_model=eval_model,
            eval_model_available=False,
            models=[],
            error=e.message,
        )
    return LLMStatus(
        connected=True,
        model=model,
        model_available=model in models,
        eval_model=eval_model,
        eval_model_available=eval_model in models,
        models=models,
    )


class SettingsOut(BaseModel):
    model: str
    eval_model: str


class SettingsUpdate(BaseModel):
    model: str | None = Field(default=None, min_length=1, max_length=100)
    eval_model: str | None = Field(default=None, min_length=1, max_length=100)


def _current(db: Session) -> SettingsOut:
    return SettingsOut(model=get_model(db), eval_model=get_eval_model(db))


@router.get("/settings", response_model=SettingsOut)
def read_settings(db: Session = Depends(get_db)):
    return _current(db)


@router.put("/settings", response_model=SettingsOut)
def update_settings(body: SettingsUpdate, db: Session = Depends(get_db)):
    for key, value in body.model_dump(exclude_none=True).items():
        set_setting(db, key, value.strip())
    return _current(db)

"""動作確認・LLM の接続状態・設定の API。"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.services.app_settings import get_model, set_setting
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
    models: list[str]
    error: str | None = None


@router.get("/llm/status", response_model=LLMStatus)
async def llm_status(db: Session = Depends(get_db), llm: OllamaClient = Depends(get_llm_client)):
    model = get_model(db)
    try:
        models = await llm.list_models()
    except LLMError as e:
        return LLMStatus(connected=False, model=model, model_available=False, models=[], error=e.message)
    return LLMStatus(connected=True, model=model, model_available=model in models, models=models)


class SettingsOut(BaseModel):
    model: str


class SettingsUpdate(BaseModel):
    model: str = Field(min_length=1, max_length=100)


@router.get("/settings", response_model=SettingsOut)
def read_settings(db: Session = Depends(get_db)):
    return SettingsOut(model=get_model(db))


@router.put("/settings", response_model=SettingsOut)
def update_settings(body: SettingsUpdate, db: Session = Depends(get_db)):
    set_setting(db, "model", body.model.strip())
    return SettingsOut(model=get_model(db))

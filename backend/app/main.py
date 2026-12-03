"""FastAPI アプリの入口。

- /api/... で始まる URL は API（routers）が担当する。
- それ以外の URL は、ビルド済みの画面（frontend/dist）を返す。
  これにより、スマホからは「PCのIPアドレス:8000」を開くだけで使える。
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.db import init_db
from app.routers import learner, schedule, study, subjects, system, tutor

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()  # 起動時に足りないテーブルを作る
    yield


app = FastAPI(title="TTIF API", lifespan=lifespan)

app.include_router(system.router, prefix="/api")
app.include_router(subjects.router, prefix="/api")
app.include_router(tutor.router, prefix="/api")
app.include_router(learner.router, prefix="/api")
app.include_router(schedule.router, prefix="/api")
app.include_router(study.router, prefix="/api")


if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        # 存在しない API は画面のHTMLではなく 404 を返す（呼び出し側がエラーに気づけるように）
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        # React Router の画面（/tutor など）を直接開いても index.html を返す
        file = FRONTEND_DIST / path
        if path and file.is_file() and FRONTEND_DIST in file.resolve().parents:
            return FileResponse(file)
        return FileResponse(FRONTEND_DIST / "index.html")

"""テスト共通の準備。

本物のDB（%LOCALAPPDATA%\\TTIF）を汚さないよう、テストごとに一時フォルダのDBを使う。
環境変数は app を import する前に設定する必要があるので、ここで先に設定する。
"""

import os
import tempfile

os.environ["TTIF_DATA_DIR"] = tempfile.mkdtemp(prefix="ttif-test-")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine)
    init_db()
    with TestClient(app) as c:
        yield c

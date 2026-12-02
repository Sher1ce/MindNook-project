import os
from pathlib import Path
import sys

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

# 在导入应用前关闭外部依赖，默认数据库也不落入仓库。
os.environ["TESTING"] = "1"
os.environ["EMBEDDINGS"] = "off"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
_REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO_ROOT / "backend"))
sys.path.insert(0, str(_REPO_ROOT))

from app import db
from app.config import get_settings
from app.main import app
from app.services.materials import documents
from app.services.agent import workspace


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("离线测试禁止真实网络请求")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked)
    monkeypatch.setenv("TESTING", "1")
    settings = get_settings()
    monkeypatch.setattr(settings, "embeddings", "off")
    monkeypatch.setattr(settings, "deepseek_api_key", "")
    monkeypatch.setattr(settings, "tavily_api_key", "")
    monkeypatch.setattr(settings, "default_user_id", "local")


@pytest.fixture(autouse=True)
def lazy_curation(monkeypatch):
    """治理后台任务在测试中按需执行，避免线程间竞态污染无关断言。

    真实异步调度（提交后由 lifespan 线程池消费）由 8011 端到端脚本验证；
    治理用例在需要时显式调用 ``curation_queue.drain_tasks``。
    """
    from app.services.materials import curation, curation_queue

    pending = []

    def submit(job_id):
        if job_id not in pending:
            pending.append(job_id)

    def drain(timeout=30):
        while pending:
            curation.run_job(pending.pop(0))

    monkeypatch.setattr(curation_queue, "submit_job", submit)
    monkeypatch.setattr(curation_queue, "drain_tasks", drain)


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
    monkeypatch.setattr(documents, "STORAGE_ROOT", tmp_path)
    monkeypatch.setattr(workspace, "ROOT_DIR", tmp_path)
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()


@pytest.fixture
def db_session(client):
    with db.SessionLocal() as session:
        yield session


@pytest.fixture
def document(client):
    response = client.post("/api/documents/text", json={
        "title": "材料力学", "text": "# 应力集中\n" + "应力集中是局部应力增大的现象，弹性材料遵循胡克定律。" * 60,
        "tags": ["力学"],
    })
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ready", response.text
    return response.json()


@pytest.fixture
def quiz(client, document):
    response = client.post("/api/quizzes/generate", json={
        "document_ids": [document["id"]], "count": 2, "types": ["single_choice", "true_false"],
    })
    assert response.status_code == 200, response.text
    return response.json()

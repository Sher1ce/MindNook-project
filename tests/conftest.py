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

from app import db  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402
from app.services.agent import workspace  # noqa: E402
from app.services.materials import documents  # noqa: E402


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
def course_document(client):
    topics = {
        "应力集中": "几何突变会导致局部峰值应力超过名义应力。薄板开圆孔时，应在孔缘寻找峰值。只研究整体均匀应力会漏掉裂纹最先萌生的位置。",
        "胡克定律": "线弹性拉伸中应力等于弹性模量乘以应变。给定钢杆的弹性模量与轴向伸长，先计算伸长率，再换算应力。超过比例极限时应改用材料实测曲线。",
        "弯曲正应力": "纯弯曲截面中的正应力沿高度线性分布。中性轴位置处正应力为零；已知截面惯性矩后，用弯矩乘以离轴距离再除以截面惯性矩。",
        "扭转剪应力": "实心圆轴承受扭矩时，横截面的切应力沿半径增大。给定轴的直径与外加扭矩，求出极惯性矩后可以定位最大切应力出现于外圆周。",
        "压杆失稳": "细长直杆受轴向压力会突然弯曲。欧拉公式适用于细长弹性杆；两端铰支时有效长度为杆长。提高截面惯性矩可提高理论临界载荷。",
        "疲劳寿命": "交变载荷会使材料在低于静强度的条件下损坏。通过记录应力幅和失效循环次数绘制寿命曲线；表面划痕会提前触发疲劳裂纹。",
        "应变能": "由外力逐步加载产生的变形可储存弹性能。对在线弹性范围内拉长的弹簧，力位移图是一条直线，三角形面积给出储存的能量。",
        "冲击载荷": "重物从高处跌落时势能转成构件变形能。给定跌落高度和弹簧刚度，联立能量方程得到最大压缩量，不能用相同质量的静载荷代替。",
    }
    response = client.post("/api/documents/text", json={
        "title": "材料力学", "tags": ["力学"],
        "text": "\n\n".join(f"## {heading}\n\n{body}" for heading, body in topics.items()),
    })
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def quiz(client, document):
    response = client.post("/api/quizzes/generate", json={
        "document_ids": [document["id"]], "count": 2, "types": ["single_choice", "true_false"],
    })
    assert response.status_code == 200, response.text
    return response.json()

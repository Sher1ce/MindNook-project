import json
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.llm import FakeLLM, LLMError, LLMNotConfigured
from app.models import Chunk, Document, WritingSubmission, WritingTask, now
from app.services.platform import prompts
from app.services.teaching import writing


CONTENT = "Campus life are very important. Students learn useful skills and make new friends."
INLINE = {"type": "essay", "level": "cet4", "prompt": "Write about campus life.", "content": CONTENT}


def create_task(client, **extra):
    response = client.post("/api/writing/tasks", json={
        "type": "essay", "level": "cet4", "prompt": "Write about campus life.", **extra,
    })
    assert response.status_code == 200, response.text
    return response.json()


def submit(client, **extra):
    response = client.post("/api/writing/submissions", json={**INLINE, **extra})
    assert response.status_code == 200, response.text
    return response.json()


class StubLLM:
    def __init__(self, *results):
        self.results = results
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append(([dict(message) for message in messages], kwargs))
        result = self.results[min(len(self.calls) - 1, len(self.results) - 1)]
        if isinstance(result, Exception):
            raise result
        return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)


def mock_llm(monkeypatch, *results):
    llm = StubLLM(*results)
    monkeypatch.setattr(writing, "get_llm", lambda: llm)
    return llm


@pytest.mark.parametrize("kind", ["essay", "translation", "sentence"])
@pytest.mark.parametrize("level", ["cet4", "cet6"])
def test_generate_task(client, db_session, kind, level):
    response = client.post("/api/writing/tasks/generate", json={
        "type": kind, "level": level, "topic": "校园生活",
    })
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["type"] == kind and task["level"] == level
    assert task["source"] == "ai" and task["direction"] == "zh2en"
    assert task["reference"] is None and task["tips"] and task["prompt"]
    assert task["created_at"].endswith("+00:00")
    saved = db_session.get(WritingTask, task["id"])
    assert saved.user_id == "local" and saved.prompt == task["prompt"]
    assert client.get(f"/api/writing/tasks/{task['id']}").json() == task


def test_custom_tasks_and_filters(client, db_session):
    first = create_task(client)
    second = create_task(client, type="translation", level="cet6", prompt="Translate this.", direction="en2zh")
    third = create_task(client, type="sentence", level="cet6")
    # Windows 的系统时钟可能为连续请求返回同一时间；显式构造不同创建时间。
    moment = now()
    for index, task in enumerate((first, second, third)):
        created_at = moment + timedelta(seconds=index)
        db_session.get(WritingTask, task["id"]).created_at = created_at
        task["created_at"] = created_at.isoformat() + "+00:00"
    db_session.commit()
    assert first["source"] == "user" and first["tips"] == ""
    assert second["direction"] == "en2zh"
    assert client.get("/api/writing/tasks").json() == [third, second, first]
    assert client.get("/api/writing/tasks?type=translation&level=cet6").json() == [second]
    assert client.get("/api/writing/tasks?type=essay&level=cet6").json() == []
    assert client.get("/api/writing/tasks?limit=1").json() == [third]


@pytest.mark.parametrize("kind,expected", [
    ("essay", [("内容", 5), ("组织", 3), ("语言", 7)]),
    ("translation", [("内容", 7), ("语言", 5), ("衔接", 3)]),
    ("sentence", [("内容", 7), ("语言", 8)]),
])
def test_grade_task_and_persist_report(client, db_session, kind, expected):
    task = create_task(client, type=kind)
    # 只传题目ID和作答，题型/级别/方向以已存题目为准。
    response = client.post("/api/writing/submissions", json={"task_id": task["id"], "content": CONTENT})
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["task"] == task and report["task_id"] == task["id"]
    assert report["task_type"] == kind and report["level"] == "cet4"
    assert report["max_score"] == 15 and 0 <= report["score"] <= 15
    assert [(d["name"], d["max"]) for d in report["dimensions"]] == expected
    assert all(0 <= d["score"] <= d["max"] for d in report["dimensions"])
    assert abs(sum(d["score"] for d in report["dimensions"]) - report["score"]) <= 0.6
    assert report["reference"] and report["overall"] and report["band_desc"]
    assert len(report["sentence_fixes"]) == 1 and report["upgrades"]
    assert report["word_count"] == 13
    assert client.get(f"/api/writing/submissions/{report['id']}").json() == report
    saved = db_session.get(WritingSubmission, report["id"])
    assert saved.content == CONTENT and saved.report["dimensions"] == report["dimensions"]
    if kind == "essay":
        assert report["score"] == 11 and report["band"] == "良好（10-12）"
        assert [d["score"] for d in report["dimensions"]] == [4, 2.5, 4.5]


def test_inline_submission_does_not_create_task(client, db_session):
    result = submit(client)
    assert result["task_id"] is None and result["task"] is None
    assert db_session.scalar(select(func.count(WritingTask.id))) == 0
    assert db_session.get(WritingSubmission, result["id"]).task_id is None


@pytest.mark.parametrize("content,message", [
    ("", "内容太短，至少 20 个字符"), ("a" * 19, "内容太短，至少 20 个字符"),
    (" " * 30, "内容太短，至少 20 个字符"), ("a" * 8001, "内容太长，最多 8000 个字符"),
])
def test_content_validation(client, monkeypatch, db_session, content, message):
    llm = mock_llm(monkeypatch, {})
    response = client.post("/api/writing/submissions", json={**INLINE, "content": content})
    assert response.status_code == 422 and response.json() == {"detail": message}
    assert not llm.calls
    assert db_session.scalar(select(func.count(WritingSubmission.id))) == 0


@pytest.mark.parametrize("length", [20, 8000])
def test_content_length_boundaries(client, length):
    assert submit(client, content="a" * length)["content"] == "a" * length


def test_ocr_content_overrides_text(client, db_session, monkeypatch):
    document = Document(user_id="local", title="作文照片", source_type="image", status="ready")
    db_session.add(document)
    db_session.flush()
    lines = ["Students learn useful skills.", "They make new friends on campus."]
    for ordinal in (1, 0):
        db_session.add(Chunk(user_id="local", document_id=document.id, ordinal=ordinal, text=lines[ordinal]))
    # 相同文档下其他用户的异常片段也不能混入作答。
    db_session.add(Chunk(user_id="other", document_id=document.id, ordinal=2, text="private"))
    db_session.commit()
    llm = mock_llm(monkeypatch, {"score": 11, "reference": "A reference."})
    report = submit(client, image_document_id=document.id, content="x" * 8001)
    assert report["content"] == "\n".join(lines)
    payload = json.loads(llm.calls[0][0][1]["content"])
    assert payload["content"] == report["content"]
    assert report["word_count"] == 10


def test_ocr_missing_wrong_type_or_empty(client, db_session):
    assert client.post("/api/writing/submissions", json={**INLINE, "image_document_id": "missing"}).status_code == 404
    for source_type, status in (("text", 400), ("image", 422)):
        document = Document(user_id="local", title="资料", source_type=source_type, status="ready")
        db_session.add(document)
        db_session.commit()
        response = client.post("/api/writing/submissions", json={**INLINE, "image_document_id": document.id})
        assert response.status_code == status


def test_history_stats_and_recent_ten(client, db_session):
    assert client.get("/api/writing/stats").json() == {
        "total": 0, "avg_score": 0, "by_type": {"essay": 0, "translation": 0, "sentence": 0}, "trend": [],
    }
    assert client.get("/api/writing/submissions").json() == []
    start = now() - timedelta(days=20)
    rows = []
    for index in range(12):
        item = WritingSubmission(user_id="local", type=list(writing.DIMENSIONS)[index % 3],
                                 level="cet6", content=CONTENT, score=index, created_at=start + timedelta(days=index))
        db_session.add(item)
        rows.append(item)
    db_session.add(WritingSubmission(user_id="other", type="essay", level="cet4", content=CONTENT, score=15))
    db_session.commit()
    stats = client.get("/api/writing/stats").json()
    assert stats["total"] == 12 and stats["avg_score"] == 5.5
    assert stats["by_type"] == {"essay": 4, "translation": 4, "sentence": 4}
    assert stats["trend"] == [{"date": item.created_at.date().isoformat(), "score": item.score} for item in rows[2:]]
    history = client.get("/api/writing/submissions?limit=2").json()
    assert [item["id"] for item in history] == [rows[-1].id, rows[-2].id]
    assert set(history[0]) == {"id", "task_id", "task_prompt", "task_type", "level", "score", "band", "word_count", "created_at"}


def test_user_isolation(client, db_session, monkeypatch):
    task = create_task(client)
    report = submit(client, task_id=task["id"])
    document = Document(user_id="local", title="私有图片", source_type="image", status="ready")
    db_session.add(document)
    db_session.commit()
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    for path in (f"/api/writing/tasks/{task['id']}", f"/api/writing/submissions/{report['id']}"):
        assert client.get(path).status_code == 404
    assert client.get("/api/writing/tasks").json() == []
    assert client.get("/api/writing/submissions").json() == []
    assert client.get("/api/writing/stats").json()["total"] == 0
    for extra in ({"task_id": task["id"]}, {"image_document_id": document.id}):
        assert client.post("/api/writing/submissions", json={**INLINE, **extra}).status_code == 404


@pytest.mark.parametrize("path", ["tasks", "submissions"])
def test_missing_resources(client, path):
    assert client.get(f"/api/writing/{path}/missing").status_code == 404
    assert client.post("/api/writing/submissions", json={"task_id": "missing", "content": CONTENT}).status_code == 404


@pytest.mark.parametrize("path,body", [
    ("tasks/generate", {"type": "invalid", "level": "cet4"}),
    ("tasks/generate", {"type": "essay", "level": "invalid"}),
    ("tasks", {"type": "essay", "level": "cet4", "prompt": "   "}),
    ("tasks", {"type": "essay", "level": "cet4", "prompt": ""}),
    ("tasks", {"type": "essay", "level": "cet4", "prompt": "topic", "direction": "bad"}),
    ("submissions", {"content": CONTENT}),
    ("submissions", {"type": "essay", "level": "cet4", "prompt": " "}),
])
def test_invalid_payload(client, path, body):
    assert client.post(f"/api/writing/{path}", json=body).status_code == 422


@pytest.mark.parametrize("query", ["tasks?type=bad", "tasks?level=bad", "tasks?limit=0", "submissions?limit=-1"])
def test_invalid_queries(client, query):
    assert client.get(f"/api/writing/{query}").status_code == 422


def test_normalize_score_uses_dimensions(client, monkeypatch, db_session):
    llm = mock_llm(monkeypatch, {
        "score": 9, "band": "一般（7-9）", "band_desc": "旧档位",
        "dimensions": [{"name": "语言", "score": 6, "max": 100},
                       {"name": "内容", "score": 4, "max": 100},
                       {"name": "组织", "score": 3, "max": 100}],
    })
    report = submit(client)
    assert report["score"] == 13 and report["band"] == "优秀（13-15）"
    assert report["band_desc"] != "旧档位"
    assert [d["score"] for d in report["dimensions"]] == [4, 3, 6]
    assert [d["max"] for d in report["dimensions"]] == [5, 3, 7]
    assert db_session.get(WritingSubmission, report["id"]).score == 13
    assert client.get("/api/writing/stats").json()["avg_score"] == 13
    assert llm.calls[0][1]["json_mode"] is True


@pytest.mark.parametrize("score,parts,expected", [
    (100, [100, 100, 100], 15), (-8, [-4, -3, -7], 0),
    (11.6, [4, 3, 4], 11.6), (11.601, [4, 3, 4], 11),
    (None, [4, 3, 6], 13), ("9", ["4", "3", "6"], 13),
])
def test_score_clamping_and_tolerance(client, monkeypatch, score, parts, expected):
    mock_llm(monkeypatch, {"score": score, "dimensions": [{"score": part} for part in parts]})
    report = submit(client)
    assert report["score"] == expected
    assert abs(sum(d["score"] for d in report["dimensions"]) - report["score"]) <= 0.60000001
    assert all(0 <= d["score"] <= d["max"] for d in report["dimensions"])


def test_defaults_and_fix_limit(client, monkeypatch):
    mock_llm(monkeypatch, {"score": 12, "sentence_fixes": [{"original": "wrong"}] * 10})
    report = submit(client)
    assert report["score"] == 12
    assert len(report["dimensions"]) == 3
    assert sum(d["score"] for d in report["dimensions"]) == pytest.approx(12)
    assert len(report["sentence_fixes"]) == 8
    assert report["sentence_fixes"][0] == {"original": "wrong", "issue": "", "suggestion": ""}
    assert report["overall"] == report["reference"] == "" and report["upgrades"] == []


@pytest.mark.parametrize("wrap", [lambda value: value, lambda value: [value]])
def test_object_and_array_responses(client, monkeypatch, wrap):
    llm = mock_llm(monkeypatch, wrap({"prompt": "A generated writing task."}))
    response = client.post("/api/writing/tasks/generate", json={"type": "sentence", "level": "cet6", "topic": "科技"})
    assert response.status_code == 200, response.text
    assert response.json()["prompt"] == "A generated writing task."
    payload = json.loads(llm.calls[0][0][1]["content"])
    assert payload == {"type": "sentence", "level": "cet6", "topic": "科技"}
    mock_llm(monkeypatch, wrap({"score": 11}))
    assert submit(client)["score"] == 11


@pytest.mark.parametrize("path,payload,valid", [
    ("tasks/generate", {"type": "essay", "level": "cet4"}, {"prompt": "Write an essay."}),
    ("submissions", INLINE, {"score": 11}),
])
def test_retry_success(client, monkeypatch, path, payload, valid):
    llm = mock_llm(monkeypatch, "invalid json", valid)
    response = client.post(f"/api/writing/{path}", json=payload)
    assert response.status_code == 200, response.text
    assert len(llm.calls) == 2
    assert llm.calls[1][0][-1] == prompts.retry_message()


@pytest.mark.parametrize("invalid", [
    "not json", [], "null", {"score": "bad"}, {"score": float("nan")},
    {"score": float("inf")}, {"score": True}, {"dimensions": "bad"},
    {"dimensions": ["bad"]}, {"upgrades": "bad"}, LLMError("服务失败"),
])
def test_grade_failure_retries_once_and_does_not_persist(client, monkeypatch, db_session, invalid):
    llm = mock_llm(monkeypatch, invalid)
    response = client.post("/api/writing/submissions", json=INLINE)
    assert response.status_code == 502, response.text
    assert len(llm.calls) == 2 and isinstance(response.json()["detail"], str)
    assert db_session.scalar(select(func.count(WritingSubmission.id))) == 0


def test_generate_failure_and_not_configured(client, db_session, monkeypatch):
    llm = mock_llm(monkeypatch, {"prompt": " "})
    payload = {"type": "essay", "level": "cet4"}
    assert client.post("/api/writing/tasks/generate", json=payload).status_code == 502
    assert len(llm.calls) == 2
    assert db_session.scalar(select(func.count(WritingTask.id))) == 0

    def no_key():
        raise LLMNotConfigured("未配置 DEEPSEEK_API_KEY")

    monkeypatch.setattr(writing, "get_llm", no_key)
    assert client.post("/api/writing/tasks/generate", json=payload).status_code == 503
    assert client.post("/api/writing/submissions", json=INLINE).status_code == 503
    # 手动出题和读取历史无需模型配置。
    assert create_task(client)["source"] == "user"
    assert client.get("/api/writing/stats").status_code == 200


def test_task_metadata_wins_and_chinese_word_count(client, monkeypatch):
    task = create_task(client, type="sentence", level="cet6", direction="en2zh")
    llm = mock_llm(monkeypatch, {"score": 10})
    text = "校园生活能帮助学生学习实用技能并结交许多新朋友。"
    result = submit(client, task_id=task["id"], content=text)
    payload = json.loads(llm.calls[0][0][1]["content"])
    assert payload["type"] == "sentence" and payload["level"] == "cet6" and payload["direction"] == "en2zh"
    assert result["word_count"] == len(text) - 1


def test_fake_llm_and_rubric():
    llm = FakeLLM()
    for system in (prompts.WRITING_TASK, prompts.WRITING_GRADE):
        messages = [{"role": "system", "content": system}, {"role": "user", "content": "{}"}]
        assert llm.chat(messages, json_mode=True) == llm.chat(messages, json_mode=True)
    grade = json.loads(llm.chat([{"role": "system", "content": prompts.WRITING_GRADE}]))
    assert grade["score"] == 11
    assert [d["score"] for d in grade["dimensions"]] == [4, 2.5, 4.5]
    assert grade["reference"] and len(grade["sentence_fixes"]) == 1
    assert all(anchor in prompts.WRITING_GRADE for anchor in ("13-15", "10-12", "7-9", "4-6", "1-3"))

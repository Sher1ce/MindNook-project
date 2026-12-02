from io import BytesIO
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZipFile

import pytest
from docx import Document

from app.config import get_settings
from app.models import Question, Quiz
from app.services.agent import workspace

TITLE = '自测 <script>alert("title")</script>'
STEM = '选择一项 <img src=x onerror="alert(1)">'
ANSWER = "仅在答案版出现"
EXPLANATION = "仅在解析出现 <script>alert(2)</script>"


@pytest.fixture
def paper(db_session):
    quiz = Quiz(title=TITLE, document_ids=[])
    db_session.add(quiz)
    db_session.flush()
    db_session.add(Question(
        quiz_id=quiz.id, ordinal=1, type="single_choice", difficulty="medium",
        stem=STEM, options=[{"key": "A", "text": "甲 <b>选项</b>"}],
        answer=ANSWER, explanation=EXPLANATION, kp_analysis="不可导出的内部笔记",
    ))
    db_session.commit()
    return quiz


@pytest.mark.parametrize("include_answers", [True, False])
def test_docx_export(client, paper, include_answers):
    response = client.get(f"/api/quizzes/{paper.id}/export", params={
        "format": "docx", "include_answers": include_answers,
    })
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].endswith("wordprocessingml.document")
    disposition, encoded = response.headers["content-disposition"].split("filename*=UTF-8''")
    assert disposition == "attachment; "
    filename = unquote(encoded)
    assert filename.startswith("自测") and filename.endswith(f"_{paper.id[:8]}_{'含答案' if include_answers else '试卷'}.docx")
    assert not set(filename) & set('<>:"/\\|?*')
    with ZipFile(BytesIO(response.content)) as archive:
        assert archive.testzip() is None
        assert "word/document.xml" in archive.namelist()
    document = Document(BytesIO(response.content))
    body = "\n".join(p.text for p in document.paragraphs)
    assert TITLE in body and STEM in body and "A. 甲 <b>选项</b>" in body
    assert "中等" in body and "共 1 题" in body
    for value in (ANSWER, EXPLANATION, "参考答案与解析"):
        assert (value in body) is include_answers
    assert "不可导出的内部笔记" not in body


@pytest.mark.parametrize("format", ["html", "md"])
def test_text_exports_escape_dynamic_values(client, paper, format):
    endpoint = f"/api/quizzes/{paper.id}/export"
    response = client.get(endpoint, params={"format": format, "download": False})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html" if format == "html" else "text/markdown")
    assert "<script>" not in response.text and "<img " not in response.text and "<b>" not in response.text
    assert "&lt;script&gt;" in response.text and "&lt;img " in response.text and "&lt;b&gt;" in response.text
    assert ANSWER in response.text and "不可导出的内部笔记" not in response.text
    if format == "html":
        assert "@media print" in response.text and "size: A4" in response.text
        assert response.headers["content-disposition"].startswith("inline;")
        assert client.get(endpoint, params={"format": format}).headers["content-disposition"].startswith("attachment;")
    else:
        assert response.text.startswith("# 自测")
        assert response.headers["content-disposition"].startswith("attachment;")
    blank = client.get(endpoint, params={"format": format, "include_answers": False})
    assert blank.status_code == 200
    assert ANSWER not in blank.text and "参考答案与解析" not in blank.text


@pytest.mark.parametrize("format", ["docx", "html", "md"])
def test_save_list_and_download(client, paper, tmp_path, format):
    response = client.post(f"/api/quizzes/{paper.id}/save-to-workspace", json={
        "format": format, "include_answers": False, "subdir": "试卷/本周",
    })
    assert response.status_code == 200, response.text
    saved = response.json()
    path = saved["path"]
    assert path.startswith("试卷/本周/") and saved["format"] == format
    assert client.get("/api/workspace/files").json() == {"files": [path]}
    download = client.get("/api/workspace/download", params={"path": path})
    assert download.status_code == 200
    assert download.content == (tmp_path / "data" / "workspace" / path).read_bytes()
    answered = client.post(f"/api/quizzes/{paper.id}/save-to-workspace", json={
        "format": format, "include_answers": True, "subdir": "试卷/本周",
    })
    assert answered.status_code == 200, answered.text
    answered_path = answered.json()["path"]
    assert answered_path != path
    assert set(client.get("/api/workspace/files").json()["files"]) == {path, answered_path}
    assert len(download.content) == saved["size"]
    assert unquote(download.headers["content-disposition"]).endswith(Path(path).name)
    direct = client.get(f"/api/quizzes/{paper.id}/export", params={"format": format, "include_answers": False})
    assert download.headers["content-type"] == direct.headers["content-type"]
    if format == "docx":
        assert [p.text for p in Document(BytesIO(download.content)).paragraphs] == [
            p.text for p in Document(BytesIO(direct.content)).paragraphs
        ]
        inline = client.get("/api/workspace/file", params={"path": path})
        assert inline.status_code == 400
        assert inline.json()["detail"] == "该文件为二进制文档，请点击下载查看"
    else:
        assert download.content == direct.content


@pytest.mark.parametrize("path", ["../outside", r"sub\..\outside", "C:/outside", "/outside", ".trash"])
def test_workspace_path_traversal(client, paper, path):
    response = client.post(f"/api/quizzes/{paper.id}/save-to-workspace", json={"format": "md", "subdir": path})
    assert response.status_code == 400
    assert client.get("/api/workspace/download", params={"path": f"{path}/quiz.docx"}).status_code == 400
    assert client.get("/api/workspace/files").json() == {"files": []}


def test_foreign_quiz_is_hidden(client, db_session, paper):
    paper.user_id = "other-user"
    db_session.commit()
    endpoint = f"/api/quizzes/{paper.id}"
    assert client.get(f"{endpoint}/export", params={"format": "docx"}).status_code == 404
    assert client.post(f"{endpoint}/save-to-workspace", json={"format": "md"}).status_code == 404


def test_exam_answer_export_respects_reveal(client, db_session, paper, monkeypatch):
    monkeypatch.setattr(get_settings(), "exam_mode_enabled", True)
    paper.activity_kind = "summative"
    db_session.commit()
    endpoint = f"/api/quizzes/{paper.id}"
    params = {"format": "md"}
    assert client.get(f"{endpoint}/export", params=params).json()["detail"]["code"] == "EXAM_REVEAL_REQUIRED"
    started = client.post(f"{endpoint}/attempts/start", json={"mode": "normal"})
    assert started.status_code == 200, started.text
    assert client.get(f"{endpoint}/export", params=params).json()["detail"]["code"] == "EXAM_ACTIVE"
    assert client.post(f"{endpoint}/save-to-workspace", json=params).status_code == 409
    blank = client.get(f"{endpoint}/export", params={**params, "include_answers": False})
    assert blank.status_code == 200 and ANSWER not in blank.text
    attempt = started.json()["attempt_id"]
    submitted = client.post(f"{endpoint}/attempts/{attempt}/submit", json={})
    assert submitted.status_code in (200, 202), submitted.text
    assert client.get(f"{endpoint}/export", params=params).json()["detail"]["code"] == "EXAM_REVEAL_REQUIRED"
    assert client.post(f"{endpoint}/attempts/{attempt}/reveal").status_code == 200
    revealed = client.get(f"{endpoint}/export", params=params)
    assert revealed.status_code == 200 and ANSWER in revealed.text


def test_pdf_binary_limits_and_hard_link_guard(client, tmp_path, monkeypatch):
    payload = b"%PDF-1.4\n"
    path = "试卷.pdf"
    workspace.write_binary_file(path, payload)
    download = client.get("/api/workspace/download", params={"path": path})
    assert download.status_code == 200 and download.content == payload
    assert download.headers["content-type"] == "application/pdf"
    monkeypatch.setattr(workspace, "MAX_BINARY_BYTES", len(payload))
    with pytest.raises(workspace.WorkspaceError):
        workspace.write_binary_file(path, payload + b"x")
    assert workspace.read_binary_file(path) == payload
    target = tmp_path / "data" / "workspace" / path
    target.write_bytes(payload + b"x")
    with pytest.raises(workspace.WorkspaceError):
        workspace.read_binary_file(path)
    target.write_bytes(payload)
    (target.parent / "alias.pdf").hardlink_to(target)
    assert client.get("/api/workspace/files").json() == {"files": []}
    assert client.get("/api/workspace/download", params={"path": path}).status_code == 400
    with pytest.raises(workspace.WorkspaceError):
        workspace.write_binary_file(path, payload)

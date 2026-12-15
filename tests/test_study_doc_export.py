"""Study document confirmation, download and rollback."""
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace

import docx
import pymupdf
import pytest
from fastapi import HTTPException

from app.models import ChatSession
from app.services.agent import action_executor, action_policy, ai_tools, workspace

TOOL = "export_study_document"
BODY = """## 重点

- **复习** `code`
- 练习

1. 例题

> 提示

|章节|内容|
|---|---|
|一|极限|
"""


@pytest.fixture
def sid(db_session):
    session = ChatSession(user_id="local", title="export")
    db_session.add(session)
    db_session.commit()
    return session.id


def propose(db, sid, path, fmt):
    return action_executor.propose(db, sid, "local", "export", TOOL,
                                   dict(path=path, format=fmt, title="学习计划", markdown_content=BODY))


def approve(client, p):
    return client.post("/api/agent/runs/" + p["run_id"] + "/confirm",
                       json=dict(confirmation_id=p["confirmation_id"], decision="approve"))


@pytest.mark.parametrize("fmt,old", [("pdf", None), ("docx", None), ("md", None), ("pdf", b"%PDF-\xff\x00")])
def test_export(client, db_session, sid, fmt, old):
    path = "exports/复习." + fmt
    if old:
        workspace.write_binary_file(path, old)
    p = propose(db_session, sid, path, fmt)
    preview = p["preview"]
    assert preview["path"] == path and preview["format"] == fmt
    assert preview["preview_excerpt"] == BODY and preview["reversible"]
    assert preview["expected_version"] == (sha256(old).hexdigest() if old else "missing")
    response = approve(client, p)
    assert response.status_code == 200, response.text
    assert response.json()["verification"]["verified"]
    url = "/api/workspace/download"
    download = client.get(url, params={"path": path})
    assert download.status_code == 200 and "attachment" in download.headers["content-disposition"]
    data = download.content
    assert sha256(data).hexdigest() == preview["result_hash"]
    if fmt == "pdf":
        assert data.startswith(b"%PDF-")
        with pymupdf.open(stream=data, filetype="pdf") as document:
            text = document[0].get_text()
            assert "学习计划" in text and "极限" in text
    elif fmt == "docx":
        assert data.startswith(b"PK\x03\x04")
        document = docx.Document(BytesIO(data))
        assert document.paragraphs[0].text == "学习计划"
        assert document.tables[0].cell(1, 1).text == "极限"
        assert document.paragraphs[2].runs[0].bold
    else:
        assert data.decode() == "# 学习计划\n\n" + BODY
    undo = client.post("/api/agent/runs/" + p["run_id"] + "/undo", json={"step_id": p["step_id"]})
    assert undo.json()["verification"]["verified"]
    restored = client.get(url, params={"path": path})
    if old:
        assert restored.content == old
    else:
        assert restored.status_code == 404


def test_guards(client, db_session, sid, monkeypatch, tmp_path):
    settings = SimpleNamespace(data_dir=tmp_path, auth_enabled=True)
    monkeypatch.setattr(workspace, "get_settings", lambda: settings)
    assert TOOL in ai_tools.TOOLS
    assert action_policy.POLICIES[TOOL] == action_policy.ActionPolicy("write", True, True, "sha256", "workspace")
    for path in ("../a.pdf", "/a.pdf", "C:/a.pdf"):
        assert client.get("/api/workspace/download", params={"path": path}).status_code == 400
        with pytest.raises(HTTPException):
            propose(db_session, sid, path, "pdf")
    with pytest.raises(HTTPException):
        propose(db_session, sid, "a.md", "pdf")
    workspace.write_binary_file("a.pdf", b"private", user_id="other")
    assert client.get("/api/workspace/download", params={"path": "a.pdf"}).status_code == 404
    p = propose(db_session, sid, "a.md", "md")
    monkeypatch.setattr(action_policy.exam_mode, "active_for", lambda db: True)
    assert approve(client, p).status_code == 409
    assert not workspace.list_files()

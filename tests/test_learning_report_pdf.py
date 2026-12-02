from datetime import date, datetime
from pathlib import Path
import subprocess
from urllib.parse import quote

from bs4 import BeautifulSoup
import pytest

from app.config import get_settings
from app.models import KnowledgeNote, LearningEvent, Subject
from app.services.knowledge import learning_report


@pytest.fixture
def pdf_subject(db_session, monkeypatch):
    monkeypatch.setattr(learning_report, "find_edge_executable", lambda: None)
    subject = Subject(name="中文 Python")
    db_session.add(subject)
    db_session.commit()
    return subject


def export(client, subject_id, **params):
    return client.get("/api/learning/report.pdf", params={
        "subject_id": subject_id, "since": "2026-11-01", "until": "2026-11-09", **params,
    })


def test_render_report_html_contains_report_and_print_styles(db_session, pdf_subject):
    report = learning_report.build_report(db_session, pdf_subject, date(2026, 11, 1), date(2026, 11, 9))
    html = learning_report.render_report_html(report["markdown"])
    soup = BeautifulSoup(html, "html.parser")
    assert soup.html["lang"] == "zh-CN"
    assert soup.h1.get_text() == "中文 Python 学习报告（2026-11-01 至 2026-11-09）"
    assert "概览" in [heading.get_text() for heading in soup.find_all("h2")]
    assert "学习天数" in soup.table.get_text()
    assert "该时间段没有学习记录" in soup.get_text()
    assert "size: A4" in html and '"Microsoft YaHei"' in html
    assert "<thead>" in html and "<tbody>" in html
    assert not soup.find_all(["script", "link", "img"])


def test_render_html_escapes_untrusted_notes_and_markdown_punctuation():
    html = learning_report.render_report_html(
        '# 标题\n\n<script>alert(1)</script><img src="file:///secret">\n\n'
        '| 名称 | 内容 |\n| --- | --- |\n| A\\|B | |\n| 路径\\\\ | **重点** |\n\n'
        '- 转义\\*符号\n- `代码`\n\n```html\n<iframe src="https://example.com">\n```'
    )
    soup = BeautifulSoup(html, "html.parser")
    assert not soup.find_all(["script", "img", "iframe"])
    assert "<script>alert(1)</script>" in soup.get_text()
    rows = soup.tbody.find_all("tr")
    assert [cell.get_text() for cell in rows[0].find_all("td")] == ["A|B", ""]
    assert rows[1].td.get_text() == "路径\\"
    assert soup.strong.get_text() == "重点"
    assert [item.get_text() for item in soup.ul.find_all("li")] == ["转义*符号", "代码"]
    assert '<iframe src="https://example.com">' in soup.pre.get_text()


def test_export_missing_edge_falls_back_to_html(client, db_session, pdf_subject):
    expected = client.get("/api/learning/report", params={
        "subject_id": pdf_subject.id, "since": "2026-11-01", "until": "2026-11-09",
    }).json()
    response = export(client, pdf_subject.id)
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.headers["x-export-fallback"] == "html"
    assert response.headers["cache-control"] == "no-store"
    assert "filename=learning-report.html" in response.headers["content-disposition"]
    assert quote(expected["filename"].removesuffix(".md") + ".html") in response.headers["content-disposition"]
    assert response.text == learning_report.render_report_html(expected["markdown"])


@pytest.mark.parametrize("params", [
    {"since": "2026-11-10"}, {"since": "2025-11-08"},
    {"since": "2026-02-30"}, {"since": "20261101"},
    {"since": "2026-1-01"}, {"until": "bad"}, {"since": ""},
    {"since": "2026-11-01T00:00:00"},
    {"since": "0001-01-01", "until": "0001-01-02"},
    {"since": "9999-12-01", "until": "9999-12-31"},
])
def test_export_rejects_invalid_dates(client, pdf_subject, params, monkeypatch):
    def unexpected_render(*args):
        pytest.fail("Invalid parameters must not launch Edge")
    monkeypatch.setattr(learning_report, "render_report_pdf", unexpected_render)
    assert export(client, pdf_subject.id, **params).status_code == 422


def test_export_requires_owned_subject(client, pdf_subject, monkeypatch):
    assert client.get("/api/learning/report.pdf").status_code == 422
    assert export(client, "").status_code == 422
    assert export(client, "missing").status_code == 404
    monkeypatch.setattr(get_settings(), "default_user_id", "intruder")
    assert export(client, pdf_subject.id).status_code == 404


def test_export_filters_other_users_subjects_and_dates(client, db_session, pdf_subject):
    other = Subject(name="其他学科")
    db_session.add(other)
    db_session.flush()
    stamp = datetime(2026, 11, 2)
    db_session.add_all([
        LearningEvent(subject_id=pdf_subject.id, kind="note", detail={"text": "本期学习内容"}, created_at=stamp),
        LearningEvent(user_id="intruder", subject_id=pdf_subject.id, kind="note", detail={"text": "其他用户事件"}, created_at=stamp),
        LearningEvent(subject_id=other.id, kind="note", detail={"text": "其他学科事件"}, created_at=stamp),
        LearningEvent(subject_id=pdf_subject.id, kind="note", detail={"text": "范围外事件"}, created_at=datetime(2026, 9, 1)),
        KnowledgeNote(user_id="intruder", subject_id=pdf_subject.id, batch_key="private", note_md="其他用户笔记", created_at=stamp),
    ])
    db_session.commit()
    response = export(client, pdf_subject.id)
    assert "本期学习内容" in response.text
    for secret in ("其他用户事件", "其他学科事件", "范围外事件", "其他用户笔记"):
        assert secret not in response.text


def test_edge_pdf_response_and_temporary_files_are_cleaned(client, pdf_subject, monkeypatch):
    monkeypatch.setattr(learning_report, "find_edge_executable", lambda: "edge-for-test")
    directories = []
    pdf = b"%PDF-1.7\nexported report\n%%EOF"

    def print_pdf(command, **kwargs):
        assert command[0] == "edge-for-test" and "--headless" in command
        assert kwargs["timeout"] == 60 and kwargs["check"] is True
        assert "--no-pdf-header-footer" in command
        target = Path(next(arg.split("=", 1)[1] for arg in command if arg.startswith("--print-to-pdf=")))
        assert "中文 Python" in (target.parent / "report.html").read_text(encoding="utf-8")
        assert command[-1] == (target.parent / "report.html").as_uri()
        directories.append(target.parent)
        target.write_bytes(pdf)

    monkeypatch.setattr(learning_report.subprocess, "run", print_pdf)
    response = export(client, pdf_subject.id)
    assert response.status_code == 200
    assert response.content == pdf
    assert response.headers["content-type"] == "application/pdf"
    assert "x-export-fallback" not in response.headers
    assert "filename=learning-report.pdf" in response.headers["content-disposition"]
    assert directories and all(not path.exists() for path in directories)


@pytest.mark.parametrize("failure,status", [("timeout", 504), ("exit", 503), ("invalid", 503), ("missing", 503)])
def test_edge_failure_is_explicit_and_cleans_temporary_files(client, pdf_subject, monkeypatch, failure, status):
    monkeypatch.setattr(learning_report, "find_edge_executable", lambda: __file__)
    directories = []

    def fail(command, **kwargs):
        target = Path(next(arg.split("=", 1)[1] for arg in command if arg.startswith("--print-to-pdf=")))
        directories.append(target.parent)
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 60)
        if failure == "exit":
            raise subprocess.CalledProcessError(1, command)
        if failure == "invalid":
            target.write_bytes(b"not a PDF")

    monkeypatch.setattr(learning_report.subprocess, "run", fail)
    response = export(client, pdf_subject.id)
    assert response.status_code == status
    assert "PDF 导出" in response.json()["detail"]
    assert "x-export-fallback" not in response.headers
    assert directories and all(not path.exists() for path in directories)

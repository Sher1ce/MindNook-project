"""S2-B 多学科正交工具矩阵与 SymPy AST 安全沙箱专项测试。"""
import json
from types import SimpleNamespace

from app.models import ChatSession, Chunk, Course, CourseLesson, Document, KnowledgePoint, PaperAnalysis, Subject
from app.services.agent import ai_tool_math
from app.models.wisdom_models import WisdomDiagnosis, WisdomNode, WisdomNodeSkill, WisdomSubskill


def _tool(client, name: str, arguments: dict | None = None) -> dict:
    res = client.post(f"/api/ai/tools/{name}", json={"arguments": arguments or {}})
    assert res.status_code == 200, res.text
    return res.json()


def _make_subject(db, name: str = "计算机网络", user_id: str = "local") -> Subject:
    s = Subject(user_id=user_id, name=name)
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


def _make_doc(db, title: str, *, subject_id: str | None = None, user_id: str = "local",
              doc_role: str = "material", chunks: list[str] | None = None) -> Document:
    doc = Document(
        user_id=user_id,
        title=title,
        source_type="txt",
        subject_id=subject_id,
        doc_role=doc_role,
        content_clean="\n".join(chunks or ["第一章内容", "第二章内容"]),
        status="ready",
    )
    db.add(doc)
    db.flush()
    for idx, text in enumerate(chunks or ["第一章内容", "第二章内容"]):
        db.add(Chunk(
            document_id=doc.id,
            ordinal=idx,
            text=text,
            locator=f"第{idx + 1}段",
            heading=f"章节 {idx + 1}",
        ))
    db.commit()
    db.refresh(doc)
    return doc


def test_docs_and_courses_tools_and_isolation(client, db_session):
    subj = _make_subject(db_session, "计算机网络")
    lecture = _make_doc(
        db_session,
        "计网讲义",
        subject_id=subj.id,
        chunks=["概述与分层", "TCP 三次握手建立连接过程", "拥塞控制慢启动"],
    )
    answer_doc = _make_doc(
        db_session,
        "期末参考答案",
        subject_id=subj.id,
        doc_role="answer_key",
        chunks=["答案：选 A"],
    )
    other_doc = _make_doc(db_session, "他人私密讲义", user_id="other_user", chunks=["私密"])

    course = Course(user_id="local", subject_id=subj.id, title="计算机网络", status="ready")
    db_session.add(course)
    db_session.flush()
    db_session.add(CourseLesson(
        course_id=course.id,
        order_index=1,
        title="TCP 的三次握手",
        status="ready",
    ))
    db_session.commit()

    docs_res = _tool(client, "list_documents", {"subject_id": subj.id})
    assert docs_res["status"] == "ok"
    titles = {item["title"] for item in docs_res["data"]["items"]}
    assert "计网讲义" in titles
    assert "期末参考答案" not in titles
    assert "他人私密讲义" not in titles

    course_res = _tool(client, "list_courses", {"query": "TCP"})
    assert course_res["status"] == "ok"
    assert any(
        any("TCP" in lesson["title"] for lesson in c["lessons"])
        for c in course_res["data"]["items"]
    )

    outline = _tool(client, "get_document_outline", {"document_id": lecture.id})
    assert outline["status"] == "ok"
    assert len(outline["data"]["items"]) == 3

    section = _tool(
        client,
        "read_document_section",
        {"document_id": lecture.id, "start_ordinal": 1, "end_ordinal": 2},
    )
    assert section["status"] == "ok"
    assert len(section["data"]["items"]) == 2
    assert "TCP 三次握手" in section["data"]["items"][0]["text"]

    ans_blocked = _tool(
        client,
        "read_document_section",
        {"document_id": answer_doc.id, "start_ordinal": 0, "end_ordinal": 0},
    )
    assert ans_blocked["status"] == "forbidden"

    other_blocked = _tool(
        client,
        "read_document_section",
        {"document_id": other_doc.id, "start_ordinal": 0, "end_ordinal": 0},
    )
    assert other_blocked["status"] == "forbidden"


def test_verify_math_operations_and_security(client, db_session):
    limit_res = _tool(
        client,
        "verify_math",
        {"operation": "limit", "expression": "sin(2*x)/(5*x)", "variable": "x", "point": "0"},
    )
    assert limit_res["status"] == "ok"
    assert limit_res["data"]["result"] == "2/5"

    diff_res = _tool(
        client,
        "verify_math",
        {"operation": "diff", "expression": "x**3 + exp(x)", "variable": "x", "order": 1},
    )
    assert diff_res["status"] == "ok"
    assert "3*x**2" in diff_res["data"]["result"]

    eq_res = _tool(
        client,
        "verify_math",
        {"operation": "equals", "expression": "(x+1)**2", "rhs": "x**2 + 2*x + 1"},
    )
    assert eq_res["status"] == "ok"
    assert eq_res["data"]["result"] is True

    injection = _tool(
        client,
        "verify_math",
        {"operation": "simplify", "expression": "__import__('os').system('echo hacked')"},
    )
    assert injection["status"] == "unavailable"
    assert injection["reason_code"] == "INVALID_ARGS"


def test_verify_math_timeout_returns_unknown(client, monkeypatch, db_session):
    def fake_run(*args, **kwargs):
        raise ai_tool_math.subprocess.TimeoutExpired(cmd="python", timeout=1.8)

    monkeypatch.setattr(ai_tool_math.subprocess, "run", fake_run)
    res = _tool(client, "verify_math", {"operation": "simplify", "expression": "x + 1"})
    assert res["status"] == "ok"
    assert res["data"]["result"] == "unknown"


def test_wisdom_vocab_paper_and_english_tools(client, monkeypatch, db_session):
    subj = _make_subject(db_session, "高等数学")
    point = KnowledgePoint(user_id="local", subject_id=subj.id, name="泰勒展开")
    db_session.add(point)
    db_session.flush()
    node = WisdomNode(user_id="local", subject_id=subj.id, node_key="taylor", title="泰勒展开专题", spine_order=1)
    db_session.add(node)
    db_session.flush()
    skill = WisdomSubskill(
        user_id="local",
        subject_id=subj.id,
        operation="expand",
        canonical_key="taylor-order",
        title="麦克劳林展开定阶",
        status="promoted",
    )
    db_session.add(skill)
    db_session.flush()
    chat_sess = ChatSession(user_id="local", title="泰勒会话")
    db_session.add(chat_sess)
    db_session.flush()
    db_session.add(WisdomNodeSkill(node_id=node.id, sub_skill_id=skill.id))
    db_session.add(WisdomDiagnosis(
        user_id="local",
        session_id=chat_sess.id,
        subject_id=subj.id,
        node_id=node.id,
        phase="probe",
        version=1,
    ))
    paper = PaperAnalysis(
        user_id="local",
        title="Attention Is All You Need",
        source_url="https://arxiv.org/abs/1706.03762",
        result={
            "research_question": "Sequence transduction with attention",
            "methods": "Self-attention",
            "main_findings": ["BLEU SOTA"],
        },
    )
    other_paper = PaperAnalysis(user_id="other_user", title="Private Paper", source_url="", result={})
    db_session.add_all([paper, other_paper])
    db_session.commit()

    wisdom = _tool(client, "get_wisdom_status", {"subject_id": subj.id})
    assert wisdom["status"] == "ok"
    assert wisdom["data"]["subskills"][0]["title"] == "麦克劳林展开定阶"
    assert wisdom["data"]["diagnoses"][0]["phase"] == "probe"

    vocab_miss = _tool(client, "lookup_vocab", {"word": "zzzznotawordxyz"})
    assert vocab_miss["status"] == "empty"

    vocab_hit = _tool(client, "lookup_vocab", {"word": "abandon"})
    assert vocab_hit["status"] in ("ok", "empty")

    paper_ok = _tool(client, "get_paper_summary", {"analysis_id": paper.id})
    assert paper_ok["status"] == "ok"
    assert paper_ok["data"]["title"] == "Attention Is All You Need"

    paper_forb = _tool(client, "get_paper_summary", {"analysis_id": other_paper.id})
    assert paper_forb["status"] == "forbidden"

    monkeypatch.setattr("app.services.agent.ai_tool_subjects.get_settings", lambda: SimpleNamespace(llm_api_key=""))
    essay_no_key = _tool(
        client,
        "grade_english_essay",
        {"content": "Education plays an essential role in shaping our future society and personal growth."},
    )
    assert essay_no_key["status"] == "ok"
    assert isinstance(essay_no_key["data"], dict)

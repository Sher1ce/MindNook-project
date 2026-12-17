"""S2-C 对话内错题重测/判分/草稿沉淀与工作台建议条契约测试。"""
from app.models import (
    AiNote, ChatCardDraft, ChatMessage, ChatSession, Course, CourseLesson,
    KnowledgeEvidence, KnowledgePoint, KnowledgePointQuestion, MistakeState, Question, Quiz, Subject,
)
from app.services.agent import agent_actions


def _tool(client, name: str, arguments: dict | None = None) -> dict:
    res = client.post(f"/api/ai/tools/{name}", json={"arguments": arguments or {}})
    assert res.status_code == 200, res.text
    return res.json()


def test_pull_drill_answer_isolation_and_atomic_idempotent_grade(client, db_session):
    subj = Subject(user_id="local", name="高等数学")
    db_session.add(subj)
    db_session.flush()
    kp = KnowledgePoint(user_id="local", subject_id=subj.id, name="洛必达法则")
    db_session.add(kp)
    db_session.flush()
    quiz = Quiz(user_id="local", title="洛必达测验")
    db_session.add(quiz)
    db_session.flush()
    q = Question(
        user_id="local",
        quiz_id=quiz.id,
        ordinal=1,
        type="single_choice",
        stem="极限 lim_{x->0} sin(2x)/x 等于多少？",
        options=["A. 1", "B. 2", "C. 0", "D. 不存在"],
        answer="B",
        explanation="2cos(2x)/1 -> 2",
    )
    db_session.add(q)
    db_session.flush()
    db_session.add(KnowledgePointQuestion(question_id=q.id, knowledge_point_id=kp.id))
    db_session.add(MistakeState(
        user_id="local",
        item_key=f"q:{q.id}",
        question_id=q.id,
        subject_id=subj.id,
        status="pending",
    ))
    db_session.commit()

    pulled = _tool(client, "pull_mistake_drill", {"knowledge_point_id": kp.id, "limit": 2})
    assert pulled["status"] == "forbidden"
    from test_agent_harness_p1 import confirmed_result
    drill = confirmed_result(client, "pull_mistake_drill", {"knowledge_point_id": kp.id, "limit": 2})["items"][0]
    assert "answer" not in drill
    assert "explanation" not in drill
    assert drill["question_id"] == q.id

    sub1 = client.post(
        f"/api/chat/sessions/drills/{drill['drill_id']}/submit",
        json={"answer": "B", "used_hint": False, "used_answer": False},
    )
    assert sub1.status_code == 200, sub1.text
    g1 = sub1.json()
    assert g1["correct"] is True
    assert g1["independent"] is True
    assert g1["redo_verified"] is True
    assert len(g1["evidence_ids"]) == 1

    # 幂等重放不重复写 KnowledgeEvidence
    sub2 = client.post(
        f"/api/chat/sessions/drills/{drill['drill_id']}/submit",
        json={"answer": "B", "used_hint": False, "used_answer": False},
    )
    assert sub2.status_code == 200
    assert sub2.json() == g1
    ev_count = db_session.query(KnowledgeEvidence).filter_by(user_id="local", question_id=q.id).count()
    assert ev_count == 1
    mistake = db_session.query(MistakeState).filter_by(user_id="local", question_id=q.id).one()
    assert mistake.status == "redo_passed"


def test_draft_save_and_workspace_actions_whitelist(client, db_session):
    subj = Subject(user_id="local", name="计算机网络")
    db_session.add(subj)
    db_session.flush()
    kp = KnowledgePoint(user_id="local", subject_id=subj.id, name="TCP 握手")
    db_session.add(kp)
    course = Course(user_id="local", subject_id=subj.id, title="计算机网络", status="ready")
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(course_id=course.id, order_index=1, title="TCP 的三次握手", status="ready")
    db_session.add(lesson)
    sess = ChatSession(user_id="local", title="计网会话")
    db_session.add(sess)
    db_session.flush()
    msg = ChatMessage(session_id=sess.id, user_id="local", role="assistant", content="三次握手要点")
    db_session.add(msg)
    db_session.commit()

    note_res = client.post(
        "/api/chat/sessions/drafts/save",
        json={
            "kind": "note",
            "message_id": msg.id,
            "title": "TCP 三次握手笔记草稿",
            "content": "SYN -> SYN+ACK -> ACK",
            "lesson_id": lesson.id,
        },
    )
    assert note_res.status_code == 200, note_res.text
    note_id = note_res.json()["draft_id"]
    note_row = db_session.get(AiNote, note_id)
    assert note_row is not None and note_row.status == "draft"

    card_res = client.post(
        "/api/chat/sessions/drafts/save",
        json={
            "kind": "card",
            "message_id": msg.id,
            "title": "三次握手记忆卡",
            "content": "为什么需要三次握手？",
            "back": "防止已失效的连接请求报文段突然传到服务端。",
        },
    )
    assert card_res.status_code == 200, card_res.text
    assert db_session.get(ChatCardDraft, card_res.json()["draft_id"]) is not None

    act_lesson = _tool(
        client,
        "suggest_workspace_actions",
        {"kind": "lesson", "target_id": lesson.id, "reason_code": "structured_reading"},
    )
    assert act_lesson["status"] == "ok"
    assert act_lesson["data"]["item"]["route"] == f"/courses/{course.id}/lessons/{lesson.id}"

    act_practice = _tool(
        client,
        "suggest_workspace_actions",
        {"kind": "practice", "tab": "review", "reason_code": "dedicated_practice"},
    )
    assert act_practice["status"] == "ok"
    assert act_practice["data"]["item"]["route"] == "/practice?tab=review"

    agent_actions.bind_message_artifacts(
        db_session, "local", msg, [], [act_lesson["data"]["item"]],
    )
    db_session.commit()
    msgs = client.get(f"/api/chat/sessions/{sess.id}/messages").json()
    assert msgs[0]["agent_actions_json"]["items"][0]["route"] == f"/courses/{course.id}/lessons/{lesson.id}"

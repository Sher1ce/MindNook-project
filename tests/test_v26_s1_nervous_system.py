"""v2.6 全站接入 S1 智慧库神经中枢专项测试。"""
from app.models.memory_models import LearnerMemory
from app.models import (
    KnowledgePoint, KnowledgePointQuestion, Question, Quiz, ReviewItem, Subject, now,
)
from app.services.teaching import writing
from app.services.wisdom.wisdom_observations import emit_domain_signal
from app.models.wisdom_models import WisdomObservation


def test_emit_domain_signal_idempotent_and_health_v26(client, db_session):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["version"] == "v3.9"

    subj = Subject(user_id="local", name="高等数学")
    db_session.add(subj)
    db_session.flush()
    kp = KnowledgePoint(user_id="local", subject_id=subj.id, name="定积分")
    db_session.add(kp)
    db_session.commit()

    obs1 = emit_domain_signal(
        db_session,
        "local",
        origin_kind="quiz",
        origin_key="quiz:test:1",
        focus_key=kp.id,
        point_ids=[kp.id],
        correct=False,
        urgent_title="定积分换元错误",
        urgent_summary="忘记换上下限",
    )
    obs2 = emit_domain_signal(
        db_session,
        "local",
        origin_kind="quiz",
        origin_key="quiz:test:1",
        focus_key=kp.id,
        point_ids=[kp.id],
        correct=False,
        urgent_title="定积分换元错误",
        urgent_summary="忘记换上下限",
    )
    db_session.commit()
    assert obs1.id == obs2.id
    mems = db_session.query(LearnerMemory).filter_by(user_id="local", subject_id=subj.id).all()
    assert len(mems) == 1
    assert "定积分换元错误" in mems[0].title


def test_review_and_chat_drill_emit_to_s1_wisdom(client, db_session):
    subj = Subject(user_id="local", name="线性代数")
    db_session.add(subj)
    db_session.flush()
    kp = KnowledgePoint(user_id="local", subject_id=subj.id, name="矩阵秩")
    db_session.add(kp)
    db_session.flush()
    quiz = Quiz(user_id="local", title="线代测验")
    db_session.add(quiz)
    db_session.flush()
    q = Question(
        user_id="local",
        quiz_id=quiz.id,
        ordinal=1,
        type="single_choice",
        stem="初等行变换是否改变矩阵的秩？",
        options=[{"key": "A", "text": "不改变"}, {"key": "B", "text": "改变"}],
        answer="A",
    )
    db_session.add(q)
    db_session.flush()
    db_session.add(KnowledgePointQuestion(question_id=q.id, knowledge_point_id=kp.id))
    item = ReviewItem(user_id="local", question_id=q.id, due_at=now())
    db_session.add(item)
    db_session.commit()

    res = client.post(f"/api/review/items/{item.id}/attempt", json={"answer": "B"})
    assert res.status_code == 200
    assert res.json()["correct"] is False
    review_obs = db_session.query(WisdomObservation).filter_by(
        user_id="local", origin_kind="review", focus_key=f"q:{q.id}",
    ).one()
    assert review_obs.verification == "verified"

    pulled = client.post("/api/ai/tools/pull_mistake_drill", json={"arguments": {"knowledge_point_id": kp.id}})
    assert pulled.status_code == 200
    assert pulled.json()["status"] == "forbidden"
    from test_agent_harness_p1 import confirmed_result
    drill_id = confirmed_result(client, "pull_mistake_drill", {"knowledge_point_id": kp.id})["items"][0]["drill_id"]
    sub = client.post(
        f"/api/chat/sessions/drills/{drill_id}/submit",
        json={"answer": "B"},
    )
    assert sub.status_code == 200
    assert sub.json()["correct"] is False
    drill_obs = db_session.query(WisdomObservation).filter_by(
        user_id="local", origin_kind="chat_drill", origin_key=f"drill:{drill_id}",
    ).one()
    assert drill_obs.verification == "verified"


def test_writing_grade_emits_to_s1_wisdom(db_session):
    eng = Subject(user_id="local", name="英语")
    db_session.add(eng)
    db_session.commit()

    sub = writing.grade_submission(
        db_session,
        "local",
        {
            "type": "essay",
            "level": "cet4",
            "prompt": "Write a short essay on lifelong learning.",
            "content": "Lifelong learning is very important for students in modern society because technology changes rapidly.",
        },
    )
    obs = db_session.query(WisdomObservation).filter_by(
        user_id="local", origin_kind="writing", origin_key=f"writing:{sub.id}",
    ).one()
    assert obs.verification == "verified"


def test_wisdom_build_messages_preserves_chat_history(db_session):
    from types import SimpleNamespace
    from app.models import ChatMessage, ChatSession
    from app.services.agent import research

    sess = ChatSession(user_id="local", title="泰勒展开讨论")
    db_session.add(sess)
    db_session.flush()
    db_session.add_all([
        ChatMessage(session_id=sess.id, user_id="local", role="user", content="我学到泰勒展开了"),
        ChatMessage(session_id=sess.id, user_id="local", role="assistant", content="你是卡在拉格朗日余项还是皮亚诺余项？"),
    ])
    db_session.commit()

    fake_route = SimpleNamespace(
        wisdom_active=True,
        brief=SimpleNamespace(text='{"route_and_action":{"action":"DIRECT_EXPLAIN"}}'),
        decision=SimpleNamespace(action="DIRECT_EXPLAIN", reason_code="explain_concept"),
    )
    plan = research.Plan(session_id=sess.id, question="你说这两点都戳到我盲区了", wisdom_route=fake_route)
    msgs = research.build_messages(db_session, plan)
    roles_contents = [(m["role"], m["content"]) for m in msgs]
    assert ("user", "我学到泰勒展开了") in roles_contents
    assert ("assistant", "你是卡在拉格朗日余项还是皮亚诺余项？") in roles_contents
    assert roles_contents[-1] == ("user", "你说这两点都戳到我盲区了")

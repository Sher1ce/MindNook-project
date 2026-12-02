"""S1-A 智慧库 Wave 1 数据底座与安全护栏全覆盖测试。"""
from datetime import timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app import db
from app.models.memory_models import LearnerMemory, PracticeBatchIn, SelfEvalVariant
from app.models import (
    Base, Chapter, ChatMessage, ChatSession, Chunk, Document,
    KnowledgeEvidence, KnowledgePoint, Question, Quiz, QuizAttempt, Subject, now,
)
from app.schemas import ChatContext
from app.services.agent.chat_context import resolve_context
from app.services.knowledge.knowledge_evidence import (
    add_evidence, calculate_understanding, record_chat_micro_evidence,
)
from app.services.knowledge.memory_bank import consolidate_memories, list_memories, record_practice_outcome
from app.models.wisdom_models import (
    DocumentProfile, WisdomJob, WisdomMicroCheck, WisdomNode, WisdomNodeChapter,
    WisdomNodePoint, WisdomNodeSkill, WisdomObservation, WisdomPolicyLog,
    WisdomProfileAnchor, WisdomQuestionSkill, WisdomSubskill,
)
from app.schemas.wisdom_schemas import (
    DocumentProfileUpsertIn, PrivateGradingContract,
    WisdomMicroCheckIssueIn, WisdomMicroCheckPublicOut, to_public_micro_check,
)


def test_wisdom_models_crud_and_fk_cascades(db_session):
    """验证 S1-A 12 张核心模型建表、默认值、级联删除与 SET NULL 行为。"""
    sub = Subject(id="s1-sub", user_id="local", name="高等数学")
    db_session.add(sub)
    db_session.flush()
    chap = Chapter(id="s1-chap", user_id="local", subject_id="s1-sub", name="第一章 极限")
    kp = KnowledgePoint(id="s1-kp", user_id="local", subject_id="s1-sub", name="1^∞型极限")
    doc = Document(id="s1-doc", user_id="local", subject_id="s1-sub", title="高数半期真题", source_type="text")
    chat = ChatSession(id="s1-chat", user_id="local", title="半期复习")
    quiz = Quiz(id="s1-quiz", user_id="local", title="极限小测", document_ids=[])
    db_session.add_all([chap, kp, doc, chat, quiz])
    db_session.flush()

    assert doc.wisdom_source_revision == 0
    assert chat.wisdom_llm_calls == 0

    chunk = Chunk(id="s1-chunk", user_id="local", document_id=doc.id, ordinal=1, text="求 lim (1+2x)^(1/x)")
    msg = ChatMessage(id="s1-msg", user_id="local", session_id=chat.id, role="user", content="这是历年半期题")
    question = Question(
        id="s1-q", user_id="local", quiz_id=quiz.id, ordinal=1,
        type="short_answer", stem="求极限", answer="e^2",
    )
    db_session.add_all([chunk, msg, question])
    db_session.flush()

    profile = DocumentProfile(
        document_id=doc.id, user_id="local", role="midterm_exam", stage="midterm",
        intent_source="user_note", user_note="历年半期真题", note_message_id=msg.id,
        profile_status="ready", source_revision=doc.wisdom_source_revision,
        profile_json={"question_count": 12},
    )
    node = WisdomNode(
        id="s1-node", user_id="local", subject_id=sub.id, node_key="limit-power-exp",
        title="幂指函数极限与对数恒等变形", spine_order=1, status="active",
        outline_json={"summary": "1^∞ 标准变形"},
    )
    subskill = WisdomSubskill(
        id="s1-skill", user_id="local", subject_id=sub.id, operation="执行变换",
        canonical_key="exec_transform:exp_log_identity:1_inf",
        title="把变指数幂改写成对数指数等价式", object_desc="f(x)^g(x)",
        condition_desc="1^∞ 未定式", observable_output="exp(g(x)*ln(f(x)))",
        error_signatures_json=[{"code": "drop_outer_factor", "description": "丢失指数外因子"}],
        aliases_json=["对数恒等变形"],
        grading_contract_json={"kind": "expr_equiv", "expected_expr": "ln(1+2*x)/x"},
        status="promoted", version=1,
    )
    db_session.add_all([profile, node, subskill])
    db_session.flush()

    db_session.add_all([
        WisdomNodeChapter(node_id=node.id, chapter_id=chap.id),
        WisdomNodePoint(node_id=node.id, point_id=kp.id),
        WisdomNodeSkill(node_id=node.id, sub_skill_id=subskill.id, importance=1.0),
        WisdomQuestionSkill(
            question_id=question.id, node_id=node.id, sub_skill_id=subskill.id, attribution="direct"
        ),
        WisdomProfileAnchor(
            document_id=doc.id, source_revision=0, node_id=node.id, chunk_id=chunk.id,
            locator="p.1#Q2", kind="question", question_key="Q2", text_hash="abc123hash",
        ),
    ])
    db_session.flush()

    mem = LearnerMemory(
        id="s1-mem", user_id="local", tier="chapter", subject_id=sub.id,
        chapter_id=chap.id, knowledge_point_id=kp.id, wisdom_node_id=node.id,
        sub_skill_id=subskill.id, memory_kind="failure_mode", urgency="urgent",
        urgent_until=now() + timedelta(days=7),
        title="变指数幂对数改写卡点", summary="取对数后常丢失指数因子 1/x",
    )
    db_session.add(mem)
    db_session.flush()

    obs = WisdomObservation(
        user_id="local", memory_id=mem.id, origin_key="msg:s1-msg",
        focus_key=f"skill:{subskill.id}", origin_kind="chat",
        message_id=msg.id, verification="unverified",
    )
    check = WisdomMicroCheck(
        check_id="s1-chk-1", user_id="local", session_id=chat.id,
        knowledge_point_id=kp.id, direct_subskill_id=subskill.id,
        family_id="fam-1inf-basic", prompt_version="v1",
        public_prompt="请写出 (1+2x)^(1/x) 取对数后的指数部分表达式：",
        private_grading_contract_json={
            "kind": "expr_equiv", "variables": ["x"], "expected_expr": "ln(1+2*x)/x",
        },
        status="issued", expires_at=now() + timedelta(minutes=30),
    )
    policy_log = WisdomPolicyLog(
        user_id="local", session_id=chat.id, sub_skill_id=subskill.id,
        action="DIAGNOSE_STEP", difficulty="medium", family_id="fam-1inf-basic", assisted=False,
    )
    job = WisdomJob(
        user_id="local", kind="document_profile", origin_key=f"doc:{doc.id}:rev:0",
        document_id=doc.id, session_id=chat.id, expected_revision=0, status="queued",
    )
    db_session.add_all([obs, check, policy_log, job])
    db_session.commit()

    # 公开微检验投影绝不能暴露 private_grading_contract_json
    public_out = to_public_micro_check(check)
    dumped = public_out.model_dump()
    assert dumped["check_id"] == "s1-chk-1"
    assert "private_grading_contract_json" not in dumped
    assert "private_grading_contract" not in dumped
    assert "ln(1+2*x)/x" not in str(dumped)

    # 删除节点与子技能时，LearnerMemory 外键自动 SET NULL，记忆本身不丢失
    db_session.delete(node)
    db_session.delete(subskill)
    db_session.commit()
    db_session.expire_all()
    refreshed_mem = db_session.get(LearnerMemory, "s1-mem")
    assert refreshed_mem is not None
    assert refreshed_mem.wisdom_node_id is None
    assert refreshed_mem.sub_skill_id is None

    # 删除 Document 时，DocumentProfile 与 WisdomJob 级联清理
    db_session.delete(db_session.get(Document, "s1-doc"))
    db_session.commit()
    assert db_session.get(DocumentProfile, "s1-doc") is None


def test_wisdom_schemas_extra_forbid_and_contract_validation():
    """验证 Pydantic v2 Schema 严格拒绝未知字段与非法判分契约。"""
    with pytest.raises(ValidationError):
        DocumentProfileUpsertIn(
            document_id="doc-1", role="midterm_exam", stage="midterm", unexpected_field="boom"
        )
    with pytest.raises(ValidationError):
        PrivateGradingContract(kind="expr_equiv", expected_expr=None)
    with pytest.raises(ValidationError):
        PrivateGradingContract(
            kind="mcq_frozen",
            options=[{"key": "A", "text": "1"}, {"key": "B", "text": "2"}],
            correct_option="A",
        )

    valid_contract = PrivateGradingContract(
        kind="expr_equiv", variables=["x"], expected_expr="ln(1+2*x)/x"
    )
    issue_in = WisdomMicroCheckIssueIn(
        session_id="sess-1", family_id="fam-1", public_prompt="求指数改写式",
        private_grading_contract=valid_contract, expires_at=now() + timedelta(minutes=15),
    )
    assert issue_in.private_grading_contract.expected_expr == "ln(1+2*x)/x"

    with pytest.raises(ValidationError):
        WisdomMicroCheckPublicOut.model_validate({
            "check_id": "c1", "session_id": "s1", "family_id": "f1",
            "prompt_version": "v1", "public_prompt": "题面", "status": "issued",
            "expires_at": now(), "created_at": now(),
            "private_grading_contract_json": {"expected_expr": "secret"},
        })


def test_old_and_new_db_double_init_db_idempotent(tmp_path, monkeypatch):
    """模拟旧库缺失 S1 表与增量列，连续两次调用 init_db() 零报错且列与部分唯一索引齐全。"""
    db_file = tmp_path / "legacy_s1.db"
    test_engine = db.make_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(test_engine)

    with test_engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
        for tbl in (
            "wisdom_jobs", "wisdom_policy_logs", "wisdom_micro_checks",
            "wisdom_observations", "wisdom_profile_anchors", "wisdom_question_skills",
            "wisdom_node_skills", "wisdom_subskills", "wisdom_node_points",
            "wisdom_node_chapters", "wisdom_nodes", "document_profiles",
        ):
            conn.exec_driver_sql(f"DROP TABLE IF EXISTS {tbl}")
        conn.exec_driver_sql("ALTER TABLE documents DROP COLUMN wisdom_source_revision")
        conn.exec_driver_sql("ALTER TABLE chat_sessions DROP COLUMN wisdom_llm_calls")
        conn.exec_driver_sql("DROP TABLE learner_memories")
        conn.exec_driver_sql(
            "CREATE TABLE learner_memories ("
            "id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(100) NOT NULL, created_at DATETIME NOT NULL, "
            "tier VARCHAR(20) NOT NULL, event_kind VARCHAR(20), subject_id VARCHAR(36), "
            "chapter_id VARCHAR(36), knowledge_point_id VARCHAR(36), question_id VARCHAR(36), "
            "session_id VARCHAR(36), title VARCHAR(200) NOT NULL DEFAULT '', summary TEXT NOT NULL, "
            "error_tag VARCHAR(40), confidence_level VARCHAR(20), self_note TEXT, "
            "is_baseline BOOLEAN NOT NULL DEFAULT 0, status VARCHAR(20) NOT NULL DEFAULT 'active', "
            "accuracy FLOAT, attempt_count INTEGER NOT NULL DEFAULT 1, "
            "occurrence_count INTEGER NOT NULL DEFAULT 1, source_ref VARCHAR(120), "
            "detail JSON NOT NULL DEFAULT '{}', updated_at DATETIME NOT NULL)"
        )
        conn.exec_driver_sql(
            "INSERT INTO learner_memories (id, user_id, created_at, tier, title, summary, updated_at) "
            "VALUES ('old-mem-1', 'local', CURRENT_TIMESTAMP, 'core', '旧记忆', '旧摘要', CURRENT_TIMESTAMP)"
        )
        conn.exec_driver_sql("PRAGMA foreign_keys=ON")

    sessions = sessionmaker(bind=test_engine, expire_on_commit=False)
    monkeypatch.setattr(db, "engine", test_engine)
    monkeypatch.setattr(db, "SessionLocal", sessions)

    db.init_db()
    db.init_db()

    inspector = inspect(test_engine)
    tables = set(inspector.get_table_names())
    assert {
        "document_profiles", "wisdom_nodes", "wisdom_subskills",
        "wisdom_micro_checks", "wisdom_policy_logs", "wisdom_jobs",
    } <= tables
    assert "wisdom_source_revision" in {c["name"] for c in inspector.get_columns("documents")}
    assert "wisdom_llm_calls" in {c["name"] for c in inspector.get_columns("chat_sessions")}
    assert {
        "wisdom_node_id", "sub_skill_id", "memory_kind", "urgency", "urgent_until"
    } <= {c["name"] for c in inspector.get_columns("learner_memories")}

    with test_engine.connect() as conn:
        idx_names = {row[1] for row in conn.execute(text("PRAGMA index_list(learner_memories)"))}
        assert "ux_learner_memories_wisdom_scope" in idx_names
        old_row = conn.execute(
            text("SELECT memory_kind, urgency FROM learner_memories WHERE id='old-mem-1'")
        ).one()
        assert old_row[0] == "legacy" and old_row[1] == "normal"


def test_partial_unique_index_on_learner_memories(db_session):
    """验证部分唯一索引 ux_learner_memories_wisdom_scope 仅约束非空双外键且为 wisdom_chapter/failure_mode 的行。"""
    sub = Subject(id="ux-sub", user_id="local", name="线性代数")
    db_session.add(sub)
    db_session.flush()
    node = WisdomNode(
        id="ux-node", user_id="local", subject_id=sub.id, node_key="eigen", title="特征值与特征向量"
    )
    skill = WisdomSubskill(
        id="ux-skill", user_id="local", subject_id=sub.id,
        operation="识别条件", canonical_key="eigen:cond", title="判定矩阵可对角化条件",
    )
    db_session.add_all([node, skill])
    db_session.flush()

    db_session.add_all([
        LearnerMemory(
            user_id="local", tier="event", event_kind="practice",
            wisdom_node_id=node.id, sub_skill_id=skill.id,
            memory_kind="legacy", title="旧记录1", summary="s1",
        ),
        LearnerMemory(
            user_id="local", tier="event", event_kind="practice",
            wisdom_node_id=node.id, sub_skill_id=skill.id,
            memory_kind="legacy", title="旧记录2", summary="s2",
        ),
        LearnerMemory(
            user_id="local", tier="chapter",
            wisdom_node_id=node.id, sub_skill_id=None,
            memory_kind="wisdom_chapter", title="章节智慧记忆1", summary="w1",
        ),
        LearnerMemory(
            user_id="local", tier="chapter",
            wisdom_node_id=node.id, sub_skill_id=None,
            memory_kind="wisdom_chapter", title="章节智慧记忆2", summary="w2",
        ),
    ])
    db_session.commit()

    db_session.add(
        LearnerMemory(
            user_id="local", tier="chapter",
            wisdom_node_id=node.id, sub_skill_id=skill.id,
            memory_kind="failure_mode", title="失败模式1", summary="f1",
        )
    )
    db_session.commit()

    db_session.add(
        LearnerMemory(
            user_id="local", tier="chapter",
            wisdom_node_id=node.id, sub_skill_id=skill.id,
            memory_kind="wisdom_chapter", title="重复作用域", summary="f2",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_chat_micro_evidence_capped_at_level_1_and_strips_private_fields(db_session):
    """验证 chat_micro 证据对父知识点最多支持 Level 1（见过），且绝不落库私有判分字段。"""
    point = KnowledgePoint(id="kp-micro", user_id="local", name="洛必达法则")
    db_session.add(point)
    db_session.commit()

    base_time = now() - timedelta(days=5)
    for idx in range(4):
        ev = record_chat_micro_evidence(
            db_session, point, check_id=f"chk-{idx}", correct=True, independent=True,
            session_id="sess-1", direct_subskill_id="subskill-1", family_id=f"fam-{idx}",
            outcome="pass", created_at=base_time + timedelta(days=idx),
            detail={
                "answer": "SECRET_ANSWER",
                "expected_answer": "ln(1+2x)/x",
                "private_grading_contract": {"expected_expr": "ln(1+2x)/x"},
                "grading_anchors": ["anchor-1"],
                "question_summary": "微检验题干摘要",
            },
        )
        for key in ("answer", "expected_answer", "private_grading_contract", "grading_anchors"):
            assert key not in ev.detail
        assert ev.detail["subtype"] == "chat_micro"
        assert ev.detail["check_id"] == f"chk-{idx}"

    dup = record_chat_micro_evidence(
        db_session, point, check_id="chk-0", correct=True, independent=True
    )
    db_session.commit()
    db_session.refresh(point)

    assert dup.dedupe_key == "chat_micro:chk-0"
    assert point.understanding_status == "见过"

    all_rows = db_session.query(KnowledgeEvidence).filter_by(knowledge_point_id=point.id).all()
    assert len(all_rows) == 4
    calc = calculate_understanding(all_rows, explained_at=now())
    assert calc["understanding_status"] == "见过"
    assert calc["independent_correct_count"] == 0
    assert calc["calibrated"] is True


def test_memory_bank_isolates_s1_wisdom_memories_and_redacts_variants(client, db_session):
    """验证旧 memory_bank 归并、复练恢复自动关闭、列表统计绝不误关或混入 S1 智慧记忆。"""
    sub = Subject(id="iso-sub", user_id="local", name="大学物理")
    db_session.add(sub)
    db_session.flush()
    chap = Chapter(id="iso-chap", user_id="local", subject_id="iso-sub", name="电磁学")
    db_session.add(chap)
    db_session.flush()
    node = WisdomNode(id="iso-node", user_id="local", subject_id="iso-sub", node_key="gauss", title="高斯定理")
    skill = WisdomSubskill(
        id="iso-skill", user_id="local", subject_id="iso-sub",
        operation="识别条件", canonical_key="gauss:surface", title="选取对称高斯面",
    )
    db_session.add_all([node, skill])
    db_session.flush()

    s1_failure = LearnerMemory(
        id="s1-failure-mem", user_id="local", tier="chapter", subject_id=sub.id,
        chapter_id=chap.id, wisdom_node_id=node.id, sub_skill_id=skill.id,
        memory_kind="failure_mode", urgency="urgent", error_tag="formula",
        occurrence_count=5, status="active",
        title="S1 细粒度失败模式", summary="把非对称曲面电通量直接写成 E·S",
    )
    db_session.add(s1_failure)
    db_session.commit()

    listed = list_memories(db_session, user_id="local")
    assert listed.total == 0 and listed.by_tier["chapter"] == 0

    record_practice_outcome(
        db_session,
        PracticeBatchIn(
            subject_id=sub.id, chapter_id=chap.id,
            total_questions=10, correct_count=4, error_tags=["formula"],
        ),
        user_id="local",
    )
    record_practice_outcome(
        db_session,
        PracticeBatchIn(
            subject_id=sub.id, chapter_id=chap.id,
            total_questions=10, correct_count=9, error_tags=[],
        ),
        user_id="local",
    )
    consolidated = consolidate_memories(db_session, user_id="local", subject_id=sub.id)
    db_session.commit()

    assert consolidated.promoted_subject == []
    assert consolidated.promoted_core == []
    db_session.refresh(s1_failure)
    assert s1_failure.status == "active" and s1_failure.occurrence_count == 5

    variant = SelfEvalVariant(stem="变式题干", answer="秘密答案", explanation="秘密解析")
    redacted = variant.safe_projection(allow_answer=False)
    assert redacted.answer == "" and redacted.explanation == "" and redacted.answer_revealed is False

    res = client.post(
        "/api/memories/self-eval-diagnose",
        json={
            "stem": "高斯面内电通量与面外电荷有关吗？",
            "student_answer": "无关",
            "correct": True,
            "confidence_level": "guessed",
            "reveal_answers": False,
        },
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["variants"][0]["answer"] == ""
    assert payload["variants"][0]["explanation"] == ""
    assert payload["variants"][0]["answer_revealed"] is False


def test_chat_context_and_get_evidence_zero_private_leak(client, db_session):
    """验证 chat_context 默认零答案泄漏，以及 GET /evidence 白名单脱敏剥离所有私有判分字段。"""
    sub = Subject(id="leak-sub", user_id="local", name="微积分")
    db_session.add(sub)
    db_session.flush()
    kp = KnowledgePoint(
        id="leak-kp", user_id="local", subject_id="leak-sub",
        name="等价无穷小", mastery=88.0, understanding_status="能跟做",
    )
    quiz = Quiz(id="leak-quiz", user_id="local", title="测验", document_ids=[])
    db_session.add_all([kp, quiz])
    db_session.flush()
    q = Question(
        id="leak-q", user_id="local", quiz_id=quiz.id, ordinal=1,
        type="short_answer", stem="求 lim sin(x)/x", answer="TOP_SECRET_ANS_1",
    )
    db_session.add(q)
    db_session.flush()

    block_default, _ = resolve_context(
        db_session, ChatContext(knowledge_point_id=kp.id, question_id=q.id)
    )
    assert "掌握度：能跟做" in block_default
    assert "88" not in block_default
    assert "TOP_SECRET_ANS_1" not in block_default
    assert "正确答案" not in block_default

    block_allowed, _ = resolve_context(
        db_session, ChatContext(knowledge_point_id=kp.id, question_id=q.id), allow_answer=True
    )
    assert "正确答案：TOP_SECRET_ANS_1" in block_allowed

    db_session.add(
        QuizAttempt(
            id="leak-attempt", user_id="local", quiz_id=quiz.id,
            status="in_progress", activity_kind="summative",
        )
    )
    db_session.commit()
    block_locked, _ = resolve_context(
        db_session, ChatContext(knowledge_point_id=kp.id, question_id=q.id), allow_answer=True
    )
    assert "TOP_SECRET_ANS_1" not in block_locked
    assert "正确答案" not in block_locked

    db_session.query(QuizAttempt).filter_by(id="leak-attempt").delete()
    add_evidence(
        db_session, kp, source="lesson", dedupe_key="leak-ev-1",
        correct=True, independent=False,
        detail={
            "subtype": "chat_micro",
            "check_id": "chk-leak-1",
            "family_id": "fam-sin",
            "outcome": "pass",
            "question_summary": "等价无穷小微检验",
            "answer": "PRIVATE_ANS",
            "expected_answer": "PRIVATE_EXPECTED",
            "private_grading_contract": {"expected_expr": "1"},
            "private_grading_contract_json": {"expected_expr": "1"},
            "grading_anchors": ["PRIVATE_ANCHOR"],
            "error_signatures": [{"code": "err1"}],
            "unlisted_internal_secret": "SHOULD_BE_DROPPED",
            "self_note": "PRIVATE_SELF_NOTE_RAW_TEXT",
            "grading": {
                "correct": True,
                "answer": "NESTED_PRIVATE_ANS",
                "correct_answer": "NESTED_CORRECT_ANS",
                "reference_steps": ["NESTED_STEP_SECRET"],
                "expected_answer": "NESTED_EXPECTED",
            },
        },
    )
    db_session.commit()

    ev_res = client.get(f"/api/knowledge-points/{kp.id}/evidence")
    assert ev_res.status_code == 200, ev_res.text
    detail = ev_res.json()[0]["detail"]
    assert detail["subtype"] == "chat_micro"
    assert detail["check_id"] == "chk-leak-1"
    assert detail["family_id"] == "fam-sin"
    assert detail["outcome"] == "pass"
    assert "grading" not in detail
    assert "self_note" not in detail
    for forbidden in (
        "answer", "expected_answer", "private_grading_contract",
        "private_grading_contract_json", "grading_anchors",
        "error_signatures", "unlisted_internal_secret", "grading", "self_note",
    ):
        assert forbidden not in detail
    raw_json = ev_res.text
    for secret in (
        "PRIVATE_ANS", "PRIVATE_EXPECTED", "PRIVATE_ANCHOR",
        "SHOULD_BE_DROPPED", "NESTED_PRIVATE_ANS", "NESTED_CORRECT_ANS",
        "NESTED_STEP_SECRET", "PRIVATE_SELF_NOTE_RAW_TEXT",
    ):
        assert secret not in raw_json

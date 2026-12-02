"""批次 A：四层分层会话记忆库中心 + 初学宽容基线与趋势巩固 + 自我评述诊断（防蒙对伪掌握）全链路测试。"""
from datetime import timedelta

import pytest

from app.config import get_settings
from app.llm import LLMError
from app.models.memory_models import LearnerMemory
from app.models import (
    Chapter,
    ChatMessage,
    ChatSession,
    KnowledgeEvidence,
    KnowledgePoint,
    KnowledgePointQuestion,
    Question,
    Quiz,
    ReviewItem,
    Subject,
    now,
)
from app.services.agent import ai_tools
from app.services.knowledge import memory_bank


def test_memory_queries_keep_legacy_scope_and_stable_pagination(db_session):
    stamp = now()
    db_session.add_all([
        LearnerMemory(
            id=memory_id, user_id=user_id, tier="core", title="复习",
            summary="摘要", self_note="Spacing", status=status, memory_kind=kind, updated_at=stamp,
        )
        for memory_id, user_id, status, kind in (
            ("mem-a", "local", "active", "legacy"),
            ("mem-b", "local", "active", "legacy"),
            ("mem-c", "local", "resolved", "legacy"),
            ("mem-d", "local", "active", "failure_mode"),
            ("mem-e", "another", "active", "legacy"),
        )
    ])
    db_session.flush()

    page = memory_bank.list_memories(db_session, user_id="local", q=" spacing ", limit=1, offset=1)
    assert page.total == 3
    assert [item.id for item in page.items] == ["mem-b"]
    assert page.by_tier == {"core": 2, "subject": 0, "chapter": 0, "event": 0}

    for include_resolved, expected in ((False, ["mem-b", "mem-a"]), (True, ["mem-c", "mem-b", "mem-a"])):
        result = memory_bank.query_learner_memory(
            db_session, "local",
            memory_bank.QueryLearnerMemoryArgs(query=" spacing ", include_resolved=include_resolved),
        )
        assert [item["id"] for item in result.data["items"]] == expected
        assert result.data["by_tier"]["core"] == result.data["items"]
        assert "self_note" not in result.data["items"][0]


def test_practice_recovery_at_patched_threshold_uses_memory_bank_clock(db_session, monkeypatch):
    stamp = now() + timedelta(days=1)
    monkeypatch.setattr(memory_bank, "now", lambda: stamp)
    monkeypatch.setattr(memory_bank, "MASTERY_RECOVERY_RATIO", 0.7)
    batch = memory_bank.PracticeBatchIn(
        event_kind="practice", total_questions=10, correct_count=6, error_tags=["formula"],
    )
    baseline, _ = memory_bank.record_practice_outcome(db_session, batch, user_id="local")
    assert baseline.is_baseline

    retry = batch.model_copy(update={"correct_count": 7, "error_tags": []})
    snapshot, resolved_count = memory_bank.record_practice_outcome(db_session, retry, user_id="local")
    assert snapshot.id == baseline.id
    assert not snapshot.is_baseline
    assert snapshot.error_tag is None
    assert resolved_count == 1
    resolved = memory_bank.list_memories(db_session, user_id="local", status="resolved")
    assert len(resolved.items) == 1
    assert resolved.items[0].updated_at == stamp


@pytest.mark.parametrize("field", ["title", "summary", "is_baseline", "status", "occurrence_count", "detail"])
def test_memory_patch_rejects_null_fields(client, field):
    created = client.post("/api/memories", json={"title": "原始标题", "summary": "待巩固"})
    assert created.status_code == 200, created.text
    path = f"/api/memories/{created.json()['id']}"
    patch = {"title": "改名", field: None}
    rejected = client.patch(path, json=patch)
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["detail"] == f"{field} 不可为空"
    updated = client.patch(path, json={"self_note": None})
    assert updated.status_code == 200, updated.text
    assert updated.json()["title"] == "原始标题"
    assert updated.json()["self_note"] is None


@pytest.mark.parametrize("start_during_model", [False, True])
def test_self_eval_blocks_summative_exam_before_and_after_model(client, db_session, monkeypatch, start_during_model):
    monkeypatch.setattr(get_settings(), "exam_mode_enabled", True)
    exam = Quiz(id="diagnosis-exam", title="考试卷", document_ids=[])
    practice = Quiz(id="diagnosis-practice", title="另一张卷", document_ids=[])
    db_session.add_all([exam, practice])
    db_session.flush()
    db_session.add_all([
        Question(id="active-exam-question", quiz_id=exam.id, ordinal=1, type="true_false",
                 stem="考试判断题", answer="原题答案标记", explanation="原题解析标记"),
        Question(id="other-quiz-question", quiz_id=practice.id, ordinal=1, type="true_false",
                 stem="另一张卷的判断题", answer="true"),
    ])
    db_session.commit()

    def start_exam():
        return client.post("/api/quizzes/diagnosis-exam/attempts/start",
                           json={"mode": "strict", "time_limit_seconds": 60})

    starts = []
    model_calls = []

    class OfflineModel:
        def chat_once(self, messages, **kwargs):
            model_calls.append(messages)
            if start_during_model and len(model_calls) == 1:
                starts.append(start_exam())
            raise LLMError("测试降级")

    monkeypatch.setattr(memory_bank, "get_llm", OfflineModel)
    if not start_during_model:
        starts.append(start_exam())
    blocked = client.post("/api/memories/self-eval-diagnose", json={"question_id": "active-exam-question"})
    assert len(starts) == 1 and starts[0].status_code == 200, [response.text for response in starts]
    assert len(model_calls) == int(start_during_model)
    assert blocked.status_code == 409, blocked.text
    assert blocked.json() == {"detail": "考试进行中暂不可查看诊断答案"}
    assert client.get("/api/memories", params={"event_kind": "self_eval"}).json()["total"] == 0

    other = client.post("/api/memories/self-eval-diagnose", json={"question_id": "other-quiz-question"})
    assert other.status_code == 200, other.text
    assert other.json()["degraded"] is True
    assert other.json()["variants"][0]["answer"] == "true"
    saved = client.get("/api/memories", params={"event_kind": "self_eval"}).json()
    assert saved["total"] == 1
    assert saved["items"][0] == other.json()["memory"]
    assert saved["items"][0]["detail"]["variant_count"] == 1

def test_memory_crud_four_tiers_and_filters(client, db_session, monkeypatch):
    math = Subject(id="sub-math", user_id="local", name="高等数学")
    db_session.add(math)
    db_session.flush()
    chapter = Chapter(id="chap-1", user_id="local", subject_id="sub-math", name="第一章 极限")
    point = KnowledgePoint(
        id="kp-limit", user_id="local", subject_id="sub-math", name="夹逼定理"
    )
    db_session.add_all([chapter, point])
    db_session.commit()

    # 1. 创建四个层级的记忆：core / subject / chapter / event (questioning, training, practice, self_eval)
    core_res = client.post(
        "/api/memories",
        json={
            "tier": "core",
            "title": "长期学习目标与习惯",
            "summary": "考研数学一目标 130+，喜欢先看几何直观再做代数推导。",
        },
    )
    assert core_res.status_code == 200, core_res.text
    core_mem = core_res.json()
    assert core_mem["tier"] == "core" and core_mem["event_kind"] is None

    sub_res = client.post(
        "/api/memories",
        json={
            "tier": "subject",
            "subject_id": "sub-math",
            "title": "高数阶段性弱项",
            "summary": "极限计算中常忽略等价无穷小代换的加减法前提条件。",
            "error_tag": "condition",
        },
    )
    assert sub_res.status_code == 200, sub_res.text

    chap_res = client.post(
        "/api/memories",
        json={
            "tier": "chapter",
            "subject_id": "sub-math",
            "chapter_id": "chap-1",
            "knowledge_point_id": "kp-limit",
            "title": "第一章水位",
            "summary": "夹逼定理放缩边界选取还不熟练。",
            "accuracy": 0.55,
            "is_baseline": True,
        },
    )
    assert chap_res.status_code == 200, chap_res.text

    for kind, text in (
        ("questioning", "提问：为什么加减法中不能随便用等价无穷小？"),
        ("training", "定时训练：10分钟限时训练完成 8 题对 6 题。"),
        ("practice", "边学边练：讲义块随堂测完成。"),
        ("self_eval", "自我评述：第二题是靠排除法蒙对的。"),
    ):
        ev_res = client.post(
            "/api/memories",
            json={
                "tier": "event",
                "event_kind": kind,
                "subject_id": "sub-math",
                "chapter_id": "chap-1",
                "summary": text,
            },
        )
        assert ev_res.status_code == 200, ev_res.text
        assert ev_res.json()["event_kind"] == kind

    # 非 event 层传入 event_kind 应拒绝 422
    bad = client.post(
        "/api/memories",
        json={"tier": "core", "event_kind": "practice", "summary": "非法组合"},
    )
    assert bad.status_code == 422

    # 2. 列表与多维筛选
    all_list = client.get("/api/memories").json()
    assert all_list["total"] == 7
    assert all_list["by_tier"] == {"core": 1, "subject": 1, "chapter": 1, "event": 4}

    ev_only = client.get(
        "/api/memories", params={"tier": "event", "event_kind": "questioning"}
    ).json()
    assert ev_only["total"] == 1
    assert "等价无穷小" in ev_only["items"][0]["summary"]

    baseline_only = client.get("/api/memories", params={"is_baseline": True}).json()
    assert baseline_only["total"] == 1
    assert baseline_only["items"][0]["id"] == chap_res.json()["id"]

    search_q = client.get("/api/memories", params={"q": "排除法"}).json()
    assert search_q["total"] == 1
    assert search_q["items"][0]["event_kind"] == "self_eval"

    # 3. PATCH 编辑与 DELETE 删除
    patched = client.patch(
        f"/api/memories/{core_mem['id']}",
        json={"summary": "考研数一目标 135+，先思路后答案。", "status": "resolved"},
    )
    assert patched.status_code == 200
    assert patched.json()["status"] == "resolved"
    assert "135+" in patched.json()["summary"]

    # 用户隔离测试
    monkeypatch.setattr(get_settings(), "default_user_id", "other_user")
    assert client.get("/api/memories").json()["total"] == 0
    assert client.patch(f"/api/memories/{core_mem['id']}", json={"title": "越权"}).status_code == 404
    assert client.delete(f"/api/memories/{core_mem['id']}").status_code == 404
    monkeypatch.setattr(get_settings(), "default_user_id", "local")

    deleted = client.delete(f"/api/memories/{core_mem['id']}")
    assert deleted.status_code == 200
    assert client.get("/api/memories").json()["total"] == 6

def test_beginner_tolerance_baseline_and_recovery_overwrite(client, db_session):
    """初学宽容与趋势归纳：
    1) 首次练习 10 题对 5 题（正确率 50%），记为 is_baseline=True 的探索期基线快照，不直接上浮为 subject/core 永久弱项；
    2) 复练提升（10 题对 9 题，正确率 90%），自动覆写章节水位为 is_baseline=False，并将原探索期已攻克错因标为 resolved；
    3) 跨章节/重复出现 >= 3 次的非基线错因，通过 consolidate 上浮沉淀至 subject 与 core。
    """
    sub = Subject(id="sub-phys", user_id="local", name="大学物理")
    db_session.add(sub)
    db_session.flush()
    chap1 = Chapter(id="chap-mech", user_id="local", subject_id="sub-phys", name="刚体力学")
    chap2 = Chapter(id="chap-elec", user_id="local", subject_id="sub-phys", name="静电场")
    db_session.add_all([chap1, chap2])
    db_session.commit()

    # Step 1: 首次在刚体力学练习 10 题对 5 题（初学探索期）
    first_res = client.post(
        "/api/memories/consolidate",
        json={
            "subject_id": "sub-phys",
            "practice_batch": {
                "subject_id": "sub-phys",
                "chapter_id": "chap-mech",
                "event_kind": "practice",
                "total_questions": 10,
                "correct_count": 5,
                "error_tags": ["formula"],
            },
        },
    )
    assert first_res.status_code == 200, first_res.text
    first_data = first_res.json()
    snapshot = first_data["chapter_snapshot"]
    assert snapshot["tier"] == "chapter"
    assert snapshot["is_baseline"] is True
    assert snapshot["accuracy"] == 0.5
    # 初学宽容：单次探索期低分不会直接沉淀到 subject 或 core
    assert first_data["promoted_subject"] == []
    assert first_data["promoted_core"] == []

    # Step 2: 复练刚体力学提升至 10 题对 9 题（无错因）
    second_res = client.post(
        "/api/memories/consolidate",
        json={
            "subject_id": "sub-phys",
            "practice_batch": {
                "subject_id": "sub-phys",
                "chapter_id": "chap-mech",
                "event_kind": "training",
                "total_questions": 10,
                "correct_count": 9,
                "error_tags": [],
            },
        },
    )
    assert second_res.status_code == 200, second_res.text
    second_data = second_res.json()
    updated_snap = second_data["chapter_snapshot"]
    assert updated_snap["id"] == snapshot["id"]  # 覆写同一章节水位快照
    assert updated_snap["is_baseline"] is False
    assert updated_snap["accuracy"] == 0.9
    assert updated_snap["attempt_count"] == 2
    assert second_data["resolved_count"] >= 1

    # 检查原本的 formula 事件记忆已被标记为 resolved
    resolved_items = client.get(
        "/api/memories",
        params={"chapter_id": "chap-mech", "status": "resolved"},
    ).json()["items"]
    assert any(item["error_tag"] == "formula" for item in resolved_items)

    # Step 3: 跨章节且重复出现 >= 3 次的顽固错因 calculation，触发上浮沉淀至 subject 与 core
    for chap_id, idx in (("chap-mech", 1), ("chap-elec", 2), ("chap-elec", 3)):
        client.post(
            "/api/memories",
            json={
                "tier": "event",
                "event_kind": "practice",
                "subject_id": "sub-phys",
                "chapter_id": chap_id,
                "title": f"积分运算失误 #{idx}",
                "summary": f"第 {idx} 次在矢量积分符号与上下限代入时算错。",
                "error_tag": "calculation",
                "is_baseline": False,
            },
        )
    promote_res = client.post(
        "/api/memories/consolidate", json={"subject_id": "sub-phys"}
    )
    assert promote_res.status_code == 200, promote_res.text
    promote_data = promote_res.json()
    assert len(promote_data["promoted_subject"]) == 1
    assert promote_data["promoted_subject"][0]["error_tag"] == "calculation"
    assert promote_data["promoted_subject"][0]["occurrence_count"] >= 3
    assert len(promote_data["promoted_core"]) == 1
    assert promote_data["promoted_core"][0]["error_tag"] == "calculation"

def test_archive_session_and_query_learner_memory_tool(client, db_session):
    """测试对话提问归档（archive-session）与 AI 主动调取工具（query_learner_memory）。"""
    sub = Subject(id="sub-cs", user_id="local", name="计算机网络")
    session = ChatSession(id="chat-1", user_id="local", title="TCP拥塞控制答疑", document_ids=[])
    db_session.add_all([sub, session])
    db_session.flush()
    db_session.add_all(
        [
            ChatMessage(
                session_id="chat-1",
                user_id="local",
                role="user",
                content="慢开始和拥塞避免的切换阈值 ssthresh 是怎么更新的？",
            ),
            ChatMessage(
                session_id="chat-1",
                user_id="local",
                role="assistant",
                content="当发生超时重传时，ssthresh 设为当前拥塞窗口的一半。",
            ),
            ChatMessage(
                session_id="chat-1",
                user_id="local",
                role="user",
                content="那快恢复阶段收到三个重复 ACK 时窗口为什么不降到 1？",
            ),
        ]
    )
    db_session.commit()

    arch_res = client.post(
        "/api/memories/archive-session",
        json={"session_id": "chat-1", "subject_id": "sub-cs"},
    )
    assert arch_res.status_code == 200, arch_res.text
    archived = arch_res.json()
    assert archived["tier"] == "event"
    assert archived["event_kind"] == "questioning"
    assert archived["subject_id"] == "sub-cs"
    assert archived["occurrence_count"] == 2
    assert "ssthresh" in archived["summary"] or "提问记忆" in archived["title"]

    # 同一 session 重复归档幂等更新而非无限新增行数
    arch_again = client.post(
        "/api/memories/archive-session",
        json={"session_id": "chat-1", "subject_id": "sub-cs"},
    )
    assert arch_again.status_code == 200
    assert arch_again.json()["id"] == archived["id"]

    # 通过 AI 工具层调用 query_learner_memory
    assert "query_learner_memory" in ai_tools.TOOLS
    tool_res = client.post(
        "/api/ai/tools/query_learner_memory",
        json={"arguments": {"subject_id": "sub-cs", "event_kind": "questioning"}},
    )
    assert tool_res.status_code == 200, tool_res.text
    envelope = tool_res.json()
    assert envelope["status"] == "ok"
    assert envelope["source_versions"] == ["learner_memory"]
    assert envelope["data"]["total_returned"] == 1
    assert envelope["data"]["items"][0]["id"] == archived["id"]
    assert len(envelope["data"]["by_tier"]["event"]) == 1

    # 越权学科 ID 返回 forbidden
    forbidden_res = client.post(
        "/api/ai/tools/query_learner_memory",
        json={"arguments": {"subject_id": "non-existent-subject"}},
    ).json()
    assert forbidden_res["status"] == "forbidden"
    assert forbidden_res["reason_code"] == "FORBIDDEN"

def test_self_eval_anti_lucky_guess_srs_evidence_and_diagnose(client, db_session):
    """防“蒙对”伪掌握测试：
    1) 复习/测验做对但标注 confidence_level='guessed' 或 'eliminated' 时：
       - SRS 不盲目拉长复习间隔（interval_days 保持 1 天，status 保持 learning，不升 mastered）；
       - 知识证据 independent 记为 False，防止虚高升入“能独立做”；
       - 自动写入一条 event/self_eval 记忆；
    2) 调用 POST /api/memories/self-eval-diagnose 返回反向原理追问与 1~2 道去幸运化变式题。
    """
    sub = Subject(id="sub-calc", user_id="local", name="微积分")
    db_session.add(sub)
    db_session.flush()
    kp = KnowledgePoint(
        id="kp-der",
        user_id="local",
        subject_id="sub-calc",
        name="分段函数在分段点处的可导性",
        understanding_status="见过",
    )
    quiz = Quiz(id="quiz-self-eval", user_id="local", title="导数测验", document_ids=[])
    db_session.add_all([kp, quiz])
    db_session.flush()
    question = Question(
        id="q-der-1",
        user_id="local",
        quiz_id=quiz.id,
        ordinal=1,
        type="single_choice",
        stem="设分段函数 f(x) 在 x=0 处连续，判断其在 x=0 处可导的充要条件是？",
        options=[
            {"key": "A", "text": "左右导数都存在且相等"},
            {"key": "B", "text": "导函数极限存在"},
        ],
        answer="A",
        explanation="按导数定义，分段点处可导当且仅当左右导数存在且相等。",
    )
    db_session.add(question)
    db_session.flush()
    db_session.add(
        KnowledgePointQuestion(knowledge_point_id=kp.id, question_id=question.id)
    )
    review_item = ReviewItem(
        id="rev-der-1",
        user_id="local",
        question_id=question.id,
        consecutive_correct=2,
        interval_days=7,
        ease=2.5,
        due_at=now() - timedelta(hours=1),
        status="learning",
    )
    db_session.add(review_item)
    db_session.commit()

    # 1. 复习做对，但学生诚实标注 confidence_level="guessed" + self_note
    attempt_res = client.post(
        f"/api/review/items/{review_item.id}/attempt",
        json={
            "answer": "A",
            "confidence_level": "guessed",
            "self_note": "看 B 选项太绝对就蒙了 A，其实分不清导函数极限和左右导数的区别",
        },
    )
    assert attempt_res.status_code == 200, attempt_res.text
    attempt_data = attempt_res.json()
    assert attempt_data["correct"] is True
    # 若无防伪掌握，consecutive_correct=2 再对一次会升到 3、interval_days=14、status='mastered'
    # 有防蒙对保护后，interval_days 被压回 1 天，status 保持 learning
    assert attempt_data["interval_days"] == 1
    assert attempt_data["status"] == "learning"
    assert attempt_data["consecutive_correct"] == 0

    # 检查证据表：蒙对的题目 independent 为 False，知识点不会虚高晋升到“能独立做”
    db_session.expire_all()
    ev = db_session.query(KnowledgeEvidence).filter_by(question_id=question.id).first()
    assert ev is not None
    assert ev.correct is True
    assert ev.independent is False
    refreshed_kp = db_session.get(KnowledgePoint, kp.id)
    assert refreshed_kp.understanding_status != "能独立做"

    # 检查自动写入的 self_eval 记忆
    mem_list = client.get(
        "/api/memories", params={"tier": "event", "event_kind": "self_eval"}
    ).json()
    assert mem_list["total"] == 1
    assert mem_list["items"][0]["confidence_level"] == "guessed"
    assert "导函数极限" in mem_list["items"][0]["self_note"]

    # 2. 调用 POST /api/memories/self-eval-diagnose 生成反向原理追问与去幸运化变式强化题
    diag_res = client.post(
        "/api/memories/self-eval-diagnose",
        json={
            "question_id": question.id,
            "subject_id": sub.id,
            "knowledge_point_id": kp.id,
            "student_answer": "A",
            "correct": True,
            "confidence_level": "eliminated",
            "self_note": "用特殊值排除了 B，但不会用差商定义正面写左右导数。",
        },
    )
    assert diag_res.status_code == 200, diag_res.text
    diag = diag_res.json()
    assert diag["pseudo_mastery"] is True
    assert diag["srs_cap_interval_days"] == 1
    assert diag["probing_question"]
    assert 1 <= len(diag["variants"]) <= 2
    assert any(v["type"] == "short_answer" for v in diag["variants"])
    assert diag["memory"]["event_kind"] == "self_eval"
    assert diag["memory"]["confidence_level"] == "eliminated"

def test_quiz_submit_self_eval_and_profile_context_injection(client, db_session):
    """测验提交携带 confidence_level='eliminated' + self_note 自动入库，并在有活跃记忆时注入 prompt_context；
    无活跃记忆时 prompt_context 保持原有契约（不含 memories 键）。"""
    from app.services.knowledge.profile import prompt_context

    # 无活跃记忆时，prompt_context 不含 memories
    ctx_empty = prompt_context(db_session)
    assert '"memories"' not in ctx_empty

    doc = client.post(
        "/api/documents/text",
        json={
            "title": "牛顿力学讲义",
            "text": "# 牛顿第二定律\n" + "物体加速度与合外力成正比，与质量成反比。" * 60,
        },
    ).json()
    quiz = client.post(
        "/api/quizzes/generate",
        json={"document_ids": [doc["id"]], "count": 1, "types": ["single_choice"]},
    ).json()
    q = quiz["questions"][0]
    sub_res = client.post(
        f"/api/quizzes/{quiz['id']}/submit",
        json={
            "answers": [
                {
                    "question_id": q["id"],
                    "answer": "A",
                    "confidence_level": "eliminated",
                    "self_note": "排除了 B，但其实对矢量方向没有把握",
                }
            ]
        },
    )
    assert sub_res.status_code == 200, sub_res.text

    memories = client.get(
        "/api/memories", params={"tier": "event", "event_kind": "self_eval"}
    ).json()
    assert memories["total"] == 1
    assert memories["items"][0]["confidence_level"] == "eliminated"

    ctx_with_mem = prompt_context(db_session)
    assert '"memories"' in ctx_with_mem
    assert "矢量方向" in ctx_with_mem


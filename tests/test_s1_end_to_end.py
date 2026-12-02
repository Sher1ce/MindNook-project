"""S1-A 智慧库端到端集成验收测试（资料备注 -> 线性主干 -> 限域路由/空范围阻断 -> 诊断触发 -> 微检验闭环）。"""
import json

from app.routers.agent import chat as router_chat
from app.models import Chapter, ChatSession, Document, KnowledgePoint, KnowledgePointDocument, KnowledgePrerequisite, Subject
from app.services.materials import document_profiles
from app.services.knowledge import notes_context
from app.services.agent import research
from app.services.wisdom import wisdom_observations
from app.services.knowledge.notes_context import NoteScope


class StubTutorLLM:
    def __init__(self, reply: str = "我们先看变指数幂的对数恒等变形[1]。"):
        self.reply = reply
        self.calls: list[list[dict]] = []

    def chat(self, messages, **kwargs):
        self.calls.append(messages)
        return self.reply

    def chat_stream(self, messages, **kwargs):
        self.calls.append(messages)
        for i in range(0, len(self.reply), 6):
            yield self.reply[i : i + 6]


def _parse_sse(response) -> dict[str, list[dict]]:
    assert response.status_code == 200, response.text
    events: dict[str, list[dict]] = {}
    for block in response.text.strip().split("\n\n"):
        if not block.strip():
            continue
        name, data_lines = None, []
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[len("event: ") :]
            elif line.startswith("data: "):
                data_lines.append(line[len("data: ") :])
        if name:
            events.setdefault(name, []).append(json.loads("\n".join(data_lines)))
    return events


def test_s1_end_to_end_midterm_scope_diagnosis_and_micro_check_loop(client, db_session, monkeypatch):
    """完整跑通 S1-A 端到端闭环并验证全部 4 条上线前硬护栏。"""
    llm = StubTutorLLM()
    monkeypatch.setattr(router_chat, "get_llm", lambda: llm)
    monkeypatch.setattr(research, "get_llm", lambda: llm)

    # 1. 建立学科、章节与先修依赖（kp_power 为 kp_lhopital 的先修）
    sub = Subject(id="e2e-math", user_id="local", name="高等数学")
    db_session.add(sub)
    db_session.flush()
    chap1 = Chapter(id="e2e-chap-1", user_id="local", subject_id=sub.id, name="第一章 极限与连续", order_index=1)
    chap2 = Chapter(id="e2e-chap-2", user_id="local", subject_id=sub.id, name="第二章 导数与洛必达", order_index=2)
    kp_power = KnowledgePoint(
        id="e2e-kp-1inf", user_id="local", subject_id=sub.id, name="1^∞型变指数幂极限", importance=5
    )
    kp_lhop = KnowledgePoint(
        id="e2e-kp-lhop", user_id="local", subject_id=sub.id, name="洛必达法则求未定式", importance=4
    )
    db_session.add_all([chap1, chap2, kp_power, kp_lhop])
    db_session.flush()
    db_session.add(
        KnowledgePrerequisite(
            user_id="local", point_id=kp_lhop.id, prerequisite_id=kp_power.id
        )
    )
    db_session.commit()

    # 2. 上传两份资料：一份半期真题，一份期末复习讲义
    midterm_doc = client.post(
        "/api/documents/text",
        json={
            "title": "高数历年真题卷A",
            "text": "# 极限计算\n" + "第一题：求 1^∞ 型极限 lim_{x->0} (1+2x)^(1/x) 的对数恒等变形。" * 15,
        },
    ).json()
    final_doc = client.post(
        "/api/documents/text",
        json={
            "title": "高数综合讲义B",
            "text": "# 级数与曲率\n" + "期末综合题：利用泰勒展开与幂级数求高阶导数与收敛域。" * 15,
        },
    ).json()

    for doc_id, cid, kpid in (
        (midterm_doc["id"], chap1.id, kp_power.id),
        (final_doc["id"], chap2.id, kp_lhop.id),
    ):
        doc_row = db_session.get(Document, doc_id)
        doc_row.subject_id = sub.id
        doc_row.chapter_id = cid
        db_session.add(KnowledgePointDocument(knowledge_point_id=kpid, document_id=doc_id))
    db_session.commit()

    # 绑定用户上传备注（「这是我们历年的高数半期习题」）
    prof_mid_res = client.put(
        f"/api/wisdom/documents/{midterm_doc['id']}/profile",
        json={"user_note": "这是我们历年的高数半期习题"},
    )
    assert prof_mid_res.status_code == 200, prof_mid_res.text
    prof_mid = prof_mid_res.json()
    assert prof_mid["stage"] == "midterm"
    assert prof_mid["role"] == "midterm_exam"
    assert prof_mid["profile_status"] == "ready"

    prof_fin_res = client.put(
        f"/api/wisdom/documents/{final_doc['id']}/profile",
        json={"user_note": "期末总复习讲义"},
    )
    assert prof_fin_res.status_code == 200, prof_fin_res.text
    assert prof_fin_res.json()["stage"] == "final"

    # 3. 重建学科线性主干并校验全景概览
    rebuild_res = client.post(f"/api/wisdom/subjects/{sub.id}/rebuild-spine")
    assert rebuild_res.status_code == 200, rebuild_res.text
    rebuild_data = rebuild_res.json()
    assert rebuild_data["node_count"] >= 2
    assert rebuild_data["cycle_warnings"] == []

    overview = client.get("/api/wisdom/overview", params={"subject_id": sub.id}).json()
    assert overview["subject_id"] == sub.id
    assert len(overview["nodes"]) >= 2
    assert len(overview["document_profiles"]) == 2
    primary_node = overview["nodes"][0]
    primary_skill = primary_node["subskills"][0]

    # 4. 首页提问「半期复习」：验证同步与流式范围完全一致，精准命中半期资料，且用户备注原文不裸露到简报
    session = client.post("/api/chat/sessions", json={}).json()
    sid = session["id"]

    preview = client.post(
        "/api/wisdom/route-preview",
        json={"question": "请结合资料帮我梳理高数半期考试的 1^∞ 极限考点", "session_id": sid},
    ).json()
    assert preview["wisdom_active"] is True
    assert preview["stage"] == "midterm"
    assert preview["scope_kind"] == "restricted"
    assert preview["matched_document_ids"] == [midterm_doc["id"]]
    assert preview["brief_bytes"] <= 8192
    assert preview["brief_tokens"] <= 1800
    assert "brief_payload" not in preview
    assert "brief_text" not in preview

    sync_res = client.post(
        f"/api/chat/sessions/{sid}/messages",
        json={"content": "请帮我梳理高数半期考试的极限考点", "document_ids": [], "web_search": "off"},
    )
    assert sync_res.status_code == 200, sync_res.text
    sync_json = sync_res.json()
    assert sync_json["wisdom"] is not None
    assert sync_json["wisdom"]["stage"] == "midterm"
    assert sync_json["wisdom"]["matched_document_ids"] == [midterm_doc["id"]]
    sync_cites = sync_json["assistant_message"]["citations"]
    assert all(c["document_id"] == midterm_doc["id"] for c in sync_cites)
    assert "这是我们历年的高数半期习题" not in llm.calls[-1][0]["content"]

    stream_res = client.post(
        f"/api/chat/sessions/{sid}/messages/stream",
        json={"content": "请帮我梳理高数半期考试的极限考点", "document_ids": [], "web_search": "off"},
    )
    sse_events = _parse_sse(stream_res)
    assert "wisdom" in sse_events
    w_meta = sse_events["wisdom"][0]
    assert w_meta["stage"] == "midterm"
    assert w_meta["matched_document_ids"] == [midterm_doc["id"]]
    assert w_meta["degraded"] is False

    # 5. 测试空范围阻断与离线 0-LLM 短路：将半期资料临时改标为期末后提问「半期复习」，必须触发 empty + degraded，离线亦不报 503
    client.put(
        f"/api/wisdom/documents/{midterm_doc['id']}/profile",
        json={"user_note": "改为期末资料", "stage": "final", "role": "final_exam"},
    )
    empty_preview = client.post(
        "/api/wisdom/route-preview",
        json={"question": "帮我找高数半期考试真题", "session_id": sid},
    ).json()
    assert empty_preview["scope_kind"] == "empty"
    assert empty_preview["matched_document_ids"] == []
    assert empty_preview["degraded"] is True
    assert empty_preview["degraded_reason"]

    from app.llm import LLMNotConfigured
    calls_before = len(llm.calls)
    monkeypatch.setattr(router_chat, "get_llm", lambda: (_ for _ in ()).throw(LLMNotConfigured("offline")))
    monkeypatch.setattr(research, "get_llm", lambda: (_ for _ in ()).throw(LLMNotConfigured("offline")))

    empty_sync = client.post(
        f"/api/chat/sessions/{sid}/messages",
        json={"content": "帮我找高数半期考试真题", "document_ids": [], "web_search": "fallback"},
    )
    assert empty_sync.status_code == 200, empty_sync.text
    assert empty_sync.json()["wisdom"]["degraded"] is True
    assert empty_sync.json()["web_search_skipped_reason"] == "scope_empty"
    assert "半期/期中" in empty_sync.json()["assistant_message"]["content"]

    empty_stream = client.post(
        f"/api/chat/sessions/{sid}/messages/stream",
        json={"content": "帮我找高数半期考试真题", "document_ids": [], "web_search": "auto"},
    )
    empty_sse = _parse_sse(empty_stream)
    assert empty_sse["wisdom"][0]["degraded"] is True
    assert empty_sse["meta"][0]["skip_reason"] == "scope_empty"
    assert len(llm.calls) == calls_before

    monkeypatch.setattr(router_chat, "get_llm", lambda: llm)
    monkeypatch.setattr(research, "get_llm", lambda: llm)

    # 恢复半期标签
    client.put(
        f"/api/wisdom/documents/{midterm_doc['id']}/profile",
        json={"user_note": "这是我们历年的高数半期习题", "stage": "midterm", "role": "midterm_exam"},
    )

    # 6. 学生表达一知半解重复卡点 -> 确定性触发 DIAGNOSE_STEP + 自动建 urgent 记忆 + 签发零答案泄漏微检验
    diag_stream = client.post(
        f"/api/chat/sessions/{sid}/messages/stream",
        json={
            "content": "我对 1^∞ 变指数幂极限学了好几次还是不会，总是一知半解，帮我诊断卡在哪",
            "document_ids": [],
            "web_search": "off",
        },
    )
    diag_events = _parse_sse(diag_stream)
    diag_wisdom = diag_events["wisdom"][0]
    assert diag_wisdom["action"] == "DIAGNOSE_STEP"
    issued_mc = diag_wisdom["micro_check"]
    assert issued_mc is not None
    assert issued_mc["status"] == "issued"
    # 公开微检验载荷严禁包含答案或私有判分契约
    mc_str = json.dumps(issued_mc, ensure_ascii=False)
    for forbidden in ("private_grading_contract", "expected_expr", "ln(1+2*x)/x", "correct_option"):
        assert forbidden not in mc_str

    overview_after_diag = client.get("/api/wisdom/overview", params={"subject_id": sub.id}).json()
    assert overview_after_diag["urgent_count"] >= 1

    # 7. 提交单步微检验：先命中特异错误签名，再在新微检验中用合法替代等价式通过，并验证幂等重放
    first_submit = client.post(
        f"/api/wisdom/micro-checks/{issued_mc['check_id']}/submit",
        json={"raw_answer": "ln(1+2x)", "idempotency_key": "idem-err-1"},
    )
    assert first_submit.status_code == 200, first_submit.text
    err_data = first_submit.json()
    assert err_data["outcome"] == "signature_error"
    assert err_data["matched_signature"] == "drop_outer_factor"
    assert err_data["next_action"] in ("SCAFFOLD_HINT", "CONTRAST_DRILL")

    # 签发第 2 道绑定 kp_power 与 primary_skill 的微检验
    mc2_res = client.post(
        "/api/wisdom/micro-checks/issue",
        json={
            "session_id": sid,
            "subject_id": sub.id,
            "wisdom_node_id": primary_node["id"],
            "sub_skill_id": primary_skill["id"],
            "knowledge_point_id": kp_power.id,
            "prompt_hint": "1^∞ 变指数幂对数变形",
        },
    )
    assert mc2_res.status_code == 200, mc2_res.text
    mc2 = mc2_res.json()
    assert "private_grading_contract" not in mc2
    assert "ln(1+2*x)/x" not in json.dumps(mc2, ensure_ascii=False)

    # 提交合法替代等价写法：(1/x)*ln(2*x+1) 与标准式 ln(1+2*x)/x 数值等价，必须判 pass！
    pass_submit = client.post(
        f"/api/wisdom/micro-checks/{mc2['check_id']}/submit",
        json={"raw_answer": "(1/x)*ln(2*x+1)", "idempotency_key": "idem-pass-1"},
    )
    assert pass_submit.status_code == 200, pass_submit.text
    pass_data = pass_submit.json()
    assert pass_data["outcome"] == "pass"
    # 首次错误后仅 1 次通过尚未满足“连续 2 次独立跨题族通过”消解条件，状态为 fragile
    assert pass_data["subskill_status"] in ("fragile", "local_pass")
    assert pass_data["idempotent_replay"] is False

    # 同一幂等键重复投递：返回幂等重放标志，且知识证据表只产生 1 条该 check 的证据
    replay_submit = client.post(
        f"/api/wisdom/micro-checks/{mc2['check_id']}/submit",
        json={"raw_answer": "(1/x)*ln(2*x+1)", "idempotency_key": "idem-pass-1"},
    )
    assert replay_submit.status_code == 200
    assert replay_submit.json()["idempotent_replay"] is True

    ev_list = client.get(f"/api/knowledge-points/{kp_power.id}/evidence").json()
    mc2_evs = [e for e in ev_list if e.get("detail", {}).get("check_id") == mc2["check_id"]]
    assert len(mc2_evs) == 1
    assert "answer" not in mc2_evs[0]["detail"]
    assert "private_grading_contract" not in mc2_evs[0]["detail"]

    # 8. 连续多次微检验通过（同模板默认冻结同一 family_id；即使显式传多题族，仅 chat_micro 仍不单独升 solid，父知识点六档封顶在「见过」）
    assert mc2["family_id"] == issued_mc["family_id"]
    for idx in range(3):
        mci = client.post(
            "/api/wisdom/micro-checks/issue",
            json={
                "session_id": sid,
                "subject_id": sub.id,
                "wisdom_node_id": primary_node["id"],
                "sub_skill_id": primary_skill["id"],
                "knowledge_point_id": kp_power.id,
                "prompt_hint": "1^∞ 变指数幂对数变形",
                "family_id": f"fam-loop-{idx}",
            },
        ).json()
        sub_i = client.post(
            f"/api/wisdom/micro-checks/{mci['check_id']}/submit",
            json={"raw_answer": "ln(1+2x)/x", "idempotency_key": f"idem-loop-{idx}"},
        ).json()
        assert sub_i["outcome"] == "pass"
        assert sub_i["subskill_status"] != "solid"
    assert sub_i["subskill_status"] == "local_pass"

    kp_view = client.get(f"/api/knowledge-points/{kp_power.id}").json()
    assert kp_view["understanding_status"] == "见过"

    # 9. 验证微检验求提示、跳过终态阻断提交与考试守卫 409
    mc_skip = client.post(
        "/api/wisdom/micro-checks/issue",
        json={"session_id": sid, "subject_id": sub.id, "sub_skill_id": primary_skill["id"]},
    ).json()
    hint_res = client.post(f"/api/wisdom/micro-checks/{mc_skip['check_id']}/hint")
    assert hint_res.status_code == 200
    assert hint_res.json()["assisted"] is True
    assert "ln(1+2*x)/x" not in hint_res.json()["hint"]

    skip_res = client.post(f"/api/wisdom/micro-checks/{mc_skip['check_id']}/skip")
    assert skip_res.status_code == 200
    assert skip_res.json()["status"] == "skipped"
    assert skip_res.json()["next_action"] == "DIRECT_EXPLAIN"

    after_skip_submit = client.post(
        f"/api/wisdom/micro-checks/{mc_skip['check_id']}/submit",
        json={"raw_answer": "ln(1+2x)/x", "idempotency_key": "idem-after-skip"},
    )
    assert after_skip_submit.status_code == 409

    from app.models import Quiz, QuizAttempt
    exam_quiz = Quiz(id="e2e-exam-quiz", user_id="local", title="期中考试", document_ids=[])
    db_session.add(exam_quiz)
    db_session.flush()
    exam_att = QuizAttempt(
        id="e2e-exam-att", user_id="local", quiz_id=exam_quiz.id,
        status="in_progress", activity_kind="summative", contract_version=1,
    )
    db_session.add(exam_att)
    db_session.commit()

    locked_res = client.post(
        "/api/wisdom/micro-checks/issue",
        json={"session_id": sid, "subject_id": sub.id, "sub_skill_id": primary_skill["id"]},
    )
    assert locked_res.status_code == 409
    assert locked_res.json()["detail"]["code"] == "EXAM_ACTIVE"
    db_session.delete(exam_att)
    db_session.commit()


def test_spine_cycle_fallback_and_revision_invalidation(client, db_session):
    """验证知识点压缩成主干节点出现环时输出 cycle_warnings 并安全回退，以及资料版本递增淘汰旧锚点。"""
    sub = Subject(id="cyc-sub", user_id="local", name="线性代数")
    db_session.add(sub)
    db_session.flush()
    c1 = Chapter(id="cyc-c1", user_id="local", subject_id=sub.id, name="行列式", order_index=1)
    c2 = Chapter(id="cyc-c2", user_id="local", subject_id=sub.id, name="矩阵逆", order_index=2)
    kp1 = KnowledgePoint(id="cyc-kp1", user_id="local", subject_id=sub.id, name="行列式展开")
    kp2 = KnowledgePoint(id="cyc-kp2", user_id="local", subject_id=sub.id, name="伴随矩阵求逆")
    db_session.add_all([c1, c2, kp1, kp2])
    db_session.commit()

    d1 = client.post(
        "/api/documents/text",
        json={"title": "行列式讲义", "text": "# 行列式\n" + "行列式按行展开定理与余子式性质。" * 20},
    ).json()
    d2 = client.post(
        "/api/documents/text",
        json={"title": "伴随矩阵讲义", "text": "# 伴随矩阵\n" + "伴随矩阵与逆矩阵核心公式推导。" * 20},
    ).json()
    for did, cid, kpid in ((d1["id"], c1.id, kp1.id), (d2["id"], c2.id, kp2.id)):
        doc = db_session.get(Document, did)
        doc.subject_id = sub.id
        doc.chapter_id = cid
        db_session.add(KnowledgePointDocument(knowledge_point_id=kpid, document_id=did))
    db_session.flush()

    # 构造跨章节双向先修环
    db_session.add_all([
        KnowledgePrerequisite(user_id="local", point_id=kp1.id, prerequisite_id=kp2.id),
        KnowledgePrerequisite(user_id="local", point_id=kp2.id, prerequisite_id=kp1.id),
    ])
    db_session.commit()

    res = client.post(f"/api/wisdom/subjects/{sub.id}/rebuild-spine")
    assert res.status_code == 200
    data = res.json()
    assert data["node_count"] == 2
    assert len(data["cycle_warnings"]) == 1
    assert "检测到先修依赖成环" in data["cycle_warnings"][0]

    # 绑定 profile 后递增 revision，旧锚点自动清理且 profile 置 stale
    client.put(f"/api/wisdom/documents/{d1['id']}/profile", json={"user_note": "半期讲义"})
    new_rev = document_profiles.bump_wisdom_revision(db_session, d1["id"], user_id="local")
    db_session.commit()
    assert new_rev == 1
    prof = client.get(f"/api/wisdom/documents/{d1['id']}/profile").json()
    assert prof["profile_status"] == "stale"


def test_session_llm_budget_cap_and_notes_wisdom_focus(client, db_session):
    """验证单会话后台智慧提取严格服从 wisdom_llm_calls <= 2 预算，且笔记上下文包含主干与薄弱子技能聚焦。"""
    chat = ChatSession(id="budget-sess", user_id="local", title="预算测试", wisdom_llm_calls=1)
    db_session.add(chat)
    db_session.commit()

    job1 = wisdom_observations.enqueue_post_chat_extraction(db_session, "local", chat.id, "msg-1")
    assert job1 is not None
    # 同一 message_id 幂等复用
    assert wisdom_observations.enqueue_post_chat_extraction(db_session, "local", chat.id, "msg-1").id == job1.id

    # 达到 2 次上限后拒绝入队新后台 LLM 任务
    chat.wisdom_llm_calls = 2
    db_session.commit()
    assert wisdom_observations.enqueue_post_chat_extraction(db_session, "local", chat.id, "msg-2") is None

    # 验证 notes_context 聚焦补充
    sub = Subject(id="note-sub", user_id="local", name="概率论")
    db_session.add(sub)
    db_session.flush()
    kp = KnowledgePoint(id="note-kp", user_id="local", subject_id=sub.id, name="全概率公式")
    db_session.add(kp)
    db_session.commit()
    doc = client.post("/api/documents/text", json={"title": "概率论第一讲", "text": "全概率公式与贝叶斯定理推导。" * 20}).json()
    doc_row = db_session.get(Document, doc["id"])
    doc_row.subject_id = sub.id
    db_session.add(KnowledgePointDocument(knowledge_point_id=kp.id, document_id=doc["id"]))
    db_session.commit()

    client.post(f"/api/wisdom/subjects/{sub.id}/rebuild-spine")
    scope = NoteScope("local", sub.id, None, None, "points:test", "全概率笔记", [kp.id], [doc["id"]])
    ctx = notes_context.context_for(db_session, scope, [kp])
    assert "wisdom_focus" in ctx
    assert len(ctx["wisdom_focus"]["spine_nodes"]) >= 1


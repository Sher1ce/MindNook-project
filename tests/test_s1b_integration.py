"""S1-B Wave 2 端到端集成验收测试（1-hop 抗环传播、shared_weakness 激活/降级、5 态诊断闭环与 CAS、聚类撤销、考试锁）。"""
from datetime import timedelta

import pytest
from fastapi import HTTPException

from app.models import (
    Chapter,
    ChatSession,
    KnowledgeEvidence,
    KnowledgePoint,
    KnowledgePrerequisite,
    Question,
    Quiz,
    QuizAttempt,
    Subject,
    now,
)
from app.models.memory_models import LearnerMemory
from app.services.wisdom import wisdom_diagnosis, wisdom_router
from app.models.wisdom_models import (
    WisdomLink,
    WisdomNode,
    WisdomNodePoint,
    WisdomNodeSkill,
    WisdomQuestionSkill,
    WisdomSubskill,
)


def _contract_1inf() -> dict:
    return {
        "kind": "expr_equiv",
        "type": "expr_equiv",
        "frozen": True,
        "template_key": "1_inf_exp_log",
        "domain": "positive",
        "variables": ["x"],
        "expected_expr": "ln(1+2*x)/x",
        "target": "ln(1+2*x)/x",
        "public_prompt": "请写出 lim_{x->0}(1+2x)^(1/x) 对数恒等变形后的指数部分：",
        "hint": "请检查底数与外层指数的乘积关系。",
        "error_signatures": [
            {
                "code": "drop_outer_factor",
                "signature": "drop_outer_factor",
                "description": "丢失外层指数因子",
                "expr": "ln(1+2*x)",
            }
        ],
    }


def test_cycle_graph_one_hop_bounded_propagation_and_no_status_mutation(client, db_session):
    """强环图 A<->B<->C<->A 下路由严格 1-hop、最多增 2 节点、增益<=0.15 且绝不修改节点能力状态。"""
    sub = Subject(id="cyc-prop-sub", user_id="local", name="高等数学")
    db_session.add(sub)
    db_session.flush()

    nodes = [
        WisdomNode(id=f"cp-n{i}", user_id="local", subject_id=sub.id, node_key=f"k{i}", title=title, spine_order=i)
        for i, title in enumerate(["极限变形", "洛必达法则", "泰勒展开", "中值定理"], start=1)
    ]
    skills = [
        WisdomSubskill(
            id=f"cp-sk{i}", user_id="local", subject_id=sub.id, operation="执行变换",
            canonical_key=f"cp:sk:{i}", title=f"子技能{i}", grading_contract_json=_contract_1inf(), status="seeded",
        )
        for i in range(1, 5)
    ]
    db_session.add_all(nodes + skills)
    db_session.flush()
    for n, sk in zip(nodes, skills):
        db_session.add(WisdomNodeSkill(node_id=n.id, sub_skill_id=sk.id, importance=1.0))

    # 构造强环 A->B->C->A 及 2 跳节点 C->D（A 到 D 需 2 跳）
    db_session.add_all([
        WisdomLink(user_id="local", subject_id=sub.id, from_node_id="cp-n1", to_node_id="cp-n2", kind="prerequisite", confidence=0.95, status="active"),
        WisdomLink(user_id="local", subject_id=sub.id, from_node_id="cp-n2", to_node_id="cp-n3", kind="prerequisite", confidence=0.95, status="active"),
        WisdomLink(user_id="local", subject_id=sub.id, from_node_id="cp-n3", to_node_id="cp-n1", kind="prerequisite", confidence=0.95, status="active"),
        WisdomLink(user_id="local", subject_id=sub.id, from_node_id="cp-n3", to_node_id="cp-n4", kind="prerequisite", confidence=0.95, status="active"),
    ])
    db_session.commit()

    route = wisdom_router.route_wisdom(db_session, "local", "极限变形", subject_id=sub.id)
    assert len(route.propagated_node_ids) <= 2
    assert "cp-n4" not in route.propagated_node_ids
    for boost in route.propagation_boosts.values():
        assert 0.0 <= boost <= 0.15

    # 校验概览返回 links 且节点 B 能力状态保持 unobserved（传播绝不篡改状态）
    ov = client.get("/api/wisdom/overview", params={"subject_id": sub.id}).json()
    assert len(ov["links"]) == 4
    node_b = next(n for n in ov["nodes"] if n["id"] == "cp-n2")
    assert node_b["subskills"][0]["status"] == "unobserved"


def test_shared_weakness_90d_activation_and_candidate_fallback(client, db_session):
    """验证 shared_weakness 边在样本不足时落回 candidate，凑足 90 天对照样本后激活为 active。"""
    sub = Subject(id="sw-sub", user_id="local", name="微积分")
    db_session.add(sub)
    db_session.flush()
    n_a = WisdomNode(id="sw-na", user_id="local", subject_id=sub.id, node_key="sw:a", title="节点A", spine_order=1)
    n_b = WisdomNode(id="sw-nb", user_id="local", subject_id=sub.id, node_key="sw:b", title="节点B", spine_order=2)
    kp_a = KnowledgePoint(id="sw-kpa", user_id="local", subject_id=sub.id, name="考点A")
    kp_b = KnowledgePoint(id="sw-kpb", user_id="local", subject_id=sub.id, name="考点B")
    sk = WisdomSubskill(
        id="sw-sk", user_id="local", subject_id=sub.id, operation="执行变换",
        canonical_key="sw:shared:sk", title="公共变换技能", status="promoted",
    )
    quiz = Quiz(id="sw-quiz", user_id="local", title="练习卷", document_ids=[])
    db_session.add_all([n_a, n_b, kp_a, kp_b, sk, quiz])
    db_session.flush()

    db_session.add_all([
        WisdomNodePoint(node_id=n_a.id, point_id=kp_a.id, order_index=0),
        WisdomNodePoint(node_id=n_b.id, point_id=kp_b.id, order_index=0),
        WisdomNodeSkill(node_id=n_a.id, sub_skill_id=sk.id, importance=1.0),
        WisdomNodeSkill(node_id=n_b.id, sub_skill_id=sk.id, importance=1.0),
        KnowledgePrerequisite(user_id="local", point_id=kp_b.id, prerequisite_id=kp_a.id),
    ])

    q_a = Question(id="sw-qa", user_id="local", quiz_id=quiz.id, ordinal=1, type="short_answer", stem="题A", answer="1")
    q_b = Question(id="sw-qb", user_id="local", quiz_id=quiz.id, ordinal=2, type="short_answer", stem="题B", answer="1")
    db_session.add_all([q_a, q_b])
    db_session.flush()
    db_session.add_all([
        WisdomQuestionSkill(question_id=q_a.id, sub_skill_id=sk.id, node_id=n_a.id, attribution="direct"),
        WisdomQuestionSkill(question_id=q_b.id, sub_skill_id=sk.id, node_id=n_b.id, attribution="direct"),
    ])

    # 1. 先仅注入 2 组配对 -> 样本不足，必须保持 candidate
    base_time = now() - timedelta(days=20)
    for idx in range(2):
        ts = base_time + timedelta(days=idx)
        db_session.add(KnowledgeEvidence(
            user_id="local", knowledge_point_id=kp_a.id, question_id=q_a.id, source="quiz",
            dedupe_key=f"sw:small:a:{idx}", correct=False, independent=True, created_at=ts,
        ))
        db_session.add(KnowledgeEvidence(
            user_id="local", knowledge_point_id=kp_b.id, question_id=q_b.id, source="quiz",
            dedupe_key=f"sw:small:b:{idx}", correct=False, independent=True, created_at=ts + timedelta(minutes=5),
        ))
    db_session.commit()

    res_small = client.post(f"/api/wisdom/subjects/{sub.id}/recompute-links")
    assert res_small.status_code == 200, res_small.text
    sw_small = [ln for ln in res_small.json()["links"] if ln["kind"] == "shared_weakness" and ln["from_node_id"] == n_a.id]
    assert len(sw_small) == 1
    assert sw_small[0]["status"] == "candidate"

    # 2. 补足 90 天内跨 5 天、A 错组 6 对（5 错 1 对）与 A 对组 6 对（1 错 5 对）-> c ~= 0.943 >= 0.90 激活为 active
    # 已有 2 对 (A=错, B=错)，再补 3 对 (A=错, B=错)、1 对 (A=错, B=对)、1 对 (A=对, B=错)、5 对 (A=对, B=对)
    extra_pairs = (
        [(False, False)] * 3
        + [(False, True)] * 1
        + [(True, False)] * 1
        + [(True, True)] * 5
    )
    for idx, (a_ok, b_ok) in enumerate(extra_pairs, start=2):
        ts = base_time + timedelta(days=idx // 2 + 2, hours=idx)
        db_session.add(KnowledgeEvidence(
            user_id="local", knowledge_point_id=kp_a.id, question_id=q_a.id, source="quiz",
            dedupe_key=f"sw:full:a:{idx}", correct=a_ok, independent=True, created_at=ts,
        ))
        db_session.add(KnowledgeEvidence(
            user_id="local", knowledge_point_id=kp_b.id, question_id=q_b.id, source="quiz",
            dedupe_key=f"sw:full:b:{idx}", correct=b_ok, independent=True, created_at=ts + timedelta(minutes=5),
        ))
    db_session.commit()

    res_full = client.post(f"/api/wisdom/subjects/{sub.id}/recompute-links")
    assert res_full.status_code == 200, res_full.text
    links = res_full.json()["links"]
    sw_active = [ln for ln in links if ln["kind"] == "shared_weakness" and ln["from_node_id"] == n_a.id]
    assert len(sw_active) == 1
    assert sw_active[0]["status"] == "active"
    assert sw_active[0]["confidence"] >= 0.90

    prereqs = [ln for ln in links if ln["kind"] == "prerequisite" and ln["from_node_id"] == n_a.id and ln["to_node_id"] == n_b.id]
    assert len(prereqs) == 1 and prereqs[0]["status"] == "active"

    # 验证 GET /api/wisdom/links 按 node_id 与 status 过滤
    q_links = client.get("/api/wisdom/links", params={"subject_id": sub.id, "node_id": n_b.id, "status": "active"}).json()
    assert len(q_links) >= 2

    # 3. 当全部证据移出 90 天窗口（0 新配对）时，旧 active shared_weakness 边必须自动降级回 candidate 且置信度归零
    aged = now() - timedelta(days=120)
    for ev in db_session.query(KnowledgeEvidence).filter(KnowledgeEvidence.user_id == "local").all():
        ev.created_at = aged
    db_session.commit()

    res_aged = client.post(f"/api/wisdom/subjects/{sub.id}/recompute-links")
    assert res_aged.status_code == 200, res_aged.text
    sw_aged = [ln for ln in res_aged.json()["links"] if ln["kind"] == "shared_weakness" and ln["from_node_id"] == n_a.id]
    assert len(sw_aged) == 1
    assert sw_aged[0]["status"] == "candidate"
    assert sw_aged[0]["confidence"] == 0.0


def test_five_state_diagnosis_full_lifecycle_cas_and_reopen(client, db_session):
    """验证 5 态诊断闭环、提示不结案、断点恢复、version CAS 并发冲突、反证重开与显式退出。"""
    sub = Subject(id="diag-sub", user_id="local", name="高等数学")
    db_session.add(sub)
    db_session.flush()
    node = WisdomNode(id="diag-n1", user_id="local", subject_id=sub.id, node_key="d:1", title="1^∞ 极限", spine_order=1)
    kp = KnowledgePoint(id="diag-kp1", user_id="local", subject_id=sub.id, name="变指数幂极限")
    skill = WisdomSubskill(
        id="diag-sk1", user_id="local", subject_id=sub.id, operation="执行变换",
        canonical_key="diag:sk:1inf", title="1^∞对数恒等变形",
        error_signatures_json=[{"code": "drop_outer_factor", "signature": "drop_outer_factor", "expr": "ln(1+2*x)"}],
        grading_contract_json=_contract_1inf(), status="seeded",
    )
    chat = ChatSession(id="diag-sess", user_id="local", title="诊断测试会话", document_ids=[])
    db_session.add_all([node, kp, skill, chat])
    db_session.flush()
    db_session.add_all([
        WisdomNodePoint(node_id=node.id, point_id=kp.id, order_index=0),
        WisdomNodeSkill(node_id=node.id, sub_skill_id=skill.id, importance=1.0),
    ])
    db_session.commit()

    # 1. 启动诊断 -> probe + 首道微检验
    start_res = client.post(
        "/api/wisdom/diagnoses/start",
        json={"session_id": chat.id, "subject_id": sub.id, "node_id": node.id, "sub_skill_id": skill.id},
    )
    assert start_res.status_code == 200, start_res.text
    diag = start_res.json()
    assert diag["phase"] == "probe"
    assert diag["version"] == 1
    assert diag["active_check_id"] is not None

    # 断点恢复 GET /diagnoses/active：同步返回脱敏 active_check（严禁泄露私有判分契约）
    resumed = client.get("/api/wisdom/diagnoses/active", params={"session_id": chat.id}).json()
    assert resumed["id"] == diag["id"] and resumed["phase"] == "probe"
    assert resumed["active_check"] is not None
    assert resumed["active_check"]["check_id"] == diag["active_check_id"]
    assert "private_grading_contract" not in str(resumed["active_check"])
    assert "ln(1+2*x)/x" not in str(resumed["active_check"])

    # 路由透传 diagnosis 摘要（零私密字段）
    r_res = wisdom_router.route_wisdom(db_session, "local", "我这里卡住了", session_id=chat.id, subject_id=sub.id)
    assert r_res.diagnosis is not None and r_res.diagnosis["phase"] == "probe"

    # 2. probe 阶段命中特异错误签名 -> verify；同时校验新写入的 WisdomPolicyLog 自身 followup_outcome 必为 None
    sub1 = client.post(
        f"/api/wisdom/micro-checks/{diag['active_check_id']}/submit",
        json={"raw_answer": "ln(1+2x)", "idempotency_key": "diag-idem-1"},
    )
    assert sub1.status_code == 200, sub1.text
    assert sub1.json()["outcome"] == "signature_error"
    assert sub1.json()["diagnosis_phase"] == "verify"

    from app.models.wisdom_models import WisdomPolicyLog

    db_session.expire_all()
    logs_after_1 = (
        db_session.query(WisdomPolicyLog)
        .filter(WisdomPolicyLog.sub_skill_id == skill.id)
        .order_by(WisdomPolicyLog.created_at.asc())
        .all()
    )
    assert len(logs_after_1) == 1
    assert logs_after_1[0].followup_outcome is None
    assert logs_after_1[0].next_unprompted_new_family_pass is None

    # 验证 version CAS 并发竞争：携带过期版本 1 必须 409 拒绝
    with pytest.raises(HTTPException) as exc_info:
        wisdom_diagnosis.advance_diagnosis_on_check_submit(
            db_session, "local", session_id=chat.id, check_id="chk-stale", family_id="fam-stale",
            outcome="signature_error", matched_signature="drop_outer_factor",
            used_hint=False, used_answer=False, is_guess=False, expected_version=1,
        )
    assert exc_info.value.status_code == 409

    # 3. verify 阶段换新题族 fam-verify 再次命中同一错误签名 -> root_cause_lock -> micro_drill，并回填前一笔 policy_log
    chk2 = client.post(
        "/api/wisdom/micro-checks/issue",
        json={"session_id": chat.id, "subject_id": sub.id, "wisdom_node_id": node.id, "sub_skill_id": skill.id, "family_id": "fam-verify"},
    ).json()
    sub2 = client.post(
        f"/api/wisdom/micro-checks/{chk2['check_id']}/submit",
        json={"raw_answer": "ln(1+2x)", "idempotency_key": "diag-idem-2"},
    ).json()
    assert sub2["diagnosis_phase"] == "micro_drill"
    assert sub2["locked_root_cause"] == "drop_outer_factor"

    db_session.expire_all()
    logs_after_2 = (
        db_session.query(WisdomPolicyLog)
        .filter(WisdomPolicyLog.sub_skill_id == skill.id)
        .order_by(WisdomPolicyLog.created_at.asc())
        .all()
    )
    assert len(logs_after_2) == 2
    assert logs_after_2[0].followup_outcome == "signature_error"
    assert logs_after_2[0].next_unprompted_new_family_pass is False
    assert logs_after_2[1].followup_outcome is None

    # 4. micro_drill 阶段先申请提示再答对 -> 严禁推进结案，保持 micro_drill
    chk3 = client.post(
        "/api/wisdom/micro-checks/issue",
        json={"session_id": chat.id, "subject_id": sub.id, "wisdom_node_id": node.id, "sub_skill_id": skill.id, "family_id": "fam-drill-assisted"},
    ).json()
    client.post(f"/api/wisdom/micro-checks/{chk3['check_id']}/hint")
    sub3 = client.post(
        f"/api/wisdom/micro-checks/{chk3['check_id']}/submit",
        json={"raw_answer": "ln(1+2x)/x", "idempotency_key": "diag-idem-3", "used_hint": True},
    ).json()
    assert sub3["diagnosis_phase"] == "micro_drill"

    # 5. micro_drill 阶段未提示新题族独立通过 -> closure(passed_on_spot)
    chk4 = client.post(
        "/api/wisdom/micro-checks/issue",
        json={"session_id": chat.id, "subject_id": sub.id, "wisdom_node_id": node.id, "sub_skill_id": skill.id, "family_id": "fam-drill-clean"},
    ).json()
    sub4 = client.post(
        f"/api/wisdom/micro-checks/{chk4['check_id']}/submit",
        json={"raw_answer": "(1/x)*ln(2*x+1)", "idempotency_key": "diag-idem-4"},
    ).json()
    assert sub4["diagnosis_phase"] == "closure"
    assert client.get("/api/wisdom/diagnoses/active", params={"session_id": chat.id}).json() is None

    # 6. 反证重开：已结案状态下独立再错 -> 安全重开回 probe 并保留历史轨迹
    chk5 = client.post(
        "/api/wisdom/micro-checks/issue",
        json={"session_id": chat.id, "subject_id": sub.id, "wisdom_node_id": node.id, "sub_skill_id": skill.id, "family_id": "fam-reopen"},
    ).json()
    sub5 = client.post(
        f"/api/wisdom/micro-checks/{chk5['check_id']}/submit",
        json={"raw_answer": "ln(1+2x)", "idempotency_key": "diag-idem-5"},
    ).json()
    assert sub5["diagnosis_phase"] == "probe"
    reopened = client.get("/api/wisdom/diagnoses/active", params={"session_id": chat.id}).json()
    assert reopened is not None and reopened["phase"] == "probe"
    assert len(reopened["evidence_trail_json"]) >= 5

    # 7. 显式退出诊断 -> closure(skipped) + DIRECT_EXPLAIN
    exited = client.post(f"/api/wisdom/diagnoses/{reopened['id']}/exit")
    assert exited.status_code == 200, exited.text
    assert exited.json()["phase"] == "closure"
    assert exited.json()["closure_status"] == "skipped"
    assert exited.json()["next_action"] == "DIRECT_EXPLAIN"


def test_subskill_clustering_merge_revert_and_exam_guard_on_all_s1b_endpoints(client, db_session):
    """验证近似聚类合并 + 快照完整撤销回放，以及考试锁 409 拦住全部 7 个 S1-B 端点。"""
    sub = Subject(id="cl-sub", user_id="local", name="高等数学")
    db_session.add(sub)
    db_session.flush()
    chap = Chapter(id="cl-ch1", user_id="local", subject_id=sub.id, name="极限", order_index=1)
    node = WisdomNode(id="cl-n1", user_id="local", subject_id=sub.id, node_key="cl:1", title="变指数极限", spine_order=1)
    quiz = Quiz(id="cl-quiz", user_id="local", title="聚类测试卷", document_ids=[])
    chat = ChatSession(id="cl-sess", user_id="local", title="聚类会话", document_ids=[])
    db_session.add_all([chap, node, quiz, chat])
    db_session.flush()
    q1 = Question(id="cl-q1", user_id="local", quiz_id=quiz.id, ordinal=1, type="short_answer", stem="题1", answer="1")
    db_session.add(q1)
    db_session.flush()

    contract = _contract_1inf()
    sk_a = WisdomSubskill(
        id="cl-sk-a", user_id="local", subject_id=sub.id, operation="执行变换",
        canonical_key="cl:a", title="变指数幂对数恒等变形",
        object_desc="1^∞型变指数幂极限", condition_desc="x趋近0且底数趋近1", observable_output="对数恒等指数式",
        grading_contract_json=contract, status="candidate",
    )
    sk_b = WisdomSubskill(
        id="cl-sk-b", user_id="local", subject_id=sub.id, operation="执行变换",
        canonical_key="cl:b", title="变指数幂对数恒等变形法",
        object_desc="1^∞型变指数幂极限", condition_desc="x趋近0且底数趋近1", observable_output="对数恒等指数式",
        grading_contract_json=contract, status="candidate",
    )
    # 契约定义域不同的技能禁止自动合并
    diff_contract = {**contract, "domain": "real"}
    sk_c = WisdomSubskill(
        id="cl-sk-c", user_id="local", subject_id=sub.id, operation="执行变换",
        canonical_key="cl:c", title="变指数幂对数恒等变形(实域)",
        object_desc="1^∞型变指数幂极限", condition_desc="x趋近0且底数趋近1", observable_output="对数恒等指数式",
        grading_contract_json=diff_contract, status="candidate",
    )
    db_session.add_all([sk_a, sk_b, sk_c])
    db_session.flush()
    db_session.add_all([
        WisdomNodeSkill(node_id=node.id, sub_skill_id=sk_b.id, importance=0.8),
        WisdomQuestionSkill(question_id=q1.id, sub_skill_id=sk_b.id, node_id=node.id, attribution="direct"),
        LearnerMemory(
            id="cl-mem-1", user_id="local", subject_id=sub.id, wisdom_node_id=node.id, sub_skill_id=sk_b.id,
            memory_kind="failure_mode", title="易漏因子", summary="测试", tier="chapter", status="active",
        ),
    ])
    db_session.commit()

    # 1. 运行聚类批处理：sk_a 与 sk_b 自动合并，sk_c 因契约指纹不同进入 alias_candidates
    cl_res = client.post(f"/api/wisdom/subjects/{sub.id}/cluster-subskills")
    assert cl_res.status_code == 200, cl_res.text
    cl_data = cl_res.json()
    assert cl_data["auto_merged_count"] == 1
    assert cl_data["alias_candidate_count"] >= 1
    merge_item = cl_data["merges"][0]

    db_session.expire_all()
    src_after = db_session.get(WisdomSubskill, merge_item["source_skill_id"])
    tgt_after = db_session.get(WisdomSubskill, merge_item["target_skill_id"])
    assert src_after.status == "archived"
    assert tgt_after.status == "candidate"

    # 2. 撤销合并：完整还原源技能状态、节点/题目/记忆绑定；二次撤销返回 409
    rev_res = client.post(f"/api/wisdom/subskill-merges/{merge_item['id']}/revert")
    assert rev_res.status_code == 200, rev_res.text
    assert rev_res.json()["status"] == "reverted"
    db_session.expire_all()
    assert db_session.get(WisdomSubskill, merge_item["source_skill_id"]).status == "candidate"
    assert db_session.get(LearnerMemory, "cl-mem-1").sub_skill_id == sk_b.id
    assert client.post(f"/api/wisdom/subskill-merges/{merge_item['id']}/revert").status_code == 409

    # 3. 考试锁 409 EXAM_ACTIVE 拦住全部 7 个 S1-B 端点
    att = QuizAttempt(
        id="cl-exam-att", user_id="local", quiz_id=quiz.id,
        status="in_progress", activity_kind="summative", contract_version=1,
    )
    db_session.add(att)
    db_session.commit()

    for method, url, payload in (
        ("GET", f"/api/wisdom/links?subject_id={sub.id}", None),
        ("POST", f"/api/wisdom/subjects/{sub.id}/recompute-links", None),
        ("GET", f"/api/wisdom/diagnoses/active?session_id={chat.id}", None),
        ("POST", "/api/wisdom/diagnoses/start", {"session_id": chat.id, "subject_id": sub.id}),
        ("POST", "/api/wisdom/diagnoses/nonexistent/exit", None),
        ("POST", f"/api/wisdom/subjects/{sub.id}/cluster-subskills", None),
        ("POST", f"/api/wisdom/subskill-merges/{merge_item['id']}/revert", None),
    ):
        resp = client.get(url) if method == "GET" else client.post(url, json=payload)
        assert resp.status_code == 409, f"{method} {url} -> {resp.status_code}: {resp.text}"
        assert resp.json()["detail"]["code"] == "EXAM_ACTIVE"


def test_disjoint_document_pins_keep_retrieval_strictly_empty(client, db_session, document, monkeypatch):
    other = client.post("/api/documents/text", json={"title": "其他", "text": "无关资料"})
    assert other.status_code == 200, other.text

    calls = []

    def single(db, query, document_ids, **options):
        calls.append((query, document_ids, options))
        return []

    def batch(*args, **kwargs):
        pytest.fail("空资料范围不得使用批量检索")

    monkeypatch.setattr(wisdom_router, "retrieve", single)
    monkeypatch.setattr(wisdom_router, "retrieve_many", batch)
    question = "先给个提示"
    route = wisdom_router.route_wisdom(
        db_session, "local", question,
        explicit_doc_ids=[document["id"]], session_doc_ids=[other.json()["id"]],
    )

    assert route.scope_kind == "empty"
    assert route.degraded and "交集为空" in route.degraded_reply
    assert route.matched_document_ids == route.selected_node_ids == route.hits == []
    assert calls == [(question, [], {
        "user_id": "local", "strict_document_scope": True, "safe_chunks_only": True,
    })]


def test_hit_ranking_breaks_ties_and_caps_each_document():
    from app.models import Chunk
    from app.services.materials.retrieval import Hit
    from app.services.wisdom.wisdom_router_helpers import rank_hits

    hits = [
        Hit(Chunk(id=chunk_id, document_id=doc_id, ordinal=ordinal), doc_id)
        for chunk_id, doc_id, ordinal in [
            ("late", "a", 2), ("b", "a", 0), ("a", "a", 0), ("other", "b", 1),
        ]
    ]
    result = rank_hits([[hit] for hit in hits], {}, {}, has_target=False)

    assert [hit.chunk.id for hit in result] == ["a", "other", "b"]

"""v3.9 P1 regressions: bounded learner memory injection, natural self-report boundary, and P2 lab templates."""

from app.models import Course, LearnerProfile, Subject
from app.models.memory_models import LearnerMemory
from app.models.wisdom_models import WisdomNode, WisdomNodeSkill, WisdomSubskill
from app.services.agent.viz_templates import VizTemplateArgs, get_viz_template
from app.services.knowledge.profile import prompt_context
from app.services.wisdom.wisdom_router_helpers import build_learner_context
from app.services.wisdom.wisdom_spine import delete_wisdom_node, prune_empty_wisdom_nodes


def test_prompt_context_bounded_and_allows_natural_summary(db_session):
    uid = "local"
    db_session.merge(LearnerProfile(user_id=uid, goal="考研", level="高数二轮", preference="先思路", daily_minutes=45))
    subj = Subject(id="subj-math", user_id=uid, name="高等数学")
    db_session.add(subj)
    db_session.add(Course(id="c1", user_id=uid, subject_id=subj.id, title="微积分斜率专题"))
    db_session.add(
        LearnerMemory(
            id="mem-1",
            user_id=uid,
            tier="event",
            memory_kind="failure_mode",
            event_kind="practice",
            subject_id=subj.id,
            title="函数值与斜率混淆",
            summary="求切线斜率时误代入 f(x0) 而非 f'(x0)",
            error_tag="slope_value_vs_function",
            status="active",
        )
    )
    db_session.commit()

    ctx = prompt_context(db_session)
    assert "微积分斜率专题" in ctx
    assert "函数值与斜率混淆" in ctx
    assert "可以用自然语言概括其目标" in ctx
    json_line = ctx.strip().splitlines()[-1]
    assert len(json_line.encode("utf-8")) <= 960


def test_build_learner_context_projects_profile_and_courses_without_top_nodes(db_session):
    uid = "local"
    db_session.merge(LearnerProfile(user_id=uid, goal="期末", level="大一", preference="先思路", daily_minutes=30))
    subj = Subject(id="subj-phy", user_id=uid, name="大学物理")
    db_session.add(subj)
    db_session.add(Course(id="c-phy", user_id=uid, subject_id=subj.id, title="电磁学实验"))
    db_session.add(
        LearnerMemory(
            id="mem-phy",
            user_id=uid,
            tier="subject",
            memory_kind="failure_mode",
            event_kind="practice",
            subject_id=subj.id,
            title="矢量方向角正负混淆",
            summary="计算阻抗角时未区分感性与容性符号",
            error_tag="slope_sign",
            status="active",
        )
    )
    db_session.commit()

    active_memories = db_session.query(LearnerMemory).filter(
        LearnerMemory.user_id == uid,
        LearnerMemory.status == "active",
    )
    summary, prefs = build_learner_context(
        db_session,
        active_memories,
        top_nodes=[],
        action="DIRECT_EXPLAIN",
        resolved_subject_id=None,
        is_assessment_locked=False,
        safe_only=False,
        clock=lambda: None,
        urgent_active=lambda m, s: False,
    )
    pref_titles = {item["title"] for item in prefs}
    assert "学习档案" in pref_titles
    assert "在学课程" in pref_titles
    assert any(item["label"] == "矢量方向角正负混淆" and item["priority_queue"] == "repair" for item in summary)


def test_p2_cross_subject_lab_templates_registered(db_session):
    for cat in ("prob_dist_lab", "physics_vector_circuit"):
        out = get_viz_template(db_session, "local", VizTemplateArgs(category=cat)).data
        assert out["category"] == cat
        assert "<canvas" in out["reference_html"]
        assert "window.MindNookViz" in out["reference_html"]


def test_wisdom_prune_empty_and_delete_node(db_session):
    uid = "local"
    subj = Subject(id="subj-prune", user_id=uid, name="测试学科")
    db_session.add(subj)
    n_empty = WisdomNode(id="wn-empty", user_id=uid, subject_id=subj.id, node_key="k1", title="空占位节点", spine_order=1, status="active")
    n_kept = WisdomNode(id="wn-kept", user_id=uid, subject_id=subj.id, node_key="k2", title="有记忆节点", spine_order=2, status="active")
    sk = WisdomSubskill(id="sk-1", user_id=uid, subject_id=subj.id, operation="identify", canonical_key="s1", title="测试子技能")
    db_session.add_all([n_empty, n_kept, sk])
    db_session.flush()
    db_session.add(WisdomNodeSkill(node_id=n_empty.id, sub_skill_id=sk.id))
    db_session.add(
        LearnerMemory(
            id="mem-kept",
            user_id=uid,
            tier="event",
            memory_kind="failure_mode",
            event_kind="practice",
            subject_id=subj.id,
            wisdom_node_id=n_kept.id,
            title="真实错因",
            summary="保留该节点",
            status="active",
        )
    )
    db_session.commit()

    res = prune_empty_wisdom_nodes(db_session, uid, subj.id)
    assert res["deleted_count"] == 1
    assert res["remaining_count"] == 1
    assert db_session.get(WisdomNode, n_empty.id) is None
    assert db_session.get(WisdomNode, n_kept.id) is not None

    del_res = delete_wisdom_node(db_session, uid, n_kept.id)
    assert del_res["deleted"] is True
    assert db_session.get(WisdomNode, n_kept.id) is None


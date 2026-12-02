"""S1-B Wave 1 数据底座测试：增量模型、自环/NULL表达唯一索引、活跃诊断部分唯一索引、CAS 并发更新与严格 DTO。"""
from datetime import timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import inspect, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app import db as db_mod
from app.models import ChatSession, Subject, now
from app.models.wisdom_models import (
    WisdomDiagnosis,
    WisdomLink,
    WisdomNode,
    WisdomSubskill,
    WisdomSubskillMerge,
)
from app.schemas.wisdom_schemas import (
    WisdomClusterRunOut,
    WisdomDiagnosisExitOut,
    WisdomDiagnosisOut,
    WisdomDiagnosisStartIn,
    WisdomLinkOut,
    WisdomLinksRecomputeOut,
    WisdomSubskillMergeOut,
    WisdomSubskillMergeRevertOut,
)


def _seed_subject_nodes_and_skills(session, user_id: str = "local"):
    sub = Subject(id="s1b-sub", user_id=user_id, name="高等数学")
    session.add(sub)
    session.flush()
    n1 = WisdomNode(id="s1b-n1", user_id=user_id, subject_id=sub.id, node_key="chap:1", title="极限与连续", spine_order=1)
    n2 = WisdomNode(id="s1b-n2", user_id=user_id, subject_id=sub.id, node_key="chap:2", title="导数与洛必达", spine_order=2)
    sk1 = WisdomSubskill(
        id="s1b-sk1", user_id=user_id, subject_id=sub.id, operation="执行变换",
        canonical_key="op:1inf:log", title="对数恒等变形", status="seeded",
    )
    sk2 = WisdomSubskill(
        id="s1b-sk2", user_id=user_id, subject_id=sub.id, operation="执行变换",
        canonical_key="op:1inf:log_alias", title="变指数对数变形", status="candidate",
    )
    chat = ChatSession(id="s1b-sess", user_id=user_id, title="S1-B 诊断会话", document_ids=[])
    session.add_all([n1, n2, sk1, sk2, chat])
    session.flush()
    return sub, n1, n2, sk1, sk2, chat


def test_init_db_idempotent_on_fresh_and_existing_s1a_db(tmp_path, monkeypatch):
    """验证新库与已有 S1-A 旧库连续调用两次 init_db() 100% 幂等且建齐 S1-B 表和索引。"""
    db_path = tmp_path / "s1b_fresh.db"
    eng = db_mod.make_engine(f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setattr(db_mod, "engine", eng)
    monkeypatch.setattr(db_mod, "SessionLocal", sessionmaker(bind=eng, expire_on_commit=False))

    # 新库连续调用两次
    db_mod.init_db()
    db_mod.init_db()

    inspector = inspect(eng)
    tables = set(inspector.get_table_names())
    assert {"wisdom_links", "wisdom_diagnoses", "wisdom_subskill_merges"} <= tables

    with eng.connect() as conn:
        idx_names = {
            row[0]
            for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='index'"))
        }
    for expected_idx in (
        "ux_wisdom_links_unique",
        "ix_wisdom_links_user_from_status",
        "ix_wisdom_links_user_to_status",
        "ux_wisdom_diagnoses_active_session",
        "ix_wisdom_diagnoses_user_session_updated",
        "ix_wisdom_subskill_merges_user_subject_status",
    ):
        assert expected_idx in idx_names

    # 模拟仅含 S1-A 数据的旧库：写入 S1-A 节点后删掉 3 张 S1-B 表，再连续两次 init_db() 升级
    with db_mod.SessionLocal() as s:
        sub = Subject(id="legacy-s1a-sub", user_id="local", name="线性代数")
        s.add(sub)
        s.flush()
        s.add(WisdomNode(id="legacy-s1a-node", user_id="local", subject_id=sub.id, node_key="k1", title="行列式"))
        s.commit()

    with eng.begin() as conn:
        conn.execute(text("DROP TABLE wisdom_links"))
        conn.execute(text("DROP TABLE wisdom_diagnoses"))
        conn.execute(text("DROP TABLE wisdom_subskill_merges"))

    db_mod.init_db()
    db_mod.init_db()

    with db_mod.SessionLocal() as s:
        assert s.get(WisdomNode, "legacy-s1a-node") is not None
    with eng.connect() as conn:
        upgraded_tables = {
            row[0]
            for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))
        }
        upgraded_idx = {
            row[0]
            for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='index'"))
        }
    assert {"wisdom_links", "wisdom_diagnoses", "wisdom_subskill_merges"} <= upgraded_tables
    assert {"ux_wisdom_links_unique", "ux_wisdom_diagnoses_active_session"} <= upgraded_idx
    eng.dispose()


def test_wisdom_links_no_self_loop_and_coalesce_null_uniqueness(db_session):
    """验证 wisdom_links 禁自环、置信度边界，以及 sub_skill_id=NULL 时精确拦截重复边。"""
    sub, n1, n2, sk1, _, _ = _seed_subject_nodes_and_skills(db_session)
    db_session.commit()

    # 1. 禁止自环 from_node_id == to_node_id
    with pytest.raises(IntegrityError):
        db_session.add(
            WisdomLink(
                user_id="local", subject_id=sub.id,
                from_node_id=n1.id, to_node_id=n1.id,
                kind="prerequisite", confidence=0.8, status="active",
            )
        )
        db_session.flush()
    db_session.rollback()

    # 2. 置信度越界 (>1.0) 被 CHECK 拦截
    with pytest.raises(IntegrityError):
        db_session.add(
            WisdomLink(
                user_id="local", subject_id=sub.id,
                from_node_id=n1.id, to_node_id=n2.id,
                kind="shared_weakness", confidence=1.2, status="candidate",
            )
        )
        db_session.flush()
    db_session.rollback()

    # 3. sub_skill_id=None 插入首条边成功
    link1 = WisdomLink(
        user_id="local", subject_id=sub.id,
        from_node_id=n1.id, to_node_id=n2.id,
        kind="shared_weakness", sub_skill_id=None,
        confidence=0.943, sample_stats_json={"n1": 6, "e1": 5, "n0": 6, "e0": 1},
        status="active",
    )
    db_session.add(link1)
    db_session.commit()

    # 4. 重复插入 sub_skill_id=None 同向同类边，必须被 ux_wisdom_links_unique(COALESCE) 拦截！
    with pytest.raises(IntegrityError):
        db_session.add(
            WisdomLink(
                user_id="local", subject_id=sub.id,
                from_node_id=n1.id, to_node_id=n2.id,
                kind="shared_weakness", sub_skill_id=None,
                confidence=0.91, status="candidate",
            )
        )
        db_session.flush()
    db_session.rollback()

    # 5. 同对节点不同 sub_skill_id 或不同 kind 允许共存，但重复相同 sub_skill_id 仍被拦截
    link_with_skill = WisdomLink(
        user_id="local", subject_id=sub.id,
        from_node_id=n1.id, to_node_id=n2.id,
        kind="shared_weakness", sub_skill_id=sk1.id,
        confidence=0.88, status="candidate",
    )
    link_diff_kind = WisdomLink(
        user_id="local", subject_id=sub.id,
        from_node_id=n1.id, to_node_id=n2.id,
        kind="prerequisite", sub_skill_id=None,
        confidence=0.95, status="active",
    )
    db_session.add_all([link_with_skill, link_diff_kind])
    db_session.commit()

    with pytest.raises(IntegrityError):
        db_session.add(
            WisdomLink(
                user_id="local", subject_id=sub.id,
                from_node_id=n1.id, to_node_id=n2.id,
                kind="shared_weakness", sub_skill_id=sk1.id,
                confidence=0.5, status="candidate",
            )
        )
        db_session.flush()
    db_session.rollback()


def test_wisdom_diagnosis_active_session_uniqueness_and_cas_version(db_session):
    """验证每会话至多 1 条非 closure 活跃诊断、closure 后允许重开新轮，以及 version CAS 乐观锁。"""
    sub, n1, _, sk1, _, chat = _seed_subject_nodes_and_skills(db_session)
    db_session.commit()

    stamp = now()
    diag1 = WisdomDiagnosis(
        user_id="local", session_id=chat.id, subject_id=sub.id,
        node_id=n1.id, sub_skill_id=sk1.id, phase="probe", version=1,
        probe_count=0, drill_count=0,
        hypotheses_json=[{"code": "drop_outer_factor", "score": 0.6}],
        evidence_trail_json=[],
        started_at=stamp, expires_at=stamp + timedelta(minutes=30),
    )
    db_session.add(diag1)
    db_session.commit()

    # 同一会话插入第二条非 closure 活跃诊断 -> 被部分唯一索引 ux_wisdom_diagnoses_active_session 拦截
    with pytest.raises(IntegrityError):
        db_session.add(
            WisdomDiagnosis(
                user_id="local", session_id=chat.id, subject_id=sub.id,
                phase="verify", version=1,
            )
        )
        db_session.flush()
    db_session.rollback()

    # CAS 并发更新语义：两个竞争方均以 expected_version=1 推进状态
    expected_v = diag1.version
    win = db_session.execute(
        update(WisdomDiagnosis)
        .where(WisdomDiagnosis.id == diag1.id, WisdomDiagnosis.version == expected_v)
        .values(phase="verify", probe_count=1, version=WisdomDiagnosis.version + 1, updated_at=now())
    )
    assert win.rowcount == 1

    # 竞争方携带过期的 expected_version=1 尝试写入 -> rowcount == 0，不覆盖新状态
    stale = db_session.execute(
        update(WisdomDiagnosis)
        .where(WisdomDiagnosis.id == diag1.id, WisdomDiagnosis.version == expected_v)
        .values(phase="micro_drill", probe_count=2, version=WisdomDiagnosis.version + 1, updated_at=now())
    )
    assert stale.rowcount == 0
    db_session.commit()

    db_session.expire_all()
    reloaded = db_session.get(WisdomDiagnosis, diag1.id)
    assert reloaded.phase == "verify"
    assert reloaded.version == 2
    assert reloaded.probe_count == 1

    # 将 diag1 关闭为 closure 后，同一会话允许新建下一轮活跃诊断，且支持多条历史 closure 共存
    reloaded.phase = "closure"
    reloaded.closure_status = "passed_on_spot"
    reloaded.version += 1
    db_session.commit()

    diag2 = WisdomDiagnosis(
        user_id="local", session_id=chat.id, subject_id=sub.id,
        node_id=n1.id, sub_skill_id=sk1.id, phase="probe", version=1,
    )
    db_session.add(diag2)
    db_session.commit()

    diag2.phase = "closure"
    diag2.closure_status = "skipped"
    db_session.commit()

    diag3 = WisdomDiagnosis(
        user_id="local", session_id=chat.id, subject_id=sub.id,
        node_id=n1.id, sub_skill_id=sk1.id, phase="probe", version=1,
    )
    db_session.add(diag3)
    db_session.commit()
    assert diag3.phase == "probe"


def test_subskill_merge_constraints_and_s1b_strict_dtos(db_session):
    """验证子技能合并约束与全部 8 个 S1-B Pydantic v2 严格 DTO（extra='forbid'）。"""
    sub, n1, n2, sk1, sk2, chat = _seed_subject_nodes_and_skills(db_session)
    db_session.commit()

    # 禁止自合并
    with pytest.raises(IntegrityError):
        db_session.add(
            WisdomSubskillMerge(
                user_id="local", subject_id=sub.id,
                source_skill_id=sk1.id, target_skill_id=sk1.id,
                similarity=1.0, contract_fingerprint="fp:expr:x", method="auto_batch",
            )
        )
        db_session.flush()
    db_session.rollback()

    merge = WisdomSubskillMerge(
        user_id="local", subject_id=sub.id,
        source_skill_id=sk2.id, target_skill_id=sk1.id,
        similarity=0.86, contract_fingerprint="expr_equiv:positive:x",
        method="auto_batch",
        snapshot_json={"source_status": "candidate", "aliases": ["变指数对数变形"], "node_ids": [n1.id]},
        status="applied",
    )
    link = WisdomLink(
        user_id="local", subject_id=sub.id, from_node_id=n1.id, to_node_id=n2.id,
        kind="contrast", confidence=0.75, status="candidate",
    )
    diag = WisdomDiagnosis(
        user_id="local", session_id=chat.id, subject_id=sub.id,
        node_id=n1.id, sub_skill_id=sk1.id, phase="probe", version=1,
    )
    db_session.add_all([merge, link, diag])
    db_session.commit()

    link_out = WisdomLinkOut.model_validate(link)
    recomp_out = WisdomLinksRecomputeOut(subject_id=sub.id, evaluated_pairs=1, created_count=1, candidate_count=1, links=[link_out])
    start_in = WisdomDiagnosisStartIn(session_id=chat.id, subject_id=sub.id, node_id=n1.id, question="卡在哪")
    diag_out = WisdomDiagnosisOut.model_validate(diag)
    exit_out = WisdomDiagnosisExitOut(id=diag.id, session_id=chat.id, version=2, updated_at=now())
    merge_out = WisdomSubskillMergeOut.model_validate(merge)
    cluster_out = WisdomClusterRunOut(subject_id=sub.id, scanned_skills=2, auto_merged_count=1, merges=[merge_out])
    revert_out = WisdomSubskillMergeRevertOut(
        merge_id=merge.id, source_skill_id=sk2.id, target_skill_id=sk1.id,
        restored_node_links=1, restored_question_links=0, reverted_at=now(),
    )

    assert recomp_out.links[0].kind == "contrast"
    assert start_in.reopen_if_closed is False
    assert diag_out.phase == "probe" and exit_out.closure_status == "skipped"
    assert cluster_out.merges[0].similarity == pytest.approx(0.86)
    assert revert_out.status == "reverted"

    # 校验 extra='forbid' 拦截未声明字段
    with pytest.raises(ValidationError):
        WisdomDiagnosisStartIn(session_id=chat.id, unexpected_field="boom")  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        WisdomSubskillMergeRevertOut(
            merge_id=merge.id, source_skill_id=sk2.id, target_skill_id=sk1.id,
            reverted_at=now(), private_secret="forbidden",  # type: ignore[call-arg]
        )

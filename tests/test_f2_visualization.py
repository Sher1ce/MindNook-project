"""教域 F2：严格边界、真实 HTTP 投影、审核漂移和缓存快照隔离。"""

import copy
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app import db
from app.models import Course, CourseLesson, KnowledgePoint, LectureBlock, Subject
from app.schemas.visualization import BinomialVizV1
from app.services.teaching import teaching
from app.services.teaching import teaching_visualization as viz

SPEC = json.loads(viz.ASSET_PATH.read_text(encoding="utf-8"))["public_spec"]
CASES = json.loads(
    (Path(__file__).parent / "fixtures/f2_v1_cases.json").read_text(encoding="utf-8")
)
LECTURE = "## 组合的观察\n\n从若干位置分别作出两种选择，比较计数与带符号数值的不同含义。\n\n解释计数的适用条件，并讨论将离散模型用于连续变化时需要增加哪些假设。"


@pytest.fixture
def reviewed(db_session, monkeypatch):
    subject = Subject(user_id="local", name="F2 数学")
    db_session.add(subject)
    db_session.flush()
    course = Course(user_id="local", subject_id=subject.id, title="F2", total_lessons=1)
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(
        user_id="local", course_id=course.id, title="F2", order_index=1
    )
    db_session.add(lesson)
    db_session.flush()
    point = KnowledgePoint(user_id="local", subject_id=subject.id, name="二项式定理")
    db_session.add(point)
    db_session.flush()
    spec = {**copy.deepcopy(SPEC), "knowledge_point_id": point.id}
    metadata = {
        "depth": "standard",
        "style": "default",
        "analogy_hit_version": 1,
        "used_analogies": [],
        "visualizations": [spec],
        "checkpoints": [
            {
                "id": "cp1",
                "after_paragraph": 2,
                "prompt": "说明模型的条件",
                "hint": "观察选择对象",
                "expect": "PRIVATE_EXPECT",
            },
            {
                "id": "cp2",
                "after_paragraph": 3,
                "prompt": "讨论应用的限制",
                "hint": "比较对象",
                "expect": "PRIVATE_EXPECT2",
            },
        ],
    }
    question = {
        "id": "q1",
        "stem": "怎样判断一个连续模型能否用离散计数解释？请给出判断过程。",
        "type": "short_answer",
        "options": [],
        "difficulty": "medium",
        "answer": "PRIVATE_ANSWER",
        "reason": "PRIVATE_REASON",
        "pitfall": "PRIVATE_PITFALL",
        "meta": {"self_check": {"version": 1, "passed": True}},
        "_teaching": metadata,
    }
    block = LectureBlock(
        course_id=course.id,
        lesson_id=lesson.id,
        order_index=0,
        title="F2",
        content_md=LECTURE,
        teaching_md=LECTURE,
        questions=[question],
    )
    db_session.add(block)
    db_session.commit()
    asset = {
        "asset_key": "test-reviewed",
        "public_spec": copy.deepcopy(spec),
        "reviewed_by": "test-only",
        "reviewed_at": "2026-11-14",
        "bindings": [
            {
                "block_id": block.id,
                "user_id": "local",
                "subject_id": subject.id,
                "snapshot_sha256": viz.review_digest(block),
                "knowledge_point_ids": [point.id],
            }
        ],
    }
    monkeypatch.setattr(viz, "load_assets", lambda: [asset])
    return block, asset, point


@pytest.mark.parametrize("n,a,b", [(0, -3, 3), (12, 3, -3), (3, 0, 0), (1, 0.25, -1.5)])
def test_valid_boundaries(n, a, b):
    spec = {**SPEC, "params": {"n": n, "a": a, "b": b}}
    assert BinomialVizV1.model_validate(spec).params.n == n


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_shared_frontend_backend_contract(case):
    if case["valid"]:
        assert BinomialVizV1.model_validate(case["spec"])
    else:
        with pytest.raises(ValidationError):
            BinomialVizV1.model_validate(case["spec"])


@pytest.mark.parametrize(
    "key,value",
    [
        ("n", True),
        ("n", False),
        ("n", "3"),
        ("n", None),
        ("n", 3.0),
        ("n", -1),
        ("n", 13),
        ("a", True),
        ("a", "1"),
        ("a", None),
        ("a", float("nan")),
        ("a", float("inf")),
        ("b", False),
        ("b", "1"),
        ("b", None),
        ("b", float("-inf")),
        ("b", -3.01),
        ("a", 3.01),
    ],
)
def test_bad_params(key, value):
    spec = copy.deepcopy(SPEC)
    spec["params"][key] = value
    with pytest.raises(ValidationError):
        BinomialVizV1.model_validate(spec)


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": True},
        {"schema_version": 1.0},
        {"schema_version": "1"},
        {"schema_version": 2},
        {"kind": "derivative_tangent"},
        {"extra": 1},
        {"params": {"n": 3, "a": 1, "b": 1, "extra": 1}},
        {"id": "<bad>"},
        {"fallback_md": "<img src=x>"},
        {"knowledge_point_id": None},
        {"fallback_md": " "},
    ],
)
def test_closed_shell(change):
    with pytest.raises(ValidationError):
        BinomialVizV1.model_validate({**SPEC, **change})


def project(block, session):
    return viz.teaching_out(block, cached=True, db=session, authorized_block=block)


@pytest.mark.parametrize(
    "source,notices",
    [
        (None, 1),
        ({}, 1),
        ("bad", 1),
        ([SPEC] * 3, 1),
        ([SPEC, SPEC], 2),
        ([{**SPEC, "fallback_md": "界" * 3000}], 1),
    ],
)
def test_bad_source_isolated(reviewed, db_session, source, notices):
    block, _, _ = reviewed
    block.questions[0]["_teaching"]["visualizations"] = source
    out = project(block, db_session)
    assert out["lecture_md"] == LECTURE and out["questions"] and out["checkpoints"]
    assert out["visualizations"] == [] and len(out["visualization_notices"]) == notices
    assert "界" * 100 not in json.dumps(out, ensure_ascii=False)


def test_http_projection_and_stable_identity(client, reviewed, db_session):
    block, _, _ = reviewed
    initial = project(block, db_session)
    response = client.post(
        f"/api/learning/blocks/{block.id}/teach", json={"depth": "standard"}
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert (
        len(data["visualizations"]) == 1
        and data["teaching_ref"] == initial["teaching_ref"]
    )
    assert "PRIVATE_" not in response.text and "snapshot_sha256" not in response.text
    assert "_teaching" not in response.text


@pytest.mark.parametrize("private_key", ["answer", "expect", "anchors", "reason", "_teaching"])
def test_option_metadata_is_private_in_http_and_public_identity(
    client, reviewed, db_session, private_key
):
    block, _, _ = reviewed
    questions = copy.deepcopy(block.questions)
    questions[0]["_teaching"]["visualizations"] = []
    questions[0]["options"] = ["旧文本选项", {"key": "B", "label": "公开题面"}]
    block.questions = questions
    db_session.commit()
    initial = project(block, db_session)
    questions = copy.deepcopy(block.questions)
    questions[0]["options"][1][private_key] = {"answer": "PRIVATE_OPTION_SECRET"}
    # Even a public option key must not serve as a tunnel for nested metadata.
    questions[0]["options"][1]["content"] = {"expect": "PRIVATE_NESTED_SECRET"}
    block.questions = questions
    db_session.commit()
    response = client.post(
        f"/api/learning/blocks/{block.id}/teach", json={"depth": "standard"}
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["questions"][0]["options"] == initial["questions"][0]["options"]
    assert data["teaching_ref"] == initial["teaching_ref"]
    assert "PRIVATE_" not in response.text


def test_one_bad_item_preserves_other(reviewed, db_session):
    block, _, _ = reviewed
    block.questions[0]["_teaching"]["visualizations"].append(
        {**SPEC, "id": "bad", "params": None, "fallback_md": "PRIVATE_ANSWER"}
    )
    data = project(block, db_session)
    assert len(data["visualizations"]) == len(data["visualization_notices"]) == 1
    assert "PRIVATE_" not in json.dumps(data)


@pytest.mark.parametrize(
    "change",
    ["lecture", "answer", "expect", "anchors", "depth", "style", "spec", "revoke"],
)
def test_review_binding_rejects_drift(reviewed, db_session, change):
    block, asset, _ = reviewed
    if change == "lecture":
        block.teaching_md += "内容变化"
    elif change in {"answer", "anchors"}:
        block.questions[0][change] = "changed"
    elif change == "expect":
        block.questions[0]["_teaching"]["checkpoints"][0]["expect"] = "changed"
    elif change in {"depth", "style"}:
        block.questions[0]["_teaching"][change] = (
            "deep" if change == "depth" else "formal_first"
        )
    elif change == "spec":
        block.questions[0]["_teaching"]["visualizations"] = [
            {**SPEC, "params": {"n": 4, "a": 1, "b": 1}}
        ]
    else:
        asset["bindings"] = []
    data = project(block, db_session)
    assert data["visualizations"] == [] and data["visualization_notices"]


@pytest.mark.parametrize("invalid", ["owner", "subject", "mapping", "missing"])
def test_knowledge_association_is_not_claimed(reviewed, db_session, invalid):
    block, asset, point = reviewed
    if invalid == "owner":
        point.user_id = "other"
    elif invalid == "subject":
        point.subject_id = None
    elif invalid == "mapping":
        asset["bindings"][0]["knowledge_point_ids"] = []
    else:
        db_session.delete(point)
    db_session.flush()
    data = project(block, db_session)
    assert len(data["visualizations"]) == 1
    assert "knowledge_point_id" not in data["visualizations"][0]


def test_identity_canonical_and_public_only(reviewed, db_session):
    block, _, _ = reviewed
    assert viz.digest({"a": -0.0, "b": "x\r\ny"}) == viz.digest({"b": "x\ny", "a": 0})
    data = project(block, db_session)
    other = copy.deepcopy(dict(data))
    other.update(cached=False, version=22, created_at="tomorrow", answer="secret")
    assert viz.add_teaching_ref(other)["teaching_ref"] == data["teaching_ref"]
    other["questions"][0]["id"] = "new-public-id"
    assert viz.add_teaching_ref(other)["teaching_ref"] != data["teaching_ref"]
    with pytest.raises(ValueError):
        viz.digest({"n": float("nan")})


def test_cas_variants_preserve_whole_snapshot_a_b_a(reviewed, db_session):
    block, _, _ = reviewed
    original = copy.deepcopy(block.questions)
    a = project(block, db_session)["teaching_ref"]
    alternative = copy.deepcopy(original)
    alternative[0]["_teaching"].update(style="formal_first", visualizations=[])
    teaching._save_teaching_variant(
        db_session,
        block,
        "standard",
        "formal_first",
        "B",
        alternative,
        [],
        cache_hit=False,
    )
    variants = teaching.teaching_variants(block)
    assert (
        variants["standard:default"]["questions"][0]["_teaching"]["visualizations"]
        == original[0]["_teaching"]["visualizations"]
    )
    saved = teaching._save_teaching_variant(
        db_session, block, "standard", "default", LECTURE, original, [], cache_hit=True
    )
    assert (
        saved["questions"][0]["_teaching"]["visualizations"]
        == original[0]["_teaching"]["visualizations"]
    )
    assert project(block, db_session)["teaching_ref"] == a


def test_missing_legacy_degraded_and_automatic_exact_install(reviewed, db_session):
    block, _, _ = reviewed
    del block.questions[0]["_teaching"]["visualizations"]
    assert project(block, db_session)["visualizations"] == []
    assert project(block, db_session)["visualization_notices"] == []
    assert viz.reviewed_candidates(block, db_session, block)
    out = teaching.generate_block_teaching(db_session, block, None, depth="standard")
    assert out["visualizations"]
    degraded = teaching.degraded_teaching_out(
        block,
        depth="standard",
        difficulty="medium",
        lecture_md="safe excerpt",
        checkpoints=block.questions[0]["_teaching"]["checkpoints"],
    )
    assert degraded["visualizations"] == [] and degraded["visualization_notices"]


def test_budget_precedes_schema_and_association(reviewed, db_session, monkeypatch):
    block, _, _ = reviewed

    def fail(*args, **kwargs):
        raise AssertionError("schema must not parse oversized source")

    monkeypatch.setattr(BinomialVizV1, "model_validate", fail)
    block.questions[0]["_teaching"]["visualizations"] = [{"params": "界" * 4096}]
    assert project(block, db_session)["visualization_notices"]


@pytest.mark.parametrize("position", [-1, 0, True, "1", None, 999])
def test_invalid_position_removed_without_losing_attachment(reviewed, db_session, position):
    block, _, _ = reviewed
    block.questions[0]["_teaching"]["visualizations"][0]["after_paragraph"] = position
    assert "after_paragraph" not in project(block, db_session)["visualizations"][0]


@pytest.mark.parametrize("bindings", [None, 1, "broken", {}])
def test_corrupt_asset_bindings_preserve_http_lecture(
    client, reviewed, db_session, bindings
):
    block, asset, _ = reviewed
    asset["bindings"] = bindings
    # Candidate discovery runs before output filtering, including for old caches.
    questions = copy.deepcopy(block.questions)
    questions[0]["_teaching"].pop("visualizations")
    block.questions = questions
    db_session.commit()
    assert viz.reviewed_candidates(block, db_session, block) == []
    response = client.post(
        f"/api/learning/blocks/{block.id}/teach", json={"depth": "standard"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["lecture_md"] == LECTURE
    assert response.json()["visualizations"] == []
    # A previously cached attachment must become a generic notice on withdrawal.
    block.questions[0]["_teaching"]["visualizations"] = [SPEC]
    out = project(block, db_session)
    assert out["visualizations"] == [] and out["visualization_notices"]


@pytest.mark.parametrize("content", [b"\xff\xfe", b"{broken", b"[]", b"[" * 2000])
def test_corrupt_asset_file_is_unavailable(tmp_path, monkeypatch, content):
    asset_path = tmp_path / "asset.json"
    asset_path.write_bytes(content)
    monkeypatch.setattr(viz, "ASSET_PATH", asset_path)
    assert viz.load_assets() == []


def test_attachment_projection_does_not_write_facts(reviewed, db_session):
    from app.models import Base

    block, _, _ = reviewed
    db_session.flush()

    def snapshot():
        return {
            table.name: [
                tuple(map(str, row)) for row in db_session.execute(select(table)).all()
            ]
            for table in Base.metadata.sorted_tables
        }

    before = snapshot()
    for _ in range(3):
        assert project(block, db_session)["visualizations"]
    assert snapshot() == before


def test_no_first_question_no_attachment():
    block = SimpleNamespace(id="old", questions=[], teaching_md="old lecture")
    assert viz.teaching_out(block, cached=True)["visualizations"] == []


@pytest.mark.parametrize("same_style", [False, True])
def test_concurrent_cas_keeps_attachment_with_its_snapshot(
    reviewed, db_session, monkeypatch, same_style
):
    block, asset, _ = reviewed
    block_id = block.id
    original = copy.deepcopy(block.questions)
    # Two reviewed candidate snapshots generated concurrently; first saved wins for one key.
    block.teaching_md = ""
    block.questions = []
    db_session.commit()
    barrier = Barrier(2)
    assets = []
    tasks = []
    for i in range(2):
        style = "default" if same_style or i == 0 else "formal_first"
        questions = copy.deepcopy(original)
        questions[0]["id"] = f"q-candidate-{i}"
        questions[0]["_teaching"]["style"] = style
        spec = {**questions[0]["_teaching"]["visualizations"][0], "id": f"reviewed-{i}"}
        questions[0]["_teaching"]["visualizations"] = [spec]
        snapshot = SimpleNamespace(
            id=block_id, teaching_md=LECTURE, questions=questions
        )
        candidate_asset = copy.deepcopy(asset)
        candidate_asset["public_spec"] = spec
        candidate_asset["bindings"][0]["snapshot_sha256"] = viz.review_digest(snapshot)
        assets.append(candidate_asset)
        tasks.append((style, questions))
    monkeypatch.setattr(viz, "load_assets", lambda: assets)

    def save(task):
        style, questions = task
        with db.SessionLocal() as session:
            current = session.get(LectureBlock, block_id)
            barrier.wait(timeout=10)
            saved = teaching._save_teaching_variant(
                session,
                current,
                "standard",
                style,
                LECTURE,
                questions,
                [],
                cache_hit=False,
            )
            return viz.teaching_out(
                SimpleNamespace(
                    id=block_id,
                    teaching_md=saved["lecture_md"],
                    questions=saved["questions"],
                ),
                cached=False,
                db=session,
                authorized_block=current,
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(save, tasks))
    assert all(len(result["visualizations"]) == 1 for result in results)
    if same_style:
        assert results[0] == results[1]
    else:
        assert [result["visualizations"][0]["id"] for result in results] == [
            "reviewed-0",
            "reviewed-1",
        ]
    db_session.refresh(block)
    assert len(teaching.teaching_variants(block)) == (1 if same_style else 2)


def test_checkpoint_and_analogy_cache_repairs_recheck_binding(
    client, reviewed, db_session, monkeypatch
):
    block, _, _ = reviewed
    questions = copy.deepcopy(block.questions)
    questions[0]["_teaching"]["checkpoints"][0]["id"] = None
    questions[0]["_teaching"]["analogy_hit_version"] = 0
    block.questions = questions
    db_session.commit()
    monkeypatch.setattr(teaching.analogies, "teaching_analogies", lambda *_: [])
    response = client.post(
        f"/api/learning/blocks/{block.id}/teach", json={"depth": "standard"}
    )
    assert response.status_code == 200
    assert response.json()["visualizations"] == []
    assert response.json()["visualization_notices"]


@pytest.mark.parametrize("repair_checkpoint", [False, True])
def test_concurrent_cache_repairs_keep_first_complete_reviewed_snapshot(
    reviewed, db_session, monkeypatch, repair_checkpoint
):
    block, asset, _ = reviewed
    original = copy.deepcopy(block.questions)
    if repair_checkpoint:
        original[0]["_teaching"]["checkpoints"][0]["id"] = None
    block.questions = copy.deepcopy(original)
    db_session.commit()
    assets = []
    candidates = []
    for index in range(2):
        questions = copy.deepcopy(original)
        questions[0]["id"] = f"repaired-question-{index}"
        metadata = questions[0]["_teaching"]
        if repair_checkpoint:
            metadata["checkpoints"][0]["id"] = f"repaired-checkpoint-{index}"
        metadata["visualizations"][0]["id"] = f"repaired-viz-{index}"
        snapshot = SimpleNamespace(teaching_md=LECTURE, questions=questions)
        candidate_asset = copy.deepcopy(asset)
        candidate_asset["public_spec"] = metadata["visualizations"][0]
        candidate_asset["bindings"][0]["snapshot_sha256"] = viz.review_digest(snapshot)
        candidates.append(questions)
        assets.append(candidate_asset)
    monkeypatch.setattr(viz, "load_assets", lambda: assets)

    # Both requests read the old cache before either saves a repair. This models
    # an LLM rewrite completing after another request has already returned.
    with db.SessionLocal() as first, db.SessionLocal() as second:
        first_block = first.get(LectureBlock, block.id)
        second_block = second.get(LectureBlock, block.id)
        first_snapshot = teaching._save_teaching_variant(
            first, first_block, "standard", "default", LECTURE,
            candidates[0], [], cache_hit=True,
        )
        second_snapshot = teaching._save_teaching_variant(
            second, second_block, "standard", "default", LECTURE,
            candidates[1], [], cache_hit=True,
        )
        assert second_snapshot == first_snapshot
        output = viz.teaching_out(
            SimpleNamespace(id=block.id, teaching_md=LECTURE,
                            questions=second_snapshot["questions"]),
            cached=True, db=second, authorized_block=second_block,
        )
        assert output["visualizations"][0]["id"] == "repaired-viz-0"
        expected_checkpoint = "repaired-checkpoint-0" if repair_checkpoint else "cp1"
        assert output["checkpoints"][0]["id"] == expected_checkpoint
    db_session.refresh(block)
    assert block.questions[0]["id"] == first_snapshot["questions"][0]["id"]
    assert teaching.teaching_variants(block)["standard:default"] == first_snapshot

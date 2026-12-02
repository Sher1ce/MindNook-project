"""F2-A 隔离验收：真实快照 + 审核绑定 → teach HTTP 附件与 teaching_ref 稳定性。"""

import copy
import importlib.util
import json
from pathlib import Path

from app.models import Course, CourseLesson, KnowledgePoint, LectureBlock, Subject
from app.services.teaching import teaching
from app.services.teaching import teaching_visualization as viz


def _content():
    path = Path(__file__).parent / "artifacts/f2-a/production_content.py"
    module = importlib.util.module_from_spec(
        importlib.util.spec_from_file_location("f2a_content", path)
    )
    module.__spec__.loader.exec_module(module)
    return module


def _save_block(db_session, block, lecture_md, checkpoints, question):
    db_session.add(block)
    db_session.flush()
    questions = [copy.deepcopy(question)]
    questions[0]["_teaching"] = {
        "depth": "standard", "style": "default", "analogy_hit_version": 1,
        "used_analogies": [], "checkpoints": copy.deepcopy(checkpoints),
    }
    teaching._save_teaching_variant(
        db_session, block, "standard", "default", lecture_md.strip(), questions, [],
        cache_hit=False,
    )
    db_session.commit()
    db_session.refresh(block)
    return block


def test_reviewed_snapshot_publishes_and_isolates_blocks(client, db_session, monkeypatch):
    content = _content()
    subject = Subject(user_id="local", name="高等数学")
    db_session.add(subject)
    db_session.flush()
    course = Course(user_id="local", subject_id=subject.id,
                    title="高等数学核心内容精讲", total_lessons=2)
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, order_index=5,
                          title=content.LESSON_TITLE, content_md=content.LECTURE_MD.strip())
    other_lesson = CourseLesson(user_id="local", course_id=course.id, order_index=6,
                                title="其他课时", content_md="## 其他\n\n另一段正文。")
    db_session.add_all([lesson, other_lesson])
    db_session.commit()

    response = client.post("/api/knowledge-points",
                           json={**content.POINT, "subject_id": subject.id})
    assert response.status_code == 200, response.text
    point_id = response.json()["id"]
    other_point = KnowledgePoint(user_id="local", subject_id=subject.id, name="其他知识点")
    db_session.add(other_point)
    db_session.commit()
    other_point_state = (other_point.name, other_point.updated_at)

    blocks = client.post(f"/api/courses/{course.id}/lessons/{lesson.id}/blocks").json()
    assert [item["title"] for item in blocks] == ["二项式定理：从选择到展开"]
    block = db_session.get(LectureBlock, blocks[0]["id"])
    _save_block(db_session, block, content.LECTURE_MD,
                content.CHECKPOINTS, content.BLOCK_QUESTION)
    other = _save_block(
        db_session,
        LectureBlock(course_id=course.id, lesson_id=other_lesson.id, order_index=0,
                     title="其他课时", content_md="另一段正文。", questions=[]),
        "## 其他\n\n另一段正文。",
        [{"id": "other-cp1", "after_paragraph": 2, "prompt": "这段讲了什么？",
          "expect": "另一段正文。", "hint": "回看这一段。"}],
        {"id": "other-q1", "stem": "用自己的话复述这一段的要点。", "type": "short_answer",
         "options": [], "difficulty": "easy", "answer": "说出要点即可。",
         "reason": "要点完整。", "pitfall": "复述原文。",
         "meta": {"self_check": {"version": 1, "passed": True, "initial_match": False,
                                 "rewrite_attempted": False, "rewrite_match": None,
                                 "fallback_used": False}}},
    )
    digest = viz.review_digest(block)
    asset = json.loads(viz.ASSET_PATH.read_text(encoding="utf-8"))
    asset["public_spec"] = {**asset["public_spec"], "knowledge_point_id": point_id}
    asset["bindings"] = [{
        "block_id": block.id, "user_id": "local", "subject_id": subject.id,
        "snapshot_sha256": digest, "knowledge_point_ids": [point_id],
    }]
    monkeypatch.setattr(viz, "load_assets", lambda: [asset])

    first = client.post(f"/api/learning/blocks/{block.id}/teach",
                        json={"depth": "standard", "style": "default"})
    second = client.post(f"/api/learning/blocks/{block.id}/teach",
                         json={"depth": "standard", "style": "default"})
    assert first.status_code == second.status_code == 200
    first_payload, second_payload = first.json(), second.json()
    assert [item["id"] for item in first_payload["visualizations"]] == ["binomial-demo-01"]
    assert first_payload["visualizations"][0]["knowledge_point_id"] == point_id
    assert first_payload["teaching_ref"] == second_payload["teaching_ref"]
    assert [item["id"] for item in first_payload["checkpoints"]] == [
        "f2a-binomial-cp1", "f2a-binomial-cp2"]
    assert first_payload["lecture_md"].strip() == content.LECTURE_MD.strip()
    db_session.rollback()
    db_session.refresh(block)
    assert viz.review_digest(block) == digest

    other_payload = client.post(f"/api/learning/blocks/{other.id}/teach",
                                json={"depth": "standard", "style": "default"}).json()
    assert other_payload["visualizations"] == []
    assert other_payload["visualization_notices"] == []
    db_session.rollback()
    db_session.refresh(other_point)
    assert (other_point.name, other_point.updated_at) == other_point_state

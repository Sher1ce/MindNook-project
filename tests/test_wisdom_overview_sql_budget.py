import pytest
from sqlalchemy import event

from app.models import Question, Quiz, Subject
from app.models.wisdom_models import (
    WisdomNode,
    WisdomNodeSkill,
    WisdomQuestionSkill,
    WisdomSubskill,
)
from app.services.wisdom.wisdom_spine import get_wisdom_overview


@pytest.mark.parametrize("size", [1, 12])
def test_overview_sql_budget(db_session, size):
    db = db_session
    subject = Subject(name="Budget")
    quiz = Quiz(title="Budget")
    db.add_all([subject, quiz])
    db.flush()
    q = Question(
        quiz_id=quiz.id, stem="shared", ordinal=0, type="single_choice", answer="a"
    )
    db.add(q)
    db.flush()
    for i in range(size):
        node = WisdomNode(
            subject_id=subject.id, node_key=str(i), title=str(i), spine_order=i
        )
        db.add(node)
        for j in range(3):
            key = f"{i}-{j}"
            skill = WisdomSubskill(
                subject_id=subject.id, canonical_key=key, operation="apply", title=key
            )
            db.add(skill)
            db.flush()
            db.add(WisdomNodeSkill(node_id=node.id, sub_skill_id=skill.id))
            db.add(WisdomQuestionSkill(question_id=q.id, sub_skill_id=skill.id))
    db.flush()
    sid, uid = subject.id, subject.user_id
    db.expire_all()
    conn = db.connection()
    statements = []

    def count(conn, cursor, statement, *args):
        statements.append(statement)

    event.listen(conn, "before_cursor_execute", count)
    try:
        result = get_wisdom_overview(db, uid, subject_id=sid)
    finally:
        event.remove(conn, "before_cursor_execute", count)
    assert [n["title"] for n in result["nodes"]] == list(map(str, range(size)))
    for node in result["nodes"]:
        assert {s["title"] for s in node["subskills"]} == {
            f"{node['title']}-{j}" for j in range(3)
        }
    print(size, len(statements))
    assert len(statements) <= 15

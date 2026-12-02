import json
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select, text

from app.routers.teaching import quizzes as router_quizzes
from app.config import get_settings
from app.llm import LLMError
from app.models import AnswerCorrection, Chunk, Document, Question, Quiz, QuizAttempt, ReviewItem, Subject
from app.services.teaching import answer_key
from app.services.teaching.quiz import Grade
from app.services.materials.retrieval import Hit


STEM = "习题1.1 第1题 计算函数 f(x)=x^2 的导数"
QUOTE = "1. 计算函数 f(x)=x^2 的导数。\n解：f'(x)=2x。代入 x=1 得到导数为 2。"


@pytest.fixture
def problem(db_session):
    doc = Document(title="习题1.1答案", source_type="text", status="ready")
    db_session.add(doc)
    db_session.flush()
    chunk = Chunk(document_id=doc.id, ordinal=1, locator="p.2#1", text="习题1.1\n" + QUOTE)
    quiz = Quiz(title="计算题", document_ids=[doc.id])
    db_session.add_all([chunk, quiz])
    db_session.flush()
    question = Question(quiz_id=quiz.id, ordinal=1, type="short_answer", stem=STEM,
                        answer="旧的内置答案", source_document_id=doc.id, source_quote="原始题干")
    db_session.add(question)
    db_session.execute(text(
        "INSERT INTO chunk_fts(text, heading, locator, chunk_id, document_id) VALUES (:text, '', :locator, :id, :doc)"
    ), dict(text=chunk.text, locator=chunk.locator, id=chunk.id, doc=doc.id))
    db_session.commit()
    return SimpleNamespace(quiz=quiz, question=question, doc=doc, chunk=chunk)


def submit(client, problem, **kwargs):
    response = client.post(f"/api/quizzes/{problem.quiz.id}/submit", json={
        "answers": [{"question_id": problem.question.id, "answer": "2x"}], **kwargs,
    })
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def hit(monkeypatch, problem):
    monkeypatch.setattr(answer_key, "retrieve", lambda *args, **kwargs: [Hit(problem.chunk, problem.doc.title, 0.02)])
    return problem


@pytest.fixture
def grader(monkeypatch):
    references = []

    def grade(question, answer, reference=None):
        references.append(reference)
        return Grade(True, 1, "已对照参考答案判分")

    monkeypatch.setattr(router_quizzes, "grade_question", grade)
    return references


def test_official_reference_is_used_for_grading_and_snapshotted(client, db_session, hit, grader, monkeypatch):
    monkeypatch.setattr(answer_key, "generate_answer", lambda *args: pytest.fail("官方命中后不应自解"))
    data = submit(client, hit, answers=[{
        "question_id": hit.question.id, "answer": "2x", "used_hint": True,
        "used_answer": False, "duration_ms": 1234, "difficulty": "hard",
    }])
    result = data["results"][0]
    assert result["answer_source"] == "official"
    assert grader == [QUOTE] and result["reference_answer"] == QUOTE
    assert result["correct_answer"] == QUOTE
    citation = result["reference_citations"][0]
    assert citation == dict(index=1, document_id=hit.doc.id, document_title=hit.doc.title,
                            quote=QUOTE, locator="p.2#1")
    snapshots = db_session.get(QuizAttempt, data["attempt_id"]).results
    # Every public grading/reference field remains an exact immutable snapshot;
    # additional persisted assistance metadata supports evidence replay.
    assert len(snapshots) == len(data["results"])
    assert [{key: saved[key] for key in public} for saved, public in zip(snapshots, data["results"])] == data["results"]
    assert {key: snapshots[0][key] for key in (
        "used_hint", "used_answer", "duration_ms", "difficulty", "evidence_source",
    )} == {"used_hint": True, "used_answer": False, "duration_ms": 1234,
           "difficulty": "hard", "evidence_source": "quiz"}
    answers = client.get(f"/api/quizzes/{hit.quiz.id}/attempts/{data['attempt_id']}/answers").json()
    assert answers["results"] == data["results"] and answers["snapshot_available"]


def test_ai_fallback_independently_solves_before_grading(client, problem, grader, monkeypatch):
    monkeypatch.setattr(answer_key, "retrieve", lambda *args, **kwargs: [])
    calls = []

    def generate(llm, question, context):
        calls.append((question.stem, context))
        return dict(answer="2x", steps=["求导", "代入验算"], confidence="high", warnings=[])

    monkeypatch.setattr(answer_key, "generate_answer", generate)
    item = submit(client, problem)["results"][0]
    assert calls == [(STEM, [])] and grader == ["2x"]
    assert item["answer_source"] == "ai" and item["reference_citations"] == []
    assert item["reference_steps"] == ["求导", "代入验算"]
    assert "AI 推导答案，供参考" in item["explanation"]
    assert "未经官方答案核对" in item["reference_warnings"]


def test_ai_disabled_leaves_subjective_ungraded(client, db_session, problem, monkeypatch):
    monkeypatch.setattr(answer_key, "retrieve", lambda *args, **kwargs: [])
    monkeypatch.setattr(answer_key, "generate_answer", lambda *args: pytest.fail("AI 已关闭"))
    monkeypatch.setattr(router_quizzes, "grade_question", lambda *args: pytest.fail("无参考答案不得判分"))
    data = submit(client, problem, allow_ai=False)
    item = data["results"][0]
    assert item["answer_source"] == "none" and item["score"] is None
    assert item["grading_status"] == "pending" and "需人工" in item["explanation"]
    assert data["graded_count"] == 0 and data["pending_count"] == 1
    assert db_session.scalar(select(func.count()).select_from(ReviewItem)) == 0


def test_pending_questions_are_excluded_from_total_score(client, db_session, problem, monkeypatch):
    monkeypatch.setattr(answer_key, "retrieve", lambda *args, **kwargs: [])
    objective = Question(quiz_id=problem.quiz.id, ordinal=2, type="single_choice", stem="选择 A",
                         options=[], answer="A")
    db_session.add(objective)
    db_session.commit()
    data = client.post(f"/api/quizzes/{problem.quiz.id}/submit", json={"allow_ai": False, "answers": [
        {"question_id": objective.id, "answer": "A"},
    ]}).json()
    assert data["score"] == 100 and data["graded_count"] == data["pending_count"] == 1


def test_correction_reused_for_normalized_stem_across_quizzes(client, db_session, hit, grader, monkeypatch):
    original = submit(client, hit)
    path = f"/api/quizzes/{hit.quiz.id}/questions/{hit.question.id}/answer-correction"
    saved = client.post(path, json={"answer": "2x", "reason": "按幂函数公式求导"})
    assert saved.status_code == 200 and saved.json()["answer_source"] == "user"
    assert saved.json()["reference_warnings"] == ["已采用你的纠正"]
    second_quiz = Quiz(title="再练", document_ids=[])
    db_session.add(second_quiz)
    db_session.flush()
    second = Question(quiz_id=second_quiz.id, ordinal=1, type="short_answer",
                      stem=" 习题１.１ 第１题  计算函数 f(x)=x^2 的导数。\n", answer="旧答案", options=[])
    db_session.add(second)
    db_session.commit()
    monkeypatch.setattr(answer_key, "find_answer_key", lambda *args: pytest.fail("纠正应优先于检索"))
    result = client.post(f"/api/quizzes/{second_quiz.id}/submit", json={"allow_ai": False, "answers": [
        {"question_id": second.id, "answer": "2x"},
    ]}).json()["results"][0]
    assert result["answer_source"] == "user" and result["reference_answer"] == "2x"
    assert grader[-1] == "2x"
    old = client.get(f"/api/quizzes/{hit.quiz.id}/attempts/{original['attempt_id']}/answers").json()
    assert old["results"] == original["results"]
    assert client.post(path, json={"answer": "更新后的答案"}).status_code == 200
    rows = db_session.scalars(select(AnswerCorrection)).all()
    assert len(rows) == 1
    db_session.refresh(rows[0])
    assert rows[0].answer == "更新后的答案"


@pytest.mark.parametrize("answer", ["", "   ", "\n\t"])
def test_empty_correction_rejected(client, problem, answer):
    response = client.post(f"/api/quizzes/{problem.quiz.id}/questions/{problem.question.id}/answer-correction",
                           json={"answer": answer})
    assert response.status_code == 422


def test_low_lexical_relevance_is_rejected(db_session, hit):
    hit.chunk.text = "习题1.1\n1. 答案：材料力学中应力集中的定义与应用。"
    assert answer_key.find_answer_key(db_session, hit.question) is None


def test_threshold_is_configurable(db_session, hit, monkeypatch):
    hit.question.stem += " 并解释"
    assert answer_key.find_answer_key(db_session, hit.question)
    monkeypatch.setattr(get_settings(), "answer_key_threshold", 0.99)
    assert answer_key.find_answer_key(db_session, hit.question) is None


@pytest.mark.parametrize("text", [
    "习题1.1\n2. " + QUOTE[3:],
    "习题2.1\n" + QUOTE,
    "习题1.1\n1. （略）；\n2. " + QUOTE[3:],
])
def test_question_number_section_and_local_answer_must_match(db_session, hit, text):
    hit.chunk.text = text
    assert answer_key.find_answer_key(db_session, hit.question) is None


def test_exercise_material_without_answers_is_not_official(db_session, hit):
    hit.doc.title = "高数练习册"
    assert answer_key.find_answer_key(db_session, hit.question) is None


def test_explicit_document_scope_and_empty_scope_are_respected(db_session, hit):
    assert answer_key.find_answer_key(db_session, hit.question, []) is None
    assert answer_key.find_answer_key(db_session, hit.question, ["other"]) is None
    assert answer_key.find_answer_key(db_session, hit.question, [hit.doc.id])


@pytest.mark.parametrize("foreign", ["chunk", "doc", "question"])
def test_foreign_user_official_answers_are_rejected(db_session, hit, foreign):
    getattr(hit, foreign).user_id = "someone-else"
    db_session.flush()
    assert answer_key.find_answer_key(db_session, hit.question) is None


def test_foreign_correction_is_invisible(db_session, problem, monkeypatch):
    db_session.add(AnswerCorrection(user_id="someone-else", question_hash=answer_key.question_hash(STEM),
                                    question_text=STEM, answer="他人私密答案"))
    db_session.commit()
    monkeypatch.setattr(answer_key, "retrieve", lambda *args, **kwargs: [])
    result = answer_key.resolve_answer(db_session, problem.question, allow_ai=False)
    assert result["source"] == "none" and result["answer"] == ""


def test_attempt_and_correction_endpoints_enforce_ownership(client, db_session, hit, grader, monkeypatch):
    data = submit(client, hit)
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    base = f"/api/quizzes/{hit.quiz.id}"
    assert client.get(f"{base}/attempts/{data['attempt_id']}/answers").status_code == 404
    assert client.post(f"{base}/questions/{hit.question.id}/answer-correction", json={"answer": "private"}).status_code == 404


def test_attempt_and_question_must_belong_to_requested_quiz(client, db_session, hit, grader):
    data = submit(client, hit)
    second = Quiz(title="其他试卷", document_ids=[])
    db_session.add(second)
    db_session.commit()
    assert client.get(f"/api/quizzes/{second.id}/attempts/{data['attempt_id']}/answers").status_code == 404
    assert client.post(f"/api/quizzes/{second.id}/questions/{hit.question.id}/answer-correction",
                       json={"answer": "2x"}).status_code == 404


def test_legacy_attempt_does_not_invent_official_evidence(client, db_session, problem):
    old = QuizAttempt(quiz_id=problem.quiz.id, score=80)
    db_session.add(old)
    db_session.commit()
    data = client.get(f"/api/quizzes/{problem.quiz.id}/attempts/{old.id}/answers").json()
    assert not data["snapshot_available"] and len(data["results"]) == 1
    assert data["results"][0]["answer_source"] == "none"
    assert data["results"][0]["reference_citations"] == []


@pytest.mark.parametrize("failure", ["low", "unavailable", "malformed", "no_verification"])
def test_unreliable_ai_is_manual_review(db_session, problem, monkeypatch, failure):
    monkeypatch.setattr(answer_key, "retrieve", lambda *args, **kwargs: [])

    class Model:
        def chat(self, *args, **kwargs):
            if failure == "unavailable":
                raise LLMError("服务不可用")
            if failure == "malformed":
                return "{}"
            return json.dumps(dict(answer="2x", steps=["求导"], verification="" if failure == "no_verification" else "代入验算",
                                   confidence="low" if failure == "low" else "high", warnings=["条件有歧义"]))

    monkeypatch.setattr(answer_key, "get_llm", Model)
    result = answer_key.resolve_answer(db_session, problem.question)
    assert result["source"] == "none" and "需人工判分" in result["warnings"][-1]


def test_generation_requires_independent_derivation_and_self_check():
    class Model:
        def chat(self, messages, **kwargs):
            assert "自我验算" in messages[0]["content"]
            assert kwargs["json_mode"]
            payload = json.loads(messages[1]["content"])
            assert payload == dict(question=STEM, context=["微分知识"])
            assert "answer" not in payload
            return json.dumps(dict(answer="2x", steps=["幂函数求导"], verification="在 x=1 处独立验证",
                                   confidence="high", warnings=[]))

    result = answer_key.generate_answer(Model(), STEM, ["微分知识"])
    assert result["answer"] == "2x" and "自我验算" in result["steps"][-1]


def test_real_fts_retrieval_and_companion_subject_scope(client, db_session, problem):
    subject = Subject(name="高数")
    db_session.add(subject)
    db_session.flush()
    problem.doc.subject_id = subject.id
    worksheet = Document(title="练习册", subject_id=subject.id, source_type="text", status="ready")
    db_session.add(worksheet)
    db_session.commit()
    scope = answer_key.answer_document_scope(db_session, [worksheet.id])
    assert set(scope) == {worksheet.id, problem.doc.id}
    result = answer_key.find_answer_key(db_session, problem.question, scope)
    assert result["quote"] == QUOTE and result["similarity"] >= 0.55


def test_calculation_type_uses_reference_resolution(client, db_session, hit, grader):
    hit.question.type = "calculation"
    db_session.commit()
    result = submit(client, hit)["results"][0]
    assert result["answer_source"] == "official" and grader == [QUOTE]


def test_stem_hash_preserves_math_operators_and_normalizes_typography():
    assert answer_key.question_hash(" f(x) = x²。\n") == answer_key.question_hash("f(x)=x^2")
    assert answer_key.question_hash("x²") != answer_key.question_hash("x2")
    assert answer_key.question_hash("x+1") != answer_key.question_hash("x-1")
    assert answer_key.question_hash("A") != answer_key.question_hash("a")


def test_manual_mistake_preserves_user_confirmed_reference(client, db_session):
    response = client.post("/api/mistakes", json={"question_text": "求 x²-1 的零点", "correct_answer": "x=±1"})
    assert response.status_code == 200
    question = db_session.get(Question, response.json()["question"]["id"])
    result = answer_key.resolve_answer(db_session, question, allow_ai=False)
    assert result["source"] == "user" and result["answer"] == "x=±1"


def test_grader_receives_resolved_reference_without_original_unverified_answer(problem, monkeypatch):
    from app.services.teaching import quiz as quiz_service

    class Model:
        def chat(self, messages, **kwargs):
            payload = json.loads(messages[1]["content"])
            assert payload["reference"] == "2x"
            assert payload["source_quote"] is None
            assert "旧的内置答案" not in messages[1]["content"]
            return json.dumps(dict(verdict="对", feedback="正确"))

    monkeypatch.setattr(quiz_service, "get_llm", Model)
    assert quiz_service.grade_question(problem.question, "2x", "2x").correct


def test_old_snapshot_keeps_reference_and_marks_missing_provenance(client, db_session, problem):
    old = QuizAttempt(quiz_id=problem.quiz.id, score=50, results=[dict(
        question_id=problem.question.id, correct=False, your_answer="作答", my_answer="作答", score=50,
        correct_answer="历史参考答案", explanation="历史解析", source_quote="原题",
    )])
    db_session.add(old)
    db_session.commit()
    data = client.get(f"/api/quizzes/{problem.quiz.id}/attempts/{old.id}/answers").json()["results"][0]
    assert data["reference_answer"] == "历史参考答案"
    assert data["answer_source"] == "none" and data["reference_citations"] == []
    assert "历史记录" in data["reference_warnings"][0]

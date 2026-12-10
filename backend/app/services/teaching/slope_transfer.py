"""Bound calculus transfer cases; only a verified course question can carry evidence."""
from types import SimpleNamespace
from unicodedata import normalize as unicode_normalize

from fastapi import HTTPException
from sqlalchemy import func, or_, select

from ...models import Course, CourseLesson, Document, IdempotentRequest, Question, Quiz, QuizAttempt, ReviewItem, new_id
from ..knowledge.knowledge import points_for_question
from ..knowledge.knowledge_evidence import is_reported_guess, record_question_evidence
from ..platform import idempotency
from ..platform.auth_context import current_user_id
from ..review.review_metadata import located_source
from . import exam_guard
from .plan_execution import begin_write
from .quiz import grade_question, normalize

START_SCOPE = "slope_transfer_start"
ANSWER_SCOPE = "slope_transfer_attempt"
TRANSFER_POINTS = (-3, 3, -4, 4, -5, 5)
SIGNS = {"正": 1, "正数": 1, "零": 0, "0": 0, "负": -1, "负数": -1}
SIGN_OPTIONS = [{"key": "A", "text": "正"}, {"key": "B", "text": "零"}, {"key": "C", "text": "负"}]


def _text(value):
    return normalize(unicode_normalize("NFKC", value or "")).replace("−", "-").replace("$", "")


def _stem(kind, x):
    target = "切线斜率的符号是什么" if kind == "slope_sign" else "切线斜率是多少"
    return f"函数 $f(x)=x^2$ 在 $x={x}$ 处的{target}？"


def _course(db, course_id, uid):
    # Per account, the first owned calculus course is the pilot. No cross-course fallback.
    title = func.lower(func.trim(Course.title))
    pilot = db.scalar(select(Course).where(
        Course.user_id == uid, Course.status != "archived",
        or_(title.like("微积分%"), title.like("calculus%")),
    ).order_by(Course.created_at, Course.id).limit(1))
    if pilot is None or pilot.id != course_id:
        raise HTTPException(404, "未找到微积分试点课程")
    return pilot


def _course_bank(course):
    return select(Question).join(Quiz, Quiz.id == Question.quiz_id).join(
        CourseLesson, CourseLesson.quiz_id == Quiz.id,
    ).where(CourseLesson.course_id == course.id, CourseLesson.user_id == course.user_id,
            Quiz.user_id == course.user_id, Question.user_id == course.user_id, Question.type == "single_choice",
            or_(Quiz.activity_kind.is_(None), Quiz.activity_kind.in_({"formative", "practice"})))


def _option_value(kind, value):
    text = _text(value)
    if kind == "slope_sign":
        return SIGNS.get(text)
    digits = text[1:] if text.startswith(("+", "-")) else text
    return int(text) if len(text) <= 5 and digits.isascii() and digits.isdigit() else None


def _options(question, kind, x):
    projected, values, keys = [], [], []
    for option in question.options or []:
        if (not isinstance(option, dict) or not isinstance(option.get("key"), str)
                or not isinstance(option.get("text"), str)):
            return None
        key = normalize(option["key"])
        value = _option_value(kind, option["text"])
        if len(key) != 1 or not ("a" <= key <= "z") or value is None:
            return None
        projected.append({"key": option["key"], "text": option["text"]})
        values.append(value)
        keys.append(key)
    expected = (1 if x > 0 else -1) if kind == "slope_sign" else 2 * x
    if (len(keys) < 2 or len(set(keys)) != len(keys) or len(set(values)) != len(values)
            or expected not in values or keys[values.index(expected)] != normalize(question.answer or "")):
        return None
    return projected


def _grounding(db, question, course):
    quote = _text(question.source_quote)
    if _text(question.stem).rstrip("?") not in quote or not points_for_question(db, question):
        return None, None
    doc = db.get(Document, question.source_document_id) if question.source_document_id else None
    if (doc is None or doc.user_id != course.user_id or doc.status != "ready" or doc.doc_role == "answer"
            or doc.id not in (course.source_document_ids or [])):
        return None, None
    return located_source(db, question)


def _could_have_seen_answer(db, question):
    # The legacy review catalogue publishes its reference answer. Quiz attempts
    # only disclose the answer on an explicit reveal or under the legacy contract.
    if db.scalar(select(ReviewItem.id).where(
        ReviewItem.user_id == question.user_id, ReviewItem.question_id == question.id,
    )) is not None:
        return True
    exposed = db.scalars(select(QuizAttempt.results).where(
        QuizAttempt.quiz_id == question.quiz_id, QuizAttempt.user_id == question.user_id,
        QuizAttempt.status == "submitted", or_(QuizAttempt.contract_version == 0, QuizAttempt.revealed_at.is_not(None)),
    ))
    return any(isinstance(result, dict) and result.get("question_id") == question.id
               for rows in exposed for result in (rows or []))


def _snapshot(question, kind, x, options):
    return {"id": question.id, "kind": kind, "x": x, "stem": question.stem, "type": question.type,
            "options": options, "answer": question.answer, "source_quote": question.source_quote,
            "source_document_id": question.source_document_id}


def _select_case(db, course, kind):
    stems = {_text(_stem(kind, x)).rstrip("?"): x for x in TRANSFER_POINTS}
    practice = None
    for question in db.scalars(_course_bank(course).where(Question.stem.contains("切线斜率"))
                               .order_by(Question.id)).unique():
        x = stems.get(_text(question.stem).rstrip("?"))
        options = _options(question, kind, x) if x is not None else None
        if options is None:
            continue
        binding = _snapshot(question, kind, x, options)
        if _grounding(db, question, course)[0] is not None and not _could_have_seen_answer(db, question):
            return binding, True
        if practice is None:
            practice = binding
    if practice is not None:
        return practice, False
    x = -3 if kind == "slope_sign" else 3
    values = (x, 2 * x, x * x)
    options = SIGN_OPTIONS if kind == "slope_sign" else [
        {"key": key, "text": str(value)} for key, value in zip("ABC", values)
    ]
    return {"id": None, "kind": kind, "x": x, "stem": _stem(kind, x), "type": "single_choice",
            "options": options, "answer": "C" if kind == "slope_sign" else "B", "source_quote": None}, False


def _reserve(db):
    exam_guard.guard(db)
    db.commit()
    begin_write(db)
    exam_guard.guard_active(db)


def start(db, course_id, kind):
    _reserve(db)
    course = _course(db, course_id, current_user_id())
    binding, eligible = _select_case(db, course, kind)
    binding_hash = idempotency.fingerprint(binding)
    key = f"{course.id}:{kind}:{binding_hash}:{int(eligible)}"
    saved = idempotency.completed(db, START_SCOPE, key)
    if saved is not None:
        public = saved.response["public"]
    else:
        identifier = new_id()
        initial_x = 1 if binding["x"] < 0 else -1
        public = dict(transfer_token=identifier, kind=kind, evidence_eligible=eligible,
                      prediction={"stem": _stem(kind, initial_x),
                                  "options": SIGN_OPTIONS if kind == "slope_sign" else []},
                      board={"id": "calculus_tangent", "function": "square", "initial_x": initial_x},
                      question={"stem": binding["stem"], "options": binding["options"]})
        idempotency.save_completed(db, START_SCOPE, key, binding_hash,
                                   {"course_id": course.id, "binding": binding, "public": public},
                                   identifier=identifier)
    db.commit()
    return public


def _verify_question(db, course, binding):
    if binding["id"] is None:
        return None
    question = db.scalar(_course_bank(course).where(Question.id == binding["id"]).limit(1))
    kind, x = binding["kind"], binding["x"]
    if question is None or _snapshot(question, kind, x, _options(question, kind, x)) != binding:
        raise HTTPException(409, {"code": "SOURCE_CHANGED", "message": "迁移题已更新，请重新开测"})
    return question


def submit(db, course_id, body):
    _reserve(db)
    uid = current_user_id()
    course = _course(db, course_id, uid)
    challenge = db.get(IdempotentRequest, body.transfer_token)
    if (challenge is None or challenge.user_id != uid or challenge.scope != START_SCOPE
            or challenge.status != "completed" or challenge.response["course_id"] != course.id):
        raise HTTPException(404, "未找到迁移题")
    payload = body.model_dump(exclude={"transfer_token"})
    payload["answer"] = normalize(payload["answer"])
    if not payload["answer"]:
        raise HTTPException(422, "请填写迁移题答案")
    payload["self_reported_guess"] = is_reported_guess(body.self_reported_guess)
    binding = challenge.response["binding"]
    if not any(normalize(option["key"]) == payload["answer"] for option in binding["options"]):
        raise HTTPException(422, "请选择题面中的一个选项")
    case_key = f"{course.id}:{binding['kind']}:{binding['x']}"
    payload_hash = idempotency.fingerprint({"challenge": challenge.id, **payload})
    prior = idempotency.completed(db, ANSWER_SCOPE, case_key)
    if prior is not None:
        if prior.payload_hash != payload_hash:
            raise HTTPException(409, {"code": "TRANSFER_ALREADY_ANSWERED", "message": "这道迁移题已提交"})
        result = prior.response
    else:
        result = _grade(db, course, challenge, payload)
        idempotency.save_completed(db, ANSWER_SCOPE, case_key, payload_hash, result)
    db.commit()
    return result


def _grade(db, course, challenge, payload):
    binding = challenge.response["binding"]
    question = _verify_question(db, course, binding)
    grade = grade_question(question or SimpleNamespace(**binding, explanation=""), payload["answer"])
    source_id, locator = (None, None)
    recorded = False
    if question is not None and challenge.response["public"]["evidence_eligible"]:
        source_id, locator = _grounding(db, question, course)
        assisted = payload["used_hint"] or payload["used_answer"] or payload["self_reported_guess"]
        if source_id and not assisted and not _could_have_seen_answer(db, question):
            recorded = record_question_evidence(
                db, question, source="variant", correct=grade.correct,
                dedupe_key=f"slope-transfer:{course.id}:{binding['kind']}:{binding['x']}",
                detail={"origin_table": "idempotent_requests", "origin_id": challenge.id,
                        "question_summary": question.stem},
            )
    return dict(correct=grade.correct, evidence_recorded=recorded,
                source_document_id=source_id, source_locator=locator)

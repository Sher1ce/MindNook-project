"""Shared domain: positive schemas for each orchestrator role's input."""
import json
from copy import deepcopy

# Never forward an arbitrary payload, conversation, profile or model metadata.
SCALARS = {
    "count", "types", "type", "difficulty", "document_ids", "direction", "title",
    "goal", "lesson_count", "variant_instruction", "depth", "style", "language",
    "content_md", "lecture_md", "source_data", "source_text", "text", "locator",
    "document_id", "source_document_id", "source_quote", "stem", "answer",
    "explanation", "reason", "pitfall", "name", "summary", "id", "key", "front",
    "back", "tags", "prompt", "expect", "hint", "after_paragraph", "order_index",
    "verification", "confidence", "answer_basis", "evidence", "quote", "ref_no",
    "kp_analysis", "knowledge_point_ids", "learning_objectives", "objectives",
    "phase", "document_title", "retrieval_fallback", "block_id", "block_title",
    "course_goal", "lesson_title", "lesson_objectives", "lesson_content_md",
    "scope_instruction", "focus",
}
CONTAINERS = {
    "sources", "knowledge_points", "original_question", "questions", "items",
    "cards", "data", "result", "options", "checkpoints", "blocks", "lessons", "question",
    "source_data", "answer_basis", "evidence", "learning_objectives", "objectives",
}
QUESTION_FIELDS = {
    "id", "type", "stem", "options", "answer", "explanation", "reason", "pitfall",
    "difficulty", "source_document_id", "source_quote", "knowledge_point_ids",
    "kp_analysis", "answer_basis", "evidence", "front", "back", "tags", "prompt", "phase",
}
TOP_FIELDS = {"lecture_md", "checkpoints"}


def whitelist(value, allowed=None):
    allowed = SCALARS | CONTAINERS if allowed is None else allowed
    if isinstance(value, dict):
        return {key: whitelist(item) for key, item in value.items() if key in allowed}
    if isinstance(value, list):
        return [whitelist(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return None


def generation_messages(messages):
    """Only the initial system contract and JSON user data enter generation.

    The initial system contract is trusted application code. Dynamic rubric,
    history and student answers must be supplied as data, never concatenated to it.
    """
    result, context = [], {}
    for message in messages:
        if message.get("role") == "system" and not result:
            result.append({"role": "system", "content": str(message.get("content", ""))})
        elif message.get("role") == "user":
            try:
                payload = json.loads(message.get("content", ""))
            except (TypeError, ValueError):
                # A free-form conversation is not a safe generation context.
                continue
            if isinstance(payload, dict):
                safe = whitelist(payload)
                context.update(safe)
                result.append({"role": "user", "content": dumps(safe)})
    if not result:
        raise ValueError("orchestrator requires a system contract or JSON generation data")
    return result, context


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def reviewer_payload(value, context, rubric):
    """Answer is the reference answer, not any learner's submitted answer."""
    payload = {"candidate": whitelist(value), "evidence": {
        key: whitelist(context[key]) for key in (
            "sources", "content_md", "source_data", "source_text", "lecture_md",
            "knowledge_points", "original_question", "types", "difficulty", "count",
            "course_goal", "lesson_title", "lesson_objectives", "lesson_content_md", "focus",
        ) if key in context}}
    if isinstance(rubric, dict):
        # Rubric has its own narrow schema; it is never sent to the generator.
        payload["rubric"] = rubric_whitelist(rubric)
    return payload


def rubric_whitelist(value):
    if isinstance(value, dict):
        allowed = {"criteria", "anchors", "description", "name", "text", "score",
                   "min", "max", "weight", "level", "requirement", "category",
                   "answer", "evidence", "expected", "key", "value", "questions",
                   "qid", "sufficient", "partial", "insufficient", "correct",
                   "incorrect", "complete", "missing", "full", "half", "wrong",
                   "correct_reasoning", "conclusion_only", "misconception"}
        if "questions" in value and isinstance(value["questions"], dict):
            # Question IDs are opaque map keys; each value still uses this schema.
            result = {key: rubric_whitelist(item) for key, item in value.items()
                      if key in allowed and key != "questions"}
            result["questions"] = {str(key): rubric_whitelist(item)
                                   for key, item in value["questions"].items()}
            return result
        return {key: rubric_whitelist(item) for key, item in value.items() if key in allowed}
    if isinstance(value, list):
        return [rubric_whitelist(item) for item in value]
    return value if value is None or isinstance(value, (str, int, float, bool)) else None


def apply_patches(value, response, issues):
    """A model cannot replace whole questions or edit an unrequested field."""
    patches = response.get("patches") if isinstance(response, dict) else None
    if not isinstance(patches, list):
        raise ValueError("revision must contain patches")
    allowed = {(issue.question_index, field) for issue in issues for field in issue.fields}
    revised = deepcopy(value)
    questions = revised if isinstance(revised, list) else next((
        revised[key] for key in ("questions", "items", "cards")
        if isinstance(revised.get(key), list)), None)
    if questions is None and isinstance(revised.get("question") if isinstance(revised, dict) else None, dict):
        questions = [revised["question"]]
    seen = set()
    for patch in patches:
        if not isinstance(patch, dict) or set(patch) != {"question_index", "field", "value"}:
            raise ValueError("invalid revision patch")
        index, field = patch["question_index"], patch["field"]
        if not isinstance(field, str) or (index, field) not in allowed:
            raise ValueError("revision exceeds reviewer scope")
        if (index, field) in seen:
            raise ValueError("duplicate revision patch")
        seen.add((index, field))
        if index is None and isinstance(revised, dict) and field in TOP_FIELDS:
            revised[field] = deepcopy(patch["value"])
        elif (type(index) is int and questions is not None and 0 <= index < len(questions)
              and isinstance(questions[index], dict) and field in QUESTION_FIELDS):
            questions[index][field] = deepcopy(patch["value"])
        elif index is None and isinstance(revised, dict) and field in QUESTION_FIELDS:
            revised[field] = deepcopy(patch["value"])
        else:
            raise ValueError("invalid revision target")
    return revised

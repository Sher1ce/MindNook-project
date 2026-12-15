"""Server-owned policy for actions requiring user consent."""
from dataclasses import dataclass
from fastapi import HTTPException
from ..teaching import exam_mode


@dataclass(frozen=True)
class ActionPolicy:
    effect: str
    confirmation: bool
    reversible: bool
    verifier: str
    resource: str


POLICIES = {name: ActionPolicy("write", True, True, "sha256", "workspace")
            for name in ("workspace_write", "workspace_patch", "export_study_document")}


# Database writes can fan out to evidence, indexes and derived artifacts.
POLICIES.update({
    name: ActionPolicy("write", True, False, "database", resource)
    for name, resource in {
        "save_text_to_library": "document",
        "create_study_course": "course_draft",
        "update_course_outline": "course_outline",
        "upsert_lesson_content": "course_lesson",
        "create_english_study_plan": "word_goal",
        "pull_mistake_drill": "drill",
        "grade_and_record": "drill_grade",
        "save_note_or_card_draft": "draft",
        "remember_learner_memory": "memory",
    }.items()
})


def enforce(db, tool, restricted=False):
    if restricted or tool not in POLICIES:
        raise HTTPException(403, "Action forbidden")
    if exam_mode.active_for(db):
        raise HTTPException(409, "EXAM_ACTIVE")
    return POLICIES[tool]

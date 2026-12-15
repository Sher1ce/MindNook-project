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
            for name in ("workspace_write", "workspace_patch")}


def enforce(db, tool, restricted=False):
    if restricted or tool not in POLICIES:
        raise HTTPException(403, "Action forbidden")
    if exam_mode.active_for(db):
        raise HTTPException(409, "EXAM_ACTIVE")
    return POLICIES[tool]

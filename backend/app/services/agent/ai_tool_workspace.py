"""Workspace proposals only. The executor owns all agent mutations."""
from difflib import unified_diff
from fastapi import HTTPException
from pydantic import Field
from ...schemas.ai_assistant import StrictArgs
from .ai_contract import ToolError, CODE_FORBIDDEN
from .action_verify import version
from .workspace import MAX_FILE_BYTES


class Write(StrictArgs):
    path: str
    content: str
    expected_hash: str | None = None


class Patch(StrictArgs):
    path: str
    target: str = Field(min_length=1)
    replacement: str
    expected_hash: str


def require_confirmation(*args, **kwargs):
    raise ToolError(CODE_FORBIDDEN, "Use a chat session to preview and confirm workspace changes")


TOOL_DEFINITIONS = (
    ("workspace_write", "Propose creating a note or replacing it after confirmation. Read existing notes first.", Write, require_confirmation),
    ("workspace_patch", "Read first. Use the returned hash as expected_hash and replace one unique exact target after confirmation.", Patch, require_confirmation),
)


def render(tool, args, before):
    expected = args.get("expected_hash")
    if expected is not None and expected != version(before):
        raise HTTPException(409, "Version conflict")
    if tool == "workspace_patch":
        target = args["target"]
        if before is None or before.find(target) < 0 or before.find(target) != before.rfind(target):
            raise HTTPException(409, "Patch target must match exactly once")
        after = before.replace(target, args["replacement"], 1)
    else:
        after = args["content"]
    if len(after.encode()) > MAX_FILE_BYTES:
        raise HTTPException(413, "Note too large")
    if before == after:
        raise HTTPException(409, "No changes")
    return after


def preview(path, before, after):
    lines = unified_diff((before or "").splitlines(True), after.splitlines(True),
                         fromfile="a/" + path if before is not None else "/dev/null", tofile="b/" + path)
    diff = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines)
    return dict(path=path, diff=diff, expected_version=version(before), result_hash=version(after))

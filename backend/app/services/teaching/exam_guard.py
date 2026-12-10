"""教域：持久考试锁。仅 summative attempt 建锁，功能软关闭后仍可结束旧考试。"""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from . import exam_mode


def guard(db):
    exam_mode.reconcile_expired(db)
    guard_active(db)


def guard_active(db):
    """Check again inside a write reservation without committing it."""
    active = exam_mode.active_for(db)
    if active:
        raise HTTPException(409, {"code": "EXAM_ACTIVE", "attempt_id": active.id, "quiz_id": active.quiz_id})


def guard_output(db):
    """模型执行期间可能开考；输出前用独立连接复核，不复用旧读事务。"""
    with Session(db.get_bind()) as fresh:
        guard(fresh)


def guard_request(db, request):
    """辅助内容请求在检索/模型调用前拒绝；题面和随堂作答本身不建立锁。"""
    path = request.url.path
    protected = (
        path.startswith(("/api/chat/", "/api/research", "/api/ai/tools/", "/api/wisdom/"))
        or path == "/api/ai/assistant/ask"
        or (path.startswith("/api/courses/") and "/tutor" in path)
        or (path.startswith("/api/courses/") and path.endswith("/blocks"))
        or any(part in path for part in ("/visualization", "/attachments"))
        or path.startswith(("/api/review/items", "/api/mistakes", "/api/good-questions", "/api/variants/"))
        or (path.startswith("/api/quizzes/") and (path.endswith(("/variant", "/answer-correction"))))
        or (path.startswith("/api/knowledge-points/") and request.method == "GET")
        or path.startswith("/api/notes")
        or (path.startswith("/api/learning/blocks/") and not path.endswith(("/checkpoint/answer", "/submit")))
    )
    if protected:
        guard(db)

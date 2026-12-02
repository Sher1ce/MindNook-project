"""清理 E2E/验收产生的学习数据（保留用户真实资料与归纳师确认的知识点）。

删除：
- subject_assistants 中 persona 含「我是红岩」等验收文案（重置为默认空人设）
- lecture_blocks / block_attempts / learning_events 中的 practice/lecture 记录
- knowledge_drafts
保留：
- 归纳师确认生成的知识点（KnowledgePoint）与 source 说明
- 用户的资料/课程/知识点

用法：python scripts/tools/cleanup_learning_qa.py [--execute]
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def main() -> int:
    execute = "--execute" in sys.argv
    from sqlalchemy import delete, select
    from app.db import SessionLocal
    from app import models as m

    db = SessionLocal()
    try:
        assistants = db.scalars(select(m.SubjectAssistant)).all()
        blocks = db.scalars(select(m.LectureBlock)).all()
        attempts = db.scalars(select(m.BlockAttempt)).all()
        events = db.scalars(select(m.LearningEvent)).all()
        drafts = db.scalars(select(m.KnowledgeDraft)).all()
        print(("执行" if execute else "预演(未修改)") + "：")
        print(f"  助教人设 {len(assistants)} 条（重置 persona/contract）")
        print(f"  讲义块 {len(blocks)}、作答 {len(attempts)}、学习事件 {len(events)}、知识点草稿 {len(drafts)}")
        if execute:
            db.execute(delete(m.BlockAttempt))
            db.execute(delete(m.LearningEvent))
            db.execute(delete(m.LectureBlock))
            db.execute(delete(m.KnowledgeDraft))
            for a in assistants:
                a.persona = ""
                a.contract = ""
                a.style = {"detail": "detailed", "answer_policy": "no_direct",
                           "practice_mode": "interleaved"}
                a.version = 1
            db.commit()
            print("已清理")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

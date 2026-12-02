"""清理测试/演示数据，保留用户真实资料。

保留：
- 文档：高数练习册/习题答案、C++/软件工程导论学情档案、蓝山课程、知识包(pack)
- 知识点：属于 软件工程导论 / 结构化程序设计 的真实知识点
删除：
- 测试文档（论文对比、BERT/Attention 分析、学科归档、演示样例）
- 测验、题目、错题、复习项、卡片、会话与消息、写作提交、归档任务、生词
- 其它学科的知识点（高数演示数据）
用法：python scripts/tools/reset_test_data.py [--execute]
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

KEEP_SUBJECTS = {"软件工程导论", "结构化程序设计"}
DELETE_DOC_TITLE_PREFIXES = ("2 篇论文对比", "[1810.04805]", "[1706.03762]",
                             "高等数学 学科归档", "高等数学_导数与微分")
KEEP_DOC_SOURCE_TYPES = {"pack"}


def main() -> int:
    execute = "--execute" in sys.argv
    from sqlalchemy import delete, select
    from app.db import SessionLocal
    from app import models as m

    db = SessionLocal()
    report = {}
    try:
        docs = db.scalars(select(m.Document)).all()
        doomed_docs = [d for d in docs
                       if d.source_type not in KEEP_DOC_SOURCE_TYPES
                       and any(d.title.startswith(prefix) for prefix in DELETE_DOC_TITLE_PREFIXES)]
        report["documents"] = [(d.title, d.source_type) for d in doomed_docs]

        subjects = {s.id: s.name for s in db.scalars(select(m.Subject)).all()}
        kps = db.scalars(select(m.KnowledgePoint)).all()
        doomed_kps = [k for k in kps if subjects.get(k.subject_id) not in KEEP_SUBJECTS]
        report["knowledge_points"] = len(doomed_kps)

        for name, model in (
            ("quizzes", getattr(m, "Quiz", None)),
            ("questions", getattr(m, "Question", None)),
            ("mistakes", getattr(m, "Mistake", None)),
            ("review_items", getattr(m, "ReviewItem", None)),
            ("cards", getattr(m, "Card", None)),
            ("chat_sessions", getattr(m, "ChatSession", None)),
            ("chat_messages", getattr(m, "ChatMessage", None)),
            ("writing_tasks", getattr(m, "WritingTask", None)),
            ("writing_submissions", getattr(m, "WritingSubmission", None)),
            ("archive_jobs", getattr(m, "ArchiveJob", None)),
            ("user_words", getattr(m, "UserWord", None)),
            ("paper_analyses", getattr(m, "PaperAnalysis", None)),
            ("paper_comparisons", getattr(m, "PaperComparison", None)),
            ("good_questions", getattr(m, "GoodQuestion", None)),
            ("courses", getattr(m, "Course", None)),
            ("course_lessons", getattr(m, "CourseLesson", None)),
        ):
            if model is None:
                continue
            count = len(db.scalars(select(model)).all())
            report[name] = count
            if execute:
                db.execute(delete(model))
        if execute:
            for doc in doomed_docs:
                db.delete(doc)
            for kp in doomed_kps:
                db.delete(kp)
            db.commit()
    finally:
        db.close()

    print(("已执行" if execute else "预演（未修改）") + "：")
    for key, value in report.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

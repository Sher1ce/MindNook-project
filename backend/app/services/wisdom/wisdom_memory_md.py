"""将数据库中的有效学习记忆镜像到本地工作区。"""
import logging
from threading import Lock

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models.memory_models import LearnerMemory
from ..agent import workspace

logger = logging.getLogger(__name__)
_SYNC_LOCK = Lock()
_PATH = "记忆档案/长期学习记忆.md"


def sync_memory_markdown(db: Session, user_id: str) -> str | None:
    """在事务提交后同步；数据库是权威来源，镜像失败不影响原事务。"""
    try:
        with _SYNC_LOCK, Session(db.get_bind()) as snapshot:
            sections: dict[str, list[str]] = {"core": [], "subject": [], "recent": []}
            memories = snapshot.scalars(select(LearnerMemory).where(
                LearnerMemory.user_id == user_id, LearnerMemory.status == "active",
            ).order_by(LearnerMemory.updated_at.desc(), LearnerMemory.id))
            for memory in memories:
                section = memory.tier if memory.tier in {"core", "subject"} else "recent"
                title = " ".join(memory.title.split()) or "未命名"
                summary = " ".join(memory.summary.split())
                sections[section].append(f"- **{title}**：{summary}")
            blocks = ["# 长期学习记忆"]
            for key, heading in (("core", "全局学习偏好与习惯"), ("subject", "各学科薄弱点与重点"), ("recent", "近期学习记录")):
                blocks.append(f"## {heading}\n\n" + ("\n".join(sections[key]) or "暂无记录"))
            workspace.write_file(_PATH, "\n\n".join(blocks) + "\n", user_id=user_id)
    except Exception:
        logger.info("长期学习记忆 Markdown 同步失败", exc_info=True)
        return None
    return _PATH

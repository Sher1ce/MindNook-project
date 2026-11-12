"""讲义配题的难度自适应：按学情决定难度、题量与提示强度。

取数口径（只读，不写库）：
- 学科知识点的 ``understanding_status`` 分布：``未接触``/``初步理解`` 视为薄弱点；
- 学科近 7 天 ``KnowledgeEvidence`` 的练习正确率：样本足够且无薄弱点才升到 hard；
- 学科缺失、证据不足或学情读取异常时一律安全降级为 medium，绝不阻断讲解生成。

规则顺序固定：有薄弱点先保基础（easy）→ 无薄弱点且近 7 天正确率 ≥80%（hard）→ 其余 medium。
"""
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select

from ..config import get_settings
from ..models import Course, KnowledgeEvidence, KnowledgePoint, now

DIFFICULTIES = ("easy", "medium", "hard")
WEAK_STATUSES = ("没接触过", "见过", "能跟做", "未接触", "初步理解")
RECENT_DAYS = 7
HIGH_ACCURACY = 0.8
# 一两次作答还不足以代表“近期正确率”，样本不足时按 medium 处理。
MIN_EVIDENCE = 3

QUESTION_COUNTS = {"easy": 1, "medium": 2, "hard": 2}
HINT_LEVELS = {"easy": "high", "medium": "normal", "hard": "low"}
LABELS = {"easy": "基础", "medium": "中等", "hard": "变式/综合"}

_ALIASES = {
    "easy": "easy", "基础": "easy", "简单": "easy",
    "medium": "medium", "中等": "medium", "普通": "medium",
    "hard": "hard", "困难": "hard", "进阶": "hard",
}

DIFFICULTY_RULES = {
    "easy": (
        "出 1 道基础题：只考本块原文最直接的定义、事实或一步判断；题干短、选项差异明显；"
        "pitfall 写成可直接照做的起步提示（提示多），但不得出现答案。"
    ),
    "medium": (
        "出 2 道常规题：1 道客观题 + 1 道同考点变式或 short_answer；题干与选项难度适中，"
        "pitfall 指出常见误区，不泄露答案。"
    ),
    "hard": (
        "出 2 道变式/综合题，其中至少 1 道 short_answer：题干可更长，设置需要两步推理的情境，"
        "选项更接近且干扰项针对常见误解；pitfall 指出最可能的思路断点，不泄露答案。"
    ),
}


@dataclass(frozen=True)
class DifficultyPlan:
    """一次配题的难度方案；对模型是约束，对前端是展示数据。"""

    difficulty: str = "medium"
    question_count: int = 2
    hint_level: str = "normal"
    reason: str = "暂无足够学情证据，按默认难度出题。"
    weak_points: int = 0
    evidence_count: int = 0
    accuracy: float | None = None

    @property
    def label(self) -> str:
        return LABELS.get(self.difficulty, "中等")

    def prompt_section(self) -> str:
        """注入系统提示的难度契约：明确“按 <难度> 出题，禁止超纲”。"""
        lines = [
            "[本次难度方案（系统按学情确定，模型不得自行更改）]",
            f"难度：{self.difficulty}（{self.label}）",
            f"题量：{self.question_count} 道",
            f"提示强度：{self.hint_level}",
            f"依据：{self.reason}",
            DIFFICULTY_RULES.get(self.difficulty, DIFFICULTY_RULES["medium"]),
            f"硬性要求：按 {self.difficulty} 出题，禁止超纲；只考本块原文，不引入本块以外的知识。"
            f"每道题必须带 difficulty=\"{self.difficulty}\" 与 pitfall 字段。",
        ]
        return "\n".join(lines)


MEDIUM_PLAN = DifficultyPlan()


def normalize_difficulty(value) -> str | None:
    text = str(value or "").strip().casefold()
    return _ALIASES.get(text)


def _plan(difficulty: str, *, reason: str, weak_points: int = 0,
          evidence_count: int = 0, accuracy: float | None = None) -> DifficultyPlan:
    difficulty = normalize_difficulty(difficulty) or "medium"
    return DifficultyPlan(
        difficulty=difficulty, question_count=QUESTION_COUNTS[difficulty],
        hint_level=HINT_LEVELS[difficulty], reason=reason,
        weak_points=max(0, int(weak_points or 0)), evidence_count=max(0, int(evidence_count or 0)),
        accuracy=accuracy,
    )


def plan_from_state(*, weak_points: int = 0, evidence_count: int = 0,
                    accuracy: float | None = None) -> DifficultyPlan:
    """三条规则的唯一入口，便于单独测试；不依赖数据库。"""
    weak_points = max(0, int(weak_points or 0))
    evidence_count = max(0, int(evidence_count or 0))
    accuracy_text = f"{accuracy:.0%}" if accuracy is not None else "未知"
    if weak_points:
        return _plan(
            "easy",
            reason=f"该学科有 {weak_points} 个没接触过/见过/能跟做的知识点，先夯实基础。",
            weak_points=weak_points, evidence_count=evidence_count, accuracy=accuracy,
        )
    if (evidence_count >= MIN_EVIDENCE and accuracy is not None
            and accuracy >= HIGH_ACCURACY):
        return _plan(
            "hard",
            reason=(f"近 {RECENT_DAYS} 天 {evidence_count} 次练习正确率 "
                    f"{accuracy_text}，且没有没接触过/见过/能跟做的知识点。"),
            evidence_count=evidence_count, accuracy=accuracy,
        )
    if evidence_count == 0:
        reason = "该学科暂无近期练习证据，按默认难度出题。"
    elif evidence_count < MIN_EVIDENCE:
        reason = f"该学科近期只有 {evidence_count} 次练习证据，样本不足，按默认难度出题。"
    else:
        reason = (f"近 {RECENT_DAYS} 天 {evidence_count} 次练习正确率 "
                  f"{accuracy_text}，未达到 80%，按默认难度出题。")
    return _plan(
        "medium", reason=reason, evidence_count=evidence_count, accuracy=accuracy,
    )


def subject_state(db, subject_id: str | None, user_id: str | None = None) -> dict:
    """读取单个学科的知识点分布与近 7 天证据；只读，不写库。"""
    if not subject_id:
        return {}
    user_id = user_id or get_settings().default_user_id
    points = list(db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.subject_id == subject_id,
        KnowledgePoint.user_id == user_id,
    )))
    weak_points = sum(
        1 for point in points if point.understanding_status in WEAK_STATUSES
    )
    if not points:
        return {"weak_points": weak_points, "evidence_count": 0, "accuracy": None,
                "status_counts": {}}
    cutoff = now() - timedelta(days=RECENT_DAYS)
    verdicts = list(db.scalars(select(KnowledgeEvidence.correct).join(
        KnowledgePoint, KnowledgePoint.id == KnowledgeEvidence.knowledge_point_id,
    ).where(
        KnowledgePoint.subject_id == subject_id,
        KnowledgePoint.user_id == user_id,
        KnowledgeEvidence.user_id == user_id,
        KnowledgeEvidence.created_at >= cutoff,
        KnowledgeEvidence.correct.is_not(None),
    )))
    evidence_count = len(verdicts)
    accuracy = (sum(1 for verdict in verdicts if verdict) / evidence_count
                if evidence_count else None)
    status_counts: dict[str, int] = {}
    for point in points:
        status = point.understanding_status or "没接触过"
        status_counts[status] = status_counts.get(status, 0) + 1
    return {"weak_points": weak_points, "evidence_count": evidence_count,
            "accuracy": accuracy, "status_counts": status_counts}


def plan_for_subject(db, subject_id: str | None, user_id: str | None = None) -> DifficultyPlan:
    """学科级建议难度；任何读取异常都安全降级为 medium。"""
    if not subject_id:
        return _plan("medium", reason="课程没有关联学科，按默认难度出题。")
    try:
        state = subject_state(db, subject_id, user_id)
    except Exception:  # pragma: no cover - 兜底：学情不可用时不能阻断讲解
        return _plan("medium", reason="学情数据读取失败，已安全降级为中等难度。")
    return plan_from_state(
        weak_points=state.get("weak_points", 0),
        evidence_count=state.get("evidence_count", 0),
        accuracy=state.get("accuracy"),
    )


def plan_for_course(db, course) -> DifficultyPlan:
    if course is None:
        return _plan("medium", reason="未找到所属课程，按默认难度出题。")
    return plan_for_subject(db, course.subject_id, course.user_id)


def plan_for_block(db, block) -> DifficultyPlan:
    """讲义块 → 所属课程 → 学科；找不到课程时回退 medium。"""
    course = db.get(Course, block.course_id) if block is not None else None
    return plan_for_course(db, course)


def depth_from_state(state: dict) -> str:
    """混合学情按最薄弱状态选讲解深度，无学情时使用 standard。"""
    counts = state.get("status_counts") or {}
    if any(counts.get(status, 0) > 0 for status in ("没接触过", "见过", "未接触", "初步理解")):
        return "deep"
    if counts.get("能跟做", 0) > 0 or counts.get("掌握中", 0) > 0:
        return "standard"
    if any(counts.get(status, 0) > 0 for status in ("能独立做", "熟练稳定", "能讲明白", "基本掌握", "熟练掌握")):
        return "concise"
    return "standard"


def depth_for_block(db, block) -> str:
    """复用学科取数和用户边界，学情读取失败时保持默认深度。"""
    try:
        course = db.get(Course, block.course_id) if block is not None else None
        if course is None:
            return "standard"
        return depth_from_state(subject_state(db, course.subject_id, course.user_id))
    except Exception:  # 与难度方案一致，学情不可用不阻断讲解
        return "standard"

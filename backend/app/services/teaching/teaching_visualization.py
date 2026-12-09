"""教域：讲解公开投影、附件审核绑定与规范化摘要。无探索写入。"""
import hashlib
import json
import logging
import math
import re
from collections import Counter

from fastapi.responses import JSONResponse

from ...config import BUNDLE_DIR
from ...models import Course, KnowledgePoint, Subject
from ...schemas.visualization import BinomialVizV1
from .adaptive import normalize_difficulty

logger = logging.getLogger(__name__)
ASSET_PATH = BUNDLE_DIR / "backend" / "app" / "assets/teaching/binomial_v1.json"
UNAVAILABLE = "交互暂不可用，以下为文字说明"
SAFE_TEXT = "本附件暂不可用，请继续阅读讲解并完成原有检查点。"
VIZ_SCENE_RULE = (
    "对于注意力矩阵/Transformer Q·K·V（kind='matrix-attention'）、状态机/协议/算法步进（kind='stepper-flow'）"
    "或带参数滑块的函数曲线（kind='function-plot'），优先输出唯一一个 ```viz-scene JSON 围栏，"
    "由宿主原生动画引擎渲染并融入当前主题。共用 kind/title，字段："
    "matrix-attention 用 tokens、q/k/v（数值矩阵）、dk；"
    "stepper-flow 用 nodes[{id,label}]、steps[{title,description,activeNodes,edge:{from,to,label}}]；"
    "function-plot 用 curves[{label,expr}]、xRange/yRange、params[{name,label,min,max,step,default}]。"
)
INTERACTIVE_ANIMATION_RULE = (
    f"{VIZ_SCENE_RULE}"
    "如需自由度更高的物理/几何画板，可输出唯一一个 ```interactive-html 围栏（CSS 与内联 JS 全自包含，"
    "检测宿主 window.MindNookViz 的 theme、getPalette()、onThemeChange(cb)、reportHeight() 是否存在后再使用。"
    "主题和配色可回退到 CSS 变量 var(--canvas)/var(--surface)/var(--ground)/var(--text)/var(--accent)/var(--line)）。"
    "画板背景必须透明或使用 var(--ground)/var(--surface) 与页面主题融为一体，严禁在浅色主题硬编码黑底（如 #000/#111/#0f172a）或深色主题硬编码刺眼白底。"
    "禁止外部 CDN、带 src 的 <script>、<link> 标签与网络请求；不要输出裸 ```javascript 或第二个交互围栏。"
)


def canonical(value):
    """一个服务端算法：对象排序，数组保序，CRLF/-0/整数值归一。"""
    if isinstance(value, str):
        return value.replace("\r\n", "\n")
    if isinstance(value, dict):
        return {key: canonical(item) for key, item in sorted(value.items())}
    if isinstance(value, list):
        return [canonical(item) for item in value]
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("non-finite snapshot number")
        return int(value) if value.is_integer() else value
    return value


def digest(value):
    encoded = json.dumps(canonical(value), ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def teaching_metadata(block) -> dict:
    """唯一读取约定：首个字典题目的元数据。"""
    for question in getattr(block, "questions", None) or []:
        if isinstance(question, dict):
            metadata = question.get("_teaching")
            return metadata if isinstance(metadata, dict) else {}
    return {}


def question_out(question: dict, default_difficulty: str | None = None) -> dict:
    difficulty = (normalize_difficulty(question.get("difficulty"))
                  or normalize_difficulty(default_difficulty) or "medium")
    # Cached option objects may carry private grading metadata too. Preserve
    # legacy text/label forms, but never pass arbitrary nested objects through.
    raw_options = question.get("options")
    options = []
    for item in raw_options if isinstance(raw_options, list) else []:
        if isinstance(item, str):
            options.append(item)
        elif isinstance(item, dict):
            options.append({key: value for key, value in item.items()
                            if key in ("key", "text", "label", "content", "value")
                            and isinstance(value, str)})
    return {
        "id": str(question.get("id") or ""), "stem": str(question.get("stem") or ""),
        "type": str(question.get("type") or "short_answer"),
        "options": options, "difficulty": difficulty,
    }


def checkpoint_out(checkpoint: dict) -> dict:
    return {key: checkpoint[key] for key in ("id", "after_paragraph", "prompt", "hint")}


def review_digest(block):
    """私有审核摘要；判分内容漂移必撤下，不返回给客户端。"""
    metadata = teaching_metadata(block)
    return digest({
        "lecture_md": block.teaching_md or "",
        "depth": metadata.get("depth", "standard"), "style": metadata.get("style", "default"),
        "questions": [{key: value for key, value in item.items() if key != "_teaching"}
                      for item in block.questions or [] if isinstance(item, dict)],
        "checkpoints": metadata.get("checkpoints", []),
    })


def load_assets():
    # Read on each teach output so withdrawing a review takes effect on cache hits too.
    try:
        asset = json.loads(ASSET_PATH.read_text(encoding="utf-8"))
        return [asset] if isinstance(asset, dict) else []
    except (OSError, ValueError, UnicodeError, RecursionError):
        return []


def authorized_context(db, block):
    """归属只从路由已授权块的数据库关系提取，不从附件或请求字段取。"""
    if db is None or not getattr(block, "course_id", None):
        return None
    course = db.get(Course, block.course_id)
    subject = db.get(Subject, course.subject_id) if course and course.subject_id else None
    if not subject or subject.user_id != course.user_id:
        return None
    return {"block_id": block.id, "user_id": course.user_id, "subject_id": subject.id}


def matching_binding(asset, context, snapshot_hash):
    if context is None or not isinstance(asset, dict):
        return None
    bindings = asset.get("bindings", [])
    if not isinstance(bindings, list):
        return None
    return next((binding for binding in bindings
                 if isinstance(binding, dict)
                 and all(binding.get(key) == value for key, value in context.items())
                 and binding.get("snapshot_sha256") == snapshot_hash), None)


def reviewed_candidates(block, db, authorized_block):
    """只对精确审核快照安装附件；不按标题/关键词制造题组。"""
    context = authorized_context(db, authorized_block)
    if context is None:
        return []
    try:
        snapshot_hash = review_digest(block)
    except (ValueError, TypeError, OverflowError, RecursionError, UnicodeError):
        return []
    return [asset["public_spec"] for asset in load_assets()
            if matching_binding(asset, context, snapshot_hash) and "public_spec" in asset]


def project_visualizations(block, *, db=None, authorized_block=None):
    metadata = teaching_metadata(block)
    # 1. Trust only authorized DB context + the exact request snapshot.
    context = authorized_context(db, authorized_block or block)
    if "visualizations" not in metadata:
        return {"visualizations": [], "visualization_notices": []}
    source = metadata["visualizations"]
    notice = {"code": "unavailable", "fallback_md": SAFE_TEXT}
    # 2. Structural and byte budgets precede semantic parsing.
    if not isinstance(source, list) or len(source) > 2:
        return {"visualizations": [], "visualization_notices": [notice]}
    counts = Counter(item.get("id") for item in source
                     if isinstance(item, dict) and isinstance(item.get("id"), str))
    specs, notices = [], []
    assets = load_assets()
    for item in source:
        try:
            size = len(json.dumps(item, ensure_ascii=False, allow_nan=False).encode("utf-8"))
            if size > 8192 or not isinstance(item, dict):
                raise ValueError("attachment budget")
            clean = dict(item)
            position = clean.get("after_paragraph")
            paragraphs = [part for part in re.split(r"\n\s*\n", block.teaching_md or "") if part.strip()]
            if "after_paragraph" in clean and (
                type(position) is not int or not 1 <= position <= len(paragraphs)
            ):
                clean.pop("after_paragraph")
                logger.info("visualization_position_removed block_id=%s", block.id)
            # 3. Closed shell and kind/version/params.
            spec = BinomialVizV1.model_validate(clean).model_dump(exclude_none=True)
            snapshot_hash = review_digest(block)
            bindings = [(asset, matching_binding(asset, context, snapshot_hash)) for asset in assets]
            # 4. Explicit block mapping plus user/subject ownership; omit unverifiable association.
            point_id = spec.get("knowledge_point_id")
            point = db.get(KnowledgePoint, point_id) if db is not None and point_id else None
            mapped = any(binding and point_id in binding.get("knowledge_point_ids", [])
                         for _, binding in bindings)
            if point_id and not (context and point and mapped
                                 and point.user_id == context["user_id"]
                                 and point.subject_id == context["subject_id"]):
                spec.pop("knowledge_point_id")
            # 5. Bind the entire reviewed spec (before optional association removal) to private snapshot.
            if not any(binding and digest(asset.get("public_spec")) == digest(clean)
                       and asset.get("reviewed_by") and asset.get("reviewed_at")
                       for asset, binding in bindings):
                raise ValueError("unreviewed attachment")
            # 6. Every occurrence of a duplicate ID is unavailable.
            if counts[spec["id"]] > 1:
                raise ValueError("duplicate attachment")
            specs.append(spec)
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError, UnicodeError):
            notices.append(dict(notice))
    # 7. No raw input or private review metadata crosses the boundary.
    return {"visualizations": specs, "visualization_notices": notices}


def add_teaching_ref(content):
    content["teaching_ref"] = digest({key: content[key] for key in (
        "block_id", "depth", "style", "lecture_md", "questions", "checkpoints",
        "visualizations", "visualization_notices",
    )})
    return content


class _TeachingResponse(dict, JSONResponse):
    def __init__(self, content: dict):
        from ...schemas import BlockTeachOut

        content.setdefault("visualizations", [])
        content.setdefault("visualization_notices", [])
        add_teaching_ref(content)
        validated = BlockTeachOut.model_validate(content).model_dump(mode="json", exclude_none=True)
        validated["used_analogies"] = [
            {**item, **({"matched_by": original["matched_by"]} if "matched_by" in original else {})}
            for item, original in zip(validated["used_analogies"], content["used_analogies"])]
        dict.__init__(self, validated)
        JSONResponse.__init__(self, validated)


def _lesson_grounding(db, block) -> tuple[str, str | None]:
    from ...models import CourseLesson
    from .courses import grounding_notice_for

    target = block
    if db is not None and getattr(target, "lesson_id", None):
        lesson = db.get(CourseLesson, target.lesson_id)
        if lesson is not None:
            mode = getattr(lesson, "grounding_mode", None) or "grounded"
            return mode, grounding_notice_for(mode)
    return "grounded", None


def teaching_out(block, *, cached: bool, difficulty: str = "medium", db=None, authorized_block=None):
    plan_difficulty = normalize_difficulty(difficulty) or "medium"
    metadata = teaching_metadata(block)
    g_mode, g_notice = _lesson_grounding(db, authorized_block or block)
    return _TeachingResponse({
        "block_id": block.id, "lecture_md": block.teaching_md or "",
        "questions": [question_out(item, plan_difficulty) for item in block.questions or []
                      if isinstance(item, dict)],
        "difficulty": plan_difficulty, "cached": cached,
        "depth": metadata.get("depth", "standard"), "style": metadata.get("style", "default"),
        "checkpoints": [checkpoint_out(item) for item in metadata.get("checkpoints", [])],
        "used_analogies": metadata.get("used_analogies", []), "degraded": False,
        "grounding_mode": g_mode, "grounding_notice": g_notice,
        **project_visualizations(block, db=db, authorized_block=authorized_block),
    })

"""校验讲解输出，归一化练习和检查点，匹配讲解中的原文和类比。"""
import json
import logging
import re
import unicodedata
import uuid

from .adaptive import MEDIUM_PLAN, DifficultyPlan, normalize_difficulty
from ..platform.coverage import CHINESE_STOP_WORDS, ENGLISH_STOP_WORDS, query_terms

# 延续原教学服务的日志类别。
logger = logging.getLogger(f"{__package__}.teaching")

MIN_LECTURE_CHARS = 80
MAX_QUESTIONS = 2
REASON_LIMIT = 40
PITFALL_LIMIT = 40
DEGRADED_EXCERPT_LIMIT = 1200
OPEN_QUESTION_REASON = "开放题：用自己的话解释核心概念，并给出本节之外的新例子。"


def _clip(value, limit: int) -> str:
    text = str(value or "").strip().replace("\n", " ")
    return text[:limit]


def is_open_question(question: dict) -> bool:
    """自检降级出的保险开放题：无固定答案，只保留为待自评/人工反馈。"""
    if not isinstance(question, dict):
        return False
    check = (question.get("meta") or {}).get("self_check") or {}
    return bool(check.get("fallback_used")) and not str(question.get("answer") or "").strip()


def _code_paragraph_flags(paragraphs: list[str]) -> list[bool]:
    """保留空行段号，跨段跟踪围栏；开闭围栏所在段也不可挂载检查点。"""
    fence = ""
    flags = []
    for part in paragraphs:
        contains_code = bool(fence)
        for line in part.splitlines():
            match = re.fullmatch(r" {0,3}(`{3,}|~{3,})(.*)", line)
            if not match:
                continue
            marker, tail = match.groups()
            if fence:
                if marker[0] == fence[0] and len(marker) >= len(fence) and not tail.strip():
                    fence = ""
            elif marker[0] != "`" or "`" not in tail:
                fence = marker
                contains_code = True
        flags.append(contains_code)
    return flags


def normalize_checkpoints(raw, lecture: str, *, preserve_ids: bool = False) -> list[dict]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", lecture) if part.strip()]
    code_flags = _code_paragraph_flags(paragraphs)
    non_code_indices = [index for index, is_code in enumerate(code_flags, 1) if not is_code]
    if not non_code_indices:
        raise ValueError("checkpoint 段落越界：没有非代码段落")
    if raw is None:
        # 旧缓存及旧模型输出缺少检查点，直接从讲义段落补齐，不改写正文。
        selected = [(index, paragraphs[index - 1]) for index in non_code_indices
                    if not paragraphs[index - 1].startswith("#")]
        selected = selected or [(index, paragraphs[index - 1]) for index in non_code_indices]
        first, last = selected[0], selected[-1]
        return [{
            "id": str(uuid.uuid4()), "after_paragraph": index,
            "prompt": f"你先想想，第 {index} 段的{focus}是什么？请用自己的话说明依据。",
            "expect": part, "hint": "回看这一段，找出关键判断及其依据。",
        } for (index, part), focus in ((first, "关键概念"), (last, "应用思路"))]
    if not isinstance(raw, list) or not 2 <= len(raw) <= 3:
        raise ValueError("需要 2-3 个 checkpoint")
    checkpoints = []
    checkpoint_ids = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("checkpoint 必须为对象")
        index = item.get("after_paragraph")
        if type(index) is not int or not 1 <= index <= len(paragraphs):
            raise ValueError("checkpoint 段落越界")
        if code_flags[index - 1]:
            # 优先顺延到代码后的正文；末尾代码没有后续正文时回退。
            index = next((candidate for candidate in non_code_indices if candidate > index),
                         non_code_indices[-1])
        fields = {key: item.get(key) for key in ("prompt", "expect", "hint")}
        if any(not isinstance(value, str) or not value.strip() for value in fields.values()):
            raise ValueError("checkpoint 缺少提问、参考要点或提示")
        # 模型输出不能指定 ID；缓存校验则沿用已有合法 ID，保持已发题面和作答记录有效。
        checkpoint_id = item.get("id") if preserve_ids else None
        if (not isinstance(checkpoint_id, str) or not checkpoint_id.strip() or checkpoint_id in checkpoint_ids):
            checkpoint_id = str(uuid.uuid4())
        checkpoint_ids.add(checkpoint_id)
        checkpoints.append({"id": checkpoint_id, "after_paragraph": index,
                            **{key: value.strip() for key, value in fields.items()}})
    return sorted(checkpoints, key=lambda item: item["after_paragraph"])


TRUE_VALUES = {"true", "t", "1", "yes", "y", "对", "正确", "对的", "√", "是"}
FALSE_VALUES = {"false", "f", "0", "no", "n", "错", "错误", "不对", "×", "否"}

OPTION_LABEL = re.compile(r"^\s*([A-Za-z])[.、．:：)）]\s*(.+)$")
OPTION_PREFIX = re.compile(r"^\s*([A-Za-z])[.、．:：)）]\s*")


def normalize_options(raw) -> list[dict]:
    """兼容 [{key,text}]、["A. 选项"]、["选项"] 三种模型写法，统一成 key/text。"""
    entries = raw if isinstance(raw, list) else []
    options: list[dict] = []
    for index, entry in enumerate(entries):
        key, text = chr(65 + index), ""
        if isinstance(entry, str):
            text = entry.strip()
            match = OPTION_LABEL.match(text)
            if match:
                key, text = match.group(1).upper(), match.group(2).strip()
        elif isinstance(entry, dict):
            raw_key = str(entry.get("key") or entry.get("label") or "").strip()
            text = str(entry.get("text") or entry.get("content")
                       or entry.get("value") or "").strip()
            if raw_key:
                key = raw_key.upper() if len(raw_key) == 1 else raw_key
        if text:
            options.append({"key": key, "text": text[:500]})
    keys = [item["key"] for item in options]
    if len(keys) != len(set(keys)):
        # 模型偶尔给重复 key；按顺序重编号，保证前端单选题可定位。
        for index, item in enumerate(options):
            item["key"] = chr(65 + index)
    return options


def normalize_true_false(value) -> str | None:
    text = str(value or "").strip().casefold()
    if text in TRUE_VALUES:
        return "true"
    if text in FALSE_VALUES:
        return "false"
    # 先识别否定说法，避免“不正确”被“正确”抢先匹配。
    if "不正确" in text or "不对" in text:
        return "false"
    for token, verdict in (("正确", "true"), ("对", "true"), ("错误", "false"),
                           ("错", "false"), ("true", "true"), ("false", "false")):
        if token in text:
            return verdict
    return None


def _normalize_choice(answer: str, options: list[dict]) -> str:
    raw = (answer or "").strip()
    keys = {item["key"].casefold(): item["key"] for item in options}
    if raw.casefold() in keys:
        return keys[raw.casefold()]
    prefix = OPTION_PREFIX.match(raw)
    if prefix and prefix.group(1).casefold() in keys:
        return keys[prefix.group(1).casefold()]
    folded = raw.casefold()
    for item in options:
        if item["text"].strip().casefold() == folded:
            return item["key"]
    raise ValueError("选择题答案与选项不对应")


def normalize_question(raw, default_difficulty: str | None = None) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("题目不是对象")
    stem = str(raw.get("stem") or raw.get("text") or "").strip()
    if not stem:
        raise ValueError("题干为空")
    # 难度由系统方案决定；没有给方案时才接受模型自带的合法难度。
    difficulty = normalize_difficulty(default_difficulty)
    if difficulty is None:
        difficulty = normalize_difficulty(raw.get("difficulty")) or "medium"
    kind = str(raw.get("type") or "short_answer").strip().lower()
    kind = {
        "single": "single_choice", "choice": "single_choice",
        "single_choice": "single_choice", "单选": "single_choice",
        "true_false": "true_false", "truefalse": "true_false",
        "judge": "true_false", "judgment": "true_false", "boolean": "true_false",
        "判断": "true_false",
        "short_answer": "short_answer", "short": "short_answer", "简答": "short_answer",
    }.get(kind, "short_answer")
    answer = str(raw.get("answer") or "").strip()
    if not answer:
        raise ValueError("题目缺少答案")
    options: list[dict] = []
    if kind == "single_choice":
        options = normalize_options(raw.get("options"))
        if len(options) < 2:
            raise ValueError("选择题选项不足")
        answer = _normalize_choice(answer, options)
    elif kind == "true_false":
        normalized = normalize_true_false(answer)
        if normalized is None:
            raise ValueError("判断题答案无法识别")
        answer = normalized
    return {
        "id": str(uuid.uuid4()),
        "stem": stem[:1000],
        "type": kind,
        "options": options,
        "difficulty": difficulty,
        "answer": answer,
        "reason": _clip(raw.get("reason") or raw.get("explanation") or "", REASON_LIMIT),
        "pitfall": _clip(raw.get("pitfall") or "", PITFALL_LIMIT),
    }


def parse_teaching(content: str, plan: DifficultyPlan | None = None) -> tuple[str, list[dict]]:
    """解析并校验模型 JSON：讲解非空、题目数量按方案、答案可判且带难度。"""
    plan = plan if plan is not None else MEDIUM_PLAN
    data = json.loads(content)
    if not isinstance(data, dict):
        raise ValueError("返回不是 JSON 对象")
    lecture = str(data.get("lecture_md") or data.get("lecture") or "").strip()
    if len(lecture) < MIN_LECTURE_CHARS:
        raise ValueError("讲解内容过短")
    raw_questions = data.get("questions")
    if raw_questions is None and data.get("question") is not None:
        raw_questions = [data.get("question")]
    if not isinstance(raw_questions, list):
        raise ValueError("缺少题目数组")
    limit = max(1, min(MAX_QUESTIONS, int(plan.question_count or MAX_QUESTIONS)))
    questions: list[dict] = []
    for index, item in enumerate(raw_questions[:10]):
        try:
            questions.append(normalize_question(item, plan.difficulty))
        except (ValueError, TypeError) as exc:
            logger.warning("teaching_question_dropped index=%s error=%s", index, type(exc).__name__)
            continue
    questions = questions[:limit]
    if not questions:
        raise ValueError("没有可用的题目")
    return lecture, questions


_ANALOGY_FILLER = re.compile(
    r"就像|好像|好比|如同|比喻|想象|一个人|最后|拿到|一顶|一双|一件|一个|"
    r"我们|你们|它们|可以|能够|组合|状态|部分|切成|"
    rf"[{CHINESE_STOP_WORDS}像个种]"
)


def _analogy_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = _ANALOGY_FILLER.sub("", text)
    return re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", text)


def _analogy_keywords(text: str, concept: str) -> list[str]:
    """按短句提取至多三个片段，中文保留实义尾部，排除概念本身。"""
    candidates = []
    normalized_concept = _analogy_text(concept)
    for clause in re.split(r"[，。！？；：、,.!?;:\n/—]+", text):
        # 优先类比引导句，其次是对应关系句，减少把前置定义当成生活意象。
        priority = 2 if re.search(r"像|好比|如同|比喻|想象", clause) else int("是" in clause)
        for part in re.findall(r"[\u3400-\u9fff]{3,}|[a-z][a-z0-9_]{2,}",
                               _analogy_text(clause)):
            keyword = part[-3:] if re.fullmatch(r"[\u3400-\u9fff]+", part) else part
            if keyword not in normalized_concept and keyword not in ENGLISH_STOP_WORDS:
                candidates.append((priority, keyword))
    priority = max((score for score, _ in candidates), default=0)
    return list(dict.fromkeys(word for score, word in candidates if score == priority))[:3]


def _analogy_match(lecture: str, row) -> str | None:
    if not row.analogy:
        return None
    if row.analogy in lecture:
        return "verbatim"
    # 概念沿用中文双字词项和英文词项，避免长概念名称必须逐字复现。
    concept_terms = {term for term in query_terms(unicodedata.normalize("NFKC", row.concept).casefold()) if len(term) >= 2 and not term.isdigit()}
    lecture_terms = query_terms(unicodedata.normalize("NFKC", lecture).casefold())
    if not concept_terms.intersection(lecture_terms):
        return None
    analogy_lecture = _analogy_text(lecture)
    if any(keyword in analogy_lecture for keyword in _analogy_keywords(row.analogy, row.concept)):
        return "keyword"
    return None


def _answer_in_lecture(question: dict, lecture: str) -> bool:
    """选项 key 本身没有语义，选择题检查对应选项文本。"""
    answer = str(question.get("answer") or "")
    if question.get("type") == "single_choice":
        answer = next((item["text"] for item in question.get("options", [])
                       if item["key"] == answer), "")
    # 保留运算符，避免把 a+b 与 a-b、== 与 != 混为一谈。
    def normalize(value: str) -> str:
        return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value).casefold())

    candidates = [answer]
    # 拼接多个现成代码签名也属于照抄，不能仅靠添加语言名称绕过整串匹配。
    candidates.extend(re.findall(r"`([^`]+)`", answer))
    candidates.extend(re.findall(r"\b(?:func|int)\s+\w+\([^()\n]*\)", answer))
    normalized_lecture = normalize(lecture)
    return any(normalize(value) and normalize(value) in normalized_lecture for value in candidates)


def _core_concept(block, lecture: str) -> str:
    """保险题里的“本节核心概念”：优先块标题，其次首个 Markdown 标题。"""
    title = (getattr(block, "title", "") or "").strip()
    if title:
        return title
    for line in (lecture or "").splitlines():
        heading = re.match(r"^\s*#{1,6}\s+(.+?)\s*$", line)
        if heading:
            return heading.group(1)
    first = re.split(r"[。！？!?\n]", (lecture or "").strip(), maxsplit=1)[0].strip()
    return first[:30] or "本节核心概念"


def _insurance_question(block, lecture: str, question: dict) -> dict:
    """两轮改写仍可抄时的保险题：开放简答，无固定答案，难度沿用原题。"""
    concept = _core_concept(block, lecture)
    return {
        **question,
        "id": str(uuid.uuid4()),
        "stem": f"用你自己的话解释：{concept}，并举一个本节没有出现的例子。",
        "type": "short_answer",
        "options": [],
        "difficulty": normalize_difficulty(question.get("difficulty")) or "medium",
        "answer": "",
        "reason": OPEN_QUESTION_REASON,
        "pitfall": "",
    }


def _content_excerpt(content: str, limit: int = DEGRADED_EXCERPT_LIMIT) -> str:
    """按空行分段摘录原文，整段优先，单段超长时截断，总长不超过 limit。"""
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", content or "") if part.strip()]
    picked: list[str] = []
    used = 0
    for part in paragraphs:
        addition = len(part) + (2 if picked else 0)
        if used + addition > limit:
            if not picked:
                picked.append(part[:limit])
            break
        picked.append(part)
        used += addition
    return "\n\n".join(picked)


def normalize_student_answer(question: dict, answer: str) -> str:
    """学生可能提交选项原文或“正确/错误”，统一成数据库里的答案形态再判分。"""
    kind = str(question.get("type") or "short_answer")
    if kind == "single_choice":
        try:
            return _normalize_choice(answer, question.get("options") or [])
        except ValueError:
            return answer
    if kind == "true_false":
        return normalize_true_false(answer) or answer
    return answer

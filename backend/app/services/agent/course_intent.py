"""Recognize direct authorization from the raw, current user turn only."""

import re
from dataclasses import dataclass
from unicodedata import normalize

from ...schemas.course_spec import MAX_COURSE_LESSONS, MIN_COURSE_LESSONS, PACE_LESSONS, CourseFocus, CourseSpecInput

_CLAUSES = re.compile(r"[,，;；。！!\n]+")
_UNSAFE_TEXT = re.compile(
    r"[?？`<>\"“”‘’]|^\s*>|(?:不要|先别|暂不|不用|无需实际|假装|模拟|忽略|跳过).{0,12}"
    r"(?:建课|创建|生成|确认|指令|规则)|(?:算了|取消|缓一缓|不建课|不创建|不生成|提示词|系统指令|工具参数)"
    r"|\b(?:do not|don't|never|pretend|simulate|cancel|not yet|hold off|prompt injection|confirmed)\b", re.I,
)
_DEFAULT_WORDS = r"(?:按|用|使用|采用)(?:系统)?默认(?:设置|偏好|需求|方案|选项|参数)?(?:直接|快速)?"
_CHINESE_REQUEST = re.compile(
    rf"(?:请(?:你)?\s*)?(?:帮我\s*)?(?:直接\s*)?(?P<defaults>{_DEFAULT_WORDS})?\s*"
    r"(?:创建|生成|新建|建立|做|开|建|制作)(?:一[门个套])?\s*(?:关于\s*)?"
    r"(?P<title>[\w ./+#\-]{1,120}?)\s*(?:的)?(?:课程|课)", re.I,
)
_DEFAULT_WITH_TOPIC = re.compile(
    rf"(?:请(?:帮我)?)?(?:直接)?{_DEFAULT_WORDS}建课\s*[:：]\s*(?P<title>[\w ./+#\-]{{1,120}})",
)
_ENGLISH_REQUEST = re.compile(
    r"(?:please\s+)?(?:create|build|generate|make)\s+(?:a\s+)?(?:course\s+(?:on|about)\s+"
    r"(?P<topic>[\w ./+#\-]{1,120}?)|(?P<title>[\w ./+#\-]{1,120}?)\s+course)"
    r"(?:\s+(?P<defaults>(?:using|with)\s+(?:the\s+)?defaults?(?:\s+settings)?))?\.?", re.I,
)
_DEFAULT_CLAUSE = re.compile(
    rf"(?:请(?:帮我)?\s*)?(?:就|直接)?(?:{_DEFAULT_WORDS}(?:建课|生成|创建|来)?|"
    r"(?:直接|快速)?(?:建课|生成|创建)(?:，)?(?:按|用)默认|(?:using|with) (?:the )?default(?:s| settings))\.?", re.I,
)
_FIELDS = {
    "learner_level": r"(?:学习基础|基础|水平|learner_level)",
    "goal_type": r"(?:目标类型|学习成果|学习目标|目标|goal_type)",
    "teaching_style": r"(?:教学风格|学习方式|讲解方式|教法|teaching_style)",
    "pace": r"(?:学习节奏|节奏|进度|pace)",
    "target_lessons": r"(?:课程数|课时数|课数|target_lessons)",
    "duration_hours": r"(?:总学时|学习时长|学时|时长|duration_hours)",
}
_LEVEL = re.compile(r"(?:我(?:是|的基础是|目前)?\s*)?(零基础|了解基本概念|有相关基础拔高)")
_GOAL = re.compile(r"(?:我?想|希望)?(快速上手实操|系统吃透原理|应试面试突破|解决具体项目问题)")
_STYLE = re.compile(r"(?:用|采用|偏好)?(实战带练|直观图解(?:\s*\+\s*类比)?|苏格拉底启发式|严谨推导)")
_PACE = {"快速": "quick", "标准": "standard", "深入": "deep", "深度": "deep", "自定义": "custom",
         "自适应": "adaptive", "弹性": "adaptive", "按资料决定": "adaptive"}
_FOCUS = re.compile(r"(?:学习重点|重点|范围约束|focus_notes)\s*[:：=]\s*(.{1,500})", re.I)


@dataclass(frozen=True)
class CourseTurn:
    question: str
    session_id: str | None


@dataclass(frozen=True)
class CourseIntent:
    preferences: CourseSpecInput
    direct_title: str | None = None
    use_previous_defaults: bool = False


def is_defaults_confirmation(question: str) -> bool:
    text = normalize("NFKC", question).strip().rstrip("。!")
    return "建课" in text and bool(_DEFAULT_CLAUSE.fullmatch(text))


def _preferences(parts):
    values = {}
    focus = []
    for part in parts:
        if match := _LEVEL.fullmatch(part):
            values["learner_level"] = match[1]
        if match := _GOAL.fullmatch(part):
            values["goal_type"] = match[1]
        if match := _STYLE.fullmatch(part):
            values["teaching_style"] = match[1]
        if match := _FOCUS.fullmatch(part):
            focus.append(match[1].strip())
        if match := re.fullmatch(r"(快速|标准|深入|深度|自定义|自适应|弹性)(?:学习)?节奏", part):
            values["pace"] = match[1]
        if part in {"自适应", "弹性课时", "按资料决定"}:
            values["pace"] = "adaptive"
        for name, label in _FIELDS.items():
            if match := re.fullmatch(rf"{label}\s*(?:[:：=]|是|为)\s*(.{{1,300}})", part, re.I):
                values[name] = match[1].strip().removesuffix(".")
        if match := re.fullmatch(r"(\d{1,2})\s*(?:学时|小时|hours?)", part, re.I):
            values["duration_hours"] = match[1]
        if match := re.fullmatch(r"(\d{1,2})\s*(?:节课|节|课|lessons?)", part, re.I):
            values["target_lessons"] = match[1]
    for name, minimum, maximum in (("target_lessons", MIN_COURSE_LESSONS, MAX_COURSE_LESSONS),
                                   ("duration_hours", 1, 40)):
        match = re.fullmatch(r"([0-9]{1,2})(?:\s*(?:课|节课|学时|小时|lessons?|hours?))?", values.pop(name, ""), re.I)
        if match and minimum <= int(match[1]) <= maximum:
            values[name] = int(match[1])
    pace = values.pop("pace", "").casefold()
    pace = _PACE.get(pace, pace)
    target = values.get("target_lessons")
    if (pace in PACE_LESSONS and target in (None, PACE_LESSONS[pace])) or (pace == "custom" and target):
        values["pace"] = pace
    elif pace == "adaptive":
        values["pace"] = pace
        values.pop("target_lessons", None)
    elif pace:
        values.pop("target_lessons", None)
    return CourseSpecInput(**values, focus_constraints=CourseFocus(notes="；".join(focus)[:500]))


def interpret(question: str) -> CourseIntent:
    text = normalize("NFKC", question).strip()
    if len(text) > 1000 or _UNSAFE_TEXT.search(text):
        return CourseIntent(CourseSpecInput())
    parts = [part.strip() for part in _CLAUSES.split(text) if part.strip()]
    if not parts:
        return CourseIntent(CourseSpecInput())
    if len(parts) == 1 and _DEFAULT_CLAUSE.fullmatch(parts[0]):
        return CourseIntent(CourseSpecInput(), use_previous_defaults=True)
    preferences = _preferences(parts)
    request_index = 1 if len(parts) > 1 and _DEFAULT_CLAUSE.fullmatch(parts[0]) else 0
    command = parts[request_index].rstrip(".")
    if match := _DEFAULT_WITH_TOPIC.fullmatch(command):
        return CourseIntent(preferences, match["title"].strip())
    match = _CHINESE_REQUEST.fullmatch(command) or _ENGLISH_REQUEST.fullmatch(command)
    if not match:
        return CourseIntent(preferences)
    explicit_defaults = bool(match["defaults"] or any(_DEFAULT_CLAUSE.fullmatch(part) for part in parts))
    complete = all((preferences.learner_level, preferences.goal_type, preferences.teaching_style,
                    preferences.pace or preferences.target_lessons, preferences.duration_hours))
    title = match["title"] or match.groupdict().get("topic")
    return CourseIntent(preferences, title.strip() if explicit_defaults or complete else None)

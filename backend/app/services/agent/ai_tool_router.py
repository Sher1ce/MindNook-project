"""根据用户本轮输入选择聊天工具。"""

import re

_CORE = {
    "search_chunks", "search_knowledge_points", "get_mastery", "get_mistakes", "get_topic_snapshot",
    "query_learner_memory", "suggest_workspace_actions",
    "get_learning_path", "get_review_due", "get_wisdom_status", "list_courses", "list_documents",
    "get_document_outline", "read_document_section", "navigate_to_page",
}
_DOMAINS = (
    (re.compile(r"高数|高等数学|微积分|线性代数|概率|统计|方程|数列|级数|极限|极值|导数|求导|积分|微分|矩阵|向量|验算|公式|函数"
                r"|\\(?:frac|lim|int|sum|sqrt|partial)\b|[∫∑√∞∂]|\b(?:math(?:ematics)?|calculus|derivative|integral|algebra)\b"
                r"|[\w)]\s*\^\s*[\w({]|\d\s*[+*/=−]\s*\d", re.I), {"verify_math", "run_code_sandbox"}),
    (re.compile(r"代码|编程|程序|算法|调试|沙箱|```|\b(?:python|javascript|typescript|sql|docker|code|debug)\b|\bprint\s*\(", re.I),
     {"run_code_sandbox"}),
    (re.compile(r"英语|英文|四六级|四级|六级|查词|词汇|语法|生词|单词|作文|\b(?:essay|vocab(?:ulary)?|english|ielts|toefl)\b",
                re.I), {"grade_english_essay", "lookup_vocab"}),
)
_INTENTS = (
    (re.compile(r"记住|记下|偏好|我喜欢|我习惯|我不会|我总是|remember", re.I), {"remember_learner_memory"}),
    (re.compile(r"导出|下载|打印|文档|pdf|docx|word|markdown|\.md\b|export", re.I), {"export_study_document"}),
    (re.compile(r"画[一幅张个图]|画图|图像|曲线|动画|演示|可视化|交互|\bplot\b", re.I), {"get_viz_template"}),
    (re.compile(r"工作[区台]|笔记|复习卡|卡片|存[下进到成]|归档|总结|整理|\bworkspace\b", re.I),
     {"workspace_list", "workspace_read", "workspace_write", "workspace_patch", "save_note_or_card_draft"}),
    (re.compile(r"论文|文献|\b(?:doi|papers?)\b", re.I), {"get_paper_summary"}),
    (re.compile(r"错题|重测|复测|再来[一1]题|出题|判分|评分|提交|[选答][A-D]", re.I),
     {"pull_mistake_drill", "grade_and_record"}),
)
_FOLLOWUP = re.compile(r"继续|接着|为什么|怎么办|怎么算|再来|再讲|再解释|多讲|展开|上[面一]|刚才|这[个题步里]|它|下一步"
                       r"|\b(?:continue|why|again|that|this|it)\b", re.I)
_WORDS = re.compile(r"\b[a-zA-Z]{2,}\b")
_NAVIGATION = re.compile(
    r"跳转|带我去|(?:打开|去|前往|进入).{0,12}"
    r"(?:页面|首页|资料库|设置|英语|学科|自测|复习卡|智慧库|学习档案|热力图|识图|课程|论文|知识点|今日任务|刷题|考试救急|/)"
    r"|(?:英语|识图|资料库|热力图|学科|设置|自测|复习卡|学习档案|智慧库|论文|课程).{0,6}(?:在哪|入口)"
    r"|\b(?:navigate to|take me to|open|go to)\b", re.I,
)
_ENGLISH_PLAN = re.compile(
    r"(?:英语|英文|四六级|四级|六级|单词|词汇|雅思|托福).{0,24}(?:计划|规划|安排|目标)"
    r"|(?:制[定订]|安排|规划|调整).{0,24}(?:英语|英文|四六级|四级|六级|单词|词汇)"
    r"|\b(?:english|vocabulary|cet-?[46]|ielts|toefl)\b.{0,42}\b(?:plan|schedule|goal)\b"
    r"|\b(?:plan|schedule|goal)\b.{0,42}\b(?:english|vocabulary|cet-?[46]|ielts|toefl)\b", re.I,
)
_ACTION_FOLLOWUP = re.compile(r"^(?:好[的呀啊]?|可以|就这[样么]|按这个|开始吧|执行吧|yes|go ahead)[！!。.]?$", re.I)
_STUDY_REQUEST = re.compile(r"怎么学|如何学|先学什么|学习计划|复习计划|练习计划|帮我.{0,8}(?:算|求解|证明)")


def _text(content: str | list) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(part["text"] for part in content if part.get("type") == "text")


def _matches(text: str, signals) -> set[str]:
    return {name for pattern, names in signals if pattern.search(text) for name in names}


def _user_history(messages: list[dict]) -> str:
    for message in reversed(messages[:-1]):
        if message["role"] != "user":
            continue
        text = _text(message["content"]).strip()
        if text and not text.startswith(("[外部网页资料（", "[外部网页正文（")):
            return text
    return ""


def inherits_tool_intent(messages: list[dict], question: str) -> bool:
    if _NAVIGATION.search(question) or _ENGLISH_PLAN.search(question) or _STUDY_REQUEST.search(question):
        return True
    if _ACTION_FOLLOWUP.fullmatch(question.strip()) and _ENGLISH_PLAN.search(_user_history(messages)):
        return True
    if not _FOLLOWUP.search(question):
        return False
    previous = _user_history(messages)
    return bool(_matches(previous, (*_DOMAINS, *_INTENTS)))


def select_tool_labels(messages: list[dict], labels: dict[str, str], *, question: str | None = None,
                       subject_name: str | None = None, document_limited: bool = False, skill: str | None = None) -> dict[str, str]:
    content = messages[-1]["content"] if messages else ""
    text = (question if question is not None else _text(content)).strip()
    text = text.split("\n\n[附带原图 ID:", 1)[0]
    has_image = isinstance(content, list) and any(part.get("type") == "image_url" for part in content)
    intents = _matches(text, _INTENTS)
    domain = _matches(text, _DOMAINS)
    if len(text) <= 40 and not domain and (not intents or _FOLLOWUP.search(text)):
        previous = _user_history(messages)
        domain |= _matches(previous, _DOMAINS)
        if not intents:
            intents = _matches(previous, _INTENTS)
    if not domain and subject_name:
        domain = _matches(subject_name, _DOMAINS)
    selected = _CORE | intents
    if skill == "wrong_review":
        selected.update({"get_mistakes", "pull_mistake_drill"})
    if skill == "draw":
        selected.add("get_viz_template")
    if _ENGLISH_PLAN.search(text) or (
        _ACTION_FOLLOWUP.fullmatch(text) and _ENGLISH_PLAN.search(_user_history(messages))
    ):
        selected.add("create_english_study_plan")
    if has_image:
        selected.add("ocr_extract_image")
    if not domain and (has_image or len(_WORDS.findall(text)) >= 3):
        # 图片内容未知，或纯英文提问可能同时涉及学科与语言学习。
        domain = {name for _, names in _DOMAINS for name in names}
    selected |= domain
    if document_limited:
        selected.discard("get_paper_summary")
    return {name: label for name, label in labels.items() if name in selected}

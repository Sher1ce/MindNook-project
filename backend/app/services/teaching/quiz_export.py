"""题面与参考答案的文件导出。"""

import re
from html import escape
from io import BytesIO
from pathlib import PureWindowsPath
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import select

from ...models import Question, Quiz, QuizAttempt
from . import exam_mode, exam_projection
from ..agent import workspace
from ..materials.documents import owned

ExportFormat = Literal["docx", "html", "md"]
ANSWER_HEADING = "参考答案与解析"
_DIFFICULTIES = {"easy": "简单", "medium": "中等", "hard": "困难"}
_INVALID_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_MEDIA_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "html": "text/html",
    "md": "text/markdown",
}


def export_quiz_data(db, quiz_id: str, *, include_answers: bool) -> dict:
    quiz = owned(db, Quiz, quiz_id)
    active = exam_mode.reconcile_expired(db)
    active = active if active and active.quiz_id == quiz.id else None
    if include_answers and active:
        raise HTTPException(409, {"code": "EXAM_ACTIVE"})

    questions = active.question_snapshot if active else None
    if quiz.activity_kind == "summative" and include_answers:
        attempt = db.scalar(select(QuizAttempt).where(
            QuizAttempt.quiz_id == quiz.id, QuizAttempt.user_id == quiz.user_id,
            QuizAttempt.contract_version == 1, QuizAttempt.status == "submitted",
        ).order_by(QuizAttempt.submitted_at.desc(), QuizAttempt.id.desc()).limit(1))
        if attempt is None or attempt.revealed_at is None:
            raise HTTPException(409, {"code": "EXAM_REVEAL_REQUIRED", "message": "请先查看考试答案"})
        answers = {row["question_id"]: row for row in exam_projection.public_results(attempt, revealed=True)}
        questions = [
            {**question, "answer": answers.get(question["id"], {}).get("reference_answer") or question.get("answer"),
             "explanation": answers.get(question["id"], {}).get("explanation") or question.get("explanation")}
            for question in attempt.question_snapshot or []
        ]

    fields = ("id", "type", "stem", "options", "difficulty")
    if include_answers:
        fields += ("answer", "explanation")
    if questions is None:
        rows = db.scalars(select(Question).where(
            Question.quiz_id == quiz.id, Question.user_id == quiz.user_id,
        ).order_by(Question.ordinal))
        questions = [{field: getattr(row, field) for field in fields} for row in rows]
    else:
        questions = [{field: row.get(field) for field in fields} for row in questions]
    return {"id": quiz.id, "title": quiz.title, "created_at": exam_projection.iso(quiz.created_at),
            "questions": questions}


def quiz_filename(quiz_dict: dict, format: ExportFormat, *, include_answers: bool = True) -> str:
    title = _INVALID_FILENAME.sub("_", _title(quiz_dict))[:48].strip(" .") or "试卷"
    prefix = re.sub(r"[^a-zA-Z0-9_-]", "_", str(quiz_dict["id"])[:8])
    suffix = "含答案" if include_answers else "试卷"
    filename = f"{title}_{prefix}_{suffix}.{format}"
    return f"_{filename}" if PureWindowsPath(filename).is_reserved() else filename


def _title(quiz_dict: dict) -> str:
    return quiz_dict.get("title") or "自测试卷"


def _metadata(quiz_dict: dict) -> str:
    questions = quiz_dict["questions"]
    difficulties = dict.fromkeys(
        q["difficulty"] for q in questions if q.get("difficulty")
    )
    labels = (quiz_dict["difficulty"],) if quiz_dict.get("difficulty") else difficulties
    difficulty = "、".join(_DIFFICULTIES.get(label, label) for label in labels) or "未标注"
    return f"难度：{difficulty}　共 {len(questions)} 题"


def _question_text(number: int, question: dict) -> str:
    points = f"（{question['score']} 分）" if question.get("score") is not None else ""
    return f"{number}. {question['stem']}{points}"


def _options(question: dict):
    for option in question.get("options") or []:
        yield f"{option['key']}. {option['text']}"


def _answer_lines(question: dict) -> tuple[str, str]:
    return (f"答案：{question.get('answer') or '未提供'}",
            f"解析：{question.get('explanation') or '未提供'}")


def render_quiz_docx(quiz_dict: dict, *, include_answers: bool = True) -> bytes:
    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.top_margin = section.bottom_margin = Mm(20)
    section.left_margin = section.right_margin = Mm(22)
    for name in ("Normal", "Title", "Heading 1", "Heading 2"):
        style = document.styles[name]
        style.font.name = "Microsoft YaHei"
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    document.styles["Normal"].font.size = Pt(11)
    document.styles["Normal"].paragraph_format.space_after = Pt(5)
    document.add_heading(_INVALID_XML.sub("", _title(quiz_dict)), 0)
    document.add_paragraph(_INVALID_XML.sub("", _metadata(quiz_dict)))
    for number, question in enumerate(quiz_dict["questions"], 1):
        options = list(_options(question))
        stem = document.add_paragraph()
        stem.paragraph_format.space_before = Pt(9)
        stem.paragraph_format.keep_with_next = bool(options)
        stem.add_run(_INVALID_XML.sub("", _question_text(number, question))).bold = True
        for option in options:
            paragraph = document.add_paragraph(_INVALID_XML.sub("", option))
            paragraph.paragraph_format.left_indent = Mm(6)
    if include_answers:
        heading = document.add_heading(ANSWER_HEADING, 1)
        heading.paragraph_format.page_break_before = True
        for number, question in enumerate(quiz_dict["questions"], 1):
            answer, explanation = _answer_lines(question)
            document.add_heading(f"第 {number} 题", 2)
            document.add_paragraph(_INVALID_XML.sub("", answer))
            document.add_paragraph(_INVALID_XML.sub("", explanation))
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def render_quiz_html(quiz_dict: dict, *, include_answers: bool = True) -> str:
    title = escape(_title(quiz_dict))
    parts = ["""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
@page { size: A4; margin: 20mm 22mm; }
body { max-width: 166mm; margin: 2rem auto; padding: 0 1rem; color: #161616;
       font: 11pt/1.65 "Microsoft YaHei", "Noto Sans CJK SC", sans-serif; }
h1, h2, h3 { line-height: 1.35; break-after: avoid; overflow-wrap: anywhere; }
p, li { white-space: pre-wrap; overflow-wrap: anywhere; }
article { margin: 1.25em 0; }
.stem { font-weight: bold; break-after: avoid; }
ul { list-style: none; padding-inline-start: 1.5em; }
@media print {
  body { max-width: none; margin: 0; padding: 0; }
  article { break-inside: avoid; }
  .answers { break-before: page; }
}
</style>""",
             f"<title>{title}</title></head><body><main><h1>{title}</h1>",
             f"<p>{escape(_metadata(quiz_dict))}</p>"]
    for number, question in enumerate(quiz_dict["questions"], 1):
        parts.append(f'<article><p class="stem">{escape(_question_text(number, question))}</p>')
        options = "".join(f"<li>{escape(option)}</li>" for option in _options(question))
        if options:
            parts.append(f"<ul>{options}</ul>")
        parts.append("</article>")
    if include_answers:
        parts.append(f'<section class="answers"><h2>{ANSWER_HEADING}</h2>')
        for number, question in enumerate(quiz_dict["questions"], 1):
            answer, explanation = _answer_lines(question)
            parts.append(f"<article><h3>第 {number} 题</h3>"
                         f"<p>{escape(answer)}</p><p>{escape(explanation)}</p></article>")
        parts.append("</section>")
    parts.append("</main></body></html>")
    return "\n".join(parts)


def _markdown_text(value: str) -> str:
    value = escape(value, quote=False)
    value = re.sub(r"([\\\[\]#*_~\x60!|])", r"\\\1", value)
    return "  \n".join(re.sub(r"^(\d*)([.)+\-])(?=\s)", r"\1\\\2", line.strip())
                      for line in value.splitlines() or [""])


def render_quiz_markdown(quiz_dict: dict, *, include_answers: bool = True) -> str:
    parts = [f"# {_markdown_text(_title(quiz_dict))}", "", _markdown_text(_metadata(quiz_dict)), ""]
    for number, question in enumerate(quiz_dict["questions"], 1):
        parts.extend([f"### {_markdown_text(_question_text(number, question))}", ""])
        parts.extend(f"- {_markdown_text(option)}" for option in _options(question))
        parts.append("")
    if include_answers:
        parts.extend([f"## {ANSWER_HEADING}", ""])
        for number, question in enumerate(quiz_dict["questions"], 1):
            parts.extend([f"### 第 {number} 题", ""])
            for line in _answer_lines(question):
                parts.extend([_markdown_text(line), ""])
    return "\n".join(parts)


def render_export(quiz_dict: dict, format: ExportFormat, *, include_answers: bool) -> tuple[bytes | str, str]:
    render = {"docx": render_quiz_docx, "html": render_quiz_html, "md": render_quiz_markdown}[format]
    return render(quiz_dict, include_answers=include_answers), _MEDIA_TYPES[format]


def save_export(quiz_dict: dict, format: ExportFormat, *, include_answers: bool, subdir: str) -> dict:
    parts = workspace._relative_parts(subdir, allow_root=True)
    path = "/".join((*parts, quiz_filename(quiz_dict, format, include_answers=include_answers)))
    content, _ = render_export(quiz_dict, format, include_answers=include_answers)
    if isinstance(content, bytes):
        workspace.write_binary_file(path, content)
        size = len(content)
    else:
        workspace.write_file(path, content)
        size = len(content.encode("utf-8"))
    return {"path": path, "size": size, "format": format}

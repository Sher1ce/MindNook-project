"""Read-only learning reports. Date ranges use the existing Beijing-day convention."""
import re
import os
import shutil
import subprocess
from collections import Counter
from datetime import date, timedelta
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import HTTPException
from sqlalchemy import select

from ..models import (
    Analogy, BlockAttempt, Course, KnowledgeDraft, KnowledgeNote, KnowledgePoint, LearningEvent, LectureBlock,
)
from . import insights


def report_range(since: str | None, until: str | None) -> tuple[date, date]:
    def parse(value: str) -> date:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise HTTPException(422, "日期必须是 YYYY-MM-DD 格式")
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise HTTPException(422, "日期必须是有效的 YYYY-MM-DD 日期")

    end = parse(until) if until is not None else date.fromisoformat(insights.today())
    try:
        start = parse(since) if since is not None else end - timedelta(days=29)
    except OverflowError:
        raise HTTPException(422, "日期超出支持的范围")
    if start > end:
        raise HTTPException(422, "since 不能晚于 until")
    if (end - start).days > 365:
        raise HTTPException(422, "时间跨度不能超过 365 天")
    if start == date.min or end == date.max:
        raise HTTPException(422, "日期超出支持的范围")
    return start, end


def inline(value: str) -> str:
    """Keep names and event summaries on one Markdown table line."""
    return re.sub(r"([\\`*_{}\[\]<>#!|])", r"\\\1", " ".join(value.split()))


def report_plus_sections(db, subject, events, weak) -> list[str]:
    """Extend the Markdown using the same scoped, Beijing-day event window."""
    lecture_blocks = {event.block_id for event in events
                      if event.kind == "lecture" and event.block_id is not None}

    def checks(kind):
        rows = [event for event in events if event.kind == kind]
        graded = [event for event in rows if event.correct is not None]
        rate = round(sum(event.correct is True for event in graded) / len(graded) * 100, 1) if graded else None
        return len(rows), rate

    check_count, check_rate = checks("check")
    retention_count, retention_rate = checks("retention")
    analogy_events = [event for event in events if event.kind == "note"
                      and isinstance(event.detail, dict) and "analogy_id" in event.detail]
    usage = Counter(event.detail["analogy_id"] for event in analogy_events
                    if isinstance(event.detail["analogy_id"], str))
    concepts = Counter()
    if usage:
        for analogy in db.scalars(select(Analogy).where(
            Analogy.user_id == subject.user_id, Analogy.subject_id == subject.id,
            Analogy.id.in_(usage),
        )):
            concepts[analogy.concept] += usage[analogy.id]
    top_concepts = sorted(concepts.items(), key=lambda item: (-item[1], item[0]))[:3]

    lines = ["", "## 讲解与理解检查", "",
             f"- 讲义块数：{str(len(lecture_blocks)) + ' 个' if lecture_blocks else '暂无'}。"]
    for label, count, rate in (("理解检查", check_count, check_rate),
                               ("复测", retention_count, retention_rate)):
        count_text = f"{count} 次" if count else "暂无"
        rate_text = f"{rate:g}%" if rate is not None else "暂无"
        lines.append(f"- {label}：{count_text}，通过率：{rate_text}。")
    lines += ["", "同一讲义块多次讲解只计 1 块，未关联讲义块的记录不计；检查与复测按记录计次，"
              "通过率仅统计已判定结果，未判定不计入分母。", "",
              "## 类比使用", "", f"类比使用次数：{len(analogy_events)} 次。", "",
              "最常用的 3 个类比概念：", ""]
    lines += [f"- {inline(concept)}：{count} 次。" for concept, count in top_concepts] or ["暂无。"]
    lines += ["", "每条类比使用记录计 1 次，同一概念合并统计；已删除或无法关联的类比仍计入使用次数，"
              "不参与概念排名。"]

    if check_rate is not None and check_rate < 60:
        focus = f"（优先复习「{inline(weak[0].name)}」）" if weak else ""
        understanding_advice = f"理解检查通过率偏低，建议把 deep 档讲解用在薄弱块{focus}，再做一次理解检查。"
    elif weak:
        understanding_advice = f"建议优先复习「{inline(weak[0].name)}」，用 deep 档讲解补足薄弱处，再做理解检查。"
    elif not check_count:
        understanding_advice = ("已有讲义学习记录，建议每学完一个讲义块就做一次理解检查。" if lecture_blocks
                                else "建议每天先学习一个讲义块，再做一次理解检查，逐步建立学习节奏。")
    elif check_rate is None:
        understanding_advice = "理解检查尚无判定结果，建议先完成作答并确认反馈，再推进新块。"
    else:
        understanding_advice = "理解检查通过率较稳，建议保持每学完一个讲义块就完成一次理解检查的节奏。"

    if retention_rate is not None and retention_rate < 60:
        retention_advice = "复测通过率偏低，建议缩短复习间隔，先回看错题对应讲义块，再复测。"
    elif not retention_count:
        retention_advice = "本期暂无复测记录，建议为已学讲义块安排隔日复测，确认是否仍能独立作答。"
    elif retention_rate is None:
        retention_advice = "复测尚无判定结果，建议先完成复测并查看反馈，再安排下一次复习。"
    elif not analogy_events:
        retention_advice = "建议为难理解的概念补充一个生活类比，用自己的话复述，并保持隔日复测。"
    else:
        retention_advice = "建议复用常用类比复述概念，并保持隔日复测，巩固已经理解的内容。"
    lines += ["", "## 学习节奏建议", "", f"- {understanding_advice}", f"- {retention_advice}"]
    return lines


def build_report(db, subject, since: date, until: date) -> dict:
    start, _ = insights.day_bounds(since.isoformat())
    _, end = insights.day_bounds(until.isoformat())
    events = insights.window_events(db, subject, start, end)
    points = list(db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == subject.user_id, KnowledgePoint.subject_id == subject.id,
    ).order_by(KnowledgePoint.created_at, KnowledgePoint.id)))
    point_by_id = {point.id: point for point in points}
    blocks = list(db.scalars(select(LectureBlock).join(Course).where(
        Course.user_id == subject.user_id, Course.subject_id == subject.id,
    )))
    block_by_id = {block.id: block for block in blocks}
    attempts = list(db.scalars(select(BlockAttempt).join(LectureBlock).join(Course).where(
        BlockAttempt.user_id == subject.user_id, Course.user_id == subject.user_id,
        Course.subject_id == subject.id,
        BlockAttempt.created_at >= start, BlockAttempt.created_at < end,
    )))
    # The event is canonical, including pending grading. Its linked attempt must
    # never count again, even if the two timestamps straddle a date boundary.
    linked = set(db.scalars(select(LearningEvent.detail["attempt_id"].as_string()).where(
        LearningEvent.user_id == subject.user_id, LearningEvent.subject_id == subject.id,
        LearningEvent.kind == "practice",
        LearningEvent.detail["attempt_id"].as_string().in_([a.id for a in attempts]),
    )))
    legacy = [attempt for attempt in attempts if attempt.id not in linked]
    practice = [event for event in events if event.kind == "practice"]

    def question_point(row):
        block = block_by_id.get(row.block_id)
        for question in (block.questions or []) if block else []:
            if isinstance(question, dict) and str(question.get("id") or question.get("question_id")) == row.question_id:
                return question.get("knowledge_point_id")
        return None

    grouped = {}
    for row in [*practice, *legacy]:
        point_id = getattr(row, "knowledge_point_id", None) or question_point(row)
        point = point_by_id.get(point_id)
        key = point.id if point else None
        group = grouped.setdefault(key, {
            "knowledge_point_id": key, "name": point.name if point else "未关联知识点",
            "questions": 0, "wrong": 0,
        })
        group["questions"] += 1
        group["wrong"] += row.correct is False
    correct = sum(row.correct is True for row in [*practice, *legacy])
    wrong = sum(row.correct is False for row in [*practice, *legacy])
    duration = sum(row.duration_ms or 0 for row in [*events, *legacy])
    days = {insights.beijing_date(row.created_at) for row in [*events, *legacy]}
    learned = {row.block_id for row in [*events, *legacy] if row.block_id in block_by_id}
    new_points = [p for p in points if start <= p.created_at < end]
    drafts = list(db.scalars(select(KnowledgeDraft).where(
        KnowledgeDraft.user_id == subject.user_id, KnowledgeDraft.subject_id == subject.id,
        KnowledgeDraft.status == "confirmed", KnowledgeDraft.created_at >= start,
        KnowledgeDraft.created_at < end,
    ).order_by(KnowledgeDraft.created_at, KnowledgeDraft.id)))
    notes = list(db.scalars(select(KnowledgeNote).where(
        KnowledgeNote.user_id == subject.user_id, KnowledgeNote.subject_id == subject.id,
        KnowledgeNote.created_at >= start, KnowledgeNote.created_at < end,
    ).order_by(KnowledgeNote.created_at, KnowledgeNote.id)))
    distribution = Counter(p.understanding_status for p in points)
    weak = sorted((p for p in points if p.understanding_status in insights.STATUS_ORDER[:2]),
                  key=lambda p: (-p.wrong_count, insights.STATUS_ORDER.index(p.understanding_status),
                                 p.mastery, p.name, p.id))[:5]
    rate = round(correct / (correct + wrong) * 100, 1) if correct + wrong else None
    stats = {
        "since": since.isoformat(), "until": until.isoformat(),
        "learning_days": len(days), "learned_blocks": len(learned),
        "answered": len(practice) + len(legacy), "correct": correct, "wrong": wrong,
        "pending": len(practice) + len(legacy) - correct - wrong,
        "accuracy": rate, "duration_ms": duration,
        "new_knowledge_points": len(new_points), "confirmed_drafts": len(drafts),
        "status_distribution": {status: distribution[status] for status in insights.STATUS_ORDER},
        "practice_by_knowledge": sorted(grouped.values(), key=lambda g: (-g["wrong"], g["name"])),
    }
    period = f"{since.isoformat()} 至 {until.isoformat()}"
    lines = [f"# {inline(subject.name)} 学习报告（{period}）", "", "日期按北京时间统计。", ""]
    if not events and not legacy and not new_points and not drafts and not notes:
        lines += ["该时间段没有学习记录。", ""]
    accuracy = f"{rate:g}%" if rate is not None else "暂无已判分作答"
    lines += ["## 概览", "", "| 学习天数 | 讲义块数 | 作答数 | 正确率 | 总用时 |",
              "| --- | --- | --- | --- | --- |",
              f"| {len(days)} | {len(learned)} | {stats['answered']} | {accuracy} | {duration / 60000:g} 分钟 |",
              "", f"正确 {correct} 次，错误 {wrong} 次，待批改 {stats['pending']} 次。正确率仅统计已判分作答。", "",
              "## 知识点变化", "", f"期间新增 {len(new_points)} 个知识点，已确认草稿 {len(drafts)} 条。", ""]
    lines += [f"- 新增 · {inline(p.name)}" for p in new_points]
    lines += [f"- 确认 · {inline(d.name)}" for d in drafts]
    lines += ["", "已确认草稿按草稿创建时间归集，历史数据未记录确认时间。", "", "### 当前五级状态分布", ""]
    lines += [f"- {status} {distribution[status]} 个" for status in insights.STATUS_ORDER]
    lines += ["", "## 薄弱点", "", "当前未接触或初步理解的知识点，按累计错误数优先列出。", ""]
    lines += [f"- {inline(p.name)}（{p.understanding_status}，累计错误 {p.wrong_count} 次）" for p in weak] or ["暂无符合条件的薄弱知识点。"]
    lines += ["", "## 练习记录", "", "| 知识点 | 题数 | 错误数 |", "| --- | --- | --- |"]
    lines += [f"| {inline(g['name'])} | {g['questions']} | {g['wrong']} |" for g in stats["practice_by_knowledge"]] or ["| 暂无练习记录 | 0 | 0 |"]
    lines += report_plus_sections(db, subject, events, weak)
    lines += ["", "## 学习事件时间线", "", "最近 30 条学习事件。", "", "| 时间（北京时间） | 类型 | 摘要 |", "| --- | --- | --- |"]
    labels = {"lecture": "讲义", "practice": "练习", "chat": "对话", "note": "笔记", "summary": "小结"}
    for event in reversed(events[-30:]):
        detail = event.detail or {}
        summary = next((str(detail[key]) for key in (
            "text", "title", "summary", "message", "content", "note_md", "question", "answer", "feedback",
        ) if detail.get(key)), "")
        block = block_by_id.get(event.block_id)
        summary = summary or (block.title if block else "已记录学习活动")
        timestamp = (event.created_at + insights.BEIJING_OFFSET).strftime("%Y-%m-%d %H:%M")
        lines.append(f"| {timestamp} | {inline(labels.get(event.kind, event.kind))} | {inline(summary[:200])} |")
    if not events:
        lines.append("| — | — | 暂无学习事件 |")
    lines += ["", "## 归纳师笔记", ""]
    for note in notes:
        if note.note_md.strip():
            lines += [f"### {insights.beijing_date(note.created_at)}", "", note.note_md.strip(), ""]
    if not any(note.note_md.strip() for note in notes):
        lines.append("该时间段暂无归纳师笔记。")
    suggestion = "从当前课程完成一个讲义块，再做一道配套练习，积累学习记录。"
    if weak:
        suggestion = f"优先复习「{inline(weak[0].name)}」，完成 1–2 道相关练习后再确认理解状态。"
    elif stats["answered"]:
        suggestion = "回顾本期练习中的错误与待批改作答，再继续下一块讲义。"
    lines += ["", "## 下一步建议", "", suggestion, ""]
    safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", subject.name).strip(" .")[:80] or "学科"
    return {"markdown": "\n".join(lines), "filename": f"{safe_name}_学习报告_{since}_{until}.md", "stats": stats}


def render_report_html(markdown: str) -> str:
    """Render the report's Markdown subset without executing HTML or loading assets."""
    def inline_html(text: str) -> str:
        # Preserve escaped punctuation from build_report before applying formatting.
        tokens = re.split(r"(\\.|`[^`]+`|\*\*[^*]+\*\*)", text)
        result = []
        for token in tokens:
            if token.startswith("\\") and len(token) == 2:
                result.append(escape(token[1]))
            elif token.startswith("`") and token.endswith("`"):
                result.append(f"<code>{escape(token[1:-1])}</code>")
            elif token.startswith("**") and token.endswith("**"):
                result.append(f"<strong>{escape(token[2:-2])}</strong>")
            else:
                result.append(escape(token))
        return "".join(result)

    def cells(line: str) -> list[str]:
        # Consume backslash pairs together so escaped pipes remain in their cell.
        result = [""]
        for token in re.findall(r"\\.|[^\\]", line.strip()[1:-1]):
            if token == "|":
                result.append("")
            else:
                result[-1] += token
        return [part.strip() for part in result]

    lines = markdown.splitlines()
    body = []
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if not line:
            index += 1
            continue
        if line.startswith("```"):
            code = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith("```"):
                code.append(lines[index])
                index += 1
            body.append("<pre><code>" + escape("\n".join(code)) + "</code></pre>")
        elif (line.startswith("|") and index + 1 < len(lines)
              and re.fullmatch(r"\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?", lines[index + 1].strip())):
            body.append("<table><thead><tr>" + "".join(f"<th>{inline_html(c)}</th>" for c in cells(line)) + "</tr></thead><tbody>")
            index += 2
            while index < len(lines) and lines[index].strip().startswith("|"):
                body.append("<tr>" + "".join(f"<td>{inline_html(c)}</td>" for c in cells(lines[index])) + "</tr>")
                index += 1
            body.append("</tbody></table>")
            continue
        elif heading := re.match(r"^(#{1,6})\s+(.+)$", line):
            level = len(heading[1])
            body.append(f"<h{level}>{inline_html(heading[2])}</h{level}>")
        elif re.match(r"^[-*+]\s+", line):
            body.append("<ul>")
            while index < len(lines) and re.match(r"^[-*+]\s+", lines[index].strip()):
                body.append("<li>" + inline_html(re.sub(r"^[-*+]\s+", "", lines[index].strip())) + "</li>")
                index += 1
            body.append("</ul>")
            continue
        else:
            body.append(f"<p>{inline_html(line)}</p>")
        index += 1
    return """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>学习报告</title><style>
@page { size: A4; margin: 16mm; }
* { box-sizing: border-box; }
body { margin: 0; color: #17202a; background: white;
  font: 11pt/1.7 "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "SimSun", sans-serif; }
main { width: 100%; max-width: 178mm; margin: 0 auto; overflow-wrap: anywhere; }
h1 { font-size: 21pt; line-height: 1.4; margin: 0 0 8mm; }
h2 { font-size: 15pt; margin: 8mm 0 3mm; border-bottom: 1px solid #cbd5e1; padding-bottom: 2mm; }
h3 { font-size: 12pt; margin: 5mm 0 2mm; }
h1, h2, h3, h4, h5, h6 { break-after: avoid; }
p, ul { margin: 2mm 0 4mm; } ul { padding-left: 6mm; }
table { width: 100%; border-collapse: collapse; table-layout: fixed; margin: 4mm 0; font-size: 10pt; }
th, td { border: 1px solid #cbd5e1; padding: 2mm; vertical-align: top; text-align: left; }
th { background: #f1f5f9; font-weight: 600; } thead { display: table-header-group; }
tr { break-inside: avoid; }
pre { white-space: pre-wrap; background: #f1f5f9; padding: 3mm; }
code { font-family: Consolas, "Microsoft YaHei", monospace; }
@media screen { body { padding: 8mm; } }
</style></head><body><main>""" + "\n".join(body) + "</main></body></html>"


def find_edge_executable() -> str | None:
    """Find Edge on PATH or in standard machine/per-user Windows installations."""
    executable = shutil.which("msedge") or shutil.which("microsoft-edge")
    if executable:
        return executable
    for variable in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        root = os.environ.get(variable)
        if root:
            candidate = Path(root) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if candidate.is_file():
                return str(candidate)
    return None


def render_report_pdf(html: str) -> bytes | None:
    """Return None only when Edge is unavailable; isolate each browser export."""
    executable = find_edge_executable()
    if executable is None:
        return None
    with TemporaryDirectory(prefix="learning-report-") as directory:
        root = Path(directory)
        source = root / "report.html"
        target = root / "report.pdf"
        source.write_text(html, encoding="utf-8")
        try:
            subprocess.run([
                executable, "--headless", "--disable-gpu", "--no-first-run",
                "--no-default-browser-check", "--disable-extensions",
                "--no-pdf-header-footer", f"--user-data-dir={root / 'profile'}",
                f"--print-to-pdf={target}", source.as_uri(),
            ], timeout=60, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            pdf = target.read_bytes()
        except FileNotFoundError:
            # Edge may have been removed between discovery and execution.
            if not Path(executable).is_file():
                return None
            raise HTTPException(503, "PDF 导出失败，请稍后重试或下载 Markdown。")
        except subprocess.TimeoutExpired:
            raise HTTPException(504, "PDF 导出超时，请重试或下载 Markdown。")
        except (OSError, subprocess.CalledProcessError):
            raise HTTPException(503, "PDF 导出失败，请稍后重试或下载 Markdown。")
        if not pdf.startswith(b"%PDF-"):
            raise HTTPException(503, "PDF 导出失败：未生成有效 PDF，请重试。")
        return pdf

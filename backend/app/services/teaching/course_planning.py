"""Plan from learning objectives, retrieve each lesson, and verify the resulting lessons."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ...schemas.course_planning import CourseV4Outline
from ...schemas.teaching import CourseOutline, GeneratedCourseLessons
from ..platform import prompts
from .course_evidence import checked_citations, cited_lesson, teaching_terms
from .course_generation import CourseGenerationTimeout, complete_course_text, course_json_object, request_course_json, time_left
from .course_quality import validate_lesson, validate_objectives
from .course_selection import LIGHTWEIGHT_LESSONS, outline_label_key, planning_view
from .course_unit_planning import UNIT_OUTLINE_PROMPT, expand_unit_outline, fake_unit_outline, topic_cards

GROUNDED_BOUNDARY = "核心论断依据所选资料，资料之外的补充标为[通用]。"
GENERAL_BOUNDARY = "仅依据课程标题和目标使用[通用]知识，未核对教材原文。"
_QUOTED_LINE = re.compile(r"(?m)^(?P<text>.+?)[ \t]*\[L\d+\](?P<end>[。.]?)[ \t]*$")


def lesson_count_for(duration_hours: int) -> int:
    """4/8/12 学时分别最多规划 4/6/8 课。"""
    return max(4, min(8, 4 + 2 * ((int(duration_hours) - 4) // 4)))


def _messages(prompt, payload):
    return [{"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]


def _outline_evidence(raw_evidence: list[dict], candidates: list[dict]) -> list[dict]:
    if not candidates:
        raise ValueError("课程主题不在提供的资料范围内")
    for attempt in (raw_evidence, (raw_evidence or [])[:3]):
        if not attempt:
            continue
        try:
            return checked_citations(attempt, candidates)
        except ValueError:
            continue
    first = candidates[0]
    quote = " ".join(first["text"].split())[:120]
    return checked_citations([{"source_id": first["source_id"], "quote": quote}], candidates)


def _outline(raw: dict, count: int, sources: list[dict], schema=CourseOutline) -> CourseOutline:
    outline = schema.model_validate(raw)
    title_key = outline_label_key if isinstance(outline, CourseV4Outline) else str.casefold
    titles = {title_key(item.title) for item in outline.lessons}
    if len(outline.lessons) > count or len(titles) != len(outline.lessons) or "" in titles:
        raise ValueError("课时超过覆盖范围或标题重复")
    topic_ids = set()
    for lesson in outline.lessons:
        validate_objectives(lesson.objectives, lesson.assessment_focus)
        if sources:
            candidates = [source for source in sources if source["topic_id"] == lesson.topic_id]
            if isinstance(outline, CourseV4Outline):
                if not candidates or lesson.topic_id in topic_ids:
                    raise ValueError("课时必须对应所选资料的独立主题")
                by_id = {source["source_id"]: source for source in candidates}
                identifiers = lesson.source_ids or [item.get("source_id") for item in lesson.evidence]
                if any(type(identifier) is not int or identifier not in by_id for identifier in identifiers):
                    raise ValueError("大纲锚点必须属于选定主题")
                # References here are retrieval anchors, not claims attributed to the source.
                lesson.evidence = checked_citations([
                    {"source_id": sid, "quote": " ".join(by_id[sid]["text"].split())[:120]}
                    for sid in dict.fromkeys(identifiers or list(by_id)[:3])
                ], candidates)
                lesson.chapter = lesson.chapter or " ".join(candidates[0]["heading"].split())[:160] or None
                topic_ids.add(lesson.topic_id)
                continue
            if not candidates or lesson.topic_id in topic_ids:
                by_id = {source["source_id"]: source for source in sources}
                matched_src = next(
                    (by_id[ev.get("source_id")] for ev in (lesson.evidence or [])
                     if isinstance(ev, dict) and ev.get("source_id") in by_id and by_id[ev["source_id"]]["topic_id"] not in topic_ids),
                    None,
                )
                if matched_src is not None:
                    lesson.topic_id = matched_src["topic_id"]
                else:
                    fallback_topic = next((s["topic_id"] for s in sources if s["topic_id"] not in topic_ids), None)
                    if fallback_topic is not None:
                        lesson.topic_id = fallback_topic
                candidates = [source for source in sources if source["topic_id"] == lesson.topic_id]
            if lesson.topic_id in topic_ids:
                raise ValueError("每个资料主题只能独立开课一次")
            lesson.evidence = _outline_evidence(lesson.evidence, candidates)
            topic_ids.add(lesson.topic_id)
        elif lesson.topic_id is not None or lesson.evidence or getattr(lesson, "source_ids", []):
            raise ValueError("无资料课程不能假设教材范围")
    return outline


def grounded_outline(*, title, goal, learner_level, duration_hours, subject, sources, introductions,
                     primary, recovery, deadline):
    count = min(lesson_count_for(duration_hours), len({item["topic_id"] for item in sources}))
    messages = _messages(prompts.COURSE_OUTLINE, {
        "title": title, "goal": goal, "learner_level": learner_level or "初学",
        "duration_hours": duration_hours, "lesson_count": count, "subject": subject or "",
        "introductions_for_description_only": introductions, "sources": sources,
    })
    return request_course_json(
        messages, lambda raw: _outline(course_json_object(raw, allow_wrapped=recovery is not None), count, sources),
        primary=primary, recovery=recovery, deadline=deadline,
        failure="课程大纲生成失败或缺少可核对的资料证据，请重试", max_tokens=4800,
    )


def _bounded_v4_messages(prompt, payload):
    messages = _messages(prompt, payload)
    # Reserve part of the input budget for corrective feedback.
    limit = 7680
    if len(messages[1]["content"].encode()) <= limit:
        return messages
    payload = json.loads(messages[1]["content"])
    payload["introductions_for_description_only"] = []
    cards = payload.get("topic_cards", [])
    excerpts = [(card, 3) for card in cards] or [(source, "text") for source in payload.get("sources", [])]
    headings = [(card, 2) for card in cards]
    for strings, minimum in ((excerpts, 20), (headings, 12)):
        while strings and len(_messages(prompt, payload)[1]["content"].encode()) > limit:
            container, key = max(strings, key=lambda field: len(field[0][field[1]].encode()))
            if len(container[key]) <= minimum:
                strings.remove((container, key))
                continue
            container[key] = container[key][:max(minimum, len(container[key]) - 16)]
    messages = _messages(prompt, payload)
    if len(messages[1]["content"].encode()) > limit:
        raise HTTPException(422, "建课偏好过长，请精简学习目标或备注")
    return messages


def topic_draft(topic: str, count: int) -> CourseV4Outline:
    """Plan learning activities only. No claims about the topic or invented references."""
    stages = (
        "识别核心概念", "说明前置条件", "区分相近概念", "写出关键定义",
        "解释基本原理", "描述概念间的关系", "判断必要条件", "构造简单示例",
        "分析典型示例", "写出操作步骤", "解释关键步骤", "检查中间结果",
        "判断适用范围", "分析边界条件", "构造反例", "比较两种方法",
        "识别常见错误", "改写错误示例", "设计自测问题", "验证解题过程",
        "选择应用场景", "设计实践任务", "评估实践结果", "归纳迁移方法",
    )
    topic = " ".join(topic.split())[:200]
    lessons = []
    for i in range(count):
        stage = stages[round(i * (len(stages) - 1) / (count - 1))]
        focus = f"{topic[:24]} · {stage}"
        lessons.append({"title": focus, "objectives": [f"围绕「{topic[:100]}」{stage}"],
                        "assessment_focus": focus, "knowledge_points": [focus]})
    notice = "[通用] 大纲生成超时，已按学习目标提供学习步骤草稿，尚未核对教材。"
    return _outline({"title": topic, "description": notice, "coverage_gaps": [notice],
                     "lessons": lessons}, count, [], schema=CourseV4Outline)


def outline_v4(*, title, goal, spec, subject, sources, introductions, model, deadline) -> CourseV4Outline:
    count = spec.target_lessons
    use_units = count > LIGHTWEIGHT_LESSONS
    if sources:
        count = min(count, len({source["topic_id"] for source in sources}))
    payload = {
        "title": title, "goal": goal, "subject": subject or "",
        "course_spec": spec.model_dump(), "lesson_count": count,
        "introductions_for_description_only": introductions,
    }
    prompt = UNIT_OUTLINE_PROMPT if use_units else prompts.COURSE_V4_OUTLINE
    if use_units:
        payload["topic_cards"] = topic_cards(sources)
    else:
        payload["sources"] = [planning_view(source) for source in sources]
        if spec.pace == "adaptive" and sources:
            prompt += "\n优先考虑符合学习目标的资料主题；其余主题在 coverage_gaps 中说明。"
    messages = _bounded_v4_messages(prompt, payload)
    max_tokens = (1100 + count * 125) if use_units else (1200 + count * 260)

    def parse():
        raw = complete_course_text(model, messages, json_mode=True, max_tokens=max_tokens,
                                   timeout=time_left(deadline))
        time_left(deadline)
        if len(raw.encode()) > (18000 if use_units else 12000):
            raise ValueError("只返回精简的备课大纲，省略讲义正文")
        data = course_json_object(raw, allow_wrapped=True)
        # The planner only chooses a topic. Never consume model-authored evidence
        # or source IDs, even if an old model supplies the retired fields.
        if use_units:
            data = expand_unit_outline(data, count)
        elif sources and isinstance(data.get("lessons"), list):
            for lesson in data["lessons"]:
                if isinstance(lesson, dict):
                    lesson.pop("source_ids", None)
                    lesson.pop("evidence", None)
        plan = _outline(data, count, sources, schema=CourseV4Outline)
        if (sources or use_units) and len(plan.lessons) < count and not plan.coverage_gaps:
            raise ValueError("缩减课数时须说明具体的覆盖缺口，或补足独立主题")
        if not (sources or use_units) and len(plan.lessons) != count:
            raise ValueError("通用课程大纲课时数不符合目标")
        if use_units and sources and not plan.coverage_gaps:
            available = {item["document_id"] for item in sources}
            covered = {item["document_id"] for lesson in plan.lessons for item in lesson.evidence}
            if len(covered) < min(len(available), len(plan.lessons)):
                raise ValueError("优先选择不同资料的主题，或说明未纳入核心资料的原因")
        return plan

    try:
        outline = parse()
    except ValueError as exc:
        if time_left(deadline) < 2.0:
            raise
        reason = str(exc) if type(exc) is ValueError else "大纲 JSON 字段不符合约定"
        messages.append({"role": "user", "content":
                         f"上一版大纲未通过：{reason[:100]}。仅修正该问题并返回完整大纲。"})
        outline = parse()
    for lesson in outline.lessons:
        lesson.knowledge_points = lesson.knowledge_points or [lesson.assessment_focus]
    return outline


def _align_verbatim_citations(content: str, evidence: list[dict], sources: list[dict]) -> tuple[str, list[dict]]:
    """Correct numbering only when a line can be matched verbatim to one allowed source."""
    checked_ids = {row["source_id"] for row in evidence}
    cited_sources = {source["source_id"]: " ".join(source["text"].split()) for source in sources
                     if source["source_id"] in checked_ids}
    expanded = {}

    def align(match: re.Match[str]) -> str:
        line = match["text"].strip().lstrip("> ").rstrip("。.")
        if len(line) < 12 or "[L" in line:
            return match[0]
        matches = [row["source_id"] for row in evidence if line in row["quote"]]
        if not matches:
            candidates = [(identifier, source) for identifier, source in cited_sources.items()
                          if line in source and len(source) <= 200]
            if len(candidates) == 1:
                identifier, source = candidates[0]
                expanded[identifier] = source
                matches = [identifier]
        if len(set(matches)) == 1:
            return f'{match["text"]} [L{matches[0]}]{match["end"]}'
        return match[0]

    content = _QUOTED_LINE.sub(align, content)
    if expanded:
        references = [row for row in evidence if row["source_id"] not in expanded]
        references.extend({"source_id": identifier, "quote": quote} for identifier, quote in expanded.items())
        evidence = checked_citations(references, sources)
    return content, evidence


def _best_sentence(text: str, quote: str) -> str:
    q_terms = teaching_terms(quote or "")
    sents = [s.strip() for s in re.split(r"[。！？\n]+", text) if len(s.strip()) >= 8]
    if q_terms and sents:
        best = max(sents, key=lambda s: len(q_terms & teaching_terms(s)))
        if len(q_terms & teaching_terms(best)) >= 2:
            return " ".join(best.split())[:120]
    return " ".join(text.split())[:120]


def _snap_lesson_evidence(raw_evidence: list[dict], sources: list[dict]) -> list[dict]:
    try:
        return checked_citations(raw_evidence, sources)
    except ValueError:
        by_id = {src["source_id"]: src for src in sources}
        snapped = []
        seen = set()
        for ev in (raw_evidence or [])[:3]:
            if not isinstance(ev, dict) or ev.get("source_id") not in by_id:
                continue
            sid = ev["source_id"]
            if sid in seen:
                continue
            seen.add(sid)
            try:
                snapped.extend(checked_citations([ev], sources))
                continue
            except ValueError:
                pass
            snapped.append({"source_id": sid, "quote": _best_sentence(by_id[sid]["text"], str(ev.get("quote") or ""))})
        if not snapped:
            first = sources[0]
            snapped = [{"source_id": first["source_id"], "quote": " ".join(first["text"].split())[:120]}]
        return checked_citations(snapped, sources)


def _write_batch(outline, lesson_sources, goal, learner_level, offset, *, primary, recovery, deadline, allow_snap=False):
    lessons = outline.lessons[offset:offset + len(lesson_sources)]
    payload = {"course_title": outline.title, "goal": goal, "learner_level": learner_level or "初学",
               "lessons": [
                   {"order_index": index, "title": lesson.title, "objectives": lesson.objectives,
                    "assessment_focus": lesson.assessment_focus, "sources": sources}
                   for index, (lesson, sources) in enumerate(zip(lessons, lesson_sources, strict=True), 1)
               ]}

    def parse(raw):
        result = GeneratedCourseLessons.model_validate(course_json_object(raw, allow_wrapped=recovery is not None))
        items = sorted(result.lessons, key=lambda item: item.order_index)
        if [item.order_index for item in items] != list(range(1, len(lessons) + 1)):
            raise ValueError("课时序号必须完整且唯一")
        for item, planned, sources in zip(items, lessons, lesson_sources, strict=True):
            if not allow_snap and item.title.strip() != planned.title:
                raise ValueError("讲义与大纲课名不一致")
            item.order_index += offset
            item.title = planned.title
            item.objectives = planned.objectives
            if not sources and item.evidence:
                raise ValueError("无资料讲义不能引用不存在的教材")
            if sources:
                item.evidence = _snap_lesson_evidence(item.evidence, sources) if allow_snap else checked_citations(item.evidence, sources)
                valid_ids = {ev["source_id"] for ev in item.evidence}
                if allow_snap:
                    item.content_md = re.sub(
                        r"\[L(\d{1,8})\]",
                        lambda m: m.group(0) if int(m.group(1)) in valid_ids else "",
                        item.content_md,
                    )
                item.content_md, item.evidence = _align_verbatim_citations(item.content_md, item.evidence, sources)
            else:
                item.evidence = []
            validate_lesson(item.content_md, item.objectives, planned.assessment_focus, item.evidence)
            if sources:
                item.content_md = cited_lesson(item.content_md, item.evidence)
        return items

    return request_course_json(
        _messages(prompts.COURSE_CONTENT, payload), parse, primary=primary, recovery=recovery,
        deadline=deadline, failure="讲义未通过学习目标、示例、练习或引用检查，请重试", max_tokens=4600,
    )


def write_lessons(outline, sources, goal, learner_level, *, primary, recovery=None, deadline, allow_snap=False):
    count = len(outline.lessons)
    if count <= 2:
        return _write_batch(outline, sources, goal, learner_level, 0,
                            primary=primary, recovery=recovery, deadline=deadline, allow_snap=allow_snap)
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [pool.submit(copy_context().run, _write_batch,
                            outline, sources[offset:offset + 2], goal, learner_level, offset,
                            primary=primary, recovery=recovery, deadline=deadline, allow_snap=allow_snap)
                for offset in range(0, count, 2)]
        return [item for job in jobs for item in job.result()]


class _LegacyLesson(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")
    title: str = Field(default="", max_length=200)
    order_index: int | None = Field(default=None, ge=1)
    objectives: list[str] = Field(min_length=1, max_length=6)
    content_md: str = Field(default="", max_length=6000)
    key_points: list[str] = Field(default_factory=list, max_length=12)


class _LegacySyllabus(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    description: str = Field(min_length=1, max_length=1000)
    lessons: list[_LegacyLesson] = Field(min_length=3, max_length=10)


def _draft(title, objectives, content="", key_points=None):
    # Keep earlier prose while masking unchecked practice and its solutions.
    content = re.split(r"(?im)^\s*(?:[#*>-]+\s*)*(?:独立练习|微检查|习题|(?:参考)?答案|解析|解答|Answers?|Solutions?)"
                       r"(?=\s*[:：]|\s*$)", content, maxsplit=1)[0].strip()
    status = "已有讲义草稿，尚未通过教学质量检查。" if len(content) >= 40 else "讲义暂未生成。"
    return {"title": title, "objectives": objectives,
            "content_md": f"> {GENERAL_BOUNDARY}\n\n> {status}\n\n{content}",
            "knowledge_points": [{"name": name, "summary": objectives[0], "importance": 3}
                                 for name in key_points or [title]]}


def general_course_plan(body, *, primary, deadline):
    title = body.title or body.textbook_title or (body.goal or "")[:200]
    goal = body.goal or f"建立对{title}的系统理解"
    count = lesson_count_for(body.duration_hours)
    context = {"title": title, "goal": goal, "learner_level": body.learner_level or "初学",
               "duration_hours": body.duration_hours, "lesson_count": count, "sources": []}
    partial = None

    def parse(raw):
        nonlocal partial
        obj = course_json_object(raw, allow_wrapped=True)
        try:
            return _outline(obj, count, [])
        except ValueError:
            lessons = obj.get("lessons")
            if not isinstance(lessons, list) or not any(
                isinstance(lesson, dict) and "content_md" in lesson for lesson in lessons
            ):
                raise
            # Older combined responses remain available as explicitly unverified reading drafts.
            syllabus = _LegacySyllabus.model_validate(obj)
            found = {}
            for lesson in syllabus.lessons:
                if lesson.title:
                    found.setdefault(lesson.title.casefold(), lesson)
            syllabus.lessons = list(found.values())
            order = [lesson.order_index for lesson in syllabus.lessons]
            if (not 3 <= len(order) <= count or (any(order) and order != list(range(1, len(order) + 1)))
                    or any(not all(lesson.objectives) for lesson in syllabus.lessons)):
                raise ValueError("章节数量、顺序或目标不符合要求")
            complete = sum(len(lesson.content_md) >= 40 for lesson in syllabus.lessons)
            if complete and (partial is None or complete > partial[0]):
                partial = (complete, syllabus)
            if complete == len(syllabus.lessons):
                return syllabus
            raise ValueError("讲义正文不完整")

    try:
        outline = request_course_json(
            _messages(prompts.COURSE_OUTLINE, context), parse, primary=primary, recovery=primary,
            deadline=deadline, failure="课程大纲或讲义暂未生成，请稍后重试", max_tokens=8192,
            primary_timeout=90, recovery_timeout=25,
        )
    except HTTPException as exc:
        if exc.status_code != 502 or partial is None:
            raise
        outline = partial[1]

    if isinstance(outline, _LegacySyllabus):
        items = [_draft(item.title, item.objectives, item.content_md, item.key_points) for item in outline.lessons]
        degraded = True
    else:
        try:
            generated = write_lessons(outline, [[] for _ in outline.lessons], goal, body.learner_level,
                                      primary=primary, recovery=primary, deadline=deadline)
            items = [{"title": item.title, "objectives": item.objectives,
                      "content_md": f"> {GENERAL_BOUNDARY}\n\n{item.content_md}",
                      "knowledge_points": [{"name": planned.assessment_focus, "summary": item.objectives[0],
                                            "importance": 3}]}
                     for item, planned in zip(generated, outline.lessons, strict=True)]
            degraded = False
        except (HTTPException, CourseGenerationTimeout) as exc:
            if isinstance(exc, HTTPException) and exc.status_code not in {502, 503}:
                raise
            items = [_draft(item.title, item.objectives) for item in outline.lessons]
            degraded = True
    return {"title": title, "description": outline.description, "scope_boundary": GENERAL_BOUNDARY,
            "coverage_gaps": getattr(outline, "coverage_gaps", []), "lessons": items,
            "degraded": degraded, "partial_fallback": degraded}


def fake_course_response(task, messages):
    if "任务：课程大纲" in task:
        payload = json.loads(messages[1]["content"])
        if "topic_cards" in payload:
            return json.dumps(fake_unit_outline(payload), ensure_ascii=False)
        count = max(1, min(8, int(payload.get("lesson_count", 4))))
        title = payload.get("title") or payload.get("goal") or "课程"
        topics = {}
        for source in payload.get("sources", []):
            topics.setdefault(source["topic_id"], source)
        general = ("基本对象", "常用记号", "定义和判定", "典型推导", "反例分析", "综合题目", "迁移应用", "独立自检")
        lessons = []
        for index in range(count):
            if topics:
                topic_id, source = list(topics.items())[index]
                label = str(source.get("heading") or source["text"].splitlines()[0]).strip(" #").rstrip("。")[:36]
                evidence = fake_course_evidence({"sources": [source]}) if "source_id" in source else []
            else:
                topic_id, label, evidence = None, f"{title[:24]}{general[index]}", []
            lessons.append({"title": f"第 {index + 1} 课：{label}", "objectives": [f"说明{label}的适用条件"],
                            "assessment_focus": label, "topic_id": topic_id, "evidence": evidence})
        description = "（测试模式）按学习目标与先修条件规划课程。"
        return json.dumps({"title": f"（测试）{title}课程"[:200], "description": description, "lessons": lessons},
                          ensure_ascii=False)
    if "任务：课时内容" in task:
        payload = json.loads(messages[1]["content"])
        lessons = []
        for item in payload["lessons"]:
            focus = item["assessment_focus"]
            evidence = fake_course_evidence(item)
            claim = f'> {evidence[0]["quote"]} [L{evidence[0]["source_id"]}]' if evidence else ""
            content = (
                f"# {item['title']}\n\n## 核心概念\n{claim}\n"
                f"[通用] 针对{focus}先列出已知条件，再逐项解释所用规则为什么适用于题面。\n\n"
                "## 完整示例\n[通用]\n"
                "输入：给定直角三角形两直角边分别为 3 和 4。\n"
                "步骤：确认是直角三角形，将两个直角边代入 $a^2+b^2=c^2$ 并计算平方和。\n"
                "结果：平方和为 25，斜边长度为 5。\n\n"
                "## 易错点\n仅凭题目的标题作判断会忽略条件，应先检查给定数据。\n\n"
                f"## 独立练习\n给定两边长为 5 和 12、夹角为 60 度的三角形，说明{focus}含有哪些适用条件。\n"
            )
            lessons.append({**item, "content_md": content, "evidence": evidence})
        return json.dumps({"lessons": lessons}, ensure_ascii=False)


def fake_course_evidence(payload, index=0):
    sources = payload.get("sources", [])
    if not sources:
        return []
    source = sources[index % len(sources)]
    return [{"source_id": source["source_id"], "quote": " ".join(source["text"].split())[:35]}]

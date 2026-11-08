#!/usr/bin/env python
"""AI-learner 端到端验收脚本（发版前回归，只读写 HTTP API）。

前置条件
--------
1. 服务已启动且可访问（默认 http://127.0.0.1:8000）：
       .venv\\Scripts\\python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
2. 用项目 venv 运行；只依赖 httpx（已随项目安装）：
       .venv\\Scripts\\python scripts\\acceptance_e2e.py
   脚本直连 --base-url（trust_env=False，忽略系统代理），避免本机代理把连接失败改写成 HTTP 502。
3. 数据：至少 1 份资料、1 份纯客观题（单选/判断）quiz；课程/论文/对比/归档为空时对应项 SKIP。
4. 完整模式需要 DEEPSEEK_API_KEY：对话项恰好发起 1 次真实模型调用；--skip-llm 跳过该项。
   Tavily 可选：/api/search/web 未配置（HTTP 503）时该项 SKIP，配置后发起 1 次真实检索。

副作用
------
- 自测项会真实提交 1 次作答：新增 attempt；答错会刷新错题复习项。建议在验收库上运行。
- 自测优先选择纯客观题 quiz（allow_ai=False），避免判分再触发模型调用。
- 对话项会创建 1 个临时会话，检查结束后尽力删除；--skip-llm 时不创建。

用法
----
    .venv\\Scripts\\python scripts\\acceptance_e2e.py
    .venv\\Scripts\\python scripts\\acceptance_e2e.py --skip-llm
    .venv\\Scripts\\python scripts\\acceptance_e2e.py --base-url http://127.0.0.1:8001 --json > acceptance.json

退出码：0 = 无 FAIL（允许 SKIP）；1 = 存在 FAIL（含服务不可达）；2 = 参数或地址错误。
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterator
from urllib.parse import quote

import httpx

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
OBJECTIVE_TYPES = {"single_choice", "true_false"}
KNOWN_QUESTION_TYPES = OBJECTIVE_TYPES | {"short_answer", "calculation"}
PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"


class CheckFailure(Exception):
    """检查项失败（业务/契约不符）。"""


class SkipCheck(Exception):
    """检查项因前置数据或配置缺失而跳过。"""


@dataclass
class Context:
    client: httpx.Client
    base_url: str
    skip_llm: bool
    expect_version: str
    service_up: bool = True


@dataclass
class Result:
    name: str
    status: str
    detail: str
    duration_ms: float


CheckFn = Callable[[Context], tuple[str, str]]


# ---------------------------------------------------------------------------
# HTTP / 断言小工具
# ---------------------------------------------------------------------------

def _snippet(resp: httpx.Response, limit: int = 180) -> str:
    try:
        text = " ".join(resp.text.split())
    except Exception:  # pragma: no cover - 响应体不可读时只做兜底
        return "<无法读取响应>"
    return text[:limit] + ("..." if len(text) > limit else "")


def _read_json(resp: httpx.Response, where: str) -> Any:
    try:
        return resp.json()
    except ValueError as exc:
        raise CheckFailure(
            f"{where} 返回非 JSON（HTTP {resp.status_code}）：{_snippet(resp)}"
        ) from exc


def request(
    ctx: Context,
    method: str,
    path: str,
    *,
    expected: int | tuple[int, ...] = 200,
    **kwargs: Any,
) -> httpx.Response:
    allowed = (expected,) if isinstance(expected, int) else tuple(expected)
    try:
        resp = ctx.client.request(method, path, **kwargs)
    except httpx.HTTPError as exc:
        raise CheckFailure(f"{method} {path} 请求失败：{type(exc).__name__}: {exc}") from exc
    if resp.status_code not in allowed:
        raise CheckFailure(f"{method} {path} -> HTTP {resp.status_code}: {_snippet(resp)}")
    return resp


def get_json(ctx: Context, path: str, **kwargs: Any) -> Any:
    resp = request(ctx, "GET", path, **kwargs)
    return _read_json(resp, f"GET {path}")


def post_json(ctx: Context, path: str, **kwargs: Any) -> Any:
    resp = request(ctx, "POST", path, **kwargs)
    return _read_json(resp, f"POST {path}")


def put_json(ctx: Context, path: str, **kwargs: Any) -> Any:
    resp = request(ctx, "PUT", path, **kwargs)
    return _read_json(resp, f"PUT {path}")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CheckFailure(message)


def require_fields(data: Any, fields: list[str] | tuple[str, ...], where: str) -> None:
    require(isinstance(data, dict), f"{where} 应为对象，实际为 {type(data).__name__}")
    missing = [field for field in fields if field not in data]
    require(not missing, f"{where} 缺少字段 {missing}")


def require_int(value: Any, where: str, *, minimum: int | None = None,
                maximum: int | None = None) -> int:
    require(isinstance(value, int) and not isinstance(value, bool),
            f"{where} 应为整数，实际为 {value!r}")
    if minimum is not None:
        require(value >= minimum, f"{where}={value} 小于 {minimum}")
    if maximum is not None:
        require(value <= maximum, f"{where}={value} 大于 {maximum}")
    return value


def require_number(value: Any, where: str, *, minimum: float | None = None,
                   maximum: float | None = None) -> float:
    require(isinstance(value, (int, float)) and not isinstance(value, bool),
            f"{where} 应为数字，实际为 {value!r}")
    number = float(value)
    if minimum is not None:
        require(number >= minimum, f"{where}={number} 小于 {minimum}")
    if maximum is not None:
        require(number <= maximum, f"{where}={number} 大于 {maximum}")
    return number


def _id(value: Any, where: str) -> str:
    require(isinstance(value, str) and bool(value.strip()), f"{where} 应为非空字符串")
    return value


# ---------------------------------------------------------------------------
# 1. 健康检查 / 版本号
# ---------------------------------------------------------------------------

def check_health(ctx: Context) -> tuple[str, str]:
    try:
        resp = ctx.client.get("/api/health", timeout=15.0)
    except httpx.HTTPError as exc:
        ctx.service_up = False
        raise CheckFailure(f"服务不可达（{ctx.base_url}）：{type(exc).__name__}: {exc}") from exc

    require(resp.status_code == 200, f"GET /api/health -> HTTP {resp.status_code}: {_snippet(resp)}")
    data = _read_json(resp, "GET /api/health")
    require_fields(data, ["status", "version", "llm", "search", "embeddings"], "health")
    require(data["status"] == "ok", f"health.status={data['status']!r}，期望 'ok'")

    version = data["version"]
    require(isinstance(version, str) and bool(version.strip()), "health.version 为空")
    version = version.strip()

    require_fields(data["llm"], ["configured"], "health.llm")
    require_fields(data["search"], ["tavily_configured"], "health.search")
    require_fields(data["embeddings"], ["mode"], "health.embeddings")

    # FastAPI 应用版本与 HealthOut.version 必须一致，避免发版漏改其中一个。
    version_note = "，OpenAPI 未校验"
    try:
        spec = ctx.client.get("/openapi.json", timeout=15.0)
        if spec.status_code == 200:
            info = _read_json(spec, "GET /openapi.json").get("info") or {}
            api_version = info.get("version")
            require(api_version == version,
                    f"版本号不一致：health.version={version}，OpenAPI info.version={api_version}")
            version_note = "，OpenAPI 一致"
    except httpx.HTTPError:
        pass

    if ctx.expect_version:
        require(version == ctx.expect_version,
                f"版本号={version}，期望 {ctx.expect_version}（--expect-version）")

    llm_configured = bool(data["llm"]["configured"])
    tavily_configured = bool(data["search"]["tavily_configured"])
    embeddings_mode = data["embeddings"]["mode"]
    detail = (
        f"version={version}{version_note}；llm={'on' if llm_configured else 'off'}；"
        f"tavily={'on' if tavily_configured else 'off'}；emb={embeddings_mode}"
    )
    if not ctx.skip_llm and not llm_configured:
        detail += "；注意：DEEPSEEK_API_KEY 未配置，对话项将失败"
    return PASS, detail


# ---------------------------------------------------------------------------
# 2. 资料库列表 + 统计
# ---------------------------------------------------------------------------

def check_library(ctx: Context) -> tuple[str, str]:
    documents = get_json(ctx, "/api/documents", params={"limit": 500})
    require(isinstance(documents, list), "GET /api/documents 应返回数组")
    require(len(documents) > 0, "资料库为空：至少需要 1 份资料")

    statuses: dict[str, int] = {}
    for index, document in enumerate(documents):
        where = f"documents[{index}]"
        require_fields(document, ["id", "title", "status", "source_type"], where)
        _id(document["id"], f"{where}.id")
        require(isinstance(document["title"], str) and document["title"].strip(),
                f"{where}.title 为空")
        require(document["status"] in {"processing", "ready", "failed"},
                f"{where}.status={document['status']!r} 非法")
        statuses[document["status"]] = statuses.get(document["status"], 0) + 1

    stats = get_json(ctx, "/api/stats")
    stat_fields = ["subjects", "documents", "chunks", "quizzes", "review_due", "cards"]
    require_fields(stats, stat_fields, "stats")
    for field in stat_fields:
        require_int(stats[field], f"stats.{field}", minimum=0)
    if len(documents) < 500:
        require(stats["documents"] == len(documents),
                f"stats.documents={stats['documents']} 与资料列表 {len(documents)} 不一致")

    detail = (
        f"docs={len(documents)}（ready={statuses.get('ready', 0)}）；"
        f"chunks={stats['chunks']}；quizzes={stats['quizzes']}；review_due={stats['review_due']}"
    )
    return PASS, detail


# ---------------------------------------------------------------------------
# 3. 今日任务结构
# ---------------------------------------------------------------------------

def check_today(ctx: Context) -> tuple[str, str]:
    data = get_json(ctx, "/api/today")
    require_fields(
        data,
        ["date", "generated_at", "total", "estimated_minutes",
         "reviews", "words", "knowledge_points", "completed"],
        "today",
    )
    date = data["date"]
    require(isinstance(date, str) and len(date) == 10 and date[4] == "-" and date[7] == "-",
            f"today.date={date!r} 不是 YYYY-MM-DD")
    require(isinstance(data["generated_at"], str) and bool(data["generated_at"]),
            "today.generated_at 为空")
    total = require_int(data["total"], "today.total", minimum=0)
    estimated = require_int(data["estimated_minutes"], "today.estimated_minutes", minimum=0)
    require(isinstance(data["completed"], bool), "today.completed 应为布尔值")

    categories = ["reviews", "words", "knowledge_points"]
    counts: list[int] = []
    minutes: list[int] = []
    for name in categories:
        category = data[name]
        where = f"today.{name}"
        require_fields(category, ["count", "estimated_minutes", "entry_url", "items"], where)
        count = require_int(category["count"], f"{where}.count", minimum=0)
        category_minutes = require_int(category["estimated_minutes"],
                                       f"{where}.estimated_minutes", minimum=0)
        require(isinstance(category["entry_url"], str) and category["entry_url"].startswith("/"),
                f"{where}.entry_url 应为站内路径")
        require(isinstance(category["items"], list), f"{where}.items 应为数组")
        require(len(category["items"]) == count,
                f"{where}.count={count} 与 items 数量 {len(category['items'])} 不一致")
        for index, item in enumerate(category["items"]):
            require_fields(item, ["id", "title", "entry_url"], f"{where}.items[{index}]")
        counts.append(count)
        minutes.append(category_minutes)

    require(total == sum(counts), f"today.total={total} 与各分类之和 {sum(counts)} 不一致")
    require(estimated == sum(minutes),
            f"today.estimated_minutes={estimated} 与各分类之和 {sum(minutes)} 不一致")

    detail = (
        f"date={date} total={total} est={estimated}m；"
        f"reviews={data['reviews']['count']} words={data['words']['count']} "
        f"kp={data['knowledge_points']['count']}"
    )
    return PASS, detail


# ---------------------------------------------------------------------------
# 4. 学习者档案 GET/PUT 往返
# ---------------------------------------------------------------------------

def check_profile(ctx: Context) -> tuple[str, str]:
    current = get_json(ctx, "/api/profile")
    require_fields(current, ["goal", "level", "preference", "daily_minutes"], "profile")
    require(current["goal"] in {"期末", "四六级", "考研"}, f"profile.goal={current['goal']!r} 非法")
    require(isinstance(current["level"], str) and bool(current["level"].strip()),
            "profile.level 为空")
    require(current["preference"] in {"先思路", "直接答案"},
            f"profile.preference={current['preference']!r} 非法")
    require_int(current["daily_minutes"], "profile.daily_minutes", minimum=1, maximum=1440)

    # 用原值 PUT，验证往返又不改变用户数据。
    updated = put_json(ctx, "/api/profile", json=current)
    require(updated == current, "PUT /api/profile 返回内容与提交不一致")
    reloaded = get_json(ctx, "/api/profile")
    require(reloaded == current, "PUT 后 GET /api/profile 与提交不一致")

    detail = (
        f"goal={current['goal']} level={current['level']} "
        f"preference={current['preference']} daily={current['daily_minutes']}；往返一致"
    )
    return PASS, detail


# ---------------------------------------------------------------------------
# 5. 自测：列表取一份 -> 详情 -> 随机作答提交
# ---------------------------------------------------------------------------

def check_quiz(ctx: Context) -> tuple[str, str]:
    quizzes = get_json(ctx, "/api/quizzes", params={"limit": 100})
    require(isinstance(quizzes, list), "GET /api/quizzes 应返回数组")
    require(len(quizzes) > 0, "quiz 列表为空")
    for index, summary in enumerate(quizzes):
        require_fields(summary, ["id", "title", "created_at", "question_count", "last_score"],
                       f"quizzes[{index}]")
        require_int(summary["question_count"], f"quizzes[{index}].question_count", minimum=0)

    candidates = [item for item in quizzes if int(item["question_count"] or 0) > 0]
    if not candidates:
        raise SkipCheck("现有 quiz 均无题目，无法验证详情与提交")

    # 优先题目最少的纯客观题 quiz，避免简答题判分触发额外模型调用。
    candidates.sort(key=lambda item: int(item["question_count"]))
    selected: dict[str, Any] | None = None
    for summary in candidates[:10]:
        quiz_id = quote(_id(summary["id"], "quizzes[].id"), safe="")
        try:
            detail = get_json(ctx, f"/api/quizzes/{quiz_id}")
        except CheckFailure as exc:
            if "HTTP 404" in str(exc):
                continue
            raise
        questions = detail.get("questions")
        if isinstance(questions, list) and questions and all(
            isinstance(question, dict) and question.get("type") in OBJECTIVE_TYPES
            for question in questions
        ):
            selected = detail
            break
    if selected is None:
        raise SkipCheck("未找到纯客观题 quiz（避免简答题判分触发额外模型调用）")

    quiz_id = _id(selected.get("id"), "quiz.id")
    require_fields(selected, ["id", "title", "created_at", "questions"], "quiz")
    questions = selected["questions"]
    require(isinstance(questions, list) and len(questions) > 0, "quiz.questions 为空")
    question_ids: set[str] = set()
    for index, question in enumerate(questions):
        where = f"quiz.questions[{index}]"
        require_fields(question, ["id", "ordinal", "type", "stem", "options"], where)
        question_id = _id(question["id"], f"{where}.id")
        require(question_id not in question_ids, f"{where}.id 重复")
        question_ids.add(question_id)
        require(question["type"] in KNOWN_QUESTION_TYPES, f"{where}.type 非法")
        require("answer" not in question and "explanation" not in question,
                f"{where} 不应返回答案/解析（答案泄漏）")
        require(isinstance(question["options"], list) and bool(question["options"]),
                f"{where}.options 为空")
        keys: set[str] = set()
        for option in question["options"]:
            require_fields(option, ["key", "text"], f"{where}.options[]")
            require(_id(option["key"], f"{where}.options[].key") not in keys,
                    f"{where}.options key 重复")
            keys.add(option["key"])

    rng = random.Random()
    answers = [
        {"question_id": question["id"], "answer": rng.choice([option["key"] for option in question["options"]])}
        for question in questions
    ]
    submitted = post_json(
        ctx,
        f"/api/quizzes/{quote(quiz_id, safe='')}/submit",
        json={"answers": answers, "allow_ai": False},
    )
    require_fields(
        submitted,
        ["quiz_id", "score", "correct_count", "total", "results"],
        "quiz.submit",
    )
    require(submitted["quiz_id"] == quiz_id, "submit 返回的 quiz_id 不一致")
    score = require_number(submitted["score"], "submit.score", minimum=0, maximum=100)
    total = require_int(submitted["total"], "submit.total", minimum=1)
    correct_count = require_int(submitted["correct_count"], "submit.correct_count", minimum=0)
    attempt_id = submitted.get("attempt_id")
    if attempt_id is not None:
        _id(attempt_id, "submit.attempt_id")
    graded = submitted.get("graded_count")
    pending = submitted.get("pending_count")
    if graded is not None:
        require_int(graded, "submit.graded_count", minimum=0)
    if pending is not None:
        require_int(pending, "submit.pending_count", minimum=0)
    if graded is not None and pending is not None:
        require(graded + pending == total, "submit.graded_count + pending_count != total")
    require(total == len(questions), f"submit.total={total} 与题目数 {len(questions)} 不一致")
    require(correct_count <= total, "submit.correct_count 大于 total")
    if pending is not None:
        require(pending == 0, f"客观题不应有未判分项（pending={pending}）")

    results = submitted["results"]
    require(isinstance(results, list), "submit.results 应为数组")
    require(len(results) == total, f"submit.results 数量 {len(results)} != total {total}")
    correct_sum = 0
    for index, result in enumerate(results):
        where = f"submit.results[{index}]"
        require_fields(
            result,
            ["question_id", "correct", "your_answer", "score",
             "correct_answer", "explanation"],
            where,
        )
        require(result["question_id"] in question_ids, f"{where}.question_id 不属于本测验")
        require(isinstance(result["correct"], bool), f"{where}.correct 应为布尔值")
        require_number(result["score"], f"{where}.score", minimum=0, maximum=100)
        require(isinstance(result["correct_answer"], str) and result["correct_answer"].strip(),
                f"{where}.correct_answer 为空")
        # 新版契约新增字段：存在时校验，兼容旧版服务。
        if "grading_status" in result:
            require(result["grading_status"] in {"graded", "pending"},
                    f"{where}.grading_status 非法")
            require(result["grading_status"] == "graded",
                    f"{where}.grading_status 应为 graded")
        if "answer_source" in result:
            require(result["answer_source"] in {"official", "ai", "none", "user", "builtin"},
                    f"{where}.answer_source 非法")
        if "reference_answer" in result:
            require(isinstance(result["reference_answer"], str),
                    f"{where}.reference_answer 应为字符串")
        correct_sum += int(result["correct"])
    require(correct_sum == correct_count,
            f"submit.correct_count={correct_count} 与 results 统计 {correct_sum} 不一致")

    # 提交后 last_attempt 应立即可见。
    after = get_json(ctx, f"/api/quizzes/{quote(quiz_id, safe='')}")
    last = after.get("last_attempt")
    require(isinstance(last, dict), "提交后 quiz.last_attempt 为空")
    last_id = _id(last.get("id"), "last_attempt.id")
    if attempt_id is not None:
        require(last_id == attempt_id, "提交后 last_attempt.id 与 attempt_id 不一致")
    last_score = require_number(last.get("score"), "last_attempt.score", minimum=0, maximum=100)
    require(abs(last_score - score) < 1e-6, "last_attempt.score 与提交分数不一致")
    require(last.get("total") == total, "last_attempt.total 与提交 total 不一致")

    detail = (
        f"quiz={quiz_id[:8]} q={total} score={score:g} "
        f"correct={correct_count}/{total}；last_attempt 已更新"
    )
    return PASS, detail


# ---------------------------------------------------------------------------
# 6. 课程：列表 / 详情 / 进度
# ---------------------------------------------------------------------------

def check_courses(ctx: Context) -> tuple[str, str]:
    courses = get_json(ctx, "/api/courses")
    require(isinstance(courses, list), "GET /api/courses 应返回数组")
    if not courses:
        raise SkipCheck("课程列表为空（暂无课程数据）")
    for index, course in enumerate(courses):
        require_fields(
            course,
            ["id", "title", "total_lessons", "completed_lessons", "percent",
             "status", "progress", "stable_version", "source_document_ids"],
            f"courses[{index}]",
        )
        require_int(course["total_lessons"], f"courses[{index}].total_lessons", minimum=0)

    course = courses[0]
    course_id = _id(course["id"], "course.id")
    detail_data = get_json(ctx, f"/api/courses/{quote(course_id, safe='')}")
    require_fields(
        detail_data,
        ["id", "title", "lessons", "total_lessons", "status", "progress", "stable_version"],
        "course.detail",
    )
    lessons = detail_data["lessons"]
    require(isinstance(lessons, list) and bool(lessons), "course.detail.lessons 为空")
    require(detail_data["total_lessons"] == len(lessons),
            f"course.total_lessons={detail_data['total_lessons']} 与 lessons 数量 {len(lessons)} 不一致")
    order_indexes: list[int] = []
    for index, lesson in enumerate(lessons):
        where = f"course.lessons[{index}]"
        require_fields(
            lesson,
            ["id", "course_id", "order_index", "title", "objectives", "content_md",
             "status", "quiz_id", "estimated_minutes", "stable_version"],
            where,
        )
        order_indexes.append(require_int(lesson["order_index"], f"{where}.order_index", minimum=1))
        require(lesson["course_id"] == course_id, f"{where}.course_id 不一致")
        require(isinstance(lesson["objectives"], list), f"{where}.objectives 应为数组")
        require(isinstance(lesson["content_md"], str) and bool(lesson["content_md"].strip()),
                f"{where}.content_md 为空")
    require(sorted(order_indexes) == list(range(1, len(lessons) + 1)),
            "course.lessons.order_index 不是连续的 1..N")

    progress = get_json(ctx, f"/api/courses/{quote(course_id, safe='')}/progress")
    require_fields(
        progress,
        ["stable_version", "course_id", "total", "completed", "in_progress",
         "not_started", "needs_review", "percent", "next_lesson", "status"],
        "course.progress",
    )
    require(progress["course_id"] == course_id, "course.progress.course_id 不一致")
    total = require_int(progress["total"], "course.progress.total", minimum=0)
    buckets = [
        require_int(progress["completed"], "course.progress.completed", minimum=0),
        require_int(progress["in_progress"], "course.progress.in_progress", minimum=0),
        require_int(progress["not_started"], "course.progress.not_started", minimum=0),
        require_int(progress["needs_review"], "course.progress.needs_review", minimum=0),
    ]
    require(total == len(lessons), f"course.progress.total={total} 与 lessons {len(lessons)} 不一致")
    require(sum(buckets) == total, f"course.progress 分桶之和 {sum(buckets)} != total {total}")
    require_number(progress["percent"], "course.progress.percent", minimum=0, maximum=100)
    require(progress["next_lesson"] is None or isinstance(progress["next_lesson"], dict),
            "course.progress.next_lesson 应为对象或 null")

    detail = (
        f"courses={len(courses)} course={course_id[:8]} lessons={len(lessons)} "
        f"progress={progress['completed']}/{total} status={progress['status']}"
    )
    return PASS, detail


# ---------------------------------------------------------------------------
# 7. 论文分析列表
# ---------------------------------------------------------------------------

def check_papers(ctx: Context) -> tuple[str, str]:
    data = get_json(ctx, "/api/papers")
    require_fields(data, ["items", "total"], "papers")
    items = data["items"]
    total = require_int(data["total"], "papers.total", minimum=0)
    require(isinstance(items, list), "papers.items 应为数组")
    if not items:
        if total > 0:
            raise CheckFailure(f"papers.total={total} 但 items 为空")
        raise SkipCheck("论文分析列表为空（暂无论文数据）")
    require(total >= len(items), f"papers.total={total} 小于 items 数量 {len(items)}")
    for index, item in enumerate(items):
        where = f"papers.items[{index}]"
        require_fields(item, ["id", "title", "analysis", "created_at"], where)
        _id(item["id"], f"{where}.id")
        analysis = item["analysis"]
        require_fields(
            analysis,
            ["research_question", "methods", "data_and_experiments",
             "main_findings", "limitations", "reproducibility", "glossary", "key_formulas"],
            f"{where}.analysis",
        )
        for field in ("research_question", "methods", "data_and_experiments"):
            require(isinstance(analysis[field], str) and bool(analysis[field].strip()),
                    f"{where}.analysis.{field} 为空")
        require(isinstance(analysis["main_findings"], list), f"{where}.analysis.main_findings 应为数组")

    detail = f"items={len(items)} total={total}"
    return PASS, detail


# ---------------------------------------------------------------------------
# 8. 论文对比列表
# ---------------------------------------------------------------------------

def check_paper_comparisons(ctx: Context) -> tuple[str, str]:
    data = get_json(ctx, "/api/papers/comparisons")
    require_fields(data, ["items", "total"], "paper_comparisons")
    items = data["items"]
    total = require_int(data["total"], "paper_comparisons.total", minimum=0)
    require(isinstance(items, list), "paper_comparisons.items 应为数组")
    if not items:
        if total > 0:
            raise CheckFailure(f"paper_comparisons.total={total} 但 items 为空")
        raise SkipCheck("论文对比列表为空（暂无对比数据）")
    require(total >= len(items), f"paper_comparisons.total={total} 小于 items 数量 {len(items)}")
    for index, item in enumerate(items):
        where = f"paper_comparisons.items[{index}]"
        require_fields(
            item, ["id", "title", "created_at", "papers", "rows", "review", "warnings"], where
        )
        _id(item["id"], f"{where}.id")
        require(isinstance(item["papers"], list) and len(item["papers"]) >= 2,
                f"{where}.papers 至少需要 2 篇")
        require(isinstance(item["rows"], list) and len(item["rows"]) == 6,
                f"{where}.rows 应为 6 行，实际 {len(item['rows']) if isinstance(item['rows'], list) else '非数组'}")
        require(isinstance(item["review"], dict), f"{where}.review 应为对象")

    detail = f"items={len(items)} total={total}"
    return PASS, detail


# ---------------------------------------------------------------------------
# 9. 学科归档任务列表（缺接口时回退学科归档历史）
# ---------------------------------------------------------------------------

def _validate_archive_page(data: Any, where: str) -> tuple[int, str]:
    require_fields(data, ["items", "total"], where)
    items = data["items"]
    total = require_int(data["total"], f"{where}.total", minimum=0)
    require(isinstance(items, list), f"{where}.items 应为数组")
    require(len(items) <= total, f"{where}.total={total} 小于 items 数量 {len(items)}")
    latest = "-"
    for index, item in enumerate(items):
        item_where = f"{where}.items[{index}]"
        require_fields(item, ["id", "subject_id", "status", "progress", "created_at"], item_where)
        _id(item["id"], f"{item_where}.id")
        require(item["status"] in {"queued", "running", "ready", "failed"},
                f"{item_where}.status={item['status']!r} 非法")
        require_int(item["progress"], f"{item_where}.progress", minimum=0, maximum=100)
        if index == 0:
            latest = str(item["status"])
    return total, latest


def check_archive(ctx: Context) -> tuple[str, str]:
    resp = request(ctx, "GET", "/api/archive/jobs", expected=(200, 404))
    if resp.status_code == 200:
        data = _read_json(resp, "GET /api/archive/jobs")
        total, latest = _validate_archive_page(data, "archive_jobs")
        return PASS, f"jobs={total} latest_status={latest}（/api/archive/jobs）"

    subjects = get_json(ctx, "/api/subjects")
    require(isinstance(subjects, list), "GET /api/subjects 应返回数组")
    if not subjects:
        raise SkipCheck("归档接口不存在（/api/archive/jobs 404），且无学科可查归档历史")

    subject_id = quote(_id(subjects[0].get("id"), "subjects[0].id"), safe="")
    fallback = request(
        ctx, "GET", f"/api/subjects/{subject_id}/archives", expected=(200, 404)
    )
    if fallback.status_code == 404:
        raise SkipCheck("归档接口不存在（/api/archive/jobs 与学科归档历史均 404）")

    data = _read_json(fallback, "GET /api/subjects/{id}/archives")
    require(isinstance(data, list), "学科归档历史应返回数组")
    for index, item in enumerate(data):
        where = f"subject_archives[{index}]"
        require_fields(item, ["id", "subject_id", "status", "progress", "created_at"], where)
        require(item["status"] in {"queued", "running", "ready", "failed"},
                f"{where}.status={item['status']!r} 非法")
        require_int(item["progress"], f"{where}.progress", minimum=0, maximum=100)
    latest = data[0]["status"] if data else "-"
    return PASS, f"jobs={len(data)} latest_status={latest}（archive/jobs 404，回退学科归档历史）"


# ---------------------------------------------------------------------------
# 10. 搜索接口（Tavily 可选）
# ---------------------------------------------------------------------------

def check_search(ctx: Context) -> tuple[str, str]:
    resp = request(
        ctx,
        "POST",
        "/api/search/web",
        expected=(200, 503),
        json={"query": "FastAPI documentation", "max_results": 3},
    )
    if resp.status_code == 503:
        detail = "Tavily 未配置（HTTP 503）：" + _snippet(resp, 100)
        raise SkipCheck(detail)

    data = _read_json(resp, "POST /api/search/web")
    require_fields(data, ["results"], "search.web")
    results = data["results"]
    require(isinstance(results, list), "search.web.results 应为数组")
    for index, result in enumerate(results):
        where = f"search.web.results[{index}]"
        require_fields(result, ["title", "url", "snippet", "score"], where)
        require(isinstance(result["url"], str) and result["url"].startswith(("http://", "https://")),
                f"{where}.url 应为 HTTP(S) 链接")
        require_number(result["score"], f"{where}.score")

    detail = f"results={len(results)}；Tavily 已配置，发起 1 次检索"
    return PASS, detail


# ---------------------------------------------------------------------------
# 11. 对话 SSE：stage -> delta -> done（唯一真实模型调用）
# ---------------------------------------------------------------------------

def _iter_sse(lines: Iterator[str]) -> Iterator[tuple[str, str]]:
    event: str | None = None
    data: list[str] = []
    for line in lines:
        if line == "":
            if event is not None:
                yield event, "\n".join(data)
            event, data = None, []
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if field == "event":
            event = value
        elif field == "data":
            data.append(value)
    if event is not None:
        yield event, "\n".join(data)


def _cleanup_session(ctx: Context, session_id: str) -> bool:
    try:
        resp = ctx.client.delete(f"/api/chat/sessions/{quote(session_id, safe='')}")
        return resp.status_code == 200
    except httpx.HTTPError:
        return False


def check_chat_stream(ctx: Context) -> tuple[str, str]:
    if ctx.skip_llm:
        raise SkipCheck("已按 --skip-llm 跳过（对话是唯一真实模型调用）")

    session = post_json(ctx, "/api/chat/sessions",
                        json={"title": "验收临时会话", "document_ids": []})
    session_id = _id(session.get("id"), "chat.session.id")
    cleaned = False
    try:
        path = f"/api/chat/sessions/{quote(session_id, safe='')}/messages/stream"
        payload = {
            "content": "请用一句话说明导数的几何意义。",
            "document_ids": [],
            "web_search": "off",
            "mode": "tutor",
        }
        with ctx.client.stream("POST", path, json=payload) as resp:
            if resp.status_code != 200:
                body = resp.read().decode("utf-8", "replace")
                raise CheckFailure(
                    f"POST {path} -> HTTP {resp.status_code}: {' '.join(body.split())[:180]}"
                )
            content_type = resp.headers.get("content-type", "")
            require("text/event-stream" in content_type,
                    f"SSE Content-Type={content_type!r}，期望 text/event-stream")

            events: list[tuple[str, dict[str, Any]]] = []
            for event, raw in _iter_sse(resp.iter_lines()):
                try:
                    parsed = json.loads(raw) if raw else {}
                except json.JSONDecodeError as exc:
                    raise CheckFailure(f"SSE 事件 {event} 的 data 不是 JSON：{raw[:160]}") from exc
                require(isinstance(parsed, dict), f"SSE 事件 {event} 的 data 应为对象")
                events.append((event, parsed))
                if len(events) > 20000:
                    raise CheckFailure("SSE 事件超过 20000 条，疑似异常")
    finally:
        cleaned = _cleanup_session(ctx, session_id)

    names = [name for name, _ in events]
    require(bool(events), "未收到任何 SSE 事件")
    errors = [payload.get("detail") for name, payload in events if name == "error"]
    if errors:
        raise CheckFailure(f"收到 SSE error 事件：{errors[0]}")
    require(names.count("done") == 1, f"done 事件数量为 {names.count('done')}，期望 1")
    require(names[-1] == "done", f"最后事件为 {names[-1]!r}，期望 done")

    stage_indexes = [index for index, name in enumerate(names) if name == "stage"]
    delta_indexes = [index for index, name in enumerate(names) if name == "delta"]
    require(bool(stage_indexes), "未收到 stage 事件")
    require(bool(delta_indexes), "未收到 delta 事件")
    require(max(stage_indexes) < min(delta_indexes), "stage 事件应全部先于 delta 事件")

    stages = [payload.get("stage") for name, payload in events if name == "stage"]
    require("local_search" in stages, f"缺少 local_search 阶段，实际 {stages}")
    require("generate" in stages, f"缺少 generate 阶段，实际 {stages}")

    meta_events = [payload for name, payload in events if name == "meta"]
    require(bool(meta_events), "未收到 meta 事件")
    meta = meta_events[-1]
    require(meta.get("web_search_used") is False, "web_search=off 但实际使用了联网搜索")
    require(meta.get("web_searches", 0) == 0, "web_search=off 但 web_searches 不为 0")
    require(meta.get("skip_reason") == "off", f"skip_reason={meta.get('skip_reason')!r}，期望 'off'")

    char_count = 0
    for name, payload in events:
        if name == "delta":
            text = payload.get("text")
            require(isinstance(text, str), "delta.text 应为字符串")
            char_count += len(text)
    require(char_count > 0, "所有 delta 文本为空")

    done_payload = events[-1][1]
    require(isinstance(done_payload.get("message_id"), str) and done_payload["message_id"],
            "done 事件缺少 message_id")

    cleanup_note = "会话已清理" if cleaned else "会话清理失败（可手动删除）"
    detail = (
        f"events={len(events)} stages={len(stage_indexes)} deltas={len(delta_indexes)} "
        f"chars={char_count} done=1；{cleanup_note}"
    )
    return PASS, detail


# ---------------------------------------------------------------------------
# 运行与输出
# ---------------------------------------------------------------------------

CHECKS: list[tuple[str, CheckFn]] = [
    ("健康检查 / 版本号", check_health),
    ("资料库列表 + 统计", check_library),
    ("今日任务结构", check_today),
    ("学习者档案 GET/PUT 往返", check_profile),
    ("自测详情 + 提交判分", check_quiz),
    ("课程列表 / 详情 / 进度", check_courses),
    ("论文分析列表", check_papers),
    ("论文对比列表", check_paper_comparisons),
    ("学科归档任务列表", check_archive),
    ("搜索接口（Tavily 可选）", check_search),
    ("对话 SSE（stage/delta/done）", check_chat_stream),
]


def run_checks(ctx: Context) -> list[Result]:
    results: list[Result] = []
    for name, check in CHECKS:
        if not ctx.service_up:
            results.append(Result(name, SKIP, "服务不可达，未执行", 0.0))
            continue
        started = time.perf_counter()
        try:
            status, detail = check(ctx)
        except SkipCheck as exc:
            status, detail = SKIP, str(exc)
        except CheckFailure as exc:
            status, detail = FAIL, str(exc)
        except httpx.HTTPError as exc:
            status, detail = FAIL, f"HTTP 错误：{type(exc).__name__}: {exc}"
        except Exception as exc:  # noqa: BLE001 - 验收脚本需要把异常转成 FAIL
            status, detail = FAIL, f"未预期异常：{type(exc).__name__}: {exc}"
        elapsed = (time.perf_counter() - started) * 1000
        results.append(Result(name, status, detail, elapsed))
    return results


def _display_width(text: str) -> int:
    width = 0
    for char in text:
        if unicodedata.combining(char):
            continue
        width += 2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1
    return width


def _truncate(text: str, max_width: int) -> str:
    if _display_width(text) <= max_width:
        return text
    kept: list[str] = []
    width = 0
    for char in text:
        char_width = 0 if unicodedata.combining(char) else (
            2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1
        )
        if width + char_width > max_width - 1:
            break
        kept.append(char)
        width += char_width
    return "".join(kept) + "…"


def _pad(text: str, width: int) -> str:
    return text + " " * max(0, width - _display_width(text))


def _duration(milliseconds: float) -> str:
    if milliseconds < 1000:
        return f"{milliseconds:.0f}ms"
    return f"{milliseconds / 1000:.2f}s"


def print_table(results: list[Result]) -> None:
    headers = ("#", "检查项", "结果", "耗时", "说明")
    name_width = max([_display_width(item.name) for item in results] + [18])
    detail_cap = 72
    details = [_truncate(" ".join(item.detail.split()), detail_cap) for item in results]
    detail_width = max([_display_width(item) for item in details] + [_display_width(headers[4])])
    widths = [3, name_width, 6, 8, detail_width]

    line = "  ".join(_pad(header, width) for header, width in zip(headers, widths))
    print()
    print(line)
    print("  ".join("-" * width for width in widths))
    for index, (item, detail) in enumerate(zip(results, details), 1):
        cells = [
            str(index),
            item.name,
            item.status,
            _duration(item.duration_ms),
            detail,
        ]
        print("  ".join(_pad(cell, width) for cell, width in zip(cells, widths)))
    print("  ".join("-" * width for width in widths))


def print_summary(results: list[Result], ctx: Context, total_ms: float) -> None:
    counts = {status: sum(1 for item in results if item.status == status)
              for status in (PASS, FAIL, SKIP)}
    mode = "--skip-llm（跳过真实模型调用）" if ctx.skip_llm else "完整（含 1 次真实模型调用）"
    print()
    print(
        f"汇总：共 {len(results)} 项 | PASS {counts[PASS]} | FAIL {counts[FAIL]} | "
        f"SKIP {counts[SKIP]} | 总耗时 {total_ms / 1000:.2f}s"
    )
    print(f"模式：{mode} | 服务：{ctx.base_url}")
    failures = [item.name for item in results if item.status == FAIL]
    if failures:
        print("失败项：" + "、".join(failures))
        print("结论：验收失败（退出码 1）")
    else:
        print("结论：验收通过（退出码 0）")


def _json_payload(results: list[Result], ctx: Context, started_at: str, total_ms: float) -> dict[str, Any]:
    counts = {status.lower(): sum(1 for item in results if item.status == status)
              for status in (PASS, FAIL, SKIP)}
    return {
        "base_url": ctx.base_url,
        "mode": "skip-llm" if ctx.skip_llm else "full",
        "started_at": started_at,
        "duration_ms": round(total_ms, 1),
        "summary": {
            "total": len(results),
            "pass": counts["pass"],
            "fail": counts["fail"],
            "skip": counts["skip"],
            "ok": counts["fail"] == 0,
        },
        "results": [
            {
                "name": item.name,
                "status": item.status,
                "detail": item.detail,
                "duration_ms": round(item.duration_ms, 1),
            }
            for item in results
        ],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="AI-learner 端到端验收（发版前回归）。需要服务已启动；Tavily 可选。",
        epilog=(
            "前置：服务运行（默认 http://127.0.0.1:8000）、项目 venv 中已有 httpx、"
            "至少 1 份资料与 1 份纯客观题 quiz。完整模式需要 DEEPSEEK_API_KEY。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--base-url", default=os.environ.get("ACCEPTANCE_BASE_URL", DEFAULT_BASE_URL),
                        help=f"服务地址（默认 {DEFAULT_BASE_URL}）")
    parser.add_argument("--skip-llm", action="store_true",
                        help="跳过需要真实模型的检查项（对话 SSE）")
    parser.add_argument("--json", action="store_true", help="只输出 JSON（含逐项结果与 summary）")
    parser.add_argument("--timeout", type=float, default=120.0,
                        help="单次 HTTP 读取超时秒数（默认 120，含模型流式回答）")
    parser.add_argument("--expect-version", default=os.environ.get("ACCEPTANCE_EXPECT_VERSION", ""),
                        help="期望的 health.version（默认只校验非空且与 OpenAPI 一致）")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        sys.stdout.reconfigure(errors="replace")
    except (AttributeError, OSError, ValueError):  # pragma: no cover - 非标准 stdout
        pass
    base_url = args.base_url.rstrip("/")
    if not base_url.startswith(("http://", "https://")):
        print(f"[ERROR] --base-url 需要 http(s) 地址：{args.base_url}", file=sys.stderr)
        return 2
    if args.timeout <= 0:
        print("[ERROR] --timeout 必须大于 0", file=sys.stderr)
        return 2

    timeout = httpx.Timeout(connect=10.0, read=args.timeout, write=30.0, pool=10.0)
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    started = time.perf_counter()
    try:
        with httpx.Client(
            base_url=base_url,
            timeout=timeout,
            headers={"User-Agent": "AI-learner-acceptance/1.0"},
            trust_env=False,
        ) as client:
            ctx = Context(
                client=client,
                base_url=base_url,
                skip_llm=args.skip_llm,
                expect_version=args.expect_version.strip(),
            )
            results = run_checks(ctx)
    except httpx.InvalidURL as exc:
        print(f"[ERROR] 服务地址无效：{exc}", file=sys.stderr)
        return 2
    total_ms = (time.perf_counter() - started) * 1000

    if args.json:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (AttributeError, OSError, ValueError):  # pragma: no cover
            pass
        print(json.dumps(_json_payload(results, ctx, started_at, total_ms),
                         ensure_ascii=False, indent=2))
    else:
        print_table(results)
        print_summary(results, ctx, total_ms)

    return 0 if all(item.status != FAIL for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

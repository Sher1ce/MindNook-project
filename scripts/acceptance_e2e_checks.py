"""????? HTTP ????????????"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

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



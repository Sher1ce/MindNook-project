#!/usr/bin/env python
"""AI-learner 端到端验收脚本（发版前回归，只读写 HTTP API）。

前置条件
--------
1. 服务已启动且可访问（默认 http://127.0.0.1:8000）：
       .venv\\Scripts\\python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
2. 用项目 venv 运行；只依赖 httpx（已随项目安装）：
       .venv\\Scripts\\python scripts\\tools\\acceptance_e2e.py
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
    .venv\\Scripts\\python scripts\\tools\\acceptance_e2e.py
    .venv\\Scripts\\python scripts\\tools\\acceptance_e2e.py --skip-llm
    .venv\\Scripts\\python scripts\\tools\\acceptance_e2e.py --base-url http://127.0.0.1:8001 --json > acceptance.json

退出码：0 = 无 FAIL（允许 SKIP）；1 = 存在 FAIL（含服务不可达）；2 = 参数或地址错误。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterator
from urllib.parse import quote

import httpx

if __package__:
    from . import acceptance_e2e_checks as checks
else:
    import acceptance_e2e_checks as checks

DEFAULT_BASE_URL = "http://127.0.0.1:8000"


@dataclass
class Result:
    name: str
    status: str
    detail: str
    duration_ms: float


CheckFn = Callable[[checks.Context], tuple[str, str]]


# ---------------------------------------------------------------------------
# 7. 论文分析列表
# ---------------------------------------------------------------------------

def check_papers(ctx: checks.Context) -> tuple[str, str]:
    data = checks.get_json(ctx, "/api/papers")
    checks.require_fields(data, ["items", "total"], "papers")
    items = data["items"]
    total = checks.require_int(data["total"], "papers.total", minimum=0)
    checks.require(isinstance(items, list), "papers.items 应为数组")
    if not items:
        if total > 0:
            raise checks.CheckFailure(f"papers.total={total} 但 items 为空")
        raise checks.SkipCheck("论文分析列表为空（暂无论文数据）")
    checks.require(total >= len(items), f"papers.total={total} 小于 items 数量 {len(items)}")
    for index, item in enumerate(items):
        where = f"papers.items[{index}]"
        checks.require_fields(item, ["id", "title", "analysis", "created_at"], where)
        checks._id(item["id"], f"{where}.id")
        analysis = item["analysis"]
        checks.require_fields(
            analysis,
            ["research_question", "methods", "data_and_experiments",
             "main_findings", "limitations", "reproducibility", "glossary", "key_formulas"],
            f"{where}.analysis",
        )
        for field in ("research_question", "methods", "data_and_experiments"):
            checks.require(isinstance(analysis[field], str) and bool(analysis[field].strip()),
                    f"{where}.analysis.{field} 为空")
        checks.require(isinstance(analysis["main_findings"], list), f"{where}.analysis.main_findings 应为数组")

    detail = f"items={len(items)} total={total}"
    return checks.PASS, detail


# ---------------------------------------------------------------------------
# 8. 论文对比列表
# ---------------------------------------------------------------------------

def check_paper_comparisons(ctx: checks.Context) -> tuple[str, str]:
    data = checks.get_json(ctx, "/api/papers/comparisons")
    checks.require_fields(data, ["items", "total"], "paper_comparisons")
    items = data["items"]
    total = checks.require_int(data["total"], "paper_comparisons.total", minimum=0)
    checks.require(isinstance(items, list), "paper_comparisons.items 应为数组")
    if not items:
        if total > 0:
            raise checks.CheckFailure(f"paper_comparisons.total={total} 但 items 为空")
        raise checks.SkipCheck("论文对比列表为空（暂无对比数据）")
    checks.require(total >= len(items), f"paper_comparisons.total={total} 小于 items 数量 {len(items)}")
    for index, item in enumerate(items):
        where = f"paper_comparisons.items[{index}]"
        checks.require_fields(
            item, ["id", "title", "created_at", "papers", "rows", "review", "warnings"], where
        )
        checks._id(item["id"], f"{where}.id")
        checks.require(isinstance(item["papers"], list) and len(item["papers"]) >= 2,
                f"{where}.papers 至少需要 2 篇")
        checks.require(isinstance(item["rows"], list) and len(item["rows"]) == 6,
                f"{where}.rows 应为 6 行，实际 {len(item['rows']) if isinstance(item['rows'], list) else '非数组'}")
        checks.require(isinstance(item["review"], dict), f"{where}.review 应为对象")

    detail = f"items={len(items)} total={total}"
    return checks.PASS, detail


# ---------------------------------------------------------------------------
# 9. 学科归档任务列表（缺接口时回退学科归档历史）
# ---------------------------------------------------------------------------

def _validate_archive_page(data: Any, where: str) -> tuple[int, str]:
    checks.require_fields(data, ["items", "total"], where)
    items = data["items"]
    total = checks.require_int(data["total"], f"{where}.total", minimum=0)
    checks.require(isinstance(items, list), f"{where}.items 应为数组")
    checks.require(len(items) <= total, f"{where}.total={total} 小于 items 数量 {len(items)}")
    latest = "-"
    for index, item in enumerate(items):
        item_where = f"{where}.items[{index}]"
        checks.require_fields(item, ["id", "subject_id", "status", "progress", "created_at"], item_where)
        checks._id(item["id"], f"{item_where}.id")
        checks.require(item["status"] in {"queued", "running", "ready", "failed"},
                f"{item_where}.status={item['status']!r} 非法")
        checks.require_int(item["progress"], f"{item_where}.progress", minimum=0, maximum=100)
        if index == 0:
            latest = str(item["status"])
    return total, latest


def check_archive(ctx: checks.Context) -> tuple[str, str]:
    resp = checks.request(ctx, "GET", "/api/archive/jobs", expected=(200, 404))
    if resp.status_code == 200:
        data = checks._read_json(resp, "GET /api/archive/jobs")
        total, latest = _validate_archive_page(data, "archive_jobs")
        return checks.PASS, f"jobs={total} latest_status={latest}（/api/archive/jobs）"

    subjects = checks.get_json(ctx, "/api/subjects")
    checks.require(isinstance(subjects, list), "GET /api/subjects 应返回数组")
    if not subjects:
        raise checks.SkipCheck("归档接口不存在（/api/archive/jobs 404），且无学科可查归档历史")

    subject_id = quote(checks._id(subjects[0].get("id"), "subjects[0].id"), safe="")
    fallback = checks.request(
        ctx, "GET", f"/api/subjects/{subject_id}/archives", expected=(200, 404)
    )
    if fallback.status_code == 404:
        raise checks.SkipCheck("归档接口不存在（/api/archive/jobs 与学科归档历史均 404）")

    data = checks._read_json(fallback, "GET /api/subjects/{id}/archives")
    checks.require(isinstance(data, list), "学科归档历史应返回数组")
    for index, item in enumerate(data):
        where = f"subject_archives[{index}]"
        checks.require_fields(item, ["id", "subject_id", "status", "progress", "created_at"], where)
        checks.require(item["status"] in {"queued", "running", "ready", "failed"},
                f"{where}.status={item['status']!r} 非法")
        checks.require_int(item["progress"], f"{where}.progress", minimum=0, maximum=100)
    latest = data[0]["status"] if data else "-"
    return checks.PASS, f"jobs={len(data)} latest_status={latest}（archive/jobs 404，回退学科归档历史）"


# ---------------------------------------------------------------------------
# 10. 搜索接口（Tavily 可选）
# ---------------------------------------------------------------------------

def check_search(ctx: checks.Context) -> tuple[str, str]:
    resp = checks.request(
        ctx,
        "POST",
        "/api/search/web",
        expected=(200, 503),
        json={"query": "FastAPI documentation", "max_results": 3},
    )
    if resp.status_code == 503:
        detail = "Tavily 未配置（HTTP 503）：" + checks._snippet(resp, 100)
        raise checks.SkipCheck(detail)

    data = checks._read_json(resp, "POST /api/search/web")
    checks.require_fields(data, ["results"], "search.web")
    results = data["results"]
    checks.require(isinstance(results, list), "search.web.results 应为数组")
    for index, result in enumerate(results):
        where = f"search.web.results[{index}]"
        checks.require_fields(result, ["title", "url", "snippet", "score"], where)
        checks.require(isinstance(result["url"], str) and result["url"].startswith(("http://", "https://")),
                f"{where}.url 应为 HTTP(S) 链接")
        checks.require_number(result["score"], f"{where}.score")

    detail = f"results={len(results)}；Tavily 已配置，发起 1 次检索"
    return checks.PASS, detail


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


def _cleanup_session(ctx: checks.Context, session_id: str) -> bool:
    try:
        resp = ctx.client.delete(f"/api/chat/sessions/{quote(session_id, safe='')}")
        return resp.status_code == 200
    except httpx.HTTPError:
        return False


def check_chat_stream(ctx: checks.Context) -> tuple[str, str]:
    if ctx.skip_llm:
        raise checks.SkipCheck("已按 --skip-llm 跳过（对话是唯一真实模型调用）")

    session = checks.post_json(ctx, "/api/chat/sessions",
                        json={"title": "验收临时会话", "document_ids": []})
    session_id = checks._id(session.get("id"), "chat.session.id")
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
                raise checks.CheckFailure(
                    f"POST {path} -> HTTP {resp.status_code}: {' '.join(body.split())[:180]}"
                )
            content_type = resp.headers.get("content-type", "")
            checks.require("text/event-stream" in content_type,
                    f"SSE Content-Type={content_type!r}，期望 text/event-stream")

            events: list[tuple[str, dict[str, Any]]] = []
            for event, raw in _iter_sse(resp.iter_lines()):
                try:
                    parsed = json.loads(raw) if raw else {}
                except json.JSONDecodeError as exc:
                    raise checks.CheckFailure(f"SSE 事件 {event} 的 data 不是 JSON：{raw[:160]}") from exc
                checks.require(isinstance(parsed, dict), f"SSE 事件 {event} 的 data 应为对象")
                events.append((event, parsed))
                if len(events) > 20000:
                    raise checks.CheckFailure("SSE 事件超过 20000 条，疑似异常")
    finally:
        cleaned = _cleanup_session(ctx, session_id)

    names = [name for name, _ in events]
    checks.require(bool(events), "未收到任何 SSE 事件")
    errors = [payload.get("detail") for name, payload in events if name == "error"]
    if errors:
        raise checks.CheckFailure(f"收到 SSE error 事件：{errors[0]}")
    checks.require(names.count("done") == 1, f"done 事件数量为 {names.count('done')}，期望 1")
    checks.require(names[-1] == "done", f"最后事件为 {names[-1]!r}，期望 done")

    stage_indexes = [index for index, name in enumerate(names) if name == "stage"]
    delta_indexes = [index for index, name in enumerate(names) if name == "delta"]
    checks.require(bool(stage_indexes), "未收到 stage 事件")
    checks.require(bool(delta_indexes), "未收到 delta 事件")
    checks.require(max(stage_indexes) < min(delta_indexes), "stage 事件应全部先于 delta 事件")

    stages = [payload.get("stage") for name, payload in events if name == "stage"]
    checks.require("local_search" in stages, f"缺少 local_search 阶段，实际 {stages}")
    checks.require("generate" in stages, f"缺少 generate 阶段，实际 {stages}")

    meta_events = [payload for name, payload in events if name == "meta"]
    checks.require(bool(meta_events), "未收到 meta 事件")
    meta = meta_events[-1]
    checks.require(meta.get("web_search_used") is False, "web_search=off 但实际使用了联网搜索")
    checks.require(meta.get("web_searches", 0) == 0, "web_search=off 但 web_searches 不为 0")
    checks.require(meta.get("skip_reason") == "off", f"skip_reason={meta.get('skip_reason')!r}，期望 'off'")

    char_count = 0
    for name, payload in events:
        if name == "delta":
            text = payload.get("text")
            checks.require(isinstance(text, str), "delta.text 应为字符串")
            char_count += len(text)
    checks.require(char_count > 0, "所有 delta 文本为空")

    done_payload = events[-1][1]
    checks.require(isinstance(done_payload.get("message_id"), str) and done_payload["message_id"],
            "done 事件缺少 message_id")

    cleanup_note = "会话已清理" if cleaned else "会话清理失败（可手动删除）"
    detail = (
        f"events={len(events)} stages={len(stage_indexes)} deltas={len(delta_indexes)} "
        f"chars={char_count} done=1；{cleanup_note}"
    )
    return checks.PASS, detail


# ---------------------------------------------------------------------------
# 运行与输出
# ---------------------------------------------------------------------------

CHECKS: list[tuple[str, CheckFn]] = [
    ("健康检查 / 版本号", checks.check_health),
    ("资料库列表 + 统计", checks.check_library),
    ("今日任务结构", checks.check_today),
    ("学习者档案 GET/PUT 往返", checks.check_profile),
    ("自测详情 + 提交判分", checks.check_quiz),
    ("课程列表 / 详情 / 进度", checks.check_courses),
    ("论文分析列表", check_papers),
    ("论文对比列表", check_paper_comparisons),
    ("学科归档任务列表", check_archive),
    ("搜索接口（Tavily 可选）", check_search),
    ("对话 SSE（stage/delta/done）", check_chat_stream),
]


def run_checks(ctx: checks.Context) -> list[Result]:
    results: list[Result] = []
    for name, check in CHECKS:
        if not ctx.service_up:
            results.append(Result(name, checks.SKIP, "服务不可达，未执行", 0.0))
            continue
        started = time.perf_counter()
        try:
            status, detail = check(ctx)
        except checks.SkipCheck as exc:
            status, detail = checks.SKIP, str(exc)
        except checks.CheckFailure as exc:
            status, detail = checks.FAIL, str(exc)
        except httpx.HTTPError as exc:
            status, detail = checks.FAIL, f"HTTP 错误：{type(exc).__name__}: {exc}"
        except Exception as exc:  # noqa: BLE001 - 验收脚本需要把异常转成 FAIL
            status, detail = checks.FAIL, f"未预期异常：{type(exc).__name__}: {exc}"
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


def print_summary(results: list[Result], ctx: checks.Context, total_ms: float) -> None:
    counts = {status: sum(1 for item in results if item.status == status)
              for status in (checks.PASS, checks.FAIL, checks.SKIP)}
    mode = "--skip-llm（跳过真实模型调用）" if ctx.skip_llm else "完整（含 1 次真实模型调用）"
    print()
    print(
        f"汇总：共 {len(results)} 项 | PASS {counts[checks.PASS]} | FAIL {counts[checks.FAIL]} | "
        f"SKIP {counts[checks.SKIP]} | 总耗时 {total_ms / 1000:.2f}s"
    )
    print(f"模式：{mode} | 服务：{ctx.base_url}")
    failures = [item.name for item in results if item.status == checks.FAIL]
    if failures:
        print("失败项：" + "、".join(failures))
        print("结论：验收失败（退出码 1）")
    else:
        print("结论：验收通过（退出码 0）")


def _json_payload(results: list[Result], ctx: checks.Context, started_at: str, total_ms: float) -> dict[str, Any]:
    counts = {status.lower(): sum(1 for item in results if item.status == status)
              for status in (checks.PASS, checks.FAIL, checks.SKIP)}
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
            ctx = checks.Context(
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

    return 0 if all(item.status != checks.FAIL for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

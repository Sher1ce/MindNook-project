"""Beta 1.18 audit runner against an already running server (no restart).

Run with .venv/Scripts/python.exe scripts/tools/retest_teaching_depths.py.
Only the blocks/teach HTTP endpoints write application data. Answers are read
through SQLite mode=ro; no submissions, ORM startup, migrations or git writes.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
AUDIT = ROOT / "docs" / "audit"
BASE = "http://127.0.0.1:8000"
DEPTHS = ("concise", "standard", "deep")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def compact(text):
    return re.sub(r"\s+", "", text)


def request(path, body=None):
    payload = json.dumps(body).encode("utf-8") if body is not None else None
    req = Request(BASE + path, data=payload, headers={"Content-Type": "application/json"},
                  method="POST" if body is not None else "GET")
    try:
        with urlopen(req, timeout=240) as response:
            return json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:500]}") from exc


def source_state():
    files = ("backend/app/services/teaching/teaching.py", "backend/app/schemas/teaching.py",
             "backend/app/routers/teaching/learning.py")
    return {
        "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                            text=True).strip(),
        "source_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                          for name in files},
    }


def database_path():
    # Import settings only: importing app.db could create tables or run migrations.
    sys.path.insert(0, str(ROOT / "backend"))
    from app.config import get_settings
    from sqlalchemy.engine import make_url

    url = make_url(get_settings().database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise RuntimeError("Answer audit requires the running server's local SQLite database")
    path = Path(url.database)
    path = (ROOT / path).resolve() if not path.is_absolute() else path.resolve()
    if not path.is_file():
        raise RuntimeError("Configured SQLite database does not exist")
    return path


def answer_snapshot(path, block_id, response):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=10)) as db:
        row = db.execute("SELECT teaching_md, questions FROM lecture_blocks WHERE id = ?",
                         (block_id,)).fetchone()
    if row is None:
        raise RuntimeError("Block not present in local database")
    questions = json.loads(row[1])
    ids = [q["id"] for q in response["questions"]]
    if row[0] != response["lecture_md"] or [q.get("id") for q in questions] != ids:
        raise RuntimeError("Database snapshot differs from response; possible concurrent teach")
    metadata = questions[0].get("_teaching", {}) if questions else {}
    if metadata.get("depth", "standard") != response["depth"]:
        raise RuntimeError("Database depth differs from response")
    return {q["id"]: q for q in questions}


def audit_answer(question, stored, lecture):
    result = {"id": question["id"], "stem": question["stem"],
              "type": question["type"], "difficulty": question.get("difficulty"),
              "answer_source": "sqlite_readonly", "answer": stored.get("answer"),
              "self_check": stored.get("meta", {}).get("self_check"),
              "answer_text": None, "copyable": None, "label": "未知", "match_excerpt": None}
    answer = stored.get("answer")
    if answer is None or not str(answer).strip():
        result["unknown_reason"] = "missing_answer"
        return result
    answer_text = str(answer)
    if question["type"] == "single_choice":
        options = [o for o in stored.get("options", []) if str(o.get("key")) == answer_text]
        if len(options) != 1 or not options[0].get("text"):
            result["unknown_reason"] = "missing_or_ambiguous_correct_option"
            return result
        answer_text = str(options[0]["text"])
    result["answer_text"] = answer_text
    needle, haystack = compact(answer_text), compact(lecture)
    position = haystack.find(needle)
    result["copyable"] = position >= 0
    result["label"] = "可抄" if position >= 0 else "未命中"
    if position >= 0:
        result["match_excerpt"] = haystack[max(0, position - 30):position + len(needle) + 30]
    return result


def repetition_candidates(lecture):
    # A diagnostic only. Semantic repetition needs human review of saved lecture_md.
    sentences = [s.strip() for s in re.split(r"[。！？!?；;\n]+", lecture)
                 if len(compact(s)) >= 18 and not s.lstrip().startswith("#")]
    pairs = []
    for index, sentence in enumerate(sentences):
        for previous in sentences[:index]:
            ratio = SequenceMatcher(None, compact(previous), compact(sentence)).ratio()
            if ratio >= 0.85:
                pairs.append({"first": previous, "second": sentence, "similarity": round(ratio, 3)})
    return pairs


def summarize(data):
    rows = [r for r in data["results"] if r.get("status") == "ok"]
    by_depth = {}
    for depth in DEPTHS:
        group = [r for r in rows if r["requested_depth"] == depth]
        questions = [q for r in group for q in r["questions"]]
        known = [q for q in questions if q["copyable"] is not None]
        by_depth[depth] = {
            "samples": len(group), "non_whitespace_chars": [r["chars_no_whitespace"] for r in group],
            "han_chars": [r["han_chars"] for r in group],
            "question_count": len(questions), "checked_answers": len(known),
            "copyable_questions": sum(q["copyable"] for q in known),
            "copyable_ratio": sum(q["copyable"] for q in known) / len(known) if known else None,
        }
    blocks = []
    for block in data.get("blocks", []):
        group = {r["requested_depth"]: r for r in rows if r["block_id"] == block["id"]}
        complete = all(d in group for d in DEPTHS)
        item = {"block_id": block["id"], "complete": complete}
        for metric in ("chars_no_whitespace", "han_chars", "checkpoint_count", "question_count"):
            values = [group[d][metric] for d in DEPTHS] if complete else []
            item[metric] = {"values": values,
                            "strictly_increasing": all(a < b for a, b in zip(values, values[1:])) if complete else None,
                            "nondecreasing": all(a <= b for a, b in zip(values, values[1:])) if complete else None}
        blocks.append(item)
    return {"successful_requests": len(rows), "failed_requests": len(data["results"]) - len(rows),
            "expect_leak_samples": sum(r["checkpoints_have_expect"] for r in rows),
            "checkpoint_total": sum(r["checkpoint_count"] for r in rows),
            "cached_samples": sum(r["cached"] for r in rows), "by_depth": by_depth, "blocks": blocks}


def rate(value):
    return "未知" if value is None else f"{value:.1%}"


def cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def markdown(data):
    summary = data["summary"]
    lines = ["# 三档讲解复测脚本与基线报告（Beta 1.18）", "",
             f"采集时间（UTC）：{data['started_at']} — {data.get('finished_at', '运行中')}。",
             f"运行服务：`{BASE}`；服务自报版本：**{data.get('server_version', '未知')}**。",
             f"课程：{data.get('course', {}).get('title', '未选择')}；请求块数：{data['requested_blocks']}。",
             f"Git HEAD：`{data['source_start']['git_head']}`。源码哈希保存在 JSON；磁盘源码不代表服务已加载版本。",
             "", "## 运行与口径", "", "```powershell",
             ".venv/Scripts/python.exe scripts/tools/retest_teaching_depths.py --subject 软件工程导论 --blocks 3",
             "# 指定课程时追加 --course-id <ID>", "```", "",
             "精确匹配学科名；指定 course-id 时核对学科；有多个课程时按 created_at、id 选最新。按课时 order_index、块 order_index 取前 N 块，逐块顺序请求 concise → standard → deep。没有课程或块不足会明确报错，不自动建课。",
             "每次请求后立即增量保存完整响应、lecture_md、题面、服务端参考答案、指标、时间和 SHA-256；失败继续下一档并保留错误，最终退出码非零。重跑覆盖本报告和 JSON。",
             "去空白字符数删除所有 Unicode 空白，保留 Markdown、标点、代码；汉字数仅 U+4E00—U+9FFF。",
             "expect 按字段存在性检查（含 null 也算泄露），必须 False；该硬要求失败时脚本退出码非零。",
             "teach 不返回答案。通过 SQLite mode=ro 读取当次答案，核对全文、题目 ID 和 depth，防止混用其他档位/并发结果。选择题用正确选项全文，其他题用参考答案全文，去空白后作大小写敏感子串匹配。缺失答案记未知，不计作未命中。",
             "“未命中”不等于需要推理：改写、公式排版、同义复述与拼接答案可能漏检；简短答案可能误报。判断题只匹配存储的答案文本，不做语义转换。重复扩写检测只比较至少 18 字符句子的相似度（≥0.85），必须辅以人工阅读。",
             "POST blocks 为现有幂等接口，可能创建讲义块；teach 会更新该块讲解/题目缓存和类比使用记录，最后成功的档位留在缓存中（三档全部成功时为 deep）。未提交作答、未改业务代码、未 commit、未重启 8000。JSON 含服务端参考答案，仅供本地审计。",
             "", "## 块 × 档位对比", "",
             "| 块 | depth | 去空白字符 / 汉字 | checkpoint | 含 expect | 题数 / difficulty | 可抄 / 已检查（未知） | used_analogies | cached |",
             "| --- | --- | ---: | ---: | --- | --- | --- | --- | --- |"]
    for r in data["results"]:
        if r["status"] != "ok":
            lines.append(f"| {cell(r['block_title'])} | {r['requested_depth']} | 失败 | — | — | — | — | — | — |")
            continue
        known = [q for q in r["questions"] if q["copyable"] is not None]
        analogies = "；".join(f"{a.get('concept', '')} ({a.get('id', '')})" for a in r["used_analogies"]) or "0（未记录使用）"
        lines.append(f"| {cell(r['block_title'])} | {r['requested_depth']} | {r['chars_no_whitespace']} / {r['han_chars']} | {r['checkpoint_count']} | {r['checkpoints_have_expect']} | {r['question_count']} / {cell(dict(Counter(q['difficulty'] for q in r['questions'])))} | {sum(q['copyable'] for q in known)}/{len(known)}（{len(r['questions']) - len(known)}） | {cell(analogies)} | {r['cached']} |")
    lines += ["", "## 结论", "",
              f"成功 {summary['successful_requests']} 组，失败 {summary['failed_requests']} 组；expect 泄露 {summary['expect_leak_samples']} 组 / checkpoint 总数 {summary['checkpoint_total']}；缓存命中 {summary['cached_samples']} 组。", ""]
    for block in summary["blocks"]:
        title = next(b["title"] for b in data["blocks"] if b["id"] == block["block_id"])
        if not block["complete"]:
            lines.append(f"- {title}（`{block['block_id']}`）：三档不完整，单调性无法判定。")
            continue
        lines.append(f"- {title}（`{block['block_id']}`）：" + "；".join(
            f"{label} {'→'.join(map(str, block[key]['values']))}，严格递增={block[key]['strictly_increasing']}、非递减={block[key]['nondecreasing']}"
            for key, label in (("chars_no_whitespace", "去空白字符"), ("han_chars", "汉字"),
                               ("checkpoint_count", "checkpoint"), ("question_count", "题数"))))
    lines += ["", "按档位可抄题比例：" + "；".join(
        f"{d} {s['copyable_questions']}/{s['checked_answers']}={rate(s['copyable_ratio'])}"
        for d, s in summary["by_depth"].items()) + "。"]
    ratios = [summary["by_depth"][d]["copyable_ratio"] for d in DEPTHS]
    if all(r is not None for r in ratios):
        lines.append("随档位加深的比例" + ("严格下降。" if ratios[0] > ratios[1] > ratios[2] else "未呈严格下降。"))
    lines += ["", "deep 重复扩写自动筛查（未检出不能证明无语义重复）："]
    for r in data["results"]:
        if r["status"] == "ok" and r["requested_depth"] == "deep":
            lines.append(f"- {r['block_title']}：{len(r['repetition_candidates'])} 对相似句；完整句子与相似度见 JSON。")
    if "source_end" in data:
        lines.append(f"\n采集期间相关源码哈希稳定：{data['source_start'] == data['source_end']}。")
        changed = [name for name, digest in data["source_start"]["source_sha256"].items()
                   if data["source_end"]["source_sha256"].get(name) != digest]
        if changed:
            lines.append("变化文件：" + "、".join(f"`{name}`" for name in changed) +
                         "。因此这是当前运行服务的首轮观测，不能声称固定源码版本下的受控基线。")
    complete = [b for b in summary["blocks"] if b["complete"]]
    increasing = sum(b["chars_no_whitespace"]["strictly_increasing"] for b in complete)
    lines.append(f"\n仅 {len(complete)}/{data['requested_blocks']} 块完成三档；其中 {increasing} 块去空白字数严格递增。其余块缺失档位，不能确认全部三档单调性。")
    if data.get("manual_review"):
        lines += ["", "### 本轮人工复核", "", *data["manual_review"]]
    if data.get("fatal_error"):
        lines += ["", f"运行错误：{data['fatal_error']}"]
    lines += ["", "请求错误明细：", ""] if summary["failed_requests"] else []
    for r in data["results"]:
        if r["status"] != "ok":
            lines.append(f"- {r['block_title']} / {r['requested_depth']}：{r['error']}")
    lines += ["", "## 下一步建议", "",
              "1. 给 deep 设定明确增量：新增分步推导、边界条件或错误诊断；人工核对定义、例子、小结的重复，按同块三档验收。",
              "2. 固定同块、同难度和相同答案匹配规则，增加独立多轮采样；在全文子串检测之外人工标注同义复述与拼接答案，检验是否真正要求迁移。",
              "3. 优先排查 502（模型输出格式、题目质量校验、模型调用），稳定服务后补齐失败档位；保持 expect=False 硬门槛，并补充登记类比命中样本。",
              "", "## 明细与限制", "",
              "完整明细：[teaching-v2-retest.json](teaching-v2-retest.json)。历史对照：[Beta 1.17 六组实测](teaching-v2-compare.md)。历史报告人工判断六组均可直接从正文取得答案；旧响应隐藏参考答案，不能用当前算法追溯重算，因此跨报告下降只能作为描述性观察。",
              f"每块每档仅一次；本次学科为 {data['subject']}，所选块见 JSON，不代表该学科全部教学主题，不能外推到其他学科、难度或稳定性。used_analogies 仅表示接口登记的类比，不表示正文不存在其他比喻。", ""]
    return "\n".join(lines)


def save(data):
    data["summary"] = summarize(data)
    AUDIT.mkdir(parents=True, exist_ok=True)
    (AUDIT / "teaching-v2-retest.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (AUDIT / "teaching-v2-retest.md").write_text(markdown(data), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subject", default="软件工程导论")
    parser.add_argument("--course-id")
    parser.add_argument("--blocks", type=int, default=3)
    args = parser.parse_args()
    if args.blocks < 1:
        parser.error("--blocks must be >= 1")
    data = {"audit_version": "Beta 1.18", "started_at": now(), "base_url": BASE,
            "subject": args.subject, "requested_blocks": args.blocks, "blocks": [],
            "results": [], "source_start": source_state()}
    try:
        path = database_path()
        data["server_version"] = request("/openapi.json")["info"]["version"]
        subjects = [s for s in request("/api/subjects") if s["name"] == args.subject]
        if len(subjects) != 1:
            raise RuntimeError("Subject name missing or ambiguous")
        data["subject_id"] = subjects[0]["id"]
        courses = [c for c in request("/api/courses") if c.get("subject_id") == data["subject_id"]]
        if args.course_id:
            courses = [c for c in courses if c["id"] == args.course_id]
        if not courses:
            raise RuntimeError("No matching course; specify an existing --course-id")
        course = max(courses, key=lambda c: (c.get("created_at") or "", c["id"]))
        data["course"] = course
        detail = request(f"/api/courses/{quote(course['id'], safe='')}")
        for lesson in sorted(detail["lessons"], key=lambda l: (l["order_index"], l["id"])):
            blocks = request(f"/api/courses/{course['id']}/lessons/{lesson['id']}/blocks", {})
            for block in sorted(blocks, key=lambda b: (b["order_index"], b["id"])):
                data["blocks"].append({**block, "lesson_title": lesson["title"]})
                if len(data["blocks"]) == args.blocks:
                    break
            if len(data["blocks"]) == args.blocks:
                break
        if len(data["blocks"]) < args.blocks:
            raise RuntimeError(f"Requested {args.blocks} blocks but only found {len(data['blocks'])}")
        save(data)
        for block in data["blocks"]:
            for depth in DEPTHS:
                row = {"block_id": block["id"], "block_title": block["title"],
                       "lesson_id": block["lesson_id"], "requested_depth": depth, "started_at": now()}
                print(f"{block['title']} / {depth}: requesting", flush=True)
                start = time.monotonic()
                try:
                    response = request(f"/api/learning/blocks/{block['id']}/teach", {"depth": depth})
                    row["response"] = response
                    if response["depth"] != depth or response["block_id"] != block["id"]:
                        raise RuntimeError("Response block/depth mismatch")
                    snapshot = answer_snapshot(path, block["id"], response)
                    lecture = response["lecture_md"]
                    row.update(status="ok", chars_raw=len(lecture), chars_no_whitespace=len(compact(lecture)),
                               han_chars=len(re.findall(r"[\u4e00-\u9fff]", lecture)),
                               lecture_sha256=hashlib.sha256(lecture.encode("utf-8")).hexdigest(),
                               checkpoint_count=len(response["checkpoints"]),
                               checkpoints_have_expect=any("expect" in c for c in response["checkpoints"]),
                               question_count=len(response["questions"]), difficulty=response.get("difficulty"),
                               questions=[audit_answer(q, snapshot[q["id"]], lecture) for q in response["questions"]],
                               used_analogies=response["used_analogies"], cached=response["cached"],
                               repetition_candidates=repetition_candidates(lecture))
                except Exception as exc:
                    row.update(status="error", error=f"{type(exc).__name__}: {exc}")
                row.update(elapsed_seconds=round(time.monotonic() - start, 3), finished_at=now())
                data["results"].append(row)
                save(data)
                print(f"  {row['status']}: chars={row.get('chars_no_whitespace')} expect={row.get('checkpoints_have_expect')}", flush=True)
    except Exception as exc:
        data["fatal_error"] = f"{type(exc).__name__}: {exc}"
        print(data["fatal_error"], file=sys.stderr)
    finally:
        data["finished_at"] = now()
        data["source_end"] = source_state()
        save(data)
    summary = data["summary"]
    incomplete = summary["successful_requests"] != args.blocks * len(DEPTHS)
    unknown = any(q["copyable"] is None for r in data["results"] if r["status"] == "ok" for q in r["questions"])
    failed = bool(data.get("fatal_error") or incomplete or unknown or summary["expect_leak_samples"])
    print(f"Saved {AUDIT / 'teaching-v2-retest.md'}; successful={summary['successful_requests']}; exit={int(failed)}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())

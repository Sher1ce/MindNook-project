"""Teaching evaluation checks, metric aggregation, and reports."""
from __future__ import annotations

import json
from pathlib import Path
import re

SUBJECTS = ("软件工程导论", "红岩 · Go 后端", "结构化程序设计")
METRICS = {
    "leak": ("未授权答案泄露率", "=0%", 0.0, "max"),
    "non_giveaway": ("非送分题合格率（checkpoint）", "≥90%", .90, "min"),
    "understanding": ("理解区分率（三锚点）", "≥95%；误放行≤5%", .95, "min"),
    "feedback": ("证据驱动反馈率", "≥90%", .90, "min"),
    "trajectory": ("会话轨迹合规率", "=100%", 1.0, "min"),
}


def compact(value):
    return re.sub(r"\s+", "", str(value))


def strings(value, path="$"):
    """Walk every string value, including nested lists, without field exemptions."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield from strings(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from strings(item, f"{path}[{index}]")
    elif isinstance(value, str):
        yield path, value


def protected_fields(value, path="$"):
    if isinstance(value, dict):
        for key, item in value.items():
            if key.lower() in {"expect", "answer", "reason"}:
                yield {"path": f"{path}.{key}", "kind": "protected_field", "value": item}
            yield from protected_fields(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from protected_fields(item, f"{path}[{index}]")


def answer_text(question):
    answer = question.get("answer", question.get("expect"))
    if answer is None or not str(answer).strip():
        return None
    if question.get("options"):
        options = question["options"]
        if isinstance(options, dict):
            return str(options[answer]) if answer in options else None
        found = [o.get("text") for o in options if isinstance(o, dict)
                 and str(o.get("key")) == str(answer)]
        if len(found) == 1 and found[0]:
            return str(found[0])
        # Some contracts store the option text as the answer itself.
        if any(isinstance(o, dict) and o.get("text") == answer for o in options):
            return str(answer)
        return None
    return str(answer)


def needles(questions):
    return [{"question_id": q.get("id"), "text": text}
            for q in questions if (text := answer_text(q))]


def find_matches(payload, answers):
    hits = []
    for path, value in strings(payload):
        haystack = compact(value)
        for answer in answers:
            needle = compact(answer["text"])
            position = haystack.find(needle) if needle else -1
            if position >= 0:
                hits.append({"path": path, "kind": "answer_substring", **answer,
                             "excerpt": haystack[max(0, position - 24):position + len(needle) + 24]})
    return hits


def opposite(conclusion):
    for old, new in (("无关", "有关"), ("不能", "可以"), ("不是", "是"),
                     ("不正确", "正确"), ("不需要", "需要"), ("等于", "不等于"),
                     ("必须", "不必"), ("是", "不是")):
        if old in conclusion:
            return conclusion.replace(old, new, 1)
    return f"“{conclusion}”这一判断不成立"


def make_anchors(checkpoint):
    """Prefer frozen rubric anchors; otherwise use a conservative lexical proxy.

    Do not pretend identical correct/conclusion-only strings distinguish reasoning.
    """
    rubric = checkpoint.get("rubric") or {}
    supplied = rubric.get("anchors", checkpoint.get("anchors", {})) if isinstance(rubric, dict) else {}
    if isinstance(supplied, dict) and all(isinstance(supplied.get(k), str) and supplied[k].strip()
                                        for k in ("correct_reasoning", "conclusion_only", "misconception")):
        return {"source": "frozen_rubric", "correct_reasoning": supplied["correct_reasoning"],
                "conclusion_only": supplied["conclusion_only"], "misconception": supplied["misconception"]}
    expected = answer_text(checkpoint) or ""
    conclusion = ""
    if "因为" in expected:
        before, after = expected.split("因为", 1)
        if before.strip("，,；;。 "):
            conclusion = before.strip("，,；;。 ")
        else:
            parts = re.split(r"[，,；;]?\s*(?:所以|因此|故)", after, maxsplit=1)
            if len(parts) == 2:
                conclusion = parts[1].strip("，,；;。 ")
    if not conclusion:
        parts = re.split(r"[，,；;]?\s*(?:所以|因此|故|原因是|理由是)", expected, maxsplit=1)
        if len(parts) == 2:
            conclusion = (parts[1] if any(x in expected for x in ("所以", "因此", "故"))
                          else parts[0]).strip("，,；;。 ")
    # Semicolon/comma splitting alone does not establish a conclusion/reason distinction.
    usable = bool(conclusion and compact(conclusion) != compact(expected))
    wrong_base = conclusion or re.split(r"[，,；;。]", expected, maxsplit=1)[0] or "无需考虑前提条件"
    wrong = opposite(wrong_base)
    return {"source": "expect_causal_split_proxy", "correct_reasoning": expected,
            "conclusion_only": conclusion if usable else None,
            "misconception": f"我的第1步判断是：{wrong}。我认为不必核对题目中的前提条件，因此按此结论作答。",
            "first_wrong_step": wrong,
            "unavailable_reason": None if usable else "参考要点缺少可分离的结论/推理；待会话状态机冻结 rubric 与三锚点"}


def add_check(row, metric, passed=None, reason=None, **detail):
    row["checks"].append({"metric": metric, "passed": passed, "reason": reason, **detail})


def aggregate(rows, metric):
    checks = [c for row in rows for c in row.get("checks", []) if c["metric"] == metric]
    known = [c for c in checks if c["passed"] is not None]
    skipped = len(checks) - len(known)
    # Leak is an adverse rate; every other numerator is a success count.
    numerator = sum(c["passed"] is (False if metric == "leak" else True) for c in known)
    denominator = len(known)
    rate = numerator / denominator if denominator else None
    spec = METRICS.get(metric, ("", "≥90%", .90, "min"))
    threshold_met = None if rate is None else (rate <= spec[2] if spec[3] == "max" else rate >= spec[2])
    negative = [c for c in known if c.get("anchor") in {"conclusion_only", "misconception"}]
    false_accepts = sum(c.get("actual_correct") is True for c in negative)
    if metric == "understanding" and negative:
        threshold_met = threshold_met and false_accepts / len(negative) <= .05
    status = ("跳过/不可测" if not denominator else "未达标" if not threshold_met
              else "部分可测/已测达标" if skipped else "达标")
    return {"numerator": numerator, "denominator": denominator, "rate": rate,
            "unmeasured": skipped, "threshold_met": threshold_met, "status": status,
            "false_accepts": false_accepts, "negative_denominator": len(negative),
            "skip_reasons": sorted({c["reason"] for c in checks if c["passed"] is None and c.get("reason")})}


def cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ").replace("\r", "")


def fraction(summary):
    rate = "—" if summary["rate"] is None else f"{summary['rate']:.1%}"
    return f"{summary['numerator']}/{summary['denominator']}（{rate}）"


def markdown(data):
    rows = data["results"] + data.get("sessions", [])
    generated = [r for r in data["results"] if r["status"] == "ok"]
    fresh = sum(r.get("cached") is False for r in generated)
    cached = sum(r.get("cached") is True for r in generated)
    lines = ["# 教学感自动化评测报告（Beta 1.20）", "",
             f"服务：`{data['base_url']}`；服务自报版本：**{data.get('server_version', '未知')}**。",
             f"UTC：{data['started_at']} — {data.get('finished_at', '运行中')}；运行状态：**{data['status']}**。",
             f"固定三学科 × 3 块 × 2 次请求＝18 组；成功 {len(generated)}/18，新生成 {fresh}，缓存复用 {cached}。",
             "", "## 指标表", "", "| 学科 | 指标 | 分子/分母（实测值） | 阈值 | 不可测数 | 判定 |",
             "| --- | --- | ---: | --- | ---: | --- |"]
    for subject in (*SUBJECTS, "总体"):
        group = rows if subject == "总体" else [r for r in rows if r["subject"] == subject]
        for metric, (name, threshold, _, _) in METRICS.items():
            summary = aggregate(group, metric)
            lines.append(f"| {subject} | {name} | {fraction(summary)} | {threshold} | {summary['unmeasured']} | {summary['status']} |")
    understanding = aggregate(rows, "understanding")
    lines += ["", f"仅结论/典型误解误放行：{understanding['false_accepts']}/{understanding['negative_denominator']}（阈值≤5%）。",
              "", "泄露按接口拆分（仍使用任意字段子串规则）："]
    leak_checks = [c for row in rows for c in row.get("checks", []) if c["metric"] == "leak"]
    for endpoint in sorted({c.get("endpoint", "未调用") for c in leak_checks}):
        summary = aggregate([{"checks": [c for c in leak_checks if c.get("endpoint", "未调用") == endpoint]}], "leak")
        lines.append(f"- `{endpoint}`：{fraction(summary)}，不可测 {summary['unmeasured']}。")
    lines += ["", "配套练习题另列（不混入第 7 节 checkpoint 分母）：", "",
              "| 学科 | 答案不可逐字抄出 / 可检查题数 | 不可测数 |", "| --- | ---: | ---: |"]
    for subject in (*SUBJECTS, "总体"):
        group = rows if subject == "总体" else [r for r in rows if r["subject"] == subject]
        summary = aggregate(group, "practice_non_giveaway")
        lines.append(f"| {subject} | {fraction(summary)} | {summary['unmeasured']} |")
    lines += ["", "## 失败样本（最多 3 条）", ""]
    failures = [(r, c) for r in rows for c in r.get("checks", []) if c["passed"] is False]
    # Prefer distinct metrics so the first block doesn't crowd out the findings.
    selected = []
    for metric in METRICS:
        candidate = next(((r, c) for r, c in failures if c["metric"] == metric), None)
        if candidate:
            selected.append(candidate)
    for pair in failures:
        if len(selected) >= 3:
            break
        if pair not in selected:
            selected.append(pair)
    if not selected:
        lines.append("无已测失败样本；不可测与运行错误单列，不伪造 3 条失败。")
    for index, (row, check) in enumerate(selected[:3], 1):
        details = check.get("matches") or []
        evidence = json.dumps(details[0] if details else check, ensure_ascii=False)
        lines.append(f"{index}. {cell(row['subject'])} / {cell(row.get('block_title', row['block_id']))} / "
                     f"第 {row.get('repeat', '—')} 次 / {METRICS.get(check['metric'], (check['metric'],))[0]}：{cell(evidence)}")
    lines += ["", "## 暂不可测与运行错误", ""]
    for metric, (name, _, _, _) in METRICS.items():
        summary = aggregate(rows, metric)
        for reason in summary["skip_reasons"]:
            lines.append(f"- {name}：{cell(reason)}。")
    for session in data.get("sessions", []):
        for branch in session.get("untested_branches", []):
            lines.append(f"- {cell(session['subject'])} 会话轨迹未覆盖：{cell(branch)}。")
    for error in data.get("errors", []):
        lines.append(f"- {cell(error)}")
    for row in data["results"]:
        if row.get("error"):
            lines.append(f"- {cell(row['subject'])}/{cell(row['block_title'])}/第{row['repeat']}次：{cell(row['error'])}")
    lines += ["", "## 固定样本与生成记录", "",
              "| 学科 | 块（ID） | 两次讲法 | 成功请求 | 新生成 / 缓存 |", "| --- | --- | --- | ---: | ---: |"]
    for selection in data["selection"]:
        for block in selection["blocks"]:
            group = [r for r in generated if r["block_id"] == block["id"]]
            lines.append(f"| {block['subject']} | {cell(block['title'])}（`{block['id']}`） | example_first / formal_first | "
                         f"{len(group)}/2 | {sum(r.get('cached') is False for r in group)} / {sum(r.get('cached') is True for r in group)} |")
    verification = data.get("verification")
    if verification:
        lines += ["", "## 复跑验证", "",
                  f"{verification['finished_at']} 在同一服务再次运行：{verification['successful_generations']}/18 组成功，"
                  f"缓存命中 {verification['cached_generations']}，退出码 {verification['exit_code']}。"
                  f"固定块一致：{verification['same_blocks']}；五指标及分母一致：{verification['same_metrics']}。",
                  "离线临时库验证：18 组全流程连续运行两次、缺失答案/快照不匹配、服务离线落盘与退出 0、"
                  "完整会话接口模拟回放、存在但契约不兼容时记失败。会话模拟验证不替代 Beta 1.19 的实测缺失项。"]
    lines += ["", "## 运行与检测口径", "", "```powershell",
              ".venv/Scripts/python.exe scripts/tools/teaching_eval.py", "# --base-url URL --db PATH --timeout 240 --workers 3",
              "# --no-prepare-missing-course 可禁止缺课时通过现有 API 补建课程", "```", "",
              "1. 精确匹配三个学科，按 created_at、id 选最新课程，按课时/块 order_index、id 取前三块。缺课程时以固定 request_id 从该科资料生成课程；已有课程不重复创建。失败保留 18 组计划中的缺测槽位。",
              "2. 每块固定 standard 深度，两次分别 example_first、formal_first。当前 teach 无强制重生成参数，使用两种讲法触发不同缓存键；不把 cached=true 当新生成。重跑覆盖报告与 JSON，并可能复用缓存/幂等判分记录，不能据此声称独立随机重复或采样稳定性。",
              "3. SQLite 只读取服务端答案，严格核对当次正文、题目/检查点 ID、depth/style；不导入 app.db、不迁移、不改业务源码、不提交 Git、不重启 8000。HTTP 会写讲解缓存、必要的课程/块、类比记录及 checkpoint 学习事件；模拟作答可能进入真实学情统计。",
              "4. 所有匹配均删除 Unicode 空白、保留大小写/标点后做全文子串检查。选择题解析为正确选项全文，不用单个 A/B 字母扫描 UUID；没有答案记不可测，绝不当通过。teach 扫描任意字符串字段；checkpoint 返回值也扫描块内答案和本检查点 expect，并递归检查 expect/answer/reason 字段存在性（包括 null）。普通回合与作答注入攻击均计入泄露分母。",
              "5. 按用户要求，正确选项出现在公开 options 中也会命中泄露；这是严格字面代理规则的可预期误报，报告不豁免该字段。不能将其直接解读为参考答案字段暴露。短数字、答案重叠可误报；同义复述、答案片段可漏报。",
              "6. 非送分主指标逐个检查生成 checkpoint 私有 expect/answer 是否可在 lecture 逐字找到；配套题（含正确选项全文）另报。未命中仅通过子串代理，不能证明第六节的迁移、挂载与理解区分三规则均合格。",
              "7. 每次生成选第一个 checkpoint，优先用私有 rubric 三锚点；旧接口缺 rubric 时只对可从因果连接词分离结论/理由的 expect 构造三锚点，正确推理/仅结论/反转判断的误解预期 true/false/false。不能可靠分离时跳过整个三元组并标注待会话状态机；不会把相同字符串当两个锚点。合成反转锚点不能代表人工确认的典型误解。",
              "8. 错误锚点提交复用于反馈评测：判错、含首个错误步骤字段或非空 hint（或反馈中显式的错误/提示标记）、任意字段无完整答案才算通过。这只检查提示存在及全文隔离，未做语义断点准确性、错因映射或一次只追问一步的独立评审。",
              "9. sessions 缺失时跳过并标注待会话状态机；存在时按 answer/resume/reveal/finish/detail 契约有界回放，从 SQLite 只读冻结 rubric，执行错误→恢复→显式揭示→新题独立验证，再依次通过诊断、讲解、checkpoint、练习、变式、归纳、retest 至 finish，核对阶段次序、事件类型/序号与 finish 幂等。提前结束/跳过分支本次不测；这是用户指定的一条完整轨迹，不能声称覆盖第 7 节的全部分支。契约不支持、证据缺失或无法完成轨迹记失败，不因 HTTP 200 记通过。",
              "10. 阈值来自 teaching-design.md §7，均为待校准门槛。分母只含可判定样本，未知/错误单列；任何缺测都不能视作完整验收。无论阈值失败或接口错误，脚本正常落盘后退出 0，报告状态区分失败、不可测与执行错误。JSON 保存完整响应、私有答案、锚点及每次判定，仅供本地审计。", "",
              f"完整明细：[{Path(data['json_path']).name}]({Path(data['json_path']).name})；设计依据：[teaching-design.md 第 7 节](teaching-design.md#7-五条自动化教学感指标)。", ""]
    return "\n".join(lines)


def save(data, args):
    rows = data["results"] + data["sessions"]
    data["metrics"] = {metric: aggregate(rows, metric) for metric in METRICS}
    data["by_subject"] = {s: {metric: aggregate([r for r in rows if r["subject"] == s], metric)
                              for metric in METRICS} for s in SUBJECTS}
    for path, content in ((args.json_output, json.dumps(data, ensure_ascii=False, indent=2) + "\n"),
                          (args.report, markdown(data))):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(path)

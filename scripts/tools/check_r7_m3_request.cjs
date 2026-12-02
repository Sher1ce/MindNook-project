/**
 * R7-M3 前端验收辅助：完成记账请求构造与深链定位断言（纯 Node，不触网、不写库）。
 * 用法：node scripts/tools/check_r7_m3_request.cjs  （从仓库根目录执行）
 * 步骤：把 learning/dailyPlan 等纯 TS 文件用本地 tsc 编译到临时目录，再逐条断言。
 * 退出码：0=PASS，1=FAIL。
 */
"use strict";

const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

async function main() {
  const root = path.resolve(__dirname, "..", "..");
  const frontend = path.join(root, "frontend");
  const outDir = fs.mkdtempSync(path.join(os.tmpdir(), "r7m3-check-"));
  const failures = [];
  const check = (name, condition, detail = "") => {
    if (condition) {
      console.log(`  PASS  ${name}`);
    } else {
      failures.push(name);
      console.error(`  FAIL  ${name}${detail ? ` — ${detail}` : ""}`);
    }
  };

  try {
    // 1) 编译纯逻辑文件（类型导入会被擦除；dailyPlan 无运行时依赖，learning 依赖 core/mistakes）。
    const tscBin = path.join(frontend, "node_modules", ".bin", process.platform === "win32" ? "tsc.cmd" : "tsc");
    const tsc = spawnSync(
      tscBin,
      [
        "--outDir", outDir, "--module", "commonjs", "--target", "es2022",
        "--lib", "es2022,dom,dom.iterable", "--esModuleInterop", "--skipLibCheck",
        "--strict", "--moduleResolution", "node",
        "src/api/client/learning.ts", "src/utils/dailyPlan.ts",
      ],
      { cwd: frontend, encoding: "utf8", shell: process.platform === "win32" },
    );
    if (tsc.status !== 0) {
      console.error("编译失败：", String(tsc.stdout || ""), String(tsc.stderr || ""));
      return 1;
    }

    const dailyPlan = require(path.join(outDir, "utils", "dailyPlan.js"));
    const learning = require(path.join(outDir, "api", "client", "learning.js"));
    const {
      planTaskHref, buildPlanCompleteRequest, planCompleteIdempotencyKey,
      planPendingCount, planKindMetaOf, deferredReasonLabel,
    } = dailyPlan;
    const { normalizeDailyPlan, normalizeDailyPlanTask, learningApi } = learning;

    const task = (over) => ({ id: "t1", kind: "review", minutes: 3, task_token: "tok", ...over });

    // 2) 深链定位。
    const reviewHref = planTaskHref(task({ question_refs: [{ kind: "review_item", id: "ri-1", question_key: "q-1" }] }));
    check("review 深链落 tab=review 且带 plan_task", reviewHref === "/practice?tab=review&plan_task=t1&item=ri-1", reviewHref);

    const redoHref = planTaskHref(task({ kind: "redo", question_refs: [{ kind: "mistake", id: "m-1" }] }));
    check("redo 深链落 tab=review 且带 mistake 锚点", redoHref === "/practice?tab=review&plan_task=t1&mistake=m-1", redoHref);

    const mergedHref = planTaskHref(task({ kind: "redo", question_refs: [{ kind: "review_item", id: "ri-1" }, { kind: "mistake", id: "m-1" }] }));
    check("redo 合并任务优先 mistake 定位", (mergedHref || "").includes("mistake=m-1"), mergedHref);

    const retentionHref = planTaskHref(task({ kind: "retention", due_ids: ["retention:check-9"] }));
    check("retention 深链落 tab=retest 且带 event", retentionHref === "/practice?tab=retest&plan_task=t1&event=check-9", retentionHref);

    const retentionActionHref = planTaskHref(task({ kind: "retention", action: { kind: "retention_check", ref_id: "check-7" } }));
    check("retention 无 due_ids 时回退 action.ref_id", (retentionActionHref || "").includes("event=check-7"), retentionActionHref);

    const wordHref = planTaskHref(task({ kind: "word", due_ids: ["word:apple"] }));
    check("word 深链落单词页", wordHref === "/english?tab=words&plan_task=t1&word=apple", wordHref);

    check("watch 深链保持课时定位", planTaskHref(task({ kind: "watch", course_id: "c1", lesson_id: "l1" })) === "/courses/c1/lessons/l1");
    check("未知 kind 不隐式转 practice（无深链）", planTaskHref(task({ kind: "mystery" })) === null);

    // 3) 未知 kind 归一化不兜底。
    const normalizedWord = normalizeDailyPlanTask({ id: "t2", kind: "word", minutes: 1 });
    check("normalize 保留 word kind", normalizedWord !== null && normalizedWord.kind === "word");
    const normalizedUnknown = normalizeDailyPlanTask({ id: "t3", kind: "mystery" });
    check("normalize 未知 kind 原样保留", normalizedUnknown !== null && normalizedUnknown.kind === "mystery", JSON.stringify(normalizedUnknown));

    // 4) v2 响应归一化。
    const v2 = normalizeDailyPlan({
      day: "2026-11-14", timezone: "Asia/Shanghai", minutes_budget: 30, total_minutes: 21,
      completed_minutes: 0, remaining_minutes: 30, mode: "cram", generated_at: "2026-11-14T08:00:00Z",
      policy_version: "r7-v1", due_counts: { srs: 4, retention: 1, mistake_redo: 0 },
      review_quota: { limit: 10, used: 2, remaining: 8, retries: 1 }, unallocated_minutes: 9,
      repair_summary: { invalid_schedule: 1 },
      tasks: [{
        id: "t4", kind: "retention", reason: "讲义延迟复测已到期", minutes: 4,
        target_point: null, source: null, level: null, due_at: "2026-11-14T08:00:00Z",
        token_version: 2, due_ids: ["retention:check-9"],
        action: { kind: "retention_check", ref_id: "check-9" },
        action_refs: [{ kind: "learning_event", id: "e-1" }], slot: null, cycle: null,
      }],
      deferred: [{ candidate_id: "d1", reason_code: "invalid_schedule", subject_id: "s1", due_ids: ["retention:bad"] }],
    });
    check("v2 plan 归一化 mode", v2.mode === "cram");
    check("v2 plan 归一化 due_counts", v2.due_counts && v2.due_counts.srs === 4, JSON.stringify(v2.due_counts));
    check("v2 plan 归一化 unallocated_minutes", v2.unallocated_minutes === 9);
    check("v2 task 归一化 due_ids/action/token_version", (v2.tasks[0].due_ids || []).includes("retention:check-9")
      && v2.tasks[0].action && v2.tasks[0].action.ref_id === "check-9" && v2.tasks[0].token_version === 2);
    check("v2 deferred 归一化 subject_id/due_ids", v2.deferred[0].subject_id === "s1"
      && (v2.deferred[0].due_ids || []).includes("retention:bad"));

    // 5) 完成记账请求构造与幂等键。
    const completeTask = task({ slot: 2, cycle: 1, token_version: 2, action_refs: [{ kind: "review_history", id: "h-1", question_key: "q-1" }] });
    const key1 = planCompleteIdempotencyKey(completeTask);
    check("幂等键同任务稳定", key1 === planCompleteIdempotencyKey(completeTask), key1);
    check("幂等键含任务身份与 slot/cycle", key1 === "plan:t1:v2:s2:c1", key1);
    check("幂等键区分 slot", planCompleteIdempotencyKey(task({ slot: 1 })) !== planCompleteIdempotencyKey(task({ slot: 2 })));

    const req = buildPlanCompleteRequest(completeTask, "custom-key");
    check("complete 请求体字段齐全", req.task_id === "t1" && req.task_token === "tok"
      && req.idempotency_key === "custom-key" && Array.isArray(req.action_refs)
      && req.action_refs.length === 1 && req.action_refs[0].kind === "review_history"
      && req.action_refs[0].id === "h-1", JSON.stringify(req));
    check("complete 请求缺省幂等键自动生成", buildPlanCompleteRequest(completeTask).idempotency_key === key1);

    // 6) 客户端 planComplete：URL / 方法 / 负载构造（mock fetch，不发网）。
    let capturedUrl = "";
    let capturedInit = null;
    globalThis.fetch = async (url, init) => {
      capturedUrl = String(url);
      capturedInit = init;
      return new Response(JSON.stringify({ task_id: "t1", completed_minutes: 3, remaining_minutes: 27 }), {
        status: 200, headers: { "Content-Type": "application/json" },
      });
    };
    const result = await learningApi.planComplete(req);
    check("planComplete 命中 /api/learning/plan/complete", capturedUrl === "/api/learning/plan/complete", capturedUrl);
    check("planComplete 使用 POST JSON", capturedInit && capturedInit.method === "POST"
      && capturedInit.headers["Content-Type"] === "application/json");
    const sent = capturedInit ? JSON.parse(capturedInit.body) : {};
    check("planComplete 负载为构造的请求体", sent.idempotency_key === "custom-key" && sent.task_id === "t1", JSON.stringify(sent));
    check("planComplete 结果归一化", result.task_id === "t1" && result.remaining_minutes === 27, JSON.stringify(result));

    // 7) 计数与文案。
    check("planPendingCount 只数未完成", planPendingCount({ tasks: [
      { id: "a", kind: "review", minutes: 3, status: "pending" },
      { id: "b", kind: "word", minutes: 1, status: "completed" },
    ] }) === 1);
    check("未知 kind 无执行动作提示", planKindMetaOf("mystake").action === "" && planKindMetaOf("mystake").label === "未知任务");
    check("新 deferred 原因码有中文文案", deferredReasonLabel("invalid_schedule") === "排期数据异常"
      && deferredReasonLabel("source_changed") === "来源已变更");

    // 8) v1（后端开关关闭）响应归一化。
    const v1 = normalizeDailyPlan({
      day: "2026-11-14", timezone: "Asia/Shanghai", minutes_budget: 30, total_minutes: 21,
      completed_minutes: 0, remaining_minutes: 30,
      tasks: [{ id: "v1-1", kind: "review", reason: "间隔复习已到期", minutes: 3, target_point: "kp-1",
        source: { doc_id: "doc-1" }, level: "basic", task_token: "tok-v1", status: "pending" }],
      deferred: [],
    });
    check("v1 响应归一化默认 mode=normal", v1.mode === "normal", v1.mode);
    check("v1 深链带 plan_task 定位", (planTaskHref(v1.tasks[0]) || "").includes("plan_task=v1-1"), planTaskHref(v1.tasks[0]));

    if (failures.length) {
      console.error(`\n${failures.length} 项断言失败`);
      return 1;
    }
    console.log("\n全部断言通过（完成记账请求构造与深链定位）。");
    return 0;
  } catch (cause) {
    console.error("断言执行异常：", cause);
    return 1;
  } finally {
    fs.rmSync(outDir, { recursive: true, force: true });
  }
}

main().then((code) => {
  process.exitCode = code;
});

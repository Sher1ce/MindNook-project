// R7 前端开关：VITE_R7_PLAN_ENABLED，默认 false。
// 关闭（默认）时全部页面走旧实现；开启后页面收敛到统一计划入口。
// 后端 R7_PLAN_ENABLED 保持关闭，前端必须容忍 v1 响应形状（无 mode / action / slot 等新字段）。
export const r7PlanEnabled = import.meta.env.VITE_R7_PLAN_ENABLED === "true";

/** plan 模式：normal=今日计划，cram=冲刺。 */
export type PlanMode = "normal" | "cram";

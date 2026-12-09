import { useEffect, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { AlertCircle, Bot, CheckCircle2, ChevronDown, Clock, Wrench } from "lucide-react";
import type { ChatMessage } from "../../api/types";
import { uiSpring } from "./motion";

export const SUBAGENT_LABELS: Record<string, string> = {
  material_reader: "资料深读",
  academic_search: "学术检索",
  memory_curator: "记忆顾问",
  math_verifier: "公式核验",
  viz_designer: "图解构建",
};

const KNOWN_SUBAGENTS = Object.keys(SUBAGENT_LABELS);

export interface SubagentTraceStep {
  title: string;
  detail?: string;
  tools?: string[];
  status: "running" | "done" | "error";
  at?: number;
}

export interface SubagentTask {
  id: string;
  label: string;
  status: "running" | "done" | "error";
  steps: SubagentTraceStep[];
  preview?: string;
}

type UnknownRecord = Record<string, unknown>;
const asRecord = (v: unknown): UnknownRecord | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as UnknownRecord) : null);
const asString = (v: unknown): string | undefined => (typeof v === "string" && v.trim() ? v.trim() : undefined);

function normalizeStatus(value: unknown): "running" | "done" | "error" {
  const s = typeof value === "string" ? value.toLowerCase() : "";
  if (s === "error" || s === "failed") return "error";
  if (s === "done" || s === "completed" || s === "success") return "done";
  return "running";
}

function detectSubagentId(raw: UnknownRecord): string | undefined {
  for (const key of ["subagent", "agent", "agent_id", "worker", "role", "name", "stage", "kind"]) {
    const val = asString(raw[key]);
    if (!val) continue;
    const hit = KNOWN_SUBAGENTS.find((id) => val === id || val.includes(id));
    if (hit) return hit;
  }
  if (Array.isArray(raw.tools)) {
    for (const tool of raw.tools) {
      if (typeof tool !== "string") continue;
      const hit = KNOWN_SUBAGENTS.find((id) => tool.includes(id));
      if (hit) return hit;
    }
  }
  return undefined;
}

export function extractSubagentTasks(messages: ChatMessage[], streaming = false): SubagentTask[] {
  const assistants = [...messages].reverse().filter((m) => m.role === "assistant");
  for (const msg of assistants) {
    const extra = msg as unknown as UnknownRecord;
    const map = new Map<string, SubagentTask>();

    const ingestItem = (item: unknown, fallbackStatus?: "running" | "done" | "error") => {
      const rec = asRecord(item);
      if (!rec) return;
      const id = detectSubagentId(rec);
      if (!id) return;
      let task = map.get(id);
      if (!task) {
        task = { id, label: SUBAGENT_LABELS[id] ?? id, status: "running", steps: [] };
        map.set(id, task);
      }
      const status = rec.status !== undefined ? normalizeStatus(rec.status) : (fallbackStatus ?? "done");
      const title = asString(rec.detail) ?? asString(rec.title) ?? asString(rec.label) ?? asString(rec.stage) ?? task.label;
      const tools = Array.isArray(rec.tools) ? rec.tools.filter((t): t is string => typeof t === "string") : undefined;
      const preview = asString(rec.output) ?? asString(rec.preview) ?? asString(rec.result) ?? asString(rec.summary);
      if (preview) task.preview = preview;
      task.steps.push({
        title,
        detail: asString(rec.description) ?? asString(rec.reason_code),
        tools,
        status,
        at: typeof rec.at === "number" ? rec.at : undefined,
      });
      if (status === "error") task.status = "error";
      else if (task.status !== "error") task.status = status === "running" ? "running" : "done";
    };

    const rawEvents = [...(Array.isArray(extra.events) ? extra.events : []), ...(Array.isArray(msg.stages) ? msg.stages : [])];
    for (const ev of rawEvents) ingestItem(ev, streaming ? "running" : "done");

    const rawToolResults = extra.tool_results;
    if (Array.isArray(rawToolResults)) {
      for (const tr of rawToolResults) ingestItem(tr, "done");
    } else if (asRecord(rawToolResults)) {
      for (const [k, v] of Object.entries(rawToolResults as UnknownRecord)) {
        ingestItem({ subagent: k, ...(asRecord(v) ?? { output: typeof v === "string" ? v : undefined }) }, "done");
      }
    }

    for (const action of msg.agent_actions_json?.items ?? []) ingestItem(action, "done");
    if (map.size > 0) return Array.from(map.values());
  }
  return [];
}

export function SubagentWorkbenchPanel({ tasks, defaultCollapsed = false }: { tasks: SubagentTask[]; defaultCollapsed?: boolean }) {
  const reduceMotion = useReducedMotion();
  const [collapsed, setCollapsed] = useState(defaultCollapsed);
  const [selectedId, setSelectedId] = useState<string>(() => tasks[0]?.id ?? "");

  useEffect(() => {
    if (!tasks.some((t) => t.id === selectedId)) setSelectedId(tasks[0]?.id ?? "");
  }, [tasks, selectedId]);

  if (tasks.length === 0) return null;
  const doneCount = tasks.filter((t) => t.status === "done").length;
  const activeTask = tasks.find((t) => t.id === selectedId) ?? tasks[0];

  return (
    <section aria-label="多智能体协作工作台" className="editorial-surface rounded-panel border border-line bg-ground p-3 text-text">
      <button type="button" aria-expanded={!collapsed} onClick={() => setCollapsed((v) => !v)} className="flex w-full items-center justify-between gap-2 text-left">
        <div className="flex min-w-0 items-center gap-2">
          <Bot size={15} className="shrink-0 text-accent" aria-hidden="true" />
          <span className="truncate text-[13px] font-medium text-text">子代理工作台</span>
          <span className="tabular-nums rounded-control bg-surface px-1.5 py-0.5 text-[11px] font-medium text-muted">
            完成 {doneCount}/{tasks.length}
          </span>
        </div>
        <ChevronDown size={14} aria-hidden="true" className={`shrink-0 text-muted transition-transform ${collapsed ? "-rotate-90" : ""}`} />
      </button>

      <AnimatePresence initial={false}>
        {!collapsed && (
          <motion.div
            initial={reduceMotion ? false : { opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={reduceMotion ? { opacity: 0 } : { opacity: 0, height: 0 }}
            transition={uiSpring}
            className="overflow-hidden"
          >
            <div className="mt-2.5 flex flex-wrap gap-1 rounded-control bg-surface p-1">
              {tasks.map((task) => {
                const active = task.id === activeTask.id;
                return (
                  <button
                    key={task.id}
                    type="button"
                    onClick={() => setSelectedId(task.id)}
                    className={`editorial-press inline-flex items-center gap-1.5 rounded-control px-2 py-1 text-[12px] font-medium transition-colors ${
                      active ? "border border-line bg-ground text-text shadow-sm" : "border border-transparent text-muted hover:text-text"
                    }`}
                  >
                    <span
                      aria-hidden="true"
                      className={`h-1.5 w-1.5 rounded-full ${
                        task.status === "done" ? "bg-accent" : task.status === "error" ? "bg-negative" : "animate-pulse bg-warning"
                      }`}
                    />
                    <span>{task.label}</span>
                  </button>
                );
              })}
            </div>

            {activeTask && (
              <div className="mt-3 space-y-2.5">
                <ol className="space-y-1.5 border-l border-line pl-3">
                  {activeTask.steps.map((step, idx) => (
                    <li key={`${activeTask.id}-step-${idx}`} className="relative text-xs">
                      <div className="flex items-start justify-between gap-2">
                        <span className="flex items-center gap-1.5 font-medium text-text">
                          {step.status === "done" ? (
                            <CheckCircle2 size={12} className="shrink-0 text-accent" aria-hidden="true" />
                          ) : step.status === "error" ? (
                            <AlertCircle size={12} className="shrink-0 text-negative" aria-hidden="true" />
                          ) : (
                            <Clock size={12} className="shrink-0 text-warning" aria-hidden="true" />
                          )}
                          <span>{step.title}</span>
                        </span>
                        {typeof step.at === "number" && (
                          <span className="tabular-nums shrink-0 text-[11px] text-muted">{(step.at / 1000).toFixed(1)}s</span>
                        )}
                      </div>
                      {step.tools && step.tools.length > 0 && (
                        <div className="mt-1 flex flex-wrap gap-1">
                          {step.tools.map((tool) => (
                            <span key={tool} className="inline-flex items-center gap-1 rounded bg-surface px-1.5 py-0.5 text-[11px] text-muted">
                              <Wrench size={10} aria-hidden="true" />
                              {tool}
                            </span>
                          ))}
                        </div>
                      )}
                    </li>
                  ))}
                </ol>

                {activeTask.preview && (
                  <div className="rounded-control border border-line bg-surface/60 p-2.5 text-xs leading-relaxed text-text">
                    <div className="mb-1 text-[11px] font-medium text-muted">输出预览</div>
                    <p className="line-clamp-4 whitespace-pre-wrap [overflow-wrap:anywhere]">{activeTask.preview}</p>
                  </div>
                )}
              </div>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </section>
  );
}

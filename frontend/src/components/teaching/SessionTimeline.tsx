import { Clock3 } from "lucide-react";
import { formatLearningTime } from "../../utils/learning";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { phaseIndex, phaseLabel, turnContent, type TeachingTurn } from "./api";

const kinds: Record<string, string> = { question: "当前提问", answer: "提交作答", feedback: "作答反馈", hint: "提示", reveal: "查看解析", resume: "恢复会话", summary: "学习小结", explanation: "讲解", lecture: "讲解", phase: "阶段更新", finish: "结束会话" };

export function SessionTimeline({ turns, warning }: { turns: TeachingTurn[]; warning: string }) {
  return <details open className="min-w-0 rounded-panel border border-line bg-ground p-4 lg:sticky lg:top-6">
    <summary className="min-h-11 cursor-pointer text-sm font-medium">
      <span className="inline-flex items-center gap-2"><Clock3 size={16} aria-hidden="true" />会话时间线 <span className="num text-muted">{turns.length}</span></span>
    </summary>
    {warning && <p role="status" className="mb-3 text-sm leading-6 text-warning">{warning}</p>}
    {turns.length ? <ol className="max-h-[32rem] space-y-4 overflow-y-auto overscroll-contain pr-1">
      {turns.map((turn, index) => <li key={`${turn.created_at}:${index}`} className="min-w-0 border-t border-line pt-3">
        <div className="flex flex-wrap items-center justify-between gap-1 text-xs text-muted">
          <span className="font-medium text-text">{turn.role === "user" || turn.role === "student" ? "你" : "助教"} · {kinds[turn.kind] ?? (phaseIndex(turn.kind) >= 0 ? phaseLabel(turn.kind) : "教学记录")}</span>
          {turn.created_at && <time dateTime={turn.created_at}>{formatLearningTime(turn.created_at)}</time>}
        </div>
        <div className="mt-1 min-w-0 break-words text-sm leading-6">
          <MarkdownAnswer content={turnContent(turn) || "已记录本次教学进展。"} />
        </div>
      </li>)}
    </ol> : <p className="py-4 text-sm leading-6 text-muted">还没有会话记录，提交第一份作答后会显示在这里。</p>}
  </details>;
}

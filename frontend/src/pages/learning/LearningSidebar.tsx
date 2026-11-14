// Domain: 教 (learning).
import { Check, Layers } from "lucide-react";
import { Card } from "../../components/Card";
import { AssistantCard } from "../../components/learning/AssistantCard";
import type { LearningSessionState } from "./helpers";
import type { LearningSessionController } from "./useLearningSession";

type LearningSidebarProps = Pick<LearningSessionController,
  | "subjectId"
  | "subjectName"
  | "assistant"
  | "setAssistant"
  | "activeBlockId"
  | "visitedIds"
  | "askWithContext"
> & { session: LearningSessionState };

export function LearningSidebar({
  session, subjectId, subjectName, assistant, setAssistant, activeBlockId, visitedIds, askWithContext,
}: LearningSidebarProps) {
  return (
        <aside className="min-w-0 space-y-4 xl:sticky xl:top-8">
          <AssistantCard
            subjectId={session.subject.id || subjectId}
            subjectName={session.subject.name || subjectName}
            assistant={assistant}
            onUpdated={setAssistant}
            onAsk={() => askWithContext(
              `问助教 · ${session.subject.name}`,
              "请用这门学科助教的身份，先问我一个关于当前学习目标的问题，再决定接下来怎么讲。",
            )}
          />

          <Card className="min-w-0">
            <div className="flex items-center gap-2">
              <Layers size={16} aria-hidden="true" className="text-muted" />
              <h2 className="text-sm font-semibold text-text">本节路线</h2>
            </div>
            <ol className="mt-3 space-y-1">
              {session.blocks.map((block, index) => {
                const current = block.id === activeBlockId;
                const visited = visitedIds.includes(block.id);
                return (
                  <li
                    key={block.id}
                    aria-current={current ? "step" : undefined}
                    className={`flex min-w-0 items-start gap-2.5 rounded-row px-2 py-2 ${
                      current ? "bg-surface" : ""
                    }`}
                  >
                    <span
                      aria-hidden="true"
                      className={`num mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[11px] ${
                        current
                          ? "border-accent bg-accent text-accent-ink"
                          : visited
                            ? "border-positive text-positive"
                            : "border-control text-muted"
                      }`}
                    >
                      {visited && !current ? <Check size={11} /> : index + 1}
                    </span>
                    <span
                      className={`min-w-0 break-words text-[13px] leading-5 ${
                        current ? "font-medium text-text" : "text-muted"
                      }`}
                    >
                      {block.title}
                    </span>
                  </li>
                );
              })}
            </ol>
            {session.course && (
              <p className="mt-3 border-t border-line pt-3 text-[12px] leading-5 text-muted">
                {session.course.title}
              </p>
            )}
          </Card>
        </aside>
  );
}

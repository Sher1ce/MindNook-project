import { memo, useLayoutEffect, useMemo, useRef, type ComponentProps } from "react";
import { motion, useReducedMotion } from "motion/react";
import { Clock } from "lucide-react";
import { ChatMessageItem as MessageBody } from "../ChatMessageItem";
import { CanvasPreviewContext } from "../viz/CanvasPreviewContext";
import { type ChatMessage, type Citation } from "../../api/types";
import { AppRouteCard, normalizeAppRoute } from "./AppRouteCard";
import { CourseLaunchCard, courseLaunchPath } from "./CourseLaunchCard";
import { CourseSpecConfirmCard } from "./CourseSpecConfirmCard";
import { MicroLessonProposalCard } from "./MicroLessonProposalCard";
import { RetrievalSourceBar } from "./RetrievalSourceBar";
import { RunActionCard } from "./RunActionCard";
import { uiSpring } from "./motion";

type MessageProps = ComponentProps<typeof MessageBody>;
type TurnActions = Pick<Required<MessageProps>, "onImported" | "onAskVariant" | "onSendPrompt" | "onRecall" | "onEditMessage"> & {
  openSource: (index: number, citation?: Citation) => void;
  onExcludeAndRetry?: (documentId: string | number, question: string) => void;
  onExcludeInSession?: (documentId: string, title: string) => void;
};
const MemoizedMessageBody = memo(MessageBody);

export function useTurnActions(actions: TurnActions): TurnActions {
  const latest = useRef(actions);
  useLayoutEffect(() => { latest.current = actions; }, [actions]);
  return useMemo(() => ({
    onImported: (doc) => latest.current.onImported(doc),
    onAskVariant: (question, answer) => latest.current.onAskVariant(question, answer),
    onSendPrompt: (prompt) => latest.current.onSendPrompt(prompt),
    onRecall: (id) => latest.current.onRecall(id),
    onEditMessage: (message, next) => latest.current.onEditMessage(message, next),
    openSource: (index, citation) => latest.current.openSource(index, citation),
    onExcludeAndRetry: (documentId, question) => latest.current.onExcludeAndRetry?.(documentId, question),
    onExcludeInSession: (documentId, title) => latest.current.onExcludeInSession?.(documentId, title),
  }), []);
}

type RouteCardItem = { path: string; title?: string; isCourse: boolean };

function extractRouteCards(message: ChatMessage): RouteCardItem[] {
  const seen = new Set<string>();
  const cards: RouteCardItem[] = [];
  const push = (rawPath: unknown, title?: string) => {
    const course = courseLaunchPath(rawPath);
    const normalized = course ?? normalizeAppRoute(rawPath);
    if (!normalized || seen.has(normalized) || message.content.includes(normalized)) return;
    seen.add(normalized);
    cards.push({ path: normalized, title, isCourse: Boolean(course) });
  };

  for (const item of message.agent_actions_json?.items ?? []) {
    if (item.kind === "confirm_course_spec") continue;
    if (item.kind === "create_study_course" || item.reason_code === "create_study_course") {
      const id = item.target_id;
      push(item.route || (typeof id === "string" ? "/courses/" + id : undefined), item.label);
    } else if (item.route) {
      push(item.route, item.label);
    }
  }

  const { tool_results: results } = message as ChatMessage & {
    tool_results?: { name?: string; result?: { action_url?: unknown; url?: unknown; route?: unknown; course_id?: unknown; title?: string; label?: string } }[];
  };
  if (Array.isArray(results)) {
    for (const entry of results) {
      const res = entry?.result;
      if (!res) continue;
      const title = res.title ?? res.label;
      push(res.action_url ?? res.route ?? res.url, title);
      if (entry.name === "create_study_course" && typeof res.course_id === "string") {
        push("/courses/" + res.course_id, title);
      }
    }
  }
  return cards;
}

export const ChatMessageItem = memo(function ChatMessageItem({
  actions, index, canRecall, canEdit, excludedIds, showMicroLessonProposal = false, onDismissMicroLessonProposal, ...props
}: Omit<MessageProps, keyof TurnActions | "onOpenCitation"> & {
  actions: TurnActions;
  index: number;
  canRecall: boolean;
  canEdit: boolean;
  excludedIds?: string[];
  showMicroLessonProposal?: boolean;
  onDismissMicroLessonProposal?: () => void;
}) {
  const { actionsDisabled, streaming, message, question } = props;
  const reduceMotion = useReducedMotion();
  const citationHandler = useMemo(() => (citation?: Citation) => actions.openSource(index, citation), [actions, index]);
  const preview = useMemo(() => ({
    streaming,
    regenerate: actionsDisabled ? undefined : () => actions.onSendPrompt(
      "请重新生成上次的交互演示：优先使用 ```viz-scene JSON（matrix-attention / stepper-flow / function-plot），或使用主题融合的自包含 ```interactive-html（可使用内联 JS 与 window.MindNookViz，背景保持与页面主题一致）。"
        + (question ? "\n原问题：" + question : ""),
    ),
  }), [actions, actionsDisabled, question, streaming]);
  const routeCards = message.role === "assistant" && !streaming ? extractRouteCards(message) : [];
  const draftIds = message.role === "assistant" && !streaming
    ? [...new Set((message.agent_actions_json?.items ?? []).flatMap(item =>
      item.kind === "confirm_course_spec" && item.target_id ? [item.target_id] : []))]
    : [];
  const incoming = !reduceMotion && (streaming || message.id.startsWith("user-"));

  return (
    <motion.div className={`min-w-0 [&_.editorial-enter]:!animate-none ${incoming ? "mn-msg-enter" : ""}`}
      initial={incoming ? { opacity: 0, y: 4 } : false} animate={{ opacity: 1, y: 0 }} transition={uiSpring}>
      <CanvasPreviewContext.Provider value={preview}>
        <MemoizedMessageBody {...props}
          onImported={actions.onImported} onAskVariant={actions.onAskVariant} onSendPrompt={actions.onSendPrompt}
          onRecall={canRecall ? actions.onRecall : undefined}
          onEditMessage={canEdit ? actions.onEditMessage : undefined} onOpenCitation={citationHandler} />
      </CanvasPreviewContext.Provider>
      {message.role === "assistant" && !streaming && (
        <RetrievalSourceBar
          message={message}
          question={question}
          excludedIds={excludedIds}
          disabled={actionsDisabled}
          onOpenSource={citationHandler}
          onExcludeAndRetry={actions.onExcludeAndRetry}
          onExcludeInSession={actions.onExcludeInSession}
        />
      )}
      {draftIds.map(draftId => <CourseSpecConfirmCard key={draftId} draftId={draftId} disabled={actionsDisabled} />)}
      {message.role === "assistant" && (Boolean(message.confirmation_required) || (!streaming && Boolean(message.run_id))) && (
        <RunActionCard
          key={message.confirmation_required?.run_id || message.run_id || message.id}
          confirmation={message.confirmation_required}
          runId={message.run_id}
          runStatus={message.run_status}
          confirmationStatus={message.confirmation_status}
          verification={message.verification}
          stepsTotal={message.steps_total}
          stepsCompleted={message.steps_completed}
          disabled={streaming && Boolean(message.confirmation_required) ? false : actionsDisabled}
        />
      )}
      {routeCards.length > 0 && (
        <div className="mt-1 flex flex-wrap gap-2">
          {routeCards.map((card) => card.isCourse
            ? <CourseLaunchCard key={card.path} to={card.path} title={card.title} />
            : <AppRouteCard key={card.path} to={card.path} title={card.title} />)}
        </div>
      )}
      {message.role === "assistant" && !streaming && showMicroLessonProposal && message.micro_lesson_proposal && (
        <MicroLessonProposalCard
          proposal={message.micro_lesson_proposal}
          disabled={actionsDisabled}
          onDismiss={onDismissMicroLessonProposal}
        />
      )}
      {message.role === "assistant" && !streaming && Boolean(
        message.auto_retest_scheduled === true
        || (typeof message.auto_retest_scheduled === "object" && message.auto_retest_scheduled && message.auto_retest_scheduled.scheduled !== false),
      ) && (
        <p role="status" className="mt-2 inline-flex items-center gap-1.5 text-[12px] text-muted">
          <Clock size={12} className="text-jade" aria-hidden="true" />
          <span>
            {typeof message.auto_retest_scheduled === "object" && message.auto_retest_scheduled?.label
              ? message.auto_retest_scheduled.label
              : "已自动排入 24h 复测"}
          </span>
        </p>
      )}
    </motion.div>
  );
});

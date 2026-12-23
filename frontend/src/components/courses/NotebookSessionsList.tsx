import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, FileText, MessageSquare } from "lucide-react";
import type { SubjectWorkspaceSession } from "../../api/types";
import { formatRelativeTime } from "../../utils/formatRelativeTime";
import { AnimatedCollapse } from "../ui/MotionPrimitives";

interface NotebookSessionsListProps {
  sessions?: SubjectWorkspaceSession[];
  notesCount?: number;
  aiDraftNotesCount?: number;
}

const INITIAL_VISIBLE = 6;

/**
 * 极简「过往对话」细线列表：
 * 展示归属本笔记本的历史会话（标题 + 消息数 tabular-nums + 相对时间），点击直达 `/chat?session=...`。
 */
export function NotebookSessionsList({
  sessions = [],
  notesCount,
  aiDraftNotesCount,
}: NotebookSessionsListProps) {
  const [expanded, setExpanded] = useState(false);
  const initialSessions = sessions.slice(0, INITIAL_VISIBLE);
  const overflowSessions = sessions.slice(INITIAL_VISIBLE);
  const hasMore = overflowSessions.length > 0;

  const renderSessionRow = (session: SubjectWorkspaceSession) => (
    <li key={session.id}>
      <Link
        to={`/chat?session=${encodeURIComponent(session.id)}`}
        className="mn-card-lift mn-press group -mx-2 flex items-center justify-between gap-3 rounded-row border border-transparent px-2 py-2.5 hover:bg-right-pane/70 hover:text-accent"
      >
        <span className="min-w-0 flex-1 truncate text-[13px] font-medium text-text group-hover:text-accent">
          {session.title || "未命名对话"}
        </span>
        <div className="flex shrink-0 items-center gap-3 text-[12px] text-muted">
          <span className="num">{session.message_count} 条</span>
          {session.updated_at && (
            <span className="num w-10 text-right">{formatRelativeTime(session.updated_at)}</span>
          )}
          <ChevronRight
            size={13}
            aria-hidden="true"
            className="text-muted/60 transition-transform group-hover:translate-x-0.5 group-hover:text-accent"
          />
        </div>
      </Link>
    </li>
  );

  return (
    <section aria-label="过往对话" className="rounded-panel border border-line bg-ground p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule pb-2.5">
        <div className="flex items-center gap-2">
          <MessageSquare size={15} className="text-accent" aria-hidden="true" />
          <h2 className="font-sans text-[14px] font-semibold text-text">过往对话</h2>
          <span className="num rounded-full bg-surface px-1.5 py-0.5 text-[11px] text-muted">
            {sessions.length}
          </span>
        </div>

        <div className="flex items-center gap-3 text-[12px]">
          {typeof notesCount === "number" && notesCount > 0 && (
            <Link
              to="/notes/archive"
              className="num inline-flex items-center gap-1 text-muted transition-colors hover:text-accent"
            >
              <FileText size={12} aria-hidden="true" />
              <span>笔记 {notesCount}</span>
            </Link>
          )}
          {typeof aiDraftNotesCount === "number" && aiDraftNotesCount > 0 && (
            <Link
              to="/notes/archive?filter=ai_draft"
              className="num rounded-full bg-amber-soft px-2 py-0.5 text-[11px] font-medium text-amber transition-opacity hover:opacity-85"
            >
              {aiDraftNotesCount} 份草稿待确认
            </Link>
          )}
        </div>
      </div>

      {initialSessions.length > 0 ? (
        <>
          <ul className="mn-stagger divide-y divide-rule">
            {initialSessions.map(renderSessionRow)}
          </ul>
          {hasMore && (
            <>
              <AnimatedCollapse open={expanded}>
                <ul className="divide-y divide-rule border-t border-rule">
                  {overflowSessions.map(renderSessionRow)}
                </ul>
              </AnimatedCollapse>
              <div className="mt-2 border-t border-rule pt-2 text-center">
                <button
                  type="button"
                  aria-expanded={expanded}
                  onClick={() => setExpanded((prev) => !prev)}
                  className="mn-press text-[12px] font-medium text-muted transition-colors hover:text-accent"
                >
                  {expanded ? "收起部分对话" : `展开全部 ${sessions.length} 条对话`}
                </button>
              </div>
            </>
          )}
        </>
      ) : (
        <div className="mt-3 rounded-row border border-dashed border-control bg-right-pane px-3.5 py-3 text-[13px] text-muted">
          还没有归属本笔记本的对话，在下方输入框直接提问即可自动绑定本笔记本资料。
        </div>
      )}
    </section>
  );
}

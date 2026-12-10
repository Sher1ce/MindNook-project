import type { RefObject } from "react";
import { motion, useReducedMotion } from "motion/react";
import { X } from "lucide-react";
import type { ChatMessage, Citation, Document } from "../../api/types";
import { WebSources } from "../WebSources";
import { uiSpring } from "./motion";

interface AgentSourcePaneProps {
  sourceMessage: ChatMessage;
  selectedCitation?: Citation;
  closeRef: RefObject<HTMLButtonElement>;
  onClose: () => void;
  onImported: (doc: Document) => void;
}

export function AgentSourcePane({
  sourceMessage,
  selectedCitation,
  closeRef,
  onClose,
  onImported,
}: AgentSourcePaneProps) {
  const reduceMotion = useReducedMotion();

  return (
    <motion.aside
      key="sources"
      aria-label="回答来源"
      className="agent-source-pane flex min-w-0 flex-col bg-ground !animate-none max-xl:absolute max-xl:inset-y-0 max-xl:right-0 max-xl:z-30 max-xl:max-w-full max-xl:shadow-float"
      initial={{ opacity: 0, x: reduceMotion ? 0 : 12 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: reduceMotion ? 0 : 12, pointerEvents: "none" }}
      transition={uiSpring}
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
    >
      <header className="flex items-center justify-between gap-2 px-4 py-3">
        <h2 className="font-display text-xl text-text">{selectedCitation ? "原文溯源" : "网页来源"}</h2>
        <button
          ref={closeRef}
          type="button"
          aria-label="关闭来源分屏"
          onClick={onClose}
          className="editorial-press flex h-10 w-10 items-center justify-center rounded-control text-muted hover:bg-surface"
        >
          <X size={18} aria-hidden="true" />
        </button>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-5 [overflow-wrap:anywhere]">
        {selectedCitation ? (
          <>
            <h3 className="font-medium text-text">{selectedCitation.document_title}</h3>
            {selectedCitation.locator && <p className="mt-1 text-[13px] text-muted">{selectedCitation.locator}</p>}
            <blockquote className="mt-4 whitespace-pre-wrap border-l border-line pl-3 text-sm leading-relaxed text-text">
              {selectedCitation.quote || "这条引用没有可显示的原文摘录。"}
            </blockquote>
          </>
        ) : (
          <WebSources expanded citations={sourceMessage.web_citations} onImported={onImported} />
        )}
      </div>
    </motion.aside>
  );
}

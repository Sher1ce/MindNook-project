import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Loader2,
  RefreshCw,
  Sparkles,
  X,
  XCircle,
} from "lucide-react";
import { api } from "../../api/client";
import type { LearningDraft } from "../../api/types";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { Modal } from "../Modal";
import { Skeleton } from "../Skeleton";

type DraftStatus = "draft" | "confirmed" | "rejected";

interface DraftRow extends LearningDraft {
  status: DraftStatus;
  busy: boolean;
  error: string;
}

function errorMessage(cause: unknown, fallback: string): string {
  return cause instanceof Error && cause.message ? cause.message : fallback;
}

function normalizeDrafts(raw: LearningDraft[] | undefined): DraftRow[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((draft) => {
    if (!draft || typeof draft.id !== "string" || typeof draft.name !== "string") return [];
    return [{
      id: draft.id,
      name: draft.name,
      essence: typeof draft.essence === "string" ? draft.essence : "",
      pitfall: typeof draft.pitfall === "string" ? draft.pitfall : "",
      source_block_id: draft.source_block_id ?? null,
      status: "draft" as const,
      busy: false,
      error: "",
    }];
  });
}

/**
 * 归纳师面板：一次学习结束后，先由后端整理今天的事件，再把草稿逐条交给用户决定。
 * 接口失败或没有任何草稿时都保留可关闭、可重试的出口，不影响本次学习小结。
 */
export function SummarizerPanel({
  subjectId,
  since,
  onClose,
}: {
  subjectId: string;
  since?: string;
  onClose: () => void;
}) {
  const [drafts, setDrafts] = useState<DraftRow[]>([]);
  const [note, setNote] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [cached, setCached] = useState(false);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    let live = true;
    setLoading(true);
    setError("");
    setDrafts([]);
    setNote("");
    setCached(false);
    api.learningSummarize(subjectId, since)
      .then((result) => {
        if (!live) return;
        setDrafts(normalizeDrafts(result?.drafts));
        setNote(typeof result?.note_md === "string" ? result.note_md : "");
        setCached(result?.cached === true);
      })
      .catch((cause: unknown) => {
        if (!live) return;
        setError(errorMessage(cause, "归纳师暂时没有整理出来，请稍后重试。"));
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [subjectId, since, reloadKey]);

  const pending = drafts.filter((draft) => draft.status === "draft").length;
  const confirmed = drafts.filter((draft) => draft.status === "confirmed").length;
  const rejected = drafts.filter((draft) => draft.status === "rejected").length;
  const allProcessed = !loading && !error && drafts.length > 0 && pending === 0;

  function updateDraft(
    draftId: string,
    update: (draft: DraftRow) => DraftRow,
  ) {
    setDrafts((previous) => previous.map((draft) => (
      draft.id === draftId ? update(draft) : draft
    )));
  }

  async function decide(draft: DraftRow, action: "confirm" | "reject") {
    if (draft.busy || draft.status !== "draft") return;
    updateDraft(draft.id, (item) => ({ ...item, busy: true, error: "" }));
    try {
      if (action === "confirm") await api.confirmLearningDraft(draft.id);
      else await api.rejectLearningDraft(draft.id);
      if (!mounted.current) return;
      updateDraft(draft.id, (item) => ({
        ...item,
        busy: false,
        status: action === "confirm" ? "confirmed" : "rejected",
      }));
    } catch (cause) {
      if (!mounted.current) return;
      updateDraft(draft.id, (item) => ({
        ...item,
        busy: false,
        error: errorMessage(cause, action === "confirm" ? "确认失败，请重试。" : "忽略失败，请重试。"),
      }));
    }
  }

  return (
    <Modal title="归纳师整理" onClose={onClose}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <p className="flex min-w-0 items-start gap-2 text-[13px] leading-6 text-muted">
          <Sparkles size={16} aria-hidden="true" className="mt-1 shrink-0 text-accent" />
          <span className="min-w-0 break-words">
            归纳师已把今天学过、做过的内容整理成知识点草稿。确认后才会入库，忽略的草稿不会写入知识点。
          </span>
        </p>
        {!loading && !error && drafts.length > 0 && (
          <Badge tone={allProcessed ? "positive" : "neutral"}>
            {allProcessed ? "全部处理完" : `待处理 ${pending}`}
          </Badge>
        )}
      </div>

      {loading && (
        <div className="mt-5" role="status" aria-label="归纳师正在整理">
          <div className="mb-4 flex items-center gap-2 text-sm text-text">
            <Loader2 size={16} aria-hidden="true" className="animate-spin text-accent" />
            归纳师正在整理今天的讲义与作答…
          </div>
          <Skeleton rows={2} rowClassName="h-32" label="正在整理知识点草稿" />
        </div>
      )}

      {!loading && error && (
        <div className="mt-5 rounded-panel border border-line bg-surface p-4" role="alert">
          <div className="flex items-start gap-2.5">
            <AlertCircle size={18} aria-hidden="true" className="mt-0.5 shrink-0 text-negative" />
            <div className="min-w-0">
              <p className="text-sm font-medium text-text">这次整理没有完成</p>
              <p className="mt-1 break-words text-[13px] leading-6 text-muted">{error}</p>
            </div>
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button className="min-h-11" onClick={() => setReloadKey((value) => value + 1)}>
              <RefreshCw size={15} aria-hidden="true" />
              重新整理
            </Button>
            <Button className="min-h-11" variant="secondary" onClick={onClose}>
              先看小结
            </Button>
          </div>
        </div>
      )}

      {!loading && !error && drafts.length === 0 && (
        <div className="mt-5 rounded-panel border border-dashed border-line bg-surface px-5 py-8 text-center">
          <CheckCircle2 size={26} aria-hidden="true" className="mx-auto text-muted" />
          <p className="mt-3 text-sm font-medium text-text">今天还没有可整理的新内容</p>
          <p className="mx-auto mt-1 max-w-[44ch] text-[13px] leading-6 text-muted">
            学过一块讲义或提交过练习后，再点「完成本节」，归纳师会把它们整理成可确认的知识点。
          </p>
          <Button className="mt-4 min-h-11" variant="secondary" onClick={onClose}>
            回到学习小结
          </Button>
        </div>
      )}

      {!loading && !error && drafts.length > 0 && (
        <>
          {note.trim() && (
            <div className="mt-4 rounded-row bg-surface px-4 py-3">
              <p className="mb-1 flex items-center gap-1.5 text-[12px] text-muted">
                <Sparkles size={12} aria-hidden="true" />
                归纳师备注
              </p>
              <div className="break-words text-[13px] leading-6 text-muted">
                <MarkdownAnswer content={note} />
              </div>
            </div>
          )}

          <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
            <p className="num text-[12px] text-muted">
              {confirmed + rejected} / {drafts.length} 条已处理
            </p>
            {cached && <span className="text-[12px] text-muted">沿用今天已生成的整理批次</span>}
          </div>

          <ul className="mt-3 space-y-3">
            {drafts.map((draft) => (
              <li
                key={draft.id}
                className={`min-w-0 rounded-panel border border-line p-4 ${
                  draft.status === "draft" ? "bg-ground" : "bg-surface"
                }`}
              >
                <div className="flex min-w-0 flex-wrap items-start justify-between gap-2">
                  <h3 className="min-w-0 break-words text-base font-medium text-text">{draft.name}</h3>
                  {draft.status === "confirmed" && (
                    <Badge tone="positive">
                      <CheckCircle2 size={12} aria-hidden="true" />
                      已入库
                    </Badge>
                  )}
                  {draft.status === "rejected" && (
                    <Badge>
                      <XCircle size={12} aria-hidden="true" />
                      已忽略
                    </Badge>
                  )}
                </div>

                <dl className="mt-2.5 space-y-2 text-[13px] leading-6">
                  <div className="flex min-w-0 items-start gap-2">
                    <dt className="shrink-0 text-muted">本质</dt>
                    <dd className="min-w-0 break-words text-text">{draft.essence || "—"}</dd>
                  </div>
                  <div className="flex min-w-0 items-start gap-2">
                    <dt className="shrink-0 text-muted">易错</dt>
                    <dd className="min-w-0 break-words text-muted">{draft.pitfall || "暂无易错点"}</dd>
                  </div>
                </dl>

                {draft.error && (
                  <p role="alert" className="mt-2 break-words text-[12px] leading-5 text-negative">
                    {draft.error}
                  </p>
                )}

                {draft.status === "draft" && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Button
                      className="min-h-11"
                      busy={draft.busy}
                      disabled={draft.busy}
                      onClick={() => void decide(draft, "confirm")}
                    >
                      <Check size={15} aria-hidden="true" />
                      确认入库
                    </Button>
                    <Button
                      className="min-h-11"
                      variant="secondary"
                      disabled={draft.busy}
                      onClick={() => void decide(draft, "reject")}
                    >
                      <X size={15} aria-hidden="true" />
                      忽略
                    </Button>
                  </div>
                )}
              </li>
            ))}
          </ul>

          {allProcessed && (
            <div
              role="status"
              className="mt-4 flex min-w-0 items-start gap-3 rounded-panel border border-line bg-surface px-4 py-4"
            >
              <CheckCircle2 size={22} aria-hidden="true" className="mt-0.5 shrink-0 text-positive" />
              <div className="min-w-0">
                <p className="text-sm font-medium text-text">已整理 {confirmed} 个知识点</p>
                <p className="mt-1 break-words text-[13px] leading-5 text-muted">
                  {rejected > 0
                    ? `另有 ${rejected} 条草稿已忽略，没有写入知识点。`
                    : "草稿已全部处理完，可以回到本次学习小结了。"}
                </p>
              </div>
            </div>
          )}
        </>
      )}

      <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-4">
        <p className="text-[12px] leading-5 text-muted">草稿确认后才会出现在学科知识点里。</p>
        <Button className="min-h-11" variant={allProcessed ? "primary" : "secondary"} onClick={onClose}>
          {allProcessed ? "完成" : "稍后处理"}
        </Button>
      </div>
    </Modal>
  );
}

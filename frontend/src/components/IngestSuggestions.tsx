import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, checkDocumentImport } from "../api/client";
import type { Classification, Document, Subject, SuggestIngest } from "../api/types";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { Spinner } from "./Spinner";
import { useToast } from "./Toast";

function safeUrl(value: string): string | null {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

function suggestionTitle(suggestion: SuggestIngest): string {
  return suggestion.title?.trim() || suggestion.domain?.trim() || suggestion.url;
}

function recommendationText(
  classification: Classification | null,
  subjects: Subject[],
  suggestion: SuggestIngest,
): string {
  const name = classification?.subject_name
    || subjects.find((subject) => subject.id === classification?.subject_id)?.name
    || suggestion.subject_name
    || "";
  return name;
}

function IngestModal({
  suggestion,
  onClose,
  onDone,
}: {
  suggestion: SuggestIngest;
  onClose: () => void;
  onDone: (document: Document, alreadyExists: boolean) => void;
}) {
  const toast = useToast();
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subjectId, setSubjectId] = useState(suggestion.subject_id ?? "");
  const [recommendation, setRecommendation] = useState<Classification | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const touched = useRef(false);
  const url = safeUrl(suggestion.url);

  useEffect(() => {
    let alive = true;
    const text = [suggestion.title, suggestion.domain, suggestion.snippet]
      .filter((part): part is string => !!part)
      .join("\n")
      .slice(0, 1600);
    void Promise.allSettled([
      api.listSubjects(),
      text ? api.classifyText({ text, hint: "document" }) : Promise.resolve(null),
    ]).then(([subjectsResult, classificationResult]) => {
      if (!alive) return;
      if (subjectsResult.status === "fulfilled") {
        setSubjects(subjectsResult.value);
      } else {
        setError(subjectsResult.reason instanceof Error ? subjectsResult.reason.message : "学科列表加载失败，可直接入库。");
      }
      if (classificationResult.status === "fulfilled" && classificationResult.value) {
        const classification = classificationResult.value;
        setRecommendation(classification);
        if (!touched.current) {
          const recommended = classification.subject_id ?? suggestion.subject_id ?? "";
          if (recommended) setSubjectId(recommended);
        }
      }
      setLoading(false);
    });
    return () => {
      alive = false;
    };
  }, [suggestion]);

  async function submit() {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await api.researchIngest({
        url: suggestion.url,
        subject_id: subjectId || null,
        tags: ["联网", "研究助理"],
      });
      const document = result.document ?? (result.id ? (result as Document) : null);
      if (!document) throw new Error("入库失败：服务未返回资料信息，请稍后重试。");
      checkDocumentImport(document);
      onDone(document, result.already_exists === true);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "入库失败，请稍后重试。");
      toast(caught);
    } finally {
      setBusy(false);
    }
  }

  const recommendedName = recommendationText(recommendation, subjects, suggestion);
  const selectedName = subjects.find((subject) => subject.id === subjectId)?.name;
  return (
    <Modal title="采纳到资料库" onClose={() => { if (!busy) onClose(); }}>
      <div className="space-y-4">
        <div className="rounded-row bg-surface p-4">
          <p className="break-words text-sm font-medium">{suggestionTitle(suggestion)}</p>
          {suggestion.domain && <p className="mt-1 break-words text-[13px] text-muted">{suggestion.domain}</p>}
          {suggestion.reason && <p className="mt-2 break-words text-[13px] text-muted">{suggestion.reason}</p>}
          {url && (
            <a
              className="mt-2 inline-block text-[13px] text-accent underline underline-offset-2"
              href={url}
              target="_blank"
              rel="noopener noreferrer"
            >
              打开原网页
            </a>
          )}
        </div>
        <label className="block text-sm">
          归入学科
          <select
            className="mt-2 w-full"
            value={subjectId}
            disabled={busy}
            onChange={(event) => {
              touched.current = true;
              setSubjectId(event.target.value);
            }}
          >
            <option value="">不指定（由 AI 自动归类）</option>
            {subjects.map((subject) => (
              <option key={subject.id} value={subject.id}>{subject.name}</option>
            ))}
            {subjectId && !subjects.some((subject) => subject.id === subjectId) && (
              <option value={subjectId}>{recommendedName || suggestion.subject_name || "AI 推荐学科"}</option>
            )}
          </select>
        </label>
        <div className="rounded-row bg-canvas p-3 text-[13px]" role="status" aria-live="polite">
          {loading ? (
            <p className="text-muted"><Spinner /> 正在获取 AI 推荐学科…</p>
          ) : recommendedName ? (
            <>
              <p>AI 推荐：<span className="font-medium text-text">{recommendedName}</span></p>
              {recommendation?.reason && <p className="mt-1 break-words text-muted">{recommendation.reason}</p>}
              {selectedName && selectedName !== recommendedName && (
                <p className="mt-1 break-words text-muted">当前选择：{selectedName}</p>
              )}
            </>
          ) : (
            <p className="text-muted">暂无明确推荐，可手动选择学科，或交给后端自动归类。</p>
          )}
        </div>
        {error && <p role="alert" className="break-words text-sm text-negative">{error}</p>}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" disabled={busy} onClick={onClose}>取消</Button>
          <Button busy={busy} onClick={() => void submit()}>采纳并入库</Button>
        </div>
      </div>
    </Modal>
  );
}

export function IngestSuggestions({
  suggestions = [],
  onImported,
}: {
  suggestions?: SuggestIngest[];
  onImported: (document: Document) => void;
}) {
  const toast = useToast();
  const [ignored, setIgnored] = useState<string[]>([]);
  const [imported, setImported] = useState<string[]>([]);
  const [active, setActive] = useState<SuggestIngest | null>(null);
  if (!suggestions.length) return null;
  const visible = suggestions.filter((suggestion) => !ignored.includes(suggestion.url));
  if (!visible.length) {
    return <p className="mt-4 text-[13px] text-muted">已忽略全部入库建议。</p>;
  }
  return (
    <>
      <section className="mt-4 rounded-panel border border-line bg-ground p-4" aria-label="建议入库">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="text-sm font-medium">建议入库</h3>
          <span className="num text-[13px] text-muted">{visible.length} 条</span>
        </div>
        <p className="mt-1 text-[13px] text-muted">这些网页与回答相关，导入后可以在以后的检索中复用。</p>
        <ul className="mt-3">
          {visible.map((suggestion) => {
            const done = imported.includes(suggestion.url);
            return (
              <li
                key={suggestion.url}
                className="flex flex-wrap items-start gap-3 border-t border-line py-3 first:border-t-0 first:pt-0 last:pb-0"
              >
                <div className="min-w-0 flex-1">
                  <p className="break-words text-sm font-medium">{suggestionTitle(suggestion)}</p>
                  <p className="mt-1 break-words text-[13px] text-muted">
                    {suggestion.domain && <span>{suggestion.domain}</span>}
                    {suggestion.reason && <span>{suggestion.domain ? " · " : ""}{suggestion.reason}</span>}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <Button
                    variant="ghost"
                    disabled={done}
                    onClick={() => setIgnored((old) => [...old, suggestion.url])}
                  >
                    忽略
                  </Button>
                  <Button
                    variant="secondary"
                    disabled={done}
                    onClick={() => setActive(suggestion)}
                  >
                    {done ? "已入库" : "采纳"}
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      </section>
      {active && (
        <IngestModal
          suggestion={active}
          onClose={() => setActive(null)}
          onDone={(document, alreadyExists) => {
            setImported((old) => [...old, active.url]);
            setActive(null);
            onImported(document);
            const needsConfirmation = document.needs_confirmation || document.classification?.needs_confirmation;
            const message = alreadyExists
              ? `资料库已有：${document.title}`
              : needsConfirmation
                ? "已入库，学科分类待确认"
                : `已入库：${document.title}`;
            toast(message, "success", <Link className="text-accent underline underline-offset-2" to="/library">查看资料库</Link>);
          }}
        />
      )}
    </>
  );
}

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Code2,
  Eye,
  FilePlus2,
  GitCompare,
  History,
  Pencil,
  RefreshCw,
  RotateCcw,
  Save,
  Sparkles,
} from "lucide-react";
import { api, isArtifactConflictError } from "../../api/client";
import type {
  ArtifactKind,
  ArtifactRevisionDetail,
  ArtifactRevisionMeta,
  ArtifactSummary,
  ChatMessage,
} from "../../api/types";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { useToast } from "../Toast";
import {
  ARTIFACT_KIND_LABELS,
  computeLineDiff,
  extractCanvasCandidates,
  loadSavedArtifacts,
  parseArtifactContentForSave,
  persistSavedArtifacts,
  serializeArtifactContent,
  type CanvasDraftCandidate,
} from "./artifactExtract";

type CanvasViewMode = "edit" | "preview" | "diff";

interface MindNookCanvasPanelProps {
  sessionId?: string;
  messages?: ChatMessage[];
}

function formatRevisionTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function MindNookCanvasPanel({ sessionId = "", messages = [] }: MindNookCanvasPanelProps) {
  const toast = useToast();
  const candidates = useMemo(() => extractCanvasCandidates(messages), [messages]);
  const [savedList, setSavedList] = useState<ArtifactSummary[]>(() => loadSavedArtifacts(sessionId));
  const [activeId, setActiveId] = useState<string | null>(() => loadSavedArtifacts(sessionId)[0]?.id ?? null);

  const [activeMeta, setActiveMeta] = useState<ArtifactSummary | null>(null);
  const [revisions, setRevisions] = useState<ArtifactRevisionMeta[]>([]);
  const [baseRevisionId, setBaseRevisionId] = useState<string>("");
  const [baseText, setBaseText] = useState<string>("");
  const [draftText, setDraftText] = useState<string>("");

  const [compareRevisionId, setCompareRevisionId] = useState<string>("");
  const [compareDetail, setCompareDetail] = useState<ArtifactRevisionDetail | null>(null);
  const [loadingCompare, setLoadingCompare] = useState(false);

  const [viewMode, setViewMode] = useState<CanvasViewMode>("edit");
  const [historyOpen, setHistoryOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [creatingKey, setCreatingKey] = useState<string | null>(null);
  const [conflictState, setConflictState] = useState<{ latestRevisionId?: string; latestText?: string } | null>(null);

  useEffect(() => {
    const list = loadSavedArtifacts(sessionId);
    setSavedList(list);
    setActiveId(list[0]?.id ?? null);
    setConflictState(null);
  }, [sessionId]);

  const upsertSavedSummary = useCallback((summary: ArtifactSummary) => {
    setSavedList((prev) => {
      const next = [summary, ...prev.filter((item) => item.id !== summary.id)];
      persistSavedArtifacts(sessionId, next);
      return next;
    });
  }, [sessionId]);

  const loadArtifact = useCallback(async (artifactId: string, preserveDraft = false) => {
    setLoading(true);
    setConflictState(null);
    try {
      const revList = await api.listArtifactRevisions(artifactId);
      const summary: ArtifactSummary = {
        id: revList.id,
        kind: revList.kind,
        title: revList.title,
        current_revision_id: revList.current_revision_id,
      };
      setActiveMeta(summary);
      setRevisions(revList.revisions);
      upsertSavedSummary(summary);

      const currentRev = await api.getArtifactRevision(artifactId, revList.current_revision_id);
      const serialized = serializeArtifactContent(currentRev.content);
      setBaseRevisionId(revList.current_revision_id);
      setBaseText(serialized);
      if (!preserveDraft) setDraftText(serialized);

      const prevRev = revList.revisions.find((r) => r.id !== revList.current_revision_id);
      setCompareRevisionId(prevRev?.id ?? revList.current_revision_id);
      setCompareDetail(prevRev ? null : currentRev);
    } catch (cause) {
      toast(cause, "error");
    } finally {
      setLoading(false);
    }
  }, [toast, upsertSavedSummary]);

  useEffect(() => {
    if (activeId) {
      void loadArtifact(activeId);
    } else {
      setActiveMeta(null);
      setRevisions([]);
      setBaseRevisionId("");
      setBaseText("");
      setDraftText("");
      setCompareDetail(null);
    }
  }, [activeId, loadArtifact]);

  const loadCompareRevision = useCallback(async (artifactId: string, revisionId: string) => {
    if (!revisionId) return;
    setLoadingCompare(true);
    try {
      const detail = await api.getArtifactRevision(artifactId, revisionId);
      setCompareDetail(detail);
    } catch (cause) {
      toast(cause, "error");
    } finally {
      setLoadingCompare(false);
    }
  }, [toast]);

  useEffect(() => {
    if (activeId && compareRevisionId && (viewMode === "diff" || historyOpen)) {
      void loadCompareRevision(activeId, compareRevisionId);
    }
  }, [activeId, compareRevisionId, viewMode, historyOpen, loadCompareRevision]);

  async function handleCreateFromCandidate(candidate: CanvasDraftCandidate) {
    if (creatingKey) return;
    setCreatingKey(candidate.key);
    try {
      const created = await api.createArtifact({
        kind: candidate.kind,
        title: candidate.title,
        content: candidate.content,
      });
      upsertSavedSummary(created);
      setActiveId(created.id);
      setViewMode("edit");
      toast(`已保存至 MindNook Canvas：${created.title}`, "success");
    } catch (cause) {
      toast(cause, "error");
    } finally {
      setCreatingKey(null);
    }
  }

  async function handleCreateBlank(kind: ArtifactKind) {
    const key = `blank:${kind}`;
    if (creatingKey) return;
    setCreatingKey(key);
    const defaultTitle = kind === "lecture" ? "新讲义草稿" : "新学习笔记";
    const defaultContent = kind === "lecture" ? "# 新讲义\n\n## 核心概念\n\n" : "# 学习笔记\n\n- 要点：\n";
    try {
      const created = await api.createArtifact({ kind, title: defaultTitle, content: defaultContent });
      upsertSavedSummary(created);
      setActiveId(created.id);
      setViewMode("edit");
      toast(`已创建${ARTIFACT_KIND_LABELS[kind]}`, "success");
    } catch (cause) {
      toast(cause, "error");
    } finally {
      setCreatingKey(null);
    }
  }

  async function handleSaveRevision(overrideBaseId?: string) {
    if (!activeMeta || saving) return;
    const targetBase = overrideBaseId ?? baseRevisionId;
    if (!targetBase) return;
    setSaving(true);
    setConflictState(null);
    try {
      const payloadContent = parseArtifactContentForSave(activeMeta.kind, draftText);
      const updated = await api.saveArtifactRevision(activeMeta.id, {
        base_revision_id: targetBase,
        content: payloadContent,
      });
      upsertSavedSummary(updated);
      setActiveMeta(updated);
      setBaseRevisionId(updated.current_revision_id);
      setBaseText(draftText);
      const revList = await api.listArtifactRevisions(activeMeta.id);
      setRevisions(revList.revisions);
      toast("已保存新版本", "success");
    } catch (cause) {
      if (isArtifactConflictError(cause)) {
        try {
          const latestList = await api.listArtifactRevisions(activeMeta.id);
          const latestRev = await api.getArtifactRevision(activeMeta.id, latestList.current_revision_id);
          setRevisions(latestList.revisions);
          setConflictState({
            latestRevisionId: latestList.current_revision_id,
            latestText: serializeArtifactContent(latestRev.content),
          });
          setCompareRevisionId(latestList.current_revision_id);
          setCompareDetail(latestRev);
          setViewMode("diff");
        } catch {
          setConflictState({});
        }
        toast("检测到版本冲突（409）：远端已有更新版本，请核对差异后再保存。", "error");
      } else {
        toast(cause, "error");
      }
    } finally {
      setSaving(false);
    }
  }

  const dirty = activeMeta !== null && draftText !== baseText;
  const diffBaseText = compareDetail ? serializeArtifactContent(compareDetail.content) : baseText;
  const diffLines = useMemo(
    () => (viewMode === "diff" ? computeLineDiff(diffBaseText, draftText) : []),
    [viewMode, diffBaseText, draftText],
  );
  const diffStats = useMemo(() => {
    let added = 0;
    let removed = 0;
    for (const line of diffLines) {
      if (line.type === "add") added += 1;
      else if (line.type === "remove") removed += 1;
    }
    return { added, removed };
  }, [diffLines]);

  return (
    <div className="space-y-3 [overflow-wrap:anywhere]">
      {/* 顶部 Artifact 选择与新建 */}
      <div className="rounded-[10px] border border-[var(--source-border)] bg-canvas p-3 shadow-card">
        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-1.5">
            <Sparkles size={13} className="shrink-0 text-accent" aria-hidden="true" />
            <h3 className="truncate font-sans text-[12px] font-semibold text-text">MindNook Canvas</h3>
          </div>
          <div className="flex shrink-0 items-center gap-1">
            <button
              type="button"
              disabled={Boolean(creatingKey)}
              onClick={() => void handleCreateBlank("note-draft")}
              className="editorial-press inline-flex h-6 items-center gap-1 rounded-control border border-rule bg-ground px-2 text-[11px] font-medium text-text hover:border-accent/50 hover:text-accent disabled:opacity-50"
            >
              <FilePlus2 size={11} aria-hidden="true" />
              笔记
            </button>
            <button
              type="button"
              disabled={Boolean(creatingKey)}
              onClick={() => void handleCreateBlank("lecture")}
              className="editorial-press inline-flex h-6 items-center gap-1 rounded-control border border-rule bg-ground px-2 text-[11px] font-medium text-text hover:border-accent/50 hover:text-accent disabled:opacity-50"
            >
              <FilePlus2 size={11} aria-hidden="true" />
              讲义
            </button>
          </div>
        </div>

        {savedList.length > 0 && (
          <div className="mt-2.5 flex flex-wrap gap-1.5">
            {savedList.map((item) => {
              const selected = item.id === activeId;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveId(item.id)}
                  className={`inline-flex max-w-full items-center gap-1 rounded-control border px-2 py-1 text-[11px] transition-colors ${
                    selected
                      ? "border-accent bg-[var(--sidebar-active)] font-semibold text-[var(--sidebar-active-text)]"
                      : "border-rule bg-ground text-muted hover:text-text"
                  }`}
                >
                  <span className="shrink-0 text-[10px] opacity-80">{ARTIFACT_KIND_LABELS[item.kind]}</span>
                  <span className="truncate">{item.title}</span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* 409 版本冲突横幅（朱砂印泥高对比） */}
      {conflictState && activeMeta && (
        <div role="alert" className="rounded-[10px] border border-cinnabar/45 bg-cinnabar-soft p-3 text-xs text-cinnabar">
          <div className="flex items-start gap-2">
            <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
            <div className="min-w-0 flex-1 space-y-2">
              <p className="font-semibold">版本冲突（409）：远端已有更新的修订版本</p>
              <p className="text-[11px] leading-relaxed opacity-90">
                下方已切至 Diff 视图对照远端最新版本与当前草稿。你可以采用远端内容，或以最新版本为基线强制提交当前编辑。
              </p>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => void loadArtifact(activeMeta.id, false)}
                  className="rounded-control border border-cinnabar/40 bg-ground px-2.5 py-1 text-[11px] font-medium text-cinnabar hover:bg-canvas"
                >
                  拉取并采用最新版
                </button>
                {conflictState.latestRevisionId && (
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => void handleSaveRevision(conflictState.latestRevisionId)}
                    className="rounded-control bg-cinnabar px-2.5 py-1 text-[11px] font-semibold text-white hover:opacity-90 disabled:opacity-50"
                  >
                    以最新版为基线保存
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* 当前 Artifact 编辑 / 预览 / Diff 工作区 */}
      {activeMeta ? (
        <section className="rounded-[10px] border border-[var(--source-border)] bg-canvas shadow-card">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule px-3 py-2">
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-1.5">
                <span className="shrink-0 rounded bg-[var(--sidebar-active)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--sidebar-active-text)]">
                  {ARTIFACT_KIND_LABELS[activeMeta.kind]}
                </span>
                <h4 className="truncate text-[12px] font-semibold text-text" title={activeMeta.title}>
                  {activeMeta.title}
                </h4>
              </div>
              <p className="num mt-0.5 text-[10px] text-muted">
                版本 {revisions.length} 个 · 基线 {baseRevisionId.slice(0, 8)}
                {dirty ? " · 有未保存修改" : " · 已同步"}
              </p>
            </div>
            <div className="flex shrink-0 items-center gap-1">
              <button
                type="button"
                aria-pressed={historyOpen}
                onClick={() => setHistoryOpen((prev) => !prev)}
                className={`inline-flex h-7 items-center gap-1 rounded-control px-2 text-[11px] font-medium transition-colors ${
                  historyOpen ? "bg-[var(--sidebar-active)] text-[var(--sidebar-active-text)]" : "text-muted hover:bg-surface hover:text-text"
                }`}
              >
                <History size={12} aria-hidden="true" />
                历史
              </button>
              <button
                type="button"
                disabled={saving || !dirty}
                onClick={() => void handleSaveRevision()}
                className="editorial-press inline-flex h-7 items-center gap-1 rounded-control bg-accent px-2.5 text-[11px] font-semibold text-accent-ink transition-opacity hover:opacity-90 disabled:opacity-45"
              >
                {saving ? <RefreshCw size={11} className="animate-spin" aria-hidden="true" /> : <Save size={11} aria-hidden="true" />}
                保存版本
              </button>
            </div>
          </div>

          {/* 视图切换栏 */}
          <div className="flex items-center justify-between gap-2 border-b border-rule/80 bg-right-pane/60 px-3 py-1.5">
            <div role="tablist" aria-label="Canvas 视图模式" className="inline-flex rounded-[6px] bg-[var(--segment-track)] p-0.5">
              {([
                { id: "edit", label: "编辑", icon: Pencil },
                { id: "preview", label: "预览", icon: Eye },
                { id: "diff", label: "Diff 对比", icon: GitCompare },
              ] as const).map(({ id, label, icon: Icon }) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={viewMode === id}
                  onClick={() => setViewMode(id)}
                  className="segmented-tab inline-flex h-6 items-center gap-1 rounded-[5px] px-2 text-[11px] font-medium"
                >
                  <Icon size={11} aria-hidden="true" />
                  {label}
                </button>
              ))}
            </div>
            {viewMode === "diff" && (
              <span className="num text-[10px] text-muted">
                <span className="text-accent">+{diffStats.added}</span>{" "}
                <span className="text-cinnabar">-{diffStats.removed}</span>
              </span>
            )}
          </div>

          {/* 版本历史抽屉 */}
          {historyOpen && (
            <div className="border-b border-rule bg-ground px-3 py-2">
              <div className="mb-1.5 flex items-center justify-between text-[11px] text-muted">
                <span>点击历史版本可查看差异或恢复</span>
                <span className="num">{revisions.length} 版</span>
              </div>
              <ul className="max-h-36 space-y-1 overflow-y-auto">
                {revisions.map((rev, idx) => {
                  const isCurrent = rev.id === activeMeta.current_revision_id;
                  const isCompared = rev.id === compareRevisionId;
                  return (
                    <li
                      key={rev.id}
                      className={`flex items-center justify-between gap-2 rounded-row border px-2 py-1 text-[11px] ${
                        isCompared ? "border-accent/45 bg-accent-soft/50" : "border-rule/70 bg-canvas"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          setCompareRevisionId(rev.id);
                          setViewMode("diff");
                        }}
                        className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
                      >
                        <span className="num font-mono text-[10px] text-accent">v{revisions.length - idx}</span>
                        <span className="truncate text-text">{formatRevisionTime(rev.created_at)}</span>
                        {isCurrent && (
                          <span className="shrink-0 rounded bg-[var(--sidebar-active)] px-1 text-[10px] text-[var(--sidebar-active-text)]">
                            当前
                          </span>
                        )}
                      </button>
                      {isCompared && compareDetail && (
                        <button
                          type="button"
                          onClick={() => {
                            setDraftText(serializeArtifactContent(compareDetail.content));
                            setViewMode("edit");
                            toast("已载入该历史版本到编辑器，保存即可生成新修订", "success");
                          }}
                          className="inline-flex shrink-0 items-center gap-0.5 text-[10px] font-medium text-accent hover:underline"
                        >
                          <RotateCcw size={10} aria-hidden="true" />
                          恢复
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}

          {/* 主体内容区 */}
          <div className="p-3">
            {loading ? (
              <p className="py-6 text-center text-xs text-muted">正在加载 Artifact 版本…</p>
            ) : viewMode === "edit" ? (
              <textarea
                aria-label="Artifact 内容编辑"
                value={draftText}
                onChange={(e) => setDraftText(e.target.value)}
                rows={14}
                spellCheck={false}
                className="w-full resize-y rounded-control border border-rule bg-ground p-2.5 font-mono text-[12px] leading-relaxed text-text focus:border-accent focus:outline-none"
              />
            ) : viewMode === "preview" ? (
              activeMeta.kind === "interactive-html" ? (
                <div className="overflow-hidden rounded-control border border-rule bg-white">
                  <iframe
                    title={activeMeta.title}
                    sandbox="allow-scripts"
                    srcDoc={draftText}
                    className="h-72 w-full border-0"
                  />
                </div>
              ) : activeMeta.kind === "viz-scene" ? (
                <div className="space-y-2">
                  <div className="flex items-center gap-1.5 text-[11px] text-muted">
                    <Code2 size={12} className="text-accent" aria-hidden="true" />
                    可视化场景 JSON 结构预览
                  </div>
                  <pre className="max-h-72 overflow-auto rounded-control border border-rule bg-ground p-2.5 font-mono text-[11px] leading-5 text-text">
                    {draftText}
                  </pre>
                </div>
              ) : (
                <div className="prose-reading max-h-80 overflow-y-auto rounded-control border border-rule/70 bg-ground p-3 text-[13px]">
                  <MarkdownAnswer content={draftText} />
                </div>
              )
            ) : (
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2 text-[11px] text-muted">
                  <span>对比基线：{compareRevisionId ? compareRevisionId.slice(0, 8) : "当前基线"} → 编辑中草稿</span>
                  {loadingCompare && <span>加载中…</span>}
                </div>
                <div className="max-h-80 overflow-auto rounded-control border border-rule bg-ground font-mono text-[11px] leading-5">
                  {diffLines.map((line, index) => (
                    <div
                      key={index}
                      className={`whitespace-pre-wrap break-all px-2.5 py-0.5 ${
                        line.type === "add"
                          ? "bg-accent-soft/80 text-accent-soft-ink"
                          : line.type === "remove"
                            ? "bg-cinnabar-soft/80 text-cinnabar line-through"
                            : "text-muted"
                      }`}
                    >
                      <span className="mr-1.5 inline-block w-3 select-none opacity-70">
                        {line.type === "add" ? "+" : line.type === "remove" ? "-" : " "}
                      </span>
                      {line.text || " "}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </section>
      ) : (
        <div className="rounded-[10px] border border-[var(--source-border)] bg-canvas px-4 py-6 text-center text-xs leading-relaxed text-muted">
          从下方对话产出中一键存为持久化 Artifact，或点击右上角新建讲义/笔记，即可在此内联编辑与追踪版本。
        </div>
      )}

      {/* 当前对话可保存产出列表 */}
      {candidates.length > 0 && (
        <section className="space-y-2">
          <div className="flex items-center justify-between px-0.5 text-[11px] text-muted">
            <span className="font-medium">本轮对话产出（可存为 Artifact）</span>
            <span className="num">{candidates.length}</span>
          </div>
          <ul className="space-y-2">
            {candidates.map((item) => (
              <li
                key={item.key}
                className="rounded-[10px] border border-[var(--source-border)] bg-canvas p-2.5 transition-colors hover:border-accent/45"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <span className="shrink-0 rounded bg-surface px-1.5 py-0.5 text-[10px] font-medium text-accent">
                        {ARTIFACT_KIND_LABELS[item.kind]}
                      </span>
                      <span className="truncate text-[12px] font-medium text-text" title={item.title}>
                        {item.title}
                      </span>
                    </div>
                    <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-muted">{item.excerpt}</p>
                  </div>
                  <button
                    type="button"
                    disabled={creatingKey === item.key}
                    onClick={() => void handleCreateFromCandidate(item)}
                    className="editorial-press shrink-0 rounded-control bg-[var(--sidebar-active)] px-2 py-1 text-[11px] font-semibold text-[var(--sidebar-active-text)] hover:opacity-85 disabled:opacity-50"
                  >
                    {creatingKey === item.key ? "保存中…" : "存为画板"}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

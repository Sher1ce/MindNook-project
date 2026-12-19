import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { CheckCircle2, Pencil } from "lucide-react";
import { api } from "../api/client";
import type { Note, NotePublicContent } from "../api/types";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { ConfirmActionDialog } from "../components/ConfirmActionDialog";
import { Modal } from "../components/Modal";
import { AutoDraftBadgeActions } from "../components/notes/AutoDraftBadgeActions";
import { NoteStructured } from "../components/notes/NoteStructured";
import { PageHeader } from "../components/PageHeader";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { noteStatusMeta } from "../utils/notesView";

const lines = (value: string): string[] => value.split("\n").map((line) => line.trim()).filter(Boolean);

/** 编辑草稿：只改公开字段（答案由服务端保留），提交必须带当前 version。 */
function EditDialog({ note, onClose, onSaved, onConflict }: {
  note: Note;
  onClose: () => void;
  onSaved: (note: Note) => void;
  onConflict: () => void;
}) {
  const toast = useToast();
  const [title, setTitle] = useState(note.title);
  const [summary, setSummary] = useState(note.content_json.summary);
  const [points, setPoints] = useState(note.content_json.points.join("\n"));
  const [why, setWhy] = useState(note.content_json.why_it_matters);
  const [how, setHow] = useState(note.content_json.how_to_use);
  const [pitfalls, setPitfalls] = useState(note.content_json.pitfalls.join("\n"));
  const [question, setQuestion] = useState(note.content_json.example.question);
  const [selfCheck, setSelfCheck] = useState(note.content_json.self_check.map((item) => item.q).join("\n"));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save() {
    if (busy) return;
    const nextPoints = lines(points);
    const nextPitfalls = lines(pitfalls);
    const nextChecks = lines(selfCheck);
    if (nextPoints.length < 3 || nextPoints.length > 5) { setError("要点需要 3–5 条。"); return; }
    if (nextPitfalls.length < 1 || nextPitfalls.length > 8) { setError("易错点需要 1–8 条。"); return; }
    if (nextChecks.length !== 3) { setError("自测题必须正好 3 条。"); return; }
    if (!summary.trim() || !why.trim() || !how.trim() || !question.trim()) { setError("结论 / 为什么重要 / 怎么用 / 例题题干都不能为空。"); return; }
    const content: NotePublicContent = {
      ...note.content_json,
      summary: summary.trim(),
      points: nextPoints,
      why_it_matters: why.trim(),
      how_to_use: how.trim(),
      pitfalls: nextPitfalls,
      example: { question: question.trim() },
      self_check: nextChecks.map((q) => ({ q })),
    };
    setBusy(true);
    setError("");
    try {
      const saved = await api.editNote(note.id, { version: note.version, title: title.trim(), content_json: content });
      toast("已保存", "success");
      onSaved(saved);
      onClose();
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : "保存失败，请重试。";
      if (/已更新|定稿|版本|刷新/.test(message)) { onConflict(); onClose(); return; }
      setError(message);
    } finally { setBusy(false); }
  }

  return (
    <Modal title="编辑笔记" onClose={onClose}>
      <div className="max-h-[62vh] space-y-3 overflow-y-auto pr-1">
        <label className="block text-[13px] text-muted">标题<input className="mt-1 w-full" value={title} onChange={(event) => setTitle(event.target.value)} /></label>
        <label className="block text-[13px] text-muted">一句话结论<textarea className="mt-1 w-full" rows={2} value={summary} onChange={(event) => setSummary(event.target.value)} /></label>
        <label className="block text-[13px] text-muted">要点（每行一条，3–5 条）<textarea className="mt-1 w-full" rows={4} value={points} onChange={(event) => setPoints(event.target.value)} /></label>
        <label className="block text-[13px] text-muted">为什么重要<textarea className="mt-1 w-full" rows={3} value={why} onChange={(event) => setWhy(event.target.value)} /></label>
        <label className="block text-[13px] text-muted">怎么用<textarea className="mt-1 w-full" rows={3} value={how} onChange={(event) => setHow(event.target.value)} /></label>
        <label className="block text-[13px] text-muted">易错点（每行一条，1–8 条）<textarea className="mt-1 w-full" rows={4} value={pitfalls} onChange={(event) => setPitfalls(event.target.value)} /></label>
        <label className="block text-[13px] text-muted">例题题干<textarea className="mt-1 w-full" rows={2} value={question} onChange={(event) => setQuestion(event.target.value)} /></label>
        <label className="block text-[13px] text-muted">自测题（每行一题，正好 3 条）<textarea className="mt-1 w-full" rows={3} value={selfCheck} onChange={(event) => setSelfCheck(event.target.value)} /></label>
        {error && <p role="alert" className="text-[13px] text-negative">{error}</p>}
      </div>
      <div className="mt-4 flex flex-wrap justify-end gap-2 border-t border-line pt-4">
        <Button variant="secondary" onClick={onClose} disabled={busy}>取消</Button>
        <Button onClick={() => void save()} disabled={busy}>{busy ? "保存中…" : "保存"}</Button>
      </div>
    </Modal>
  );
}

/**
 * 笔记详情（/notes/:id）：8 段结构化渲染 + 引用可点 + 编辑/确认/删除。
 * 编辑带 version，冲突（409）时提示刷新而不覆盖别人的修改。
 */
export function NoteDetailPage() {
  const { noteId = "" } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const [note, setNote] = useState<Note | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [conflict, setConflict] = useState(false);
  const [retry, setRetry] = useState(0);
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirming, setConfirming] = useState(false);

  useEffect(() => {
    let live = true;
    setLoading(true);
    setError("");
    void api.getNote(noteId)
      .then((data) => { if (live) setNote(data); })
      .catch((cause: unknown) => { if (live) setError(cause instanceof Error ? cause.message : "笔记加载失败，请重试。"); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [noteId, retry]);

  const confirm = useCallback(async () => {
    if (!note || confirming) return;
    setConfirming(true);
    try {
      const saved = await api.confirmNote(note.id);
      setNote(saved);
      toast("已定稿，可以进复习了", "success");
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "定稿失败", "error");
    } finally { setConfirming(false); }
  }, [note, confirming, toast]);

  const meta = note ? noteStatusMeta[note.status] : null;

  return (
    <>
      <PageHeader
        title={note?.title ?? "笔记详情"}
        description="AI 按你的课程内容与错题生成的章节笔记"
        backTo="/notes/archive"
        primaryAction={note && note.status === "draft"
          ? <Button disabled={confirming} onClick={() => void confirm()}><CheckCircle2 size={16} aria-hidden="true" />确认定稿</Button>
          : undefined}
        overflowActions={note ? <>
          <button disabled={note.status !== "draft"} onClick={() => setEditing(true)}>编辑</button>
          <button className="text-negative" onClick={() => setDeleting(true)}>删除</button>
        </> : undefined}
      />

      {conflict && (
        <div role="alert" className="mb-3 flex flex-wrap items-center gap-3 rounded-panel border border-line bg-ground px-4 py-3 text-[13px] text-warning">
          <p className="min-w-0 flex-1 break-words">笔记已被更新或已定稿，你的修改没有覆盖它。请刷新后再改。</p>
          <Button variant="secondary" onClick={() => { setConflict(false); setRetry((value) => value + 1); }}>刷新</Button>
        </div>
      )}

      {loading ? (
        <Skeleton rows={5} />
      ) : error || !note ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-panel border border-line bg-ground px-4 py-3 text-sm text-negative">
          <p className="min-w-0 flex-1 break-words">{error || "笔记不存在"}</p>
          <Button variant="secondary" onClick={() => setRetry((value) => value + 1)}>重试</Button>
        </div>
      ) : (
        <div className="space-y-3">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            {meta && <Badge tone={meta.tone}>{note.status === "draft" ? "AI 草稿（待你确认）" : "已定稿"}</Badge>}
            {note.degraded && <Badge tone="warning">骨架笔记（生成降级）</Badge>}
            <span className="num text-[13px] text-muted">更新 {new Date(note.updated_at).toLocaleString("zh-CN")}</span>
            {note.status === "draft" && (
              <button type="button" onClick={() => setEditing(true)}
                className="inline-flex min-h-9 items-center gap-1 text-[13px] text-accent hover:underline">
                <Pencil size={13} aria-hidden="true" />编辑
              </button>
            )}
          </div>
          <AutoDraftBadgeActions
            note={note}
            onConfirmed={(saved) => setNote(saved)}
            onDeleted={() => navigate("/notes/archive")}
          />
          <NoteStructured note={note} />
        </div>
      )}

      {editing && note && (
        <EditDialog
          note={note}
          onClose={() => setEditing(false)}
          onSaved={(saved) => setNote(saved)}
          onConflict={() => setConflict(true)}
        />
      )}
      {deleting && note && (
        <ConfirmActionDialog
          title="删除笔记"
          confirmLabel="确认删除"
          description={<>确定删除「{note.title}」？删除后这份笔记不能恢复，已关联的复习项会失效。</>}
          onClose={() => setDeleting(false)}
          onConfirm={async () => {
            await api.deleteNote(note.id);
            toast("笔记已删除", "success");
            navigate("/notes/archive");
          }}
        />
      )}
    </>
  );
}

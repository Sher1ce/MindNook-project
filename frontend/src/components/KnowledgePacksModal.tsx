import { EmptyState } from "./EmptyState";
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { KnowledgePack, PackPreview, Subject } from "../api/types";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { Skeleton } from "./Skeleton";
import { useToast } from "./Toast";

export function KnowledgePacksModal({ onClose, onInstalled }: { onClose: () => void; onInstalled: () => Promise<void> }) {
  const toast = useToast();
  const [packs, setPacks] = useState<KnowledgePack[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [installError, setInstallError] = useState("");
  const [retry, setRetry] = useState(0);
  const [installing, setInstalling] = useState<string | null>(null);
  const [target, setTarget] = useState<string | null>(null);
  const [subjectId, setSubjectId] = useState("");
  const [previewId, setPreviewId] = useState<string | null>(null);
  const [preview, setPreview] = useState<PackPreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const previewSequence = useRef(0);
  const installLock = useRef(false);
  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    Promise.all([api.listPacks(), api.listSubjects()]).then(([list, options]) => {
      if (active) { setPacks(list); setSubjects(options); }
    }).catch((err: unknown) => { if (active) { toast(err); setError(err instanceof Error ? err.message : "知识包加载失败"); } })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [retry, toast]);
  useEffect(() => () => { ++previewSequence.current; }, []);

  async function showPreview(key: string) {
    const token = ++previewSequence.current;
    setPreviewId(key); setPreview(null); setPreviewError(""); setPreviewLoading(true);
    try {
      const data = await api.previewPack(key);
      if (token === previewSequence.current) setPreview(data);
    } catch (err) { if (token === previewSequence.current) { toast(err); setPreviewError(err instanceof Error ? err.message : "预览加载失败"); } }
    finally { if (token === previewSequence.current) setPreviewLoading(false); }
  }
  async function install(key: string) {
    if (installLock.current) return;
    installLock.current = true;
    setSuccess("");
    setInstallError("");
    setInstalling(key);
    try {
      const result = await api.installPack(key, subjectId || null);
      const message = `已安装 ${result.created ?? 0} 篇，跳过 ${result.skipped ?? 0} 篇`;
      toast(message, "success");
      setSuccess(message);
      setTarget(null);
      setPacks(old => old.map(pack => pack.id === key ? { ...pack, installed: true } : pack));
      setRetry(value => value + 1);
      await onInstalled();
    } catch (err) {
      setInstallError(err instanceof Error ? err.message : "安装失败，请重试");
      toast(err);
    }
    finally { installLock.current = false; setInstalling(null); }
  }
  return <Modal title="公共知识包" onClose={() => { if (!installing) onClose(); }}>
    <div className="space-y-4">
      <p className="text-sm text-muted">选择知识包并安装到资料库。重复安装会跳过已有文档，不会重复入库。</p>
      {installing && <p role="status" className="text-sm text-accent">正在安装，请稍候…</p>}
      {success && <p role="status" className="text-sm text-positive">{success}</p>}
      {installError && <p role="alert" className="text-sm text-negative">安装未完成：{installError}，请再次确认安装。</p>}
      {loading ? <Skeleton label="正在加载知识包…" rowClassName="h-24" /> : error ? <EmptyState title="知识包加载失败" description={error} action={<Button variant="secondary" onClick={() => setRetry(value => value + 1)}>重试</Button>} /> : !packs.length ? <EmptyState title="暂无公共知识包" description="请稍后再来" /> : packs.map(pack => <article key={pack.id} className="min-w-0 space-y-3 rounded-panel border border-line p-4">
        <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="break-words text-sm font-medium">{pack.name}</h3><span className={`inline-flex items-center gap-2 rounded px-2 py-1 text-xs ${installing === pack.id ? "badge-warning" : installError && target === pack.id ? "badge-negative" : pack.installed ? "badge-positive" : "badge-warning"}`}><span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-current" />{installing === pack.id ? "安装中" : installError && target === pack.id ? "安装失败" : pack.installed ? "已安装" : "未安装"}</span></div>
        <p className="break-words text-sm text-muted">{pack.description || "暂无描述"}</p>
        <div className="flex flex-wrap gap-2 text-[13px] text-muted"><span className="num">{pack.doc_count == null ? "文档数量待提供" : `${pack.doc_count} 篇文档`}</span><span className="rounded bg-surface px-2 py-1 text-accent">{pack.subject_hint || "不限学科"}</span></div>
        <div className="flex flex-wrap gap-2"><Button variant="secondary" aria-expanded={previewId === pack.id} onClick={() => void showPreview(pack.id)}>预览</Button><Button variant="secondary" disabled={!!installing} onClick={() => { setInstallError(""); setTarget(pack.id); setSubjectId(subjects.find(subject => subject.name.trim() === pack.subject_hint?.trim())?.id ?? ""); }}>{pack.installed ? "重新安装" : "安装"}</Button></div>
        {target === pack.id && <form className="space-y-3 rounded-lg bg-canvas p-3" onSubmit={event => { event.preventDefault(); void install(pack.id); }}>
          <label className="block text-sm">目标学科<select className="mt-2 w-full" value={subjectId} disabled={!!installing} onChange={event => setSubjectId(event.target.value)}><option value="">自动匹配推荐学科，无匹配则未分类</option>{subjects.map(subject => <option key={subject.id} value={subject.id}>{subject.name}</option>)}</select></label>
          {pack.installed && <p className="text-[13px] text-muted">重新安装只补充缺失文档；已有文档会跳过，不会移动到其他学科。</p>}
          <div className="flex flex-wrap gap-2"><Button type="submit" variant="secondary" busy={installing === pack.id} disabled={!!installing}>确认安装</Button><Button variant="secondary" disabled={!!installing} onClick={() => setTarget(null)}>取消</Button></div>
        </form>}
        {previewId === pack.id && <section aria-label={`${pack.name}预览`} className="space-y-3 rounded-lg bg-canvas p-3">
          <div className="flex items-center justify-between gap-2"><h4 className="text-sm font-medium">{preview?.title || "首篇文档预览"}（前 800 字）</h4><Button variant="secondary" onClick={() => { ++previewSequence.current; setPreviewId(null); }}>关闭预览</Button></div>
          {previewLoading ? <Skeleton label="正在加载预览…" /> : previewError ? <div role="alert" className="text-sm text-negative">{previewError}<Button variant="secondary" onClick={() => void showPreview(pack.id)}>重试</Button></div> : <p className="whitespace-pre-wrap break-words text-sm leading-7">{(preview?.preview ?? preview?.content)?.slice(0, 800) || "暂无可预览内容"}</p>}
        </section>}
      </article>)}
    </div>
  </Modal>;
}

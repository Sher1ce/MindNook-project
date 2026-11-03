import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { CramToday } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { EmptyState } from "../components/EmptyState";
import { Skeleton } from "../components/Skeleton";
import { KnowledgeDetails, MasteryBar } from "../components/KnowledgeDetails";
import { useToast } from "../components/Toast";

function notifyToday(count: number) {
  if (!count || !("Notification" in window) || Notification.permission !== "granted") return;
  const now = new Date();
  const today = `${now.getFullYear()}-${now.getMonth() + 1}-${now.getDate()}`;
  if (localStorage.getItem("cram_notify") !== "1" || localStorage.getItem("cram_notify_date") === today) return;
  new Notification("AI-learner 考试救急", { body: `今天有 ${count} 个知识点建议复习` });
  localStorage.setItem("cram_notify_date", today);
}

export function CramPage() {
  const navigate = useNavigate();
  const toast = useToast();
  const [data, setData] = useState<CramToday | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [permission, setPermission] = useState<NotificationPermission | "unsupported">(() => "Notification" in window ? Notification.permission : "unsupported");
  const [requesting, setRequesting] = useState(false);
  const [enabled, setEnabled] = useState(() => { try { return localStorage.getItem("cram_notify") === "1"; } catch { return false; } });
  const load = useCallback(async () => {
    setLoading(true);
    try { setData(await api.getCramToday()); setError(""); }
    catch (error) { setError(error instanceof Error ? error.message : "加载失败"); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!data) return;
    try { notifyToday(data.items.filter((item) => item.type !== "word").length); } catch (error) { toast(error); }
  }, [data, enabled, toast]);
  async function enable() {
    if (!("Notification" in window)) return;
    setRequesting(true);
    try {
      const result = await Notification.requestPermission();
      setPermission(result);
      if (result === "granted") {
        localStorage.setItem("cram_notify", "1");
        setEnabled(true);
        if (data) notifyToday(data.items.filter((item) => item.type !== "word").length);
        toast("浏览器通知已开启", "success");
      } else toast(result === "denied" ? "通知权限已被拒绝，可在浏览器站点设置中修改" : "尚未授予通知权限");
    } catch (error) { toast(error); }
    finally { setRequesting(false); }
  }
  return <>
    <div className="page-heading"><div><h1 className="text-2xl font-semibold">考试救急</h1><p className="page-subtitle">按 掌握度缺口 / 重要度 / 错题热度 排序</p></div><Button variant="secondary" busy={requesting} disabled={permission === "unsupported" || (permission === "granted" && enabled)} onClick={() => void enable()}>{permission === "unsupported" ? "浏览器不支持通知" : permission === "granted" && enabled ? "浏览器通知已开启" : "开启浏览器通知"}</Button></div>
    <div className="mb-6 grid grid-cols-3 gap-3">{[["总知识点", data?.summary.total], ["薄弱（<60）", data?.summary.weak], ["危急（<40）", data?.summary.critical]].map(([label, value]) => <Card key={label}><p className="text-sm text-slate-500">{label}</p><p className="num mt-3 text-3xl font-semibold text-indigo-600">{value ?? "—"}</p></Card>)}</div>
    {loading ? <Skeleton /> : error ? <EmptyState title="救急数据加载失败" description={error} action={<Button onClick={() => void load()}>重试</Button>} /> : !data?.items.length ? <EmptyState title="暂时没有需要救急的知识点或单词，很棒" /> : <div className="space-y-4">{data.items.map((item, index) => <button key={item.type === "word" ? `word:${item.word.word}` : `kp:${item.knowledge_point.id}`} className="active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 flex w-full flex-wrap items-center gap-4 rounded-card bg-white p-5 text-left shadow-card hover-lift" onClick={() => item.type === "word" ? navigate("/words") : setSelected(item.knowledge_point.id)}>
      <span className="num text-2xl font-semibold text-slate-500">{index + 1}</span><div className="min-w-40 flex-1">{item.type === "word" && <span className="mb-2 inline-block rounded bg-blue-50 px-2 py-1 text-xs text-blue-700">单词</span>}<h2 className="break-words font-semibold">{item.type === "word" ? item.word.word : item.knowledge_point.name}</h2><p className="mt-2 line-clamp-2 text-sm text-slate-500">{item.type === "word" ? item.word.translation.join("；") || "暂无释义" : item.knowledge_point.summary}</p><p className="mt-2 text-sm text-amber-700">{item.reason}</p></div><div className="w-40 shrink-0"><p className="num mb-3 font-semibold text-indigo-600">优先级 {item.priority.toFixed(1)}</p><MasteryBar value={item.mastery} /></div>
    </button>)}</div>}
    {selected && <KnowledgeDetails id={selected} onClose={() => setSelected(null)} />}
  </>;
}

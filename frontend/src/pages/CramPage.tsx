import { PageHeader } from "../components/PageHeader";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { CramToday } from "../api/types";
import { Button } from "../components/Button";
import { StatTile } from "../components/StatTile";
import { EmptyState } from "../components/EmptyState";
import { Skeleton } from "../components/Skeleton";
import { KnowledgeDetails, MasteryBar } from "../components/KnowledgeDetails";
import { UnderstandingState } from "../components/UnderstandingState";
import { useToast } from "../components/Toast";
import { priorityTone } from "../utils/colors";
import { DailyPlanPanel } from "../components/DailyPlanPanel";
import { DailyPlanProvider } from "../hooks/useDailyPlan";
import { r7PlanEnabled } from "../utils/r7";

function notifyToday(count: number) {
  if (!count || !("Notification" in window) || Notification.permission !== "granted") return;
  const now = new Date();
  const today = `${now.getFullYear()}-${now.getMonth() + 1}-${now.getDate()}`;
  if (localStorage.getItem("cram_notify") !== "1" || localStorage.getItem("cram_notify_date") === today) return;
  new Notification("MindNook 考试救急", { body: `今天有 ${count} 个知识点建议复习` });
  localStorage.setItem("cram_notify_date", today);
}

/** R7：冲刺视图使用同一计划状态，切 mode=cram；开关关闭时沿用旧聚合推荐。 */
export function CramPage({ embedded = false }: { embedded?: boolean }) {
  if (r7PlanEnabled) {
    if (embedded) return <DailyPlanPanel mode="cram" />;
    return (
      <DailyPlanProvider initialMode="cram">
        <PageHeader level="h2" title="考试救急" description="冲刺排序共用同一份计划与完成账" />
        <DailyPlanPanel mode="cram" />
      </DailyPlanProvider>
    );
  }
  return <LegacyCramPage embedded={embedded} />;
}

function LegacyCramPage({ embedded }: { embedded: boolean }) {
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
    catch (error) { toast(error); setError(error instanceof Error ? error.message : "加载失败"); }
    finally { setLoading(false); }
  }, [toast]);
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
    {!embedded && <Link to="/today" className="mb-4 inline-flex min-h-11 items-center text-sm text-accent underline">返回今日任务</Link>}
    <PageHeader level={embedded ? "h2" : "h1"} title={embedded ? "救急复习" : "考试救急"} description="按 掌握度缺口 / 重要度 / 错题热度 排序" overflowActions={<>
<Button variant="secondary" busy={requesting} disabled={permission === "unsupported" || (permission === "granted" && enabled)} onClick={() => void enable()}>{permission === "unsupported" ? "浏览器不支持通知" : permission === "granted" && enabled ? "浏览器通知已开启" : "开启浏览器通知"}</Button>
      </>} />
    <div className="stagger-list mb-6 grid grid-cols-2 gap-4 sm:grid-cols-3 [&>:last-child]:col-span-2 sm:[&>:last-child]:col-span-1">{[{ label: "总知识点", value: data?.summary.total }, { label: "薄弱（<60）", value: data?.summary.weak }, { label: "危急（<40）", value: data?.summary.critical, accent: true }].map((tile) => <StatTile key={tile.label} {...tile} />)}</div>
    {loading ? <Skeleton /> : error ? <EmptyState title="救急数据加载失败" description={error} action={<Button onClick={() => void load()}>重试</Button>} /> : !data?.items.length ? <EmptyState title="暂时没有需要救急的知识点或单词，很棒" description="可以生成一份自测，检查还有哪些知识需要巩固。" action={<Link to="/quiz" className="text-accent underline">生成自测</Link>} /> : <div className="stagger-list">{data.items.map((item, index) => <button key={item.type === "word" ? `word:${item.word.word}` : `kp:${item.knowledge_point.id}`} className="active:scale-[0.98] disabled:active:scale-100 flex w-full flex-wrap items-center gap-4 border-b border-line py-5 text-left transition-[background-color] duration-150 hover:bg-surface" onClick={() => item.type === "word" ? navigate("/english?tab=words") : setSelected(item.knowledge_point.id)}>
      <span className="num w-6 shrink-0 text-sm text-muted">{index + 1}</span><div className="min-w-40 flex-1">{item.type === "word" && <span className="mb-2 inline-block rounded bg-surface px-2 py-1 text-xs text-muted">单词</span>}<h2 className="break-words text-sm font-medium">{item.type === "word" ? item.word.word : item.knowledge_point.name}</h2><p className="mt-2 line-clamp-2 text-sm text-muted">{item.type === "word" ? item.word.translation.join("；") || "暂无释义" : item.knowledge_point.summary}</p><p className="mt-2 text-sm text-muted">{item.reason}</p></div><div className="w-48 shrink-0 space-y-3"><p className={`num inline-flex items-center gap-2 rounded px-2 py-1 text-xs badge-${priorityTone(item.priority)}`}><span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />{item.priority >= 70 ? "高" : item.priority >= 40 ? "中" : "低"}优先级 {item.priority.toFixed(1)}</p><>{item.type === "word" ? <MasteryBar value={item.mastery} /> : <UnderstandingState status={item.knowledge_point.understanding_status} mastery={item.mastery} />}</></div>
    </button>)}</div>}
    {selected && <KnowledgeDetails id={selected} onClose={() => setSelected(null)} />}
  </>;
}

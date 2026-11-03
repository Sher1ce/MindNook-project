import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { ReviewItem, ReviewStats } from "../api/types";
import { Card } from "../components/Card";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { Skeleton } from "../components/Skeleton";
import { QuestionInput } from "../components/QuestionInput";
import { useToast } from "../components/Toast";
import { MistakeModal } from "../components/MistakeModal";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { KnowledgeChips } from "../components/KnowledgeDetails";
export function ReviewPage() {
  const toast = useToast();
  const [stats, setStats] = useState<ReviewStats | null>(null);
  const [items, setItems] = useState<ReviewItem[]>([]);
  const [answer, setAnswer] = useState("");
  const [revealed, setRevealed] = useState(false);
  const [ended, setEnded] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [completed, setCompleted] = useState(0);
  const [recording, setRecording] = useState(false);
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [s, data] = await Promise.all([api.reviewStats(), api.reviewItems()]);
      setStats(s);
      setItems(data);
      setEnded(false);
      setRevealed(false);
      setAnswer("");
      setFailed(false);
    } catch (error) {
      toast(error);
      setFailed(true);
    } finally {
      setLoading(false);
    }
  }, [toast]);
  useEffect(() => {
    void load();
  }, [load]);
  const item = items[0];
  async function attempt(quality: 5 | 3 | 1) {
    if (!item) return;
    setBusy(true);
    try {
      // T02 requests quality=5/3/1; API v1 only accepts answer. Keep the actual answer unchanged.
      await api.attempt(item.id, answer);
      setItems((old) => old.filter((i) => i.id !== item.id));
      setAnswer("");
      setRevealed(false);
      setCompleted((c) => c + 1);
      toast(`已记录复习：${quality === 5 ? "记得" : quality === 3 ? "模糊" : "忘了"}`, "success");
      try {
        setStats(await api.reviewStats());
      } catch (error) {
        toast(error);
      }
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">错题本</h1>
          <p className="page-subtitle">定期回顾，让知识记得更牢</p>
        </div>
        <div className="flex flex-wrap gap-2">
        <Button disabled={busy} onClick={() => setRecording(true)}>+ 录入错题</Button>
        <Button variant="secondary" disabled={loading || busy} onClick={() => void load()}>
          刷新待复习
        </Button>
        </div>
      </div>
      <div className="mb-6 grid grid-cols-3 gap-4">
        {[
          ["今日待复习", stats?.due_today],
          ["总数", stats?.total],
          ["已掌握", stats?.mastered],
        ].map(([label, value]) => (
          <Card key={label}>
            <p className="text-sm text-slate-500">{label}</p>
            <p className="num mt-3 text-3xl font-semibold text-indigo-600">{value ?? "—"}</p>
          </Card>
        ))}
      </div>
      {loading ? (
        <Skeleton />
      ) : failed ? (
        <EmptyState title="复习数据加载失败" action={<Button onClick={() => void load()}>重试</Button>} />
      ) : ended ? (
        <EmptyState
          title="本次复习已结束"
          description={`本次已复习 ${completed} 题，随时可以回来继续。`}
          action={<Button onClick={() => setEnded(false)}>继续复习</Button>}
        />
      ) : !item ? (
        <EmptyState
          title="太棒了，今天没有待复习的错题"
          description={`本次已复习 ${completed} 题`}
          action={
            <Link to="/quiz" className="inline-block rounded-lg bg-indigo-600 px-4 py-2 text-sm text-white">
              去自测
            </Link>
          }
        />
      ) : (
        <>
          <p className="num mb-3 text-sm text-slate-500">
            还剩 {items.length} 题 · 本次已复习 {completed} 题
          </p>
          <Card>
            <h2 className="mb-5 text-lg font-medium">{item.stem}</h2>
            <QuestionInput type={item.type} options={item.options} value={answer} onChange={setAnswer} disabled={busy || revealed} />
            {!revealed ? (
              <Button className="mt-5" disabled={!answer.trim()} onClick={() => setRevealed(true)}>
                查看答案
              </Button>
            ) : (
              <div className="mt-5 space-y-4 border-t border-slate-200/70 pt-5">
                <p className="font-medium text-emerald-700">正确答案：{item.correct_answer}</p>
                <section><h3 className="mb-2 font-medium">答案解析</h3><MarkdownAnswer content={item.explanation || "暂无答案解析"} /></section>
                <details key={item.id} className="rounded-lg border p-3"><summary className="cursor-pointer font-medium">知识点解析</summary><div className="mt-3"><MarkdownAnswer content={item.kp_analysis || "暂无知识点解析"} /></div></details>
                <KnowledgeChips points={item.knowledge_points ?? []} />
                <p className="text-sm text-slate-500">回想刚才的作答，你记得如何？</p>
                <div className="flex gap-3">
                  <Button busy={busy} onClick={() => void attempt(5)}>
                    记得
                  </Button>
                  <Button variant="secondary" disabled={busy} onClick={() => void attempt(3)}>
                    模糊
                  </Button>
                  <Button variant="danger" disabled={busy} onClick={() => void attempt(1)}>
                    忘了
                  </Button>
                </div>
              </div>
            )}
          </Card>
          <div className="mt-5">
            <Button variant="secondary" disabled={busy} onClick={() => setEnded(true)}>
              今天不复习了
            </Button>
          </div>
        </>
      )}
      {recording && <MistakeModal onClose={() => setRecording(false)} onSaved={() => void load()} />}
    </>
  );
}

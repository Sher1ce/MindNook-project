import { PageHeader } from "../components/PageHeader";
import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { ReviewItem, ReviewStats } from "../api/types";
import { StatTile } from "../components/StatTile";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { Skeleton } from "../components/Skeleton";
import { QuestionInput } from "../components/QuestionInput";
import { useToast } from "../components/Toast";
import { MistakeModal } from "../components/MistakeModal";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { KnowledgeChips } from "../components/KnowledgeDetails";
export function ReviewPage({ itemId, onCompleted }: { itemId?: string; onCompleted?: () => void } = {}) {
  const [params] = useSearchParams();
  const targetId = itemId ?? params.get("item") ?? undefined;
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
      const [s, data] = await Promise.all([api.reviewStats(), api.reviewItems(true, 50, targetId)]);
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
  }, [toast, targetId]);
  useEffect(() => {
    void load();
  }, [load]);
  const item = items[0];
  async function attempt(quality: 5 | 3 | 1) {
    if (!item) return;
    setBusy(true);
    try {
      await api.attempt(item.id, answer, quality);
      setItems((old) => old.filter((i) => i.id !== item.id));
      setAnswer("");
      setRevealed(false);
      setCompleted((c) => c + 1);
      toast(`已记录复习：${quality === 5 ? "记得" : quality === 3 ? "模糊" : "忘了"}`, "success");
      onCompleted?.();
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
      {!onCompleted && <><PageHeader title="错题本" description="定期回顾，让知识记得更牢" actions={<>
<div className="flex flex-wrap gap-2">
        <Button disabled={busy} onClick={() => setRecording(true)}>+ 录入错题</Button>
        <Button variant="secondary" disabled={loading || busy} onClick={() => void load()}>
          刷新待复习
        </Button>
        </div>
      </>} />
      <div className="stagger-list mb-6 grid grid-cols-2 gap-4 sm:grid-cols-3 [&>:last-child]:col-span-2 sm:[&>:last-child]:col-span-1">
        {[{ label: "今日待复习", value: stats?.due_today }, { label: "总数", value: stats?.total }, { label: "已掌握", value: stats?.mastered }].map((tile) => <StatTile key={tile.label} {...tile} />)}
      </div></>}
      {loading ? (
        <Skeleton />
      ) : failed ? (
        <EmptyState title="复习数据加载失败" action={<Button variant="secondary" onClick={() => void load()}>重试</Button>} />
      ) : ended ? (
        <EmptyState
          title="本次复习已结束"
          description={`本次已复习 ${completed} 题，随时可以回来继续。`}
          action={<Button variant="secondary" onClick={() => setEnded(false)}>继续复习</Button>}
        />
      ) : !item ? (
        <EmptyState
          title="太棒了，今天没有待复习的错题"
          description={`本次已复习 ${completed} 题`}
          action={
            onCompleted ? <Button onClick={onCompleted}>任务已更新，继续</Button> : <Link to="/quiz" className="button-secondary inline-block rounded-control px-4 py-2 text-sm">
              去自测
            </Link>
          }
        />
      ) : (
        <>
          <p className="num mb-3 text-sm text-muted">
            还剩 {items.length} 题 · 本次已复习 {completed} 题
          </p>
          <section key={item.id} className="stagger-list border-b border-line pb-5">
            <h2 className="mb-5 text-lg font-medium">{item.stem}</h2>
            <QuestionInput type={item.type} options={item.options} value={answer} onChange={setAnswer} disabled={busy || revealed} />
            {!revealed ? (
              <Button variant="secondary" className="mt-5" disabled={!answer.trim()} onClick={() => setRevealed(true)}>
                查看答案
              </Button>
            ) : (
              <div className="mt-5 space-y-4 border-t border-line pt-5">
                <p className="font-medium text-positive">正确答案：{item.correct_answer}</p>
                <section><h3 className="mb-2 font-medium">答案解析</h3><MarkdownAnswer content={item.explanation || "暂无答案解析"} /></section>
                <details key={item.id} className="rounded-lg border p-3"><summary className="cursor-pointer font-medium">知识点解析</summary><div className="mt-3"><MarkdownAnswer content={item.kp_analysis || "暂无知识点解析"} /></div></details>
                <KnowledgeChips points={item.knowledge_points ?? []} />
                <p className="text-sm text-muted">回想刚才的作答，你记得如何？</p>
                <div className="flex gap-3">
                  <Button variant="secondary" busy={busy} onClick={() => void attempt(5)}>
                    记得
                  </Button>
                  <Button variant="secondary" disabled={busy} onClick={() => void attempt(3)}>
                    模糊
                  </Button>
                  <Button variant="ghost" disabled={busy} onClick={() => void attempt(1)}>
                    忘了
                  </Button>
                </div>
              </div>
            )}
          </section>
          {!onCompleted && <div className="mt-5">
            <Button variant="secondary" disabled={busy} onClick={() => setEnded(true)}>
              今天不复习了
            </Button>
          </div>}
        </>
      )}
      {recording && <MistakeModal onClose={() => setRecording(false)} onSaved={() => void load()} />}
    </>
  );
}

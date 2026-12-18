import { Link } from "react-router-dom";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Layers, RotateCw } from "lucide-react";
import { api } from "../api/client";
import type { Card as NoteCard, Document } from "../api/types";
import { PageHeader } from "../components/PageHeader";
import { DomainSubNav, PRACTICE_NAV } from "../components/DomainSubNav";
import { Card } from "../components/Card";
import { Button } from "../components/Button";
import { ConfirmActionDialog } from "../components/ConfirmActionDialog";
import { EmptyState } from "../components/EmptyState";
import { Skeleton } from "../components/Skeleton";
import { DocumentSelect } from "../components/DocumentSelect";
import { useToast } from "../components/Toast";
import { StudyFlipCard } from "../components/cards/StudyFlipCard";
import { classifyCardText } from "../components/cards/CardRichContent";
import "../styles/cards.css";

export function CardsPage({ embedded = false }: { embedded?: boolean }) {
  const toast = useToast();
  const [cards, setCards] = useState<NoteCard[]>([]);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [scope, setScope] = useState<string[]>([]);
  const [filter, setFilter] = useState("");
  const [count, setCount] = useState(5);
  const [flipped, setFlipped] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState<NoteCard | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const form = useRef<HTMLDivElement>(null);
  const generation = useRef({ value: 0 });

  const documentTitles = useMemo(
    () => new Map(documents.map((doc) => [doc.id, doc.title])),
    [documents],
  );

  const load = useCallback(async () => {
    const current = ++generation.current.value;
    setLoading(true);
    try {
      const data = await api.cards(filter);
      if (current === generation.current.value) {
        setCards(data);
        setFlipped((old) => old.filter((id) => data.some((card) => card.id === id)));
        setFailed(false);
      }
    } catch (error) {
      if (current === generation.current.value) {
        toast(error);
        setFailed(true);
      }
    } finally {
      if (current === generation.current.value) setLoading(false);
    }
  }, [filter, toast]);

  useEffect(() => {
    api.documents().then(setDocuments).catch(toast);
  }, [toast]);

  useEffect(() => {
    const current = generation.current;
    void load();
    return () => {
      current.value++;
    };
  }, [load]);

  async function generate() {
    setBusy(true);
    try {
      await api.generateCards(scope, count);
      toast("卡片已生成", "success");
      await load();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }

  async function remove(card: NoteCard) {
    setBusy(true);
    try {
      await api.deleteCard(card.id);
      setCards((old) => old.filter((c) => c.id !== card.id));
      setFlipped((old) => old.filter((key) => key !== card.id));
    } catch (error) {
      toast(error);
      throw error;
    } finally {
      setBusy(false);
    }
  }

  const toggleCard = useCallback((cardId: string) => {
    setFlipped((old) => (old.includes(cardId) ? old.filter((key) => key !== cardId) : [...old, cardId]));
  }, []);

  const flippedCount = useMemo(
    () => cards.filter((card) => flipped.includes(card.id)).length,
    [cards, flipped],
  );
  const allFlipped = cards.length > 0 && flippedCount === cards.length;

  return (
    <>
      {!embedded && (
        <>
          <DomainSubNav label="练习与记忆导航" items={PRACTICE_NAV} />
          <PageHeader
            title="学习卡片"
            description="提炼重点问答，翻面自测回忆"
            secondaryActions={
              <Link to="/knowledge" className="button-secondary inline-flex h-9 items-center rounded-control px-3 text-[13px] font-medium">
                知识点总览
              </Link>
            }
          />
        </>
      )}

      <Card variant="subtle" className="mb-5 p-4 sm:p-5">
        <div ref={form}>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void generate();
            }}
            className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between"
          >
            <div className="min-w-0 flex-1">
              <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="text-sm font-semibold text-text">生成笔记卡片</h2>
                <span className="text-[13px] text-muted">从选定资料提炼重点问答</span>
              </div>
              <DocumentSelect documents={documents} value={scope} onChange={setScope} disabled={busy} />
            </div>

            <div className="flex shrink-0 flex-wrap items-end gap-3">
              <label className="flex flex-col gap-1 text-[13px] text-muted">
                <span>数量</span>
                <input
                  type="number"
                  min={1}
                  max={50}
                  value={count}
                  disabled={busy}
                  onChange={(e) => setCount(Number(e.target.value))}
                  className="num w-20 md:h-9"
                />
              </label>
              <Button
                type="submit"
                busy={busy}
                disabled={!Number.isInteger(count) || count < 1 || count > 50}
              >
                {busy ? "生成中…" : "生成卡片"}
              </Button>
            </div>
          </form>
        </div>
      </Card>

      <div className="mb-4 flex flex-col gap-3 border-b border-rule pb-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-3">
          <label className="flex min-w-0 flex-1 items-center gap-2 text-sm sm:flex-initial">
            <span className="shrink-0 text-muted">筛选资料</span>
            <select
              value={filter}
              disabled={busy}
              className="min-w-0 flex-1 sm:w-56 sm:flex-initial"
              onChange={(e) => setFilter(e.target.value)}
            >
              <option value="">全部资料</option>
              {documents.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title}
                </option>
              ))}
            </select>
          </label>
        </div>

        {!loading && !failed && cards.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-2 sm:justify-end sm:gap-3">
            <p className="num text-[13px] tabular-nums text-muted" aria-live="polite">
              共 {cards.length} 张
              {flippedCount > 0 ? ` · 已翻开 ${flippedCount} 张` : ""}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <span className="hidden text-[13px] text-muted lg:inline">
                点击卡片或按空格翻面
              </span>
              <Button
                variant="secondary"
                className="h-8 px-3 text-[13px]"
                onClick={() => setFlipped(allFlipped ? [] : cards.map((card) => card.id))}
              >
                <RotateCw size={13} aria-hidden="true" />
                {allFlipped ? "全部回到正面" : "全部翻到背面"}
              </Button>
              {flippedCount > 0 && !allFlipped && (
                <Button
                  variant="ghost"
                  className="h-8 px-2.5 text-[13px]"
                  onClick={() => setFlipped([])}
                >
                  重置翻面
                </Button>
              )}
            </div>
          </div>
        )}
      </div>

      {loading ? (
        <Skeleton
          rows={3}
          rowClassName="h-[184px] rounded-panel"
          className="grid grid-cols-1 gap-4 !space-y-0 md:grid-cols-2 xl:grid-cols-3"
          label="正在加载学习卡片"
        />
      ) : failed ? (
        <EmptyState title="卡片加载失败" action={<Button onClick={() => void load()}>重试</Button>} />
      ) : !cards.length ? (
        <EmptyState
          icon={<Layers size={28} />}
          title={filter ? "当前筛选资料暂无卡片" : "还没有学习卡片"}
          description={filter ? "切换为全部资料，或从该资料生成一组学习卡片" : "选择资料，生成一组知识卡片"}
          action={
            filter ? (
              <Button variant="secondary" onClick={() => setFilter("")}>
                查看全部资料
              </Button>
            ) : (
              <Button
                onClick={() => {
                  form.current?.scrollIntoView({ behavior: "smooth" });
                  form.current?.querySelector<HTMLElement>('[role="combobox"]')?.focus();
                }}
              >
                去生成
              </Button>
            )
          }
        />
      ) : (
        <div className="stagger-list grid grid-cols-1 items-start gap-4 md:grid-cols-2 xl:grid-cols-3">
          {cards.map((card, index) => (
            <StudyFlipCard
              key={card.id}
              card={card}
              index={index}
              total={cards.length}
              documentTitle={card.source_document_id ? documentTitles.get(card.source_document_id) : undefined}
              flipped={flipped.includes(card.id)}
              busy={busy}
              onToggle={toggleCard}
              onDelete={setConfirmDelete}
            />
          ))}
        </div>
      )}

      {confirmDelete && (
        <ConfirmActionDialog
          title="删除卡片"
          confirmLabel="确认删除"
          description={`确定删除卡片“${classifyCardText(confirmDelete.front).plainSummary}”？`}
          onClose={() => setConfirmDelete(null)}
          onConfirm={() => remove(confirmDelete)}
        />
      )}
    </>
  );
}

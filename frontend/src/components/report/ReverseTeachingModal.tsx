import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  Award,
  CheckCircle2,
  GraduationCap,
  Lightbulb,
  RotateCcw,
  Send,
  Sparkles,
} from "lucide-react";
import { Button } from "../Button";
import { Modal } from "../Modal";
import type { ReverseTeachingSnapshot } from "./CognitiveRadarChart";
import {
  REVERSE_TOPICS,
  buildEvaluationResult,
  evaluateReverseTurn,
  type ReverseChatMessage,
  type ReverseEvaluationResult,
  type ReverseTopicId,
} from "./reverseTeachingEngine";

interface ReverseTeachingModalProps {
  onClose: () => void;
  onCompleteEvaluation?: (snapshot: ReverseTeachingSnapshot) => void;
}

/**
 * 「AI 反向教学 · 今天你当老师」互动体验弹窗（费曼学习法）。
 * - 内置 3 个大学高频考点剧本，支持自由输入或一键填充示范回答
 * - 确定性苏格拉底追问引擎：自动捕获常见概念混淆，2–3 轮后输出反向教学评估卡
 */
export function ReverseTeachingModal({
  onClose,
  onCompleteEvaluation,
}: ReverseTeachingModalProps) {
  const [topicId, setTopicId] = useState<ReverseTopicId>("limit_vs_value");
  const topic = REVERSE_TOPICS.find((item) => item.id === topicId) ?? REVERSE_TOPICS[0];

  const [messages, setMessages] = useState<ReverseChatMessage[]>(() => [
    {
      id: "opening-0",
      role: "ai_student",
      content: topic.openingQuestion,
    },
  ]);
  const [draft, setDraft] = useState("");
  const [round, setRound] = useState(0);
  const [coveredIds, setCoveredIds] = useState<Set<string>>(() => new Set());
  const [blindSpotIds, setBlindSpotIds] = useState<Set<string>>(() => new Set());
  const [evaluation, setEvaluation] = useState<ReverseEvaluationResult | null>(null);
  const [syncedToRadar, setSyncedToRadar] = useState(false);

  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, evaluation]);

  function resetTopic(nextId: ReverseTopicId) {
    const nextTopic = REVERSE_TOPICS.find((item) => item.id === nextId) ?? REVERSE_TOPICS[0];
    setTopicId(nextTopic.id);
    setMessages([
      {
        id: `opening-${nextTopic.id}-${Date.now()}`,
        role: "ai_student",
        content: nextTopic.openingQuestion,
      },
    ]);
    setDraft("");
    setRound(0);
    setCoveredIds(new Set());
    setBlindSpotIds(new Set());
    setEvaluation(null);
    setSyncedToRadar(false);
  }

  function handleSend(overrideText?: string) {
    const content = (overrideText ?? draft).trim();
    if (!content || evaluation) return;

    const nextRound = round + 1;
    const outcome = evaluateReverseTurn(topic, content, nextRound, coveredIds, blindSpotIds);

    const nextCovered = new Set([...coveredIds, ...outcome.newlyCovered]);
    const nextBlindSpots = new Set([...blindSpotIds, ...outcome.newlyCaughtBlindSpots]);

    const userMsg: ReverseChatMessage = {
      id: `u-${nextRound}-${Date.now()}`,
      role: "user_teacher",
      content,
    };
    const aiMsg: ReverseChatMessage = {
      id: `a-${nextRound}-${Date.now() + 1}`,
      role: "ai_student",
      content: outcome.aiReply,
      detectedNote: outcome.detectedNote,
    };

    const nextMessages = [...messages, userMsg, aiMsg];
    setMessages(nextMessages);
    setDraft("");
    setRound(nextRound);
    setCoveredIds(nextCovered);
    setBlindSpotIds(nextBlindSpots);

    if (outcome.shouldFinish) {
      const userTexts = nextMessages
        .filter((m) => m.role === "user_teacher")
        .map((m) => m.content);
      const result = buildEvaluationResult(topic, nextRound, nextCovered, nextBlindSpots, userTexts);
      setEvaluation(result);
    }
  }

  function handleFinishEarly() {
    if (round < 2 || evaluation) return;
    const userTexts = messages
      .filter((m) => m.role === "user_teacher")
      .map((m) => m.content);
    const result = buildEvaluationResult(topic, round, coveredIds, blindSpotIds, userTexts);
    setEvaluation(result);
  }

  function handleSyncToRadar() {
    if (!evaluation || !onCompleteEvaluation) return;
    onCompleteEvaluation({
      topicId: evaluation.topicId,
      topicTitle: evaluation.topicTitle,
      clarityScore: evaluation.clarityScore,
      rounds: evaluation.rounds,
      blindSpotsCount: evaluation.blindSpots.length,
    });
    setSyncedToRadar(true);
  }

  const scoreToneClass =
    evaluation && evaluation.clarityScore >= 80
      ? "text-jade"
      : evaluation && evaluation.clarityScore >= 60
        ? "text-amber"
        : "text-cinnabar";

  return (
    <Modal title="AI 反向教学 · 今天你当老师" onClose={onClose}>
      <div className="space-y-4">
        {/* 顶部说明与考点剧本切换 */}
        <div className="rounded-row border border-rule bg-right-pane p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-[12px] text-muted">
              费曼学习法检验：你来向 AI 学生讲清概念，AI 会扮演「有疑惑的同学」追问边界与反例。
            </p>
            <span className="num rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">
              第 {Math.min(round + (evaluation ? 0 : 1), 3)}/3 轮
            </span>
          </div>

          <div
            role="tablist"
            aria-label="选择反向教学高频考点"
            className="mt-2.5 flex flex-wrap gap-1.5"
          >
            {REVERSE_TOPICS.map((item) => {
              const selected = item.id === topic.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  onClick={() => resetTopic(item.id)}
                  className={`mn-press rounded-control border px-2.5 py-1.5 text-left text-[12px] transition-colors ${
                    selected
                      ? "border-accent bg-accent-soft font-medium text-accent"
                      : "border-line bg-ground text-muted hover:border-control hover:text-text"
                  }`}
                >
                  <span className="mr-1 text-[10px] opacity-80">{item.subject}</span>
                  <span>{item.shortTitle}</span>
                </button>
              );
            })}
          </div>
          <p className="mt-2 text-[11px] text-muted">
            当前考点：<strong className="font-medium text-text">{topic.title}</strong> · {topic.tagline}
          </p>
        </div>

        {/* 对话记录区 */}
        <div
          ref={scrollRef}
          aria-label="反向教学对话记录"
          className="max-h-[300px] space-y-3 overflow-y-auto rounded-row border border-line bg-canvas/60 p-3.5"
        >
          {messages.map((msg) => {
            const isUser = msg.role === "user_teacher";
            return (
              <div
                key={msg.id}
                className={`mn-msg-enter flex flex-col ${isUser ? "items-end" : "items-start"}`}
              >
                <div className="mb-1 flex items-center gap-1.5 text-[11px] text-muted">
                  {isUser ? (
                    <span>你（讲授者）</span>
                  ) : (
                    <>
                      <GraduationCap size={12} className="text-accent" aria-hidden="true" />
                      <span>AI 学生（追问中）</span>
                    </>
                  )}
                </div>
                <div
                  className={`max-w-[88%] rounded-row px-3.5 py-2.5 text-[13px] leading-relaxed ${
                    isUser
                      ? "bg-accent text-accent-ink"
                      : "border border-line bg-ground text-text"
                  }`}
                >
                  {msg.content}
                </div>
                {msg.detectedNote && (
                  <span className="mt-1 inline-flex items-center gap-1 rounded-full bg-amber-soft px-2 py-0.5 text-[10px] font-medium text-amber">
                    <Sparkles size={10} aria-hidden="true" />
                    {msg.detectedNote}
                  </span>
                )}
              </div>
            );
          })}
        </div>

        {/* 评估卡或输入区 */}
        {evaluation ? (
          <section
            aria-label="反向教学评估卡"
            className="mn-reveal space-y-3 rounded-panel border border-accent/35 bg-right-pane p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule pb-2.5">
              <div className="flex items-center gap-2">
                <Award size={16} className="text-accent" aria-hidden="true" />
                <h3 className="font-sans text-[14px] font-semibold text-text">
                  反向教学评估卡 · {evaluation.topicTitle}
                </h3>
              </div>
              <span className="rounded-full bg-accent-soft px-2.5 py-0.5 text-[11px] font-medium text-accent">
                {evaluation.verdictLabel}
              </span>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-row border border-line bg-ground p-3">
                <div className="text-[11px] text-muted">表达清晰度</div>
                <div className={`num mt-1 text-[26px] font-semibold leading-none ${scoreToneClass}`}>
                  {evaluation.clarityScore}
                  <span className="ml-1 text-[12px] font-normal text-muted">/ 100</span>
                </div>
                <div className="num mt-1.5 text-[11px] text-muted">
                  完成 {evaluation.rounds} 轮苏格拉底追问
                </div>
              </div>

              <div className="rounded-row border border-line bg-ground p-3 sm:col-span-2">
                <div className="flex items-center gap-1.5 text-[12px] font-medium text-text">
                  {evaluation.blindSpots.length > 0 ? (
                    <>
                      <AlertCircle size={13} className="text-cinnabar" aria-hidden="true" />
                      <span>捕获的盲区（{evaluation.blindSpots.length} 项）</span>
                    </>
                  ) : (
                    <>
                      <CheckCircle2 size={13} className="text-jade" aria-hidden="true" />
                      <span>未发现核心概念混淆</span>
                    </>
                  )}
                </div>
                {evaluation.blindSpots.length > 0 ? (
                  <ul className="mt-1.5 space-y-1 text-[12px] text-cinnabar">
                    {evaluation.blindSpots.map((spot) => (
                      <li key={spot}>· {spot}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-1.5 text-[12px] text-jade">
                    关键前提、边界与反例阐述完整，已具备「能讲明白」的表达证据。
                  </p>
                )}
              </div>
            </div>

            <div className="rounded-row border border-rule bg-ground p-3 text-[12px]">
              <div className="flex items-center gap-1.5 font-medium text-text">
                <Lightbulb size={13} className="text-amber" aria-hidden="true" />
                <span>建议的巩固动作</span>
              </div>
              <ul className="mt-1.5 space-y-1 text-muted">
                {evaluation.suggestions.map((tip) => (
                  <li key={tip}>· {tip}</li>
                ))}
              </ul>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <Button variant="secondary" className="!h-8 text-xs" onClick={() => resetTopic(topic.id)}>
                <RotateCcw size={12} aria-hidden="true" />
                重新讲这一题
              </Button>

              <div className="flex flex-wrap items-center gap-2">
                {onCompleteEvaluation && (
                  <Button
                    variant={syncedToRadar ? "secondary" : "primary"}
                    className="!h-8 text-xs"
                    disabled={syncedToRadar}
                    onClick={handleSyncToRadar}
                  >
                    <CheckCircle2 size={12} aria-hidden="true" />
                    {syncedToRadar ? "已同步至六维雷达图" : "同步至六维雷达「知识表达」"}
                  </Button>
                )}
                <Button variant="ghost" className="!h-8 text-xs" onClick={onClose}>
                  完成返回报告
                </Button>
              </div>
            </div>
          </section>
        ) : (
          <div className="space-y-2.5">
            {/* 快捷示范填入（方便现场演示对比「误区回答」与「严谨讲解」） */}
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="text-muted">快捷填入体验：</span>
              <button
                type="button"
                onClick={() => setDraft(topic.sampleMisconceptionAnswer)}
                className="mn-press rounded-full border border-cinnabar/35 bg-cinnabar-soft px-2.5 py-0.5 text-cinnabar hover:border-cinnabar/60"
              >
                填入常见误区回答（看 AI 如何反例追问）
              </button>
              <button
                type="button"
                onClick={() => setDraft(topic.sampleClearAnswer)}
                className="mn-press rounded-full border border-jade/35 bg-jade-soft px-2.5 py-0.5 text-jade hover:border-jade/60"
              >
                填入严谨讲解示范
              </button>
            </div>

            <div className="flex items-end gap-2">
              <textarea
                rows={2}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleSend();
                  }
                }}
                placeholder="用自己的话向 AI 学生解释这个概念（Enter 发送，Shift+Enter 换行）…"
                className="min-h-[60px] flex-1 resize-none text-[13px]"
              />
              <div className="flex flex-col gap-1.5">
                <Button
                  variant="primary"
                  className="!h-9 !px-3.5 text-xs"
                  disabled={!draft.trim()}
                  onClick={() => handleSend()}
                >
                  <Send size={13} aria-hidden="true" />
                  讲解
                </Button>
                {round >= 2 && (
                  <Button
                    variant="secondary"
                    className="!h-7 !px-2.5 text-[11px]"
                    onClick={handleFinishEarly}
                  >
                    生成评估
                  </Button>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}

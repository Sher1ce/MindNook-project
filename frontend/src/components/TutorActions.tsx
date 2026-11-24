import { useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { BookX, NotebookPen, Shuffle } from "lucide-react";
import type { Document, ResearchMode } from "../api/types";
import { api } from "../api/client";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { Skeleton } from "./Skeleton";
import { useToast } from "./Toast";
import { KnowledgeDetails } from "./KnowledgeDetails";

export interface TutorKnowledgePoint {
  name: string;
  detail: string;
}

/**
 * tutor 回答按作业帮式结构输出（考查要点/解题思路/关键点/步骤N/答案/易错点）；
 * 历史消息可能仍是旧六段结构且不带 mode_used，因此两套标题都用于兜底识别。
 */
const TUTOR_HEADINGS = ["考查要点", "解题思路", "关键点", "答案", "易错点"];
const LEGACY_TUTOR_HEADINGS = ["审题", "思路", "分步解答", "涉及知识点"];
const TUTOR_STEP_HEADING = /^#{1,4}[ \t]*步骤\s*\d+[ \t]*[：:]/m;

const STUDY_CONTENT_SIGNAL = /[$\\]|```|\bdef\b|\bfunction\b|定理|公式|证明|推导|例题|错因|易错点|知识点|步骤\s*\d|解[：:]|解法/;
const GREETING_OPEN = /^(?:你好|您好|哈喽|早安|晚安|没关系|别急|别哭|哈哈|当然可以|我是\s*(?:AI-learner|MindNook))/;

export function isTutorAnswer(content: string, modeUsed?: ResearchMode): boolean {
  if (!content || !content.trim()) return false;
  const trimmed = content.trim();
  const headings = Array.from(new Set([...TUTOR_HEADINGS, ...LEGACY_TUTOR_HEADINGS]));
  const hits = headings.filter((heading) =>
    new RegExp(`^#{1,4}[ \\t]*${heading}[ \\t]*$`, "m").test(trimmed),
  ).length;
  if (hits >= 3 || (hits >= 2 && TUTOR_STEP_HEADING.test(trimmed))) return true;
  if (modeUsed !== "tutor") return false;
  const hasStudySignal = STUDY_CONTENT_SIGNAL.test(trimmed);
  if (trimmed.length < 140 && !hasStudySignal) return false;
  if (GREETING_OPEN.test(trimmed) && !hasStudySignal && trimmed.length < 360) return false;
  return true;
}

function clean(value: string): string {
  return value
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/\*\*|__|~~|`/g, "")
    .replace(/\[\s*通用\s*\]|【\s*通用\s*】|[（(]\s*通用\s*[)）]/g, "")
    .replace(/[（(]\s*[)）]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * 从「## 考查要点」的“知识点归类：”行提取标签；旧结构回退到「## 涉及知识点」，
 * 兼容列表与顿号分隔。
 */
export function parseTutorKnowledgePoints(content: string): TutorKnowledgePoint[] {
  let section = "";
  for (const name of ["考查要点", "涉及知识点"]) {
    const heading = new RegExp(`^#{1,4}[ \\t]*${name}[^\\n]*$`, "m").exec(content);
    if (!heading) continue;
    section = content.slice(heading.index + heading[0].length);
    const nextHeading = /^#{1,4}[ \t]+\S/m.exec(section);
    if (nextHeading) section = section.slice(0, nextHeading.index);
    section = section.replace(new RegExp(`^\\s*${name}[:：]\\s*`), "");
    if (section.trim()) break;
  }
  if (!section.trim()) return [];
  const labeled = /知识点归类[：:]\s*([^\n]*)/.exec(section);
  if (labeled) {
    section = labeled[1].replace(/[）)\]】。\s]+$/, "");
  } else {
    const bullets = section
      .split(/\r?\n/)
      .filter((line) => /^\s*(?:[-*+]|\d+[.)、])\s+/.test(line));
    if (bullets.length) section = bullets.join("\n");
  }
  const raw: string[] = [];
  for (const line of section.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || /^[|>]/.test(trimmed)) continue;
    const bullet = trimmed.replace(/^(?:[-*+]|\d+[.)、])\s+/, "");
    if (bullet !== trimmed) {
      if (!/[：:]/.test(bullet) && !/\$/.test(bullet)) raw.push(...bullet.split(/[、,，;；]/));
      else raw.push(bullet);
      continue;
    }
    raw.push(...trimmed.split(/[、,，;；]/));
  }
  const points: TutorKnowledgePoint[] = [];
  const seen = new Set<string>();
  for (const item of raw) {
    const text = clean(item);
    if (!text || text.length > 160) continue;
    const matched = /^([^：:（(]{1,40})[：:]\s*(.*)$/.exec(text);
    let name = matched ? clean(matched[1]) : text;
    let detail = matched ? clean(matched[2]) : "";
    const inlineMath = /\$[^$]+\$/.exec(name);
    if (!matched && inlineMath && inlineMath.index > 0) {
      // 没有冒号说明时把公式留在详情里，chip 只显示名称。
      detail = text;
      name = name.slice(0, inlineMath.index);
    }
    name = name
      .replace(/\$[^$]+\$/g, "")
      .replace(/[（(]\s*[)）]/g, "")
      .replace(/[。.]$/, "")
      .trim();
    if (!name || seen.has(name)) continue;
    seen.add(name);
    points.push({ name, detail });
    if (points.length >= 8) break;
  }
  return points;
}

function defaultNoteTitle(question?: string): string {
  const line = clean(question ?? "").replace(/\$[^$]*\$/g, "").replace(/\s+/g, " ").trim();
  return line ? `解题笔记：${line.slice(0, 36)}` : "对话解题笔记";
}

export function TutorActions({
  content,
  question,
  disabled = false,
  onImported,
  onAskVariant,
}: {
  content: string;
  question?: string;
  disabled?: boolean;
  onImported: (document: Document) => void;
  onAskVariant: (question: string, answer: string) => void;
}) {
  const points = useMemo(() => parseTutorKnowledgePoints(content), [content]);
  const [activePoint, setActivePoint] = useState<TutorKnowledgePoint | null>(null);
  const [kpId, setKpId] = useState<string | null>(null);
  const [kpLoading, setKpLoading] = useState(false);
  const [noteOpen, setNoteOpen] = useState(false);
  const [mistakeOpen, setMistakeOpen] = useState(false);
  const [variantOpen, setVariantOpen] = useState(false);
  const pointRequest = useRef(0);
  const hasQuestion = !!question?.trim();

  async function openPoint(point: TutorKnowledgePoint) {
    const sequence = ++pointRequest.current;
    setActivePoint(point);
    setKpId(null);
    setKpLoading(true);
    try {
      const list = await api.listKnowledgePoints({ q: point.name });
      const exact = list.find((item) => item.name.trim() === point.name.trim());
      if (sequence === pointRequest.current && exact) setKpId(exact.id);
    } catch {
      // 知识点库不可用时退回展示本题解析中的说明。
    } finally {
      if (sequence === pointRequest.current) setKpLoading(false);
    }
  }

  function closePoint() {
    pointRequest.current += 1;
    setActivePoint(null);
    setKpId(null);
    setKpLoading(false);
  }

  return (
    <section aria-label="回答操作" className="mt-4 rounded-row border border-line bg-canvas p-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <span className="text-[13px] font-medium text-text">涉及知识点</span>
        {points.length ? (
          <div className="flex min-w-0 flex-wrap gap-2">
            {points.map((point) => (
              <button
                key={point.name}
                type="button"
                onClick={() => void openPoint(point)}
                className="inline-flex max-w-full items-center rounded-control border border-control bg-ground px-3 py-1 text-left text-[13px] text-accent transition-[transform,background-color,border-color,color] duration-150 ease-out hover:border-accent active:scale-[0.98]"
              >
                <span title={point.name} className="truncate">{point.name}</span>
              </button>
            ))}
          </div>
        ) : (
          <span className="text-[13px] text-muted">本题未标注知识点</span>
        )}
      </div>
      <div className="mt-3 flex flex-wrap gap-2 border-t border-line pt-3">
        <Button
          variant="secondary"
          className="!h-8 !px-3 text-[13px]"
          disabled={disabled}
          onClick={() => setNoteOpen(true)}
        >
          <NotebookPen size={14} aria-hidden="true" />
          存入笔记
        </Button>
        <Button
          variant="secondary"
          className="!h-8 !px-3 text-[13px]"
          disabled={disabled || !hasQuestion}
          title={hasQuestion ? undefined : "未找到对应的题干，无法加入错题"}
          onClick={() => setMistakeOpen(true)}
        >
          <BookX size={14} aria-hidden="true" />
          加入错题
        </Button>
        <Button
          variant="secondary"
          className="!h-8 !px-3 text-[13px]"
          disabled={disabled || !hasQuestion}
          title={hasQuestion ? undefined : "未找到对应的题干，无法再练一题"}
          onClick={() => setVariantOpen(true)}
        >
          <Shuffle size={14} aria-hidden="true" />
          再练一题
        </Button>
      </div>

      {activePoint && (kpId ? (
        <KnowledgeDetails id={kpId} onClose={closePoint} />
      ) : (
        <Modal title={activePoint.name} onClose={closePoint}>
          {kpLoading ? (
            <Skeleton rowClassName="h-20" />
          ) : (
            <div className="space-y-4">
              <p className="text-[13px] text-muted">知识点库中没有找到同名条目，以下为本题解答中的说明。</p>
              {activePoint.detail ? (
                <p className="whitespace-pre-wrap break-words text-sm">{activePoint.detail}</p>
              ) : (
                <p className="text-sm text-muted">暂无更多说明。</p>
              )}
              <Link className="inline-block text-sm text-accent underline underline-offset-2" to="/knowledge">
                去知识点页查看
              </Link>
            </div>
          )}
        </Modal>
      ))}

      {noteOpen && (
        <NoteDialog
          content={content}
          question={question}
          onClose={() => setNoteOpen(false)}
          onImported={onImported}
        />
      )}
      {mistakeOpen && hasQuestion && (
        <MistakeDialog question={question!.trim()} answer={content} onClose={() => setMistakeOpen(false)} />
      )}
      {variantOpen && hasQuestion && (
        <VariantDialog
          question={question!.trim()}
          onClose={() => setVariantOpen(false)}
          onConfirm={() => {
            setVariantOpen(false);
            onAskVariant(question!.trim(), content);
          }}
        />
      )}
    </section>
  );
}

function NoteDialog({
  content,
  question,
  onClose,
  onImported,
}: {
  content: string;
  question?: string;
  onClose: () => void;
  onImported: (document: Document) => void;
}) {
  const toast = useToast();
  const [title, setTitle] = useState(() => defaultNoteTitle(question));
  const [busy, setBusy] = useState(false);

  async function save() {
    const trimmed = title.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    try {
      const document = await api.text(trimmed, content, ["对话笔记"]);
      toast("已存入笔记，可在资料库中检索", "success", (
        <Link className="text-accent underline underline-offset-2" to="/library">去资料库查看</Link>
      ));
      onImported(document);
      onClose();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="存入笔记" onClose={() => { if (!busy) onClose(); }}>
      <div className="space-y-4">
        <p className="text-[13px] text-muted">把这道题的完整解答保存为资料库中的文本笔记，之后可检索、生成自测或加入复习。</p>
        <label className="block text-sm">
          笔记标题
          <input
            className="mt-2 w-full"
            value={title}
            maxLength={120}
            disabled={busy}
            onChange={(event) => setTitle(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") void save();
            }}
          />
        </label>
        <div>
          <p className="mb-2 text-[13px] text-muted">内容预览</p>
          <div className="max-h-52 overflow-auto whitespace-pre-wrap break-words rounded-row bg-canvas p-3 text-[13px] leading-6 text-muted">
            {content.slice(0, 600)}{content.length > 600 ? "…" : ""}
          </div>
        </div>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" disabled={busy} onClick={onClose}>取消</Button>
          <Button busy={busy} disabled={!title.trim()} onClick={() => void save()}>
            {busy ? "正在存入…" : "确认存入"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function MistakeDialog({ question, answer, onClose }: { question: string; answer: string; onClose: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);

  async function save() {
    if (busy) return;
    setBusy(true);
    try {
      await api.createMistake({ question_text: question, correct_answer: answer });
      toast("已加入错题本，可到复习页巩固", "success", (
        <Link className="text-accent underline underline-offset-2" to="/review">去复习</Link>
      ));
      onClose();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="加入错题" onClose={() => { if (!busy) onClose(); }}>
      <div className="space-y-4">
        <p className="text-[13px] text-muted">确认后会把题干与本题答案写入错题本，并由 AI 补充解析和知识点。</p>
        <div>
          <p className="mb-2 text-[13px] text-muted">题干</p>
          <p className="max-h-40 overflow-auto whitespace-pre-wrap break-words rounded-row bg-canvas p-3 text-sm">{question}</p>
        </div>
        <div>
          <p className="mb-2 text-[13px] text-muted">答案（截取前 400 字）</p>
          <p className="max-h-40 overflow-auto whitespace-pre-wrap break-words rounded-row bg-canvas p-3 text-[13px] leading-6 text-muted">
            {answer.replace(/[#*`>]/g, "").slice(0, 400)}{answer.length > 400 ? "…" : ""}
          </p>
        </div>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" disabled={busy} onClick={onClose}>取消</Button>
          <Button busy={busy} onClick={() => void save()}>{busy ? "正在加入…" : "确认加入"}</Button>
        </div>
      </div>
    </Modal>
  );
}

function VariantDialog({ question, onClose, onConfirm }: { question: string; onClose: () => void; onConfirm: () => void }) {
  return (
    <Modal title="再练一题" onClose={onClose}>
      <div className="space-y-4">
        <p className="text-sm">将基于这道题的题面与上一轮解答，再出 1 道同类型练习题，并作为新消息继续当前对话。</p>
        <p className="max-h-40 overflow-auto whitespace-pre-wrap break-words rounded-row bg-canvas p-3 text-[13px] leading-6 text-muted">
          {question}
        </p>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>取消</Button>
          <Button onClick={onConfirm}>
            <Shuffle size={15} aria-hidden="true" />
            生成新题
          </Button>
        </div>
      </div>
    </Modal>
  );
}

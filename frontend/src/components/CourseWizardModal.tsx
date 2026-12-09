import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Check, Search } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { api } from "../api/client";
import type { Course, Document } from "../api/types";
import { courseErrorMessage, durationOptions, type CourseDuration } from "../utils/courses";
import { clearCourseGeneration, pendingCourseGeneration, saveCourseGeneration } from "../utils/courseGeneration";
import { Badge } from "./Badge";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { Skeleton } from "./Skeleton";
import { useToast } from "./Toast";
import { uiSpring } from "./chat/motion";

const steps = ["选择资料", "学习目标", "学时安排"] as const;
const generationSteps = ["梳理所选资料", "设计课程大纲", "编写课时内容与目标"];

export function CourseWizardModal({
  onClose,
  onCreated,
  subjectId,
}: {
  onClose: () => void;
  onCreated: (course: Course) => void;
  subjectId?: string;
}) {
  const toast = useToast();
  const reduceMotion = useReducedMotion();
  const [pending, setPending] = useState(() => {
    const saved = pendingCourseGeneration();
    return !subjectId || saved?.input.subject_id === subjectId ? saved : null;
  });
  const [step, setStep] = useState(0);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [documentState, setDocumentState] = useState<"loading" | "ready" | "failed">("loading");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<string[]>(pending?.input.document_ids ?? []);
  const [goal, setGoal] = useState(pending?.input.goal ?? "");
  const [hours, setHours] = useState<CourseDuration>((pending?.input.duration_hours as CourseDuration) ?? 8);
  const [phase, setPhase] = useState<"form" | "generating" | "failed">(pending ? "failed" : "form");
  const [error, setError] = useState("");
  const [hint, setHint] = useState(0);
  const abortRef = useRef<AbortController | null>(null);
  const requestIdRef = useRef(pending?.input.request_id ?? crypto.randomUUID());

  const loadDocuments = useCallback(async () => {
    setDocumentState("loading");
    try {
      setDocuments(await api.listDocuments({ subjectId }));
      setDocumentState("ready");
    } catch (cause) {
      toast(cause);
      setDocumentState("failed");
    }
  }, [toast, subjectId]);

  useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);

  useEffect(() => () => abortRef.current?.abort(), []);

  useEffect(() => {
    if (phase !== "generating") return;
    setHint(0);
    const timer = setInterval(() => setHint((value) => Math.min(value + 1, generationSteps.length - 1)), 6000);
    return () => clearInterval(timer);
  }, [phase]);

  const filtered = useMemo(() => {
    const keyword = query.trim().toLocaleLowerCase();
    if (!keyword) return documents;
    return documents.filter((document) => [document.title, document.subject_name ?? "", ...(document.tags ?? [])]
      .some((value) => value.toLocaleLowerCase().includes(keyword)));
  }, [documents, query]);

  const usable = (document: Document) => document.status === "ready" && document.chunk_count > 0;
  const selectable = filtered.filter(usable);
  const allSelectableSelected = selectable.length > 0 && selectable.every((document) => selected.includes(document.id));

  function toggleDocument(id: string) {
    setSelected((old) => (old.includes(id) ? old.filter((item) => item !== id) : [...old, id]));
  }

  function toggleAllFiltered() {
    setSelected((old) => (allSelectableSelected
      ? old.filter((id) => !selectable.some((document) => document.id === id))
      : [...new Set([...old, ...selectable.map((document) => document.id)])]));
  }

  async function startGenerate() {
    if (abortRef.current || (!pending && !selected.length && !goal.trim())) return;
    setPhase("generating");
    setError("");
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const subjects = [...new Set(documents.filter((document) => selected.includes(document.id)).map((document) => document.subject_id))];
      const input = pending?.input ?? {
        request_id: requestIdRef.current,
        document_ids: selected,
        subject_id: subjectId || (subjects.length === 1 ? subjects[0] ?? undefined : undefined),
        ...(goal.trim() ? { goal: goal.trim() } : {}),
        duration_hours: hours,
      };
      if (!pending) setPending(saveCourseGeneration(input));
      const course = await api.generateCourse(input, controller.signal);
      if (controller.signal.aborted) return;
      clearCourseGeneration(input.request_id);
      onCreated(course);
    } catch (cause) {
      if (controller.signal.aborted) return;
      setError(courseErrorMessage(cause, "课程生成失败，请稍后重试。"));
      setPhase("failed");
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
    }
  }

  function cancel() {
    const controller = abortRef.current;
    abortRef.current = null;
    controller?.abort();
    toast("已停止等待，课程可能仍在后台生成，可稍后在列表查看。");
    onClose();
  }

  return (
    <Modal title="生成课程" onClose={phase === "generating" ? cancel : onClose}>
      <motion.div initial={{ opacity: 0, y: reduceMotion ? 0 : 4 }}
        animate={{ opacity: 1, y: 0 }} transition={uiSpring}>
      {phase === "generating" ? (
        <div className="py-1">
          <div role="status" aria-live="polite">
            <p className="text-base font-medium text-text">正在生成课程…</p>
            <p className="mt-1 text-[13px] leading-5 text-muted">通常需要 1–2 分钟，生成期间请保持页面打开。</p>
            <div role="progressbar" aria-label="课程生成进度" className="progress-indeterminate mt-4 h-1.5 overflow-hidden rounded-control bg-surface">
              <span className="block h-full w-1/3 rounded-control bg-accent" />
            </div>
            <ol className="mt-5 space-y-3 text-sm">
              {generationSteps.map((label, index) => {
                const done = index < hint;
                const active = index === hint;
                return (
                  <li key={label} className="flex items-center gap-3">
                    <span className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-control ${done ? "bg-surface text-positive" : active ? "bg-surface text-accent" : "bg-surface text-muted"}`}>
                      {done
                        ? <Check size={12} aria-hidden="true" />
                        : active
                          ? <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" aria-hidden="true" />
                          : <span className="h-1 w-1 rounded-full bg-current" aria-hidden="true" />}
                    </span>
                    <span className={active ? "text-text" : "text-muted"}>{label}{active ? "…" : ""}</span>
                  </li>
                );
              })}
            </ol>
          </div>
          <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
            <p className="text-[13px] text-muted">生成完成后会自动跳转到课程详情。</p>
            <Button variant="secondary" onClick={cancel}>停止等待</Button>
          </div>
        </div>
      ) : phase === "failed" ? (
        <div role="alert">
          <p className="text-sm font-medium text-negative">生成结果尚未确认</p>
          <p className="mt-1 break-words text-sm text-muted">{error || "请稍后重试。"}</p>
          <p className="mt-2 text-[13px] text-muted">上次请求可能已保存。恢复时沿用原请求，不会重复创建同一课程。</p>
          <div className="mt-5 flex flex-wrap gap-2">
            <Button onClick={() => void startGenerate()}>恢复 / 重试原请求</Button>
            <Button variant="secondary" onClick={() => {
              clearCourseGeneration(requestIdRef.current);
              requestIdRef.current = crypto.randomUUID(); setPending(null); setPhase("form");
            }}>另建新课程（可能重复）</Button>
          </div>
        </div>
      ) : (
        <>
          <ol className="mb-5 flex items-center gap-2" aria-label="生成步骤">
            {steps.map((label, index) => (
              <li key={label} className={`flex min-w-0 items-center gap-2 ${index === step ? "flex-1" : "shrink-0 sm:flex-1"}`} aria-current={index === step ? "step" : undefined}>
                <span className={`num flex h-6 w-6 shrink-0 items-center justify-center rounded-control border text-xs ${index === step ? "border-accent bg-accent text-accent-ink" : index < step ? "border-accent text-accent" : "border-line text-muted"}`}>
                  {index < step ? <Check size={12} aria-hidden="true" /> : index + 1}
                </span>
                <span className={`truncate text-[13px] ${index === step ? "" : "hidden sm:inline"} ${index === step ? "font-medium text-text" : "text-muted"}`}>{label}</span>
                {index < steps.length - 1 && <span className="hidden h-px min-w-2 flex-1 bg-line sm:block" aria-hidden="true" />}
              </li>
            ))}
          </ol>

          {step === 0 && (
            <section aria-labelledby="wizard-material-title">
              <div className="flex flex-wrap items-end justify-between gap-2">
                <div>
                  <h3 id="wizard-material-title" className="text-sm font-medium">选择资料</h3>
                  <p className="mt-1 text-[13px] text-muted">可选已解析的资料，也可直接填写学习主题或目标。</p>
                </div>
                <span className="num text-[13px] text-muted">已选 {selected.length} / {documents.length}</span>
              </div>
              <div className="relative mt-3">
                <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden="true" />
                <input
                  type="search"
                  aria-label="搜索资料"
                  placeholder="搜索资料标题、学科或标签…"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  className="w-full !pl-9"
                />
              </div>
              {documentState === "loading" ? (
                <div className="mt-3 rounded-row border border-line p-3">
                  <Skeleton rows={3} rowClassName="h-10" label="正在加载资料" />
                </div>
              ) : documentState === "failed" ? (
                <div role="alert" className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-row border border-line p-4">
                  <p className="text-sm text-muted">资料加载失败，请重试后选择资料。</p>
                  <Button variant="secondary" onClick={() => void loadDocuments()}>重试</Button>
                </div>
              ) : (
                <>
                  <div className="mt-3 flex items-center justify-between gap-3 text-[13px]">
                    <button type="button" onClick={toggleAllFiltered} className="flex min-h-11 items-center text-accent disabled:opacity-50 md:min-h-0" disabled={!selectable.length}>
                      {allSelectableSelected ? "取消全选" : "全选"}
                    </button>
                    <button type="button" onClick={() => setSelected([])} className="flex min-h-11 items-center text-muted disabled:opacity-50 md:min-h-0" disabled={!selected.length}>
                      清空
                    </button>
                  </div>
                  <div role="group" aria-label="选择资料" className="mt-2 max-h-72 overflow-y-auto rounded-row border border-line">
                    {filtered.map((document) => (
                      <label key={document.id} className={`flex items-center gap-3 border-b border-rule px-3 py-2.5 text-sm last:border-b-0 ${usable(document) ? "cursor-pointer" : "cursor-default opacity-60"} ${selected.includes(document.id) ? "bg-surface" : ""}`}>
                        <input type="checkbox" disabled={!usable(document)} checked={selected.includes(document.id)} onChange={() => toggleDocument(document.id)} className="shrink-0" />
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-text" title={document.title}>{document.title}</span>
                          <span className="mt-0.5 block truncate text-[13px] text-muted">
                            {document.subject_name ? `${document.subject_name} · ` : ""}{document.source_type}
                            {document.chunk_count > 0 ? ` · ${document.chunk_count} 片段` : ""}
                          </span>
                        </span>
                        {document.status === "processing" && <Badge tone="warning">解析中</Badge>}
                        {document.status === "failed" && <Badge tone="negative">不可用</Badge>}
                        {document.status === "ready" && !document.chunk_count && <Badge tone="warning">无正文</Badge>}
                      </label>
                    ))}
                    {!filtered.length && (
                      <p className="px-3 py-8 text-center text-sm text-muted">
                        {documents.length ? "没有匹配的资料" : "还没有资料，可以直接进入下一步填写学习目标。"}
                      </p>
                    )}
                  </div>
                </>
              )}
            </section>
          )}

          {step === 1 && (
            <section aria-labelledby="wizard-goal-title">
              <h3 id="wizard-goal-title" className="text-sm font-medium">学习主题或目标 <span className="font-normal text-muted">{selected.length ? "（可选）" : "（必填）"}</span></h3>
              <p className="mt-1 text-[13px] leading-5 text-muted">越具体，课时安排越贴合你。可以写想弄懂什么、打算怎么用。</p>
              <textarea
                id="wizard-goal"
                aria-labelledby="wizard-goal-title"
                rows={5}
                maxLength={300}
                value={goal}
                aria-required={!selected.length}
                onChange={(event) => setGoal(event.target.value)}
                placeholder="例如：两周内弄懂特征值与对角化，能独立做完课后题。"
                className="mt-3 w-full"
              />
              <div className="mt-1 flex justify-between gap-3 text-[13px] text-muted">
                <span>{selected.length ? "留空时按所选资料安排。" : "填写主题或目标即可生成课程。"}</span>
                <span className="num">{goal.length}/300</span>
              </div>
            </section>
          )}

          {step === 2 && (
            <section aria-labelledby="wizard-duration-title">
              <h3 id="wizard-duration-title" className="text-sm font-medium">期望学时</h3>
              <p className="mt-1 text-[13px] leading-5 text-muted">用于估算课时深度，实际课时数由资料内容决定。</p>
              <fieldset className="mt-3">
                <legend className="sr-only">选择学时</legend>
                <div className="grid gap-3 sm:grid-cols-3">
                  {durationOptions.map((option) => {
                    const active = hours === option.hours;
                    return (
                      <label key={option.hours} className={`flex cursor-pointer flex-col gap-1 rounded-row border p-4 transition-colors duration-150 ${active ? "border-accent bg-surface" : "border-line hover:border-control"}`}>
                        <span className="flex items-center justify-between gap-2">
                          <span className="num text-lg font-medium text-text">{option.label}</span>
                          <input
                            type="radio"
                            name="course-duration"
                            value={option.hours}
                            checked={active}
                            onChange={() => setHours(option.hours)}
                            className="shrink-0"
                          />
                        </span>
                        <span className="text-[13px] leading-5 text-muted">{option.hint}</span>
                      </label>
                    );
                  })}
                </div>
              </fieldset>
              <dl className="mt-5 space-y-2 rounded-row bg-surface p-4 text-sm">
                <div className="flex flex-wrap justify-between gap-2">
                  <dt className="text-muted">资料来源</dt>
                  <dd className="num">{selected.length} 份</dd>
                </div>
                <div className="flex justify-between gap-4">
                  <dt className="shrink-0 text-muted">学习目标</dt>
                  <dd className="line-clamp-2 max-w-[70%] break-words text-right">{goal.trim() || "未填写"}</dd>
                </div>
              </dl>
            </section>
          )}

          <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
            {step > 0
              ? <Button variant="secondary" onClick={() => setStep(step - 1)}>上一步</Button>
              : <span className="text-[13px] text-muted">第 1 / 3 步</span>}
            <Button
              onClick={() => { if (step < 2) setStep(step + 1); else void startGenerate(); }}
              disabled={step > 0 && !selected.length && !goal.trim()}
            >
              {step < 2 ? "下一步" : "生成课程"}
            </Button>
          </div>
        </>
      )}
      </motion.div>
    </Modal>
  );
}

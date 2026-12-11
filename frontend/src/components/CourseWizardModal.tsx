import { useCallback, useEffect, useRef, useState } from "react";
import { Check } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { api } from "../api/client";
import type { Course, Document } from "../api/types";
import { courseErrorMessage, type CourseDuration } from "../utils/courses";
import { clearCourseGeneration, pendingCourseGeneration, saveCourseGeneration } from "../utils/courseGeneration";
import {
  composeGoal, generationEta, stepKeys, stepLabels, studyIntents, topicProblem, type CourseSource,
} from "../utils/courseWizard";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { useToast } from "./Toast";
import { uiSpring } from "./chat/motion";
import { SourceToggle, WizardProgress } from "./course/CourseWizardChrome";
import { CourseWizardDuration } from "./course/CourseWizardDuration";
import { CourseWizardGoal } from "./course/CourseWizardGoal";
import { CourseWizardMaterials } from "./course/CourseWizardMaterials";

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
  const [source, setSource] = useState<CourseSource>(pending && !pending.input.document_ids.length ? "topic" : "materials");
  const [step, setStep] = useState(0);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [documentState, setDocumentState] = useState<"loading" | "ready" | "failed">("loading");
  const [selected, setSelected] = useState<string[]>(pending?.input.document_ids ?? []);
  const [topic, setTopic] = useState("");
  const [intentId, setIntentId] = useState<string | null>(null);
  const [detail, setDetail] = useState("");
  const [showErrors, setShowErrors] = useState(false);
  const [hours, setHours] = useState<CourseDuration>((pending?.input.duration_hours as CourseDuration) ?? 8);
  const [phase, setPhase] = useState<"form" | "generating" | "failed">(pending ? "failed" : "form");
  const [error, setError] = useState("");
  const [hint, setHint] = useState(0);
  const abortRef = useRef<AbortController | null>(null);
  const hoursTouched = useRef(false);
  const sourceTouched = useRef(Boolean(pending));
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

  // 资料库为空时不停在什么都做不了的空步骤，直接分流到“只写主题”。
  const libraryEmpty = documentState === "ready" && documents.length === 0;
  useEffect(() => {
    if (libraryEmpty && !sourceTouched.current) {
      setSource("topic");
      setStep(0);
    }
  }, [libraryEmpty]);

  useEffect(() => {
    if (phase !== "generating") return;
    setHint(0);
    const timer = setInterval(() => setHint((value) => Math.min(value + 1, generationSteps.length - 1)), 6000);
    return () => clearInterval(timer);
  }, [phase]);

  const keys = stepKeys(source);
  const key = keys[step] ?? keys[0]!;
  const documentIds = source === "materials" ? selected : [];
  const goal = composeGoal(source, topic, intentId, detail);
  const topicError = source === "topic" ? topicProblem(topic) : "";
  const needMaterials = key === "materials" && (documentState !== "ready" || !selected.length);
  const libraryHref = subjectId ? `/subjects/${encodeURIComponent(subjectId)}` : "/library";
  const eta = generationEta(pending?.input.document_ids.length ?? documentIds.length);

  function changeSource(next: CourseSource) {
    sourceTouched.current = true;
    setSource(next);
    setStep(0);
    setShowErrors(false);
  }

  function chooseIntent(id: string | null) {
    setIntentId(id);
    const intent = studyIntents.find((item) => item.id === id);
    if (intent && !hoursTouched.current) setHours(intent.hours);
  }

  function goNext() {
    if (needMaterials) return;
    if (key === "goal" && topicError) { setShowErrors(true); return; }
    setShowErrors(false);
    if (step < keys.length - 1) setStep(step + 1);
    else void startGenerate();
  }

  async function startGenerate() {
    if (abortRef.current || (!pending && !documentIds.length && !goal)) return;
    setPhase("generating");
    setError("");
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const subjects = [...new Set(documents.filter((document) => documentIds.includes(document.id)).map((document) => document.subject_id))];
      const input = pending?.input ?? {
        request_id: requestIdRef.current,
        document_ids: documentIds,
        subject_id: subjectId || (subjects.length === 1 ? subjects[0] ?? undefined : undefined),
        ...(goal ? { goal } : {}),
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

  const materialTitles = documents.filter((document) => selected.includes(document.id)).map((document) => document.title);

  return (
    <Modal title="生成课程" onClose={phase === "generating" ? cancel : onClose}>
      <motion.div initial={{ opacity: 0, y: reduceMotion ? 0 : 4 }} animate={{ opacity: 1, y: 0 }} transition={uiSpring}>
      {phase === "generating" ? (
        <div className="py-1">
          <div role="status" aria-live="polite">
            <p className="text-base font-medium text-text">正在生成课程…</p>
            <p className="mt-1 text-[13px] leading-5 text-muted">通常需要 {eta}，生成期间请保持页面打开。</p>
            <div role="progressbar" aria-label="课程生成进度" className="progress-indeterminate mt-4 h-1 overflow-hidden rounded-full bg-surface">
              <span className="block h-full w-1/3 rounded-full bg-accent" />
            </div>
            <ol className="mt-5 space-y-2.5 text-sm">
              {generationSteps.map((label, index) => {
                const done = index < hint;
                const active = index === hint;
                return (
                  <li key={label} className="flex items-center gap-3">
                    <span className={`flex h-4 w-4 shrink-0 items-center justify-center ${done ? "text-positive" : active ? "text-accent" : "text-muted"}`}>
                      {done
                        ? <Check size={14} aria-hidden="true" />
                        : <span className={`rounded-full bg-current ${active ? "h-1.5 w-1.5 animate-pulse" : "h-1 w-1"}`} aria-hidden="true" />}
                    </span>
                    <span className={active ? "text-text" : "text-muted"}>{label}{active ? "…" : ""}</span>
                  </li>
                );
              })}
            </ol>
          </div>
          <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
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
          <WizardProgress labels={keys.map((item) => stepLabels[item])} step={step} />
          {step === 0 && !libraryEmpty && <SourceToggle value={source} onChange={changeSource} />}

          {key === "materials" && (
            <CourseWizardMaterials
              documents={documents}
              state={documentState}
              selected={selected}
              onChange={setSelected}
              onRetry={() => void loadDocuments()}
              onUseTopic={() => changeSource("topic")}
            />
          )}
          {key === "goal" && (
            <CourseWizardGoal
              source={source}
              topic={topic}
              intentId={intentId}
              detail={detail}
              topicError={showErrors ? topicError : ""}
              materialTitles={materialTitles}
              libraryHref={libraryHref}
              noDocuments={libraryEmpty}
              onTopic={setTopic}
              onIntent={chooseIntent}
              onDetail={setDetail}
              onSubmit={goNext}
            />
          )}
          {key === "duration" && (
            <CourseWizardDuration
              hours={hours}
              intentId={intentId}
              materialCount={documentIds.length}
              goal={goal}
              onHours={(value) => { hoursTouched.current = true; setHours(value); }}
              onEditGoal={() => setStep(keys.indexOf("goal"))}
            />
          )}

          <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
            <p className="min-w-0 flex-1 text-[13px] text-muted" aria-live="polite">
              {key === "materials" && documentState === "ready" && !selected.length ? "勾选至少 1 份资料，或切换到「只写主题」。" : ""}
            </p>
            <div className="flex gap-2">
              {step > 0 && <Button variant="secondary" onClick={() => setStep(step - 1)}>上一步</Button>}
              <Button onClick={goNext} disabled={needMaterials}>{step < keys.length - 1 ? "下一步" : "生成课程"}</Button>
            </div>
          </div>
        </>
      )}
      </motion.div>
    </Modal>
  );
}

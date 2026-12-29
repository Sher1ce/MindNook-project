import { useCallback, useEffect, useRef, useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import { api, ApiError } from "../api/client";
import type { Course, Document } from "../api/types";
import { courseErrorMessage } from "../utils/courses";
import { clearCourseGeneration, pendingCourseGeneration, saveCourseGeneration } from "../utils/courseGeneration";
import {
  composeGoal, stepKeys, stepLabels, topicProblem, type CourseSource,
} from "../utils/courseWizard";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { useToast } from "./Toast";
import { uiSpring } from "./chat/motion";
import { SourceToggle, WizardProgress } from "./course/CourseWizardChrome";
import { CourseSpecFields, courseSpecPayload, courseSpecValues } from "./course/CourseSpecFields";
import { CourseWizardGoal } from "./course/CourseWizardGoal";
import { CourseWizardMaterials } from "./course/CourseWizardMaterials";

export function CourseWizardModal({
  onClose,
  onCreated,
  subjectId,
  onUseOutline,
}: {
  onClose: () => void;
  onCreated: (course: Course) => void;
  subjectId?: string;
  onUseOutline?: () => void;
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
  const [detail, setDetail] = useState("");
  const [spec, setSpec] = useState(() => courseSpecValues(pending?.input.course_spec));
  const [showErrors, setShowErrors] = useState(false);
  const [phase, setPhase] = useState<"form" | "generating" | "failed">(pending ? "failed" : "form");
  const [error, setError] = useState("");
  const abortRef = useRef<AbortController | null>(null);
  const [uploading, setUploading] = useState(false);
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

  const libraryEmpty = documentState === "ready" && documents.length === 0;
  const keys = stepKeys(source);
  const key = keys[step] ?? keys[0]!;
  const documentIds = source === "materials" ? selected : [];
  const goal = composeGoal(source, topic, detail);
  const topicError = source === "topic" ? topicProblem(topic) : "";
  const needMaterials = key === "materials" && (uploading || documentState !== "ready" || !selected.length);
  const libraryHref = subjectId ? `/subjects/${encodeURIComponent(subjectId)}` : "/library";
  const specForm = useRef<HTMLFormElement>(null);

  function changeSource(next: CourseSource) {
    setSource(next);
    setStep(0);
    setShowErrors(false);
  }

  function goNext() {
    if (needMaterials) return;
    if (key === "goal" && topicError) { setShowErrors(true); return; }
    setShowErrors(false);
    if (step < keys.length - 1) setStep(step + 1);
  }

  async function startGenerate(mode: "custom" | "defaults" = "custom") {
    if (abortRef.current) return;
    if (!pending && topicError) { setShowErrors(true); return; }
    if (!pending && !documentIds.length && !goal) return;
    setPhase("generating");
    setError("");
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const requestId = pending?.input.request_id ?? requestIdRef.current;
      const subjects = [...new Set(documents.filter((document) => documentIds.includes(document.id)).map((document) => document.subject_id))];
      const input = pending?.input ?? {
        engine_version: 4 as const,
        request_id: requestId,
        document_ids: documentIds,
        subject_id: subjectId || (subjects.length === 1 ? subjects[0] ?? undefined : undefined),
        ...(source === "topic" ? { title: topic.trim() } : {}),
        ...(goal ? { goal } : {}),
        ...(mode === "custom" ? { course_spec: courseSpecPayload(spec) } : {}),
      };
      if (!pending) setPending(saveCourseGeneration(input));
      const recovered = pending ? await api.courseGeneration(requestId, controller.signal).catch(cause => {
        if (!(cause instanceof ApiError) || cause.status !== 404) throw cause;
        return null;
      }) : null;
      const course = recovered ?? await api.generateCourse(input, controller.signal);
      if (controller.signal.aborted) return;
      clearCourseGeneration(requestId);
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
      <motion.div initial={reduceMotion ? false : { opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={uiSpring}>
      {phase === "generating" ? (
        <div className="py-1">
          <div role="status" aria-live="polite">
            <p className="text-base font-medium text-text">正在准备课程大纲…</p>
            <p className="mt-1 text-[13px] leading-5 text-muted">大纲就绪后会打开课程目录，各节讲义将在后台生成。</p>
            <div role="progressbar" aria-label="课程生成进度" className="progress-indeterminate mt-4 h-1 overflow-hidden rounded-full bg-surface">
              <span className="block h-full w-1/3 rounded-full bg-accent" />
            </div>
          </div>
          <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
            <Button variant="secondary" onClick={cancel}>停止等待</Button>
          </div>
        </div>
      ) : phase === "failed" ? (
        <div role="alert" className="rounded-row border border-line bg-surface p-4">
          <p className="text-sm font-medium text-negative">生成结果尚未确认</p>
          <p className="mt-1 break-words text-sm text-muted">{error || "请稍后重试。"}</p>
          <p className="mt-2 text-[13px] text-muted">上次请求可能已保存。恢复时沿用原请求，不会重复创建同一课程。</p>
          <div className="mt-4 flex flex-wrap gap-2">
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
          {step === 0 && <SourceToggle disabled={uploading} value={source} onChange={changeSource} />}

          <motion.div
            key={key}
            initial={reduceMotion ? false : { opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={uiSpring}
          >
            {key === "materials" && (
              <CourseWizardMaterials
                subjectId={subjectId}
                uploading={uploading}
                onUploading={setUploading}
                onImported={(doc, use) => {
                  setDocuments(old => [doc, ...old.filter(item => item.id !== doc.id)]);
                  setSelected(old => use ? [...new Set([...old, doc.id])] : old.filter(id => id !== doc.id));
                }}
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
                detail={detail}
                topicError={showErrors ? topicError : ""}
                materialTitles={materialTitles}
                libraryHref={libraryHref}
                noDocuments={libraryEmpty}
                onTopic={setTopic}
                onDetail={setDetail}
                onSubmit={goNext}
              />
            )}
            {key === "spec" && (
              <form ref={specForm} onSubmit={event => { event.preventDefault(); void startGenerate(); }}>
                <CourseSpecFields value={spec} onChange={setSpec} />
              </form>
            )}
          </motion.div>

          <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
            <p className="min-w-0 flex-1 text-[13px] text-muted" aria-live="polite">
              {step === 0 && onUseOutline
                ? <button type="button" disabled={uploading} onClick={onUseOutline} className="min-h-11 text-left text-accent hover:underline">按教材目录或真题建课</button>
                : key === "materials" && documentState === "ready" && !selected.length
                  ? "勾选至少 1 份资料，或切换到「只写主题」。"
                  : null}
            </p>
            <div className="flex flex-wrap gap-2">
              {step > 0 && <Button variant="secondary" onClick={() => setStep(step - 1)}>上一步</Button>}
              {key === "goal" && <Button variant="secondary" onClick={() => void startGenerate("defaults")}>按默认设置快建</Button>}
              {key === "spec"
                ? <Button onClick={() => specForm.current?.requestSubmit()}>生成课程</Button>
                : <Button onClick={goNext} disabled={needMaterials}>下一步</Button>}
            </div>
          </div>
        </>
      )}
      </motion.div>
    </Modal>
  );
}

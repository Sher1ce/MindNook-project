import { useEffect, useId, useRef, useState } from "react";
import { api } from "../../api/client";
import type { CourseSpec, CourseSpecDraft } from "../../api/types";
import { courseErrorMessage } from "../../utils/courses";
import { Button } from "../Button";
import { CourseSpecFields, courseSpecPayload, courseSpecValues } from "../course/CourseSpecFields";
import { CourseLaunchCard } from "./CourseLaunchCard";

export function CourseSpecConfirmCard({ draftId, disabled }: { draftId: string; disabled?: boolean }) {
  const heading = useId();
  const [draft, setDraft] = useState<CourseSpecDraft | null>(null);
  const [spec, setSpec] = useState<CourseSpec | null>(null);
  const [editing, setEditing] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [refreshFailed, setRefreshFailed] = useState(false);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const edited = useRef(false);
  const confirming = useRef(false);
  const guard = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    guard.current = controller;
    let timer: number | undefined;
    let inFlight = false;
    let creating = false;

    async function inspect() {
      if (inFlight || controller.signal.aborted) return;
      inFlight = true;
      try {
        const next = await api.courseSpecDraft(draftId, controller.signal);
        if (controller.signal.aborted) return;
        creating = next.status === "creating";
        setRefreshFailed(false);
        setDraft(next);
        if (!edited.current) setSpec(courseSpecValues(next.course_spec));
      } catch (cause) {
        creating = false;
        if (!controller.signal.aborted) {
          setRefreshFailed(true);
          setError(courseErrorMessage(cause, "建课草稿加载失败，请重试。"));
        }
      } finally {
        inFlight = false;
        if (!controller.signal.aborted) {
          setLoading(false);
          if (creating && !document.hidden) timer = window.setTimeout(() => void inspect(), 2000);
        }
      }
    }

    const onVisibility = () => {
      window.clearTimeout(timer);
      if (!document.hidden && creating) void inspect();
    };
    void inspect();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [draftId, reload]);

  async function confirm(mode: "custom" | "defaults") {
    const current = guard.current;
    if (!draft || draft.status !== "pending" || !current || loading || refreshFailed || confirming.current || disabled) return;
    confirming.current = true;
    setBusy(true);
    setError("");
    try {
      const course = await api.confirmCourseSpecDraft(draftId, {
        expected_version: draft.version,
        mode,
        ...(mode === "custom" && spec ? { course_spec: courseSpecPayload(spec) } : {}),
      });
      if (!current.signal.aborted) setDraft({ ...draft, title: course.title, status: "created", course_id: course.id });
    } catch (cause) {
      if (current.signal.aborted) return;
      setError(courseErrorMessage(cause, "建课未完成，请保留当前偏好后重试。"));
      // A dropped response can also hide a committed course. Read the durable draft again.
      setLoading(true);
      setReload(value => value + 1);
    } finally {
      confirming.current = false;
      if (!current.signal.aborted) setBusy(false);
    }
  }

  if (draft?.status === "created" && draft.course_id) {
    return <CourseLaunchCard to={`/courses/${encodeURIComponent(draft.course_id)}`} title={draft.title ?? undefined} />;
  }

  const pending = draft?.status === "pending" && spec;
  const actionsDisabled = disabled || loading || busy || refreshFailed;
  return (
    <section aria-labelledby={heading} className="mt-2 w-full min-w-0 max-w-xl rounded-panel border border-dashed border-control bg-ground p-3 sm:p-4">
      <h3 id={heading} className="break-words text-sm font-semibold text-text">确认建课需求</h3>
      {draft?.title && <p className="mt-1 break-words text-sm text-text">{draft.title}</p>}
      {draft?.goal && draft.goal !== draft.title && <p className="mt-1 break-words text-[13px] text-muted">{draft.goal}</p>}
      {!!draft?.document_ids.length && <p className="num mt-1 text-[13px] text-muted">已选 {draft.document_ids.length} 份资料</p>}
      {(loading || busy || draft?.status === "creating") && (
        <p role="status" className="mt-2 text-[13px] text-muted">{busy || draft?.status === "creating" ? "正在准备课程大纲…" : "正在读取建课草稿…"}</p>
      )}
      {draft?.status === "expired" && <p role="status" className="mt-2 text-[13px] text-muted">草稿已过期，可在对话中重新提出建课需求。</p>}
      {error && <p role="alert" className="mt-2 break-words text-[13px] text-negative">{error}</p>}
      {!loading && !busy && (refreshFailed || draft?.status === "creating") && (
        <Button className="mt-3" variant="secondary" onClick={() => { setError(""); setLoading(true); setReload(value => value + 1); }}>刷新草稿</Button>
      )}
      {pending && (
        <div className="mt-3 space-y-3">
          {!editing && <p className="break-words text-[13px] text-muted">
            {spec.learner_level} · {spec.goal_type} · {spec.teaching_style} · {spec.pace === "adaptive" ? "根据资料规划" : `${spec.target_lessons} 课`} / {spec.duration_hours} 小时
          </p>}
          {editing && (
            <form onSubmit={event => { event.preventDefault(); void confirm("custom"); }}>
              <CourseSpecFields value={spec} disabled={actionsDisabled} onChange={value => { edited.current = true; setSpec(value); }}>
                <Button type="submit" disabled={actionsDisabled}>确认并建课</Button>
              </CourseSpecFields>
            </form>
          )}
          <div className="flex flex-wrap gap-2">
            <Button variant={editing ? "secondary" : "primary"} disabled={actionsDisabled} onClick={() => void confirm("defaults")}>采用建议并建课</Button>
            <Button variant="secondary" aria-expanded={editing} disabled={actionsDisabled} onClick={() => setEditing(!editing)}>{editing ? "收起偏好" : "调整偏好"}</Button>
          </div>
        </div>
      )}
    </section>
  );
}

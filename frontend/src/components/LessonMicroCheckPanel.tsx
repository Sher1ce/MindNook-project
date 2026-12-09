import { useId, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../api/client";
import type { MicroCheckGradeResult } from "../api/client";
import type { CourseLesson } from "../api/types";
import { courseErrorMessage } from "../utils/courses";
import { Button } from "./Button";
import { Card } from "./Card";
import { MarkdownAnswer } from "./MarkdownAnswer";

function microCheckQuestions(markdown: string): string[] {
  const questions = new Set<string>();
  let inChecks = false;
  let fence = "";
  for (const line of markdown.split(/\r?\n/)) {
    const marker = line.match(/^ {0,3}(`{3,}|~{3,})(.*)$/);
    if (fence) {
      if (marker && marker[1].startsWith(fence) && !marker[2].trim()) fence = "";
      continue;
    }
    if (marker) {
      fence = marker[1];
      continue;
    }
    if (/^ {0,3}#{1,6}\s/.test(line)) {
      inChecks = /^ {0,3}##\s+微检查(?:\s+#+)?\s*$/.test(line);
    }
    if (inChecks) {
      const question = line.match(/^ {0,3}(?:[-*]|\d+\.)\s+(.+?)\s*$/)?.[1].trim();
      if (question) questions.add(question);
    }
  }
  return [...questions];
}

type MicroCheckTarget = { courseId: string; lessonId: string; question: string };

function PointChips({ label, points }: { label: string; points: string[] }) {
  if (points.length === 0) return null;
  return (
    <div className="flex flex-wrap items-baseline gap-2">
      <span className="text-muted">{label}</span>
      {[...new Set(points)].map((point) => (
        <span key={point} className="max-w-full break-words rounded-control border border-line bg-surface px-2 py-1">
          {point}
        </span>
      ))}
    </div>
  );
}

function MicroCheckQuestion({ courseId, lessonId, question }: MicroCheckTarget) {
  const inputId = useId();
  const [answer, setAnswer] = useState("");
  const [result, setResult] = useState<MicroCheckGradeResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !answer.trim()) return;
    setBusy(true);
    setError("");
    setResult(null);
    try {
      setResult(await api.gradeLessonMicroCheck(courseId, lessonId, { question, answer: answer.trim() }));
    } catch (cause) {
      setError(courseErrorMessage(cause, "微检查判分失败，请稍后重试。"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="min-w-0 space-y-3 py-4">
      <div id={`${inputId}-question`} className="break-words text-sm text-text">
        <MarkdownAnswer content={question} />
      </div>
      <label htmlFor={inputId} className="sr-only">你的答案</label>
      <textarea
        id={inputId}
        aria-describedby={`${inputId}-question`}
        className="w-full min-w-0 resize-y rounded-control border border-line bg-surface px-3 py-2 text-sm text-text"
        rows={3}
        maxLength={2000}
        value={answer}
        disabled={busy}
        onChange={(event) => {
          setAnswer(event.target.value);
          setResult(null);
          setError("");
        }}
      />
      <Button type="submit" busy={busy} disabled={!answer.trim()} variant="secondary">
        {busy ? "正在判分" : "提交判分"}
      </Button>
      {error && <p role="alert" className="break-words text-sm text-negative">{error}</p>}
      <div aria-live="polite">
        {result && (
          <div className="space-y-2 text-sm text-text">
            <span className={`inline-flex rounded-control bg-surface px-2 py-1 font-medium ${result.passed ? "text-positive" : "text-negative"}`}>
              {result.passed ? "通过" : "待巩固"} · {result.score}/100
            </span>
            <p className="break-words">{result.feedback}</p>
            <PointChips label="已掌握" points={result.key_points_covered} />
            <PointChips label="待复习" points={result.missing_points} />
            {result.evidence_recorded > 0 && (
              <p className="text-muted">已写入掌握度证据（{result.evidence_recorded} 个知识点）</p>
            )}
          </div>
        )}
      </div>
    </form>
  );
}

export function LessonMicroCheckPanel({ courseId, lesson }: { courseId: string; lesson: CourseLesson }) {
  const headingId = useId();
  const questions = microCheckQuestions(lesson.content_md);
  if (!questions.length) return null;
  return (
    <section aria-labelledby={headingId}>
      <Card>
        <h2 id={headingId} className="break-words text-base font-semibold text-text">
          随堂微检查（即时判分 · 同步更新热力图）
        </h2>
        <div className="divide-y divide-line">
          {questions.map((question) => (
            <MicroCheckQuestion
              key={`${lesson.id}:${question}`}
              courseId={courseId}
              lessonId={lesson.id}
              question={question}
            />
          ))}
        </div>
      </Card>
    </section>
  );
}

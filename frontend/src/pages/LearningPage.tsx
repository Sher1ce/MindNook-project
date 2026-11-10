import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import {
  ArrowRight,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronRight,
  CircleHelp,
  GraduationCap,
  Layers,
  Sparkles,
} from "lucide-react";
import { api, ApiError, generateLessonBlocks } from "../api/client";
import type {
  Course,
  CourseLesson,
  LearningAssistant,
  LearningBlockSummary,
  LearningProgress,
  LearningQuestion,
  LearningStart,
  LearningSuggestion,
  LearningSubmitResult,
  LearningTeach,
  LearningDepth,
  LearningStyle,
  Subject,
} from "../api/types";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { EmptyState } from "../components/EmptyState";
import { Modal } from "../components/Modal";
import { AssistantCard } from "../components/learning/AssistantCard";
import { DailyInsightCard, useDailyInsight } from "../components/learning/InsightsCards";
import { LearningQuestionCard } from "../components/learning/LearningQuestionCard";
import { LearningDepthControl, LEARNING_DEPTH_KEY, readLearningDepth } from "../components/learning/LearningDepthControl";
import { LearningLecture, LearningStyleControl, LEARNING_STYLE_KEY, readLearningStyle, checkpointContentKey, normalizeCheckpoints } from "../components/learning/LearningLecture";
import type { CheckpointState } from "../components/learning/LearningCheckpointCard";
import { SummarizerPanel } from "../components/learning/SummarizerPanel";
import { saveContext, teachingApi, text as teachingText } from "../components/teaching/api";
import { useToast } from "../components/Toast";
import { ProgressBar } from "../components/ProgressBar";
import { Skeleton } from "../components/Skeleton";
import { useQuickAsk, useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import {
  newIdempotencyKey,
  normalizeLearningQuestions,
} from "../utils/learning";

interface LearningSessionState {
  subject: Subject;
  course: Course | null;
  lesson: CourseLesson | null;
  blocks: LearningBlockSummary[];
  progress: LearningProgress;
  /** 学习接口不可用时，按课时兼容展示课程讲义。 */
  compatibility: boolean;
}

type EmptyKind = "no-course" | "no-content";
type TeachSource = "api" | "block" | "lesson";

interface CompatibleReady {
  kind: "ready";
  subject: Subject;
  session: LearningSessionState;
  initialBlockId: string;
}

interface CompatibleEmpty {
  kind: "no-course" | "no-content";
  subject: Subject;
  course: Course | null;
}

type CompatibleResult = CompatibleReady | CompatibleEmpty;

function isUnavailable(cause: unknown): boolean {
  return cause instanceof ApiError && [404, 405, 501].includes(cause.status);
}

function errorMessage(cause: unknown, fallback: string): string {
  return cause instanceof Error && cause.message ? cause.message : fallback;
}

function stripLeadingH1(markdown: string): string {
  return markdown.replace(/^\s*#\s+[^\n]*\n+/, "").trimStart();
}

/** teach 生成内容常重复块标题；标题去掉数字与标点后相同则省略，避免一处标题出现三次。 */
function stripDuplicateLectureHeading(markdown: string, blockTitle: string): string {
  const text = markdown.replace(/\r\n/g, "\n").trimStart();
  const lines = text.split("\n");
  const first = /^#{1,3}\s+(.+?)\s*#*\s*$/.exec(lines[0] ?? "");
  const normalize = (value: string) => value
    .replace(/^[\d一二三四五六七八九十]+[.、．:：)）\s]+/, "")
    .replace(/[\s:：、，,。.]+/g, "")
    .toLowerCase();
  if (first && normalize(first[1]) === normalize(blockTitle)) {
    lines.shift();
    while (lines[0]?.trim() === "") lines.shift();
    return lines.join("\n");
  }
  return text;
}

function normalizeStartBlocks(raw: LearningBlockSummary[] | undefined): LearningBlockSummary[] {
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((block) => block && typeof block.id === "string" && typeof block.title === "string")
    .map((block, index) => ({
      id: block.id,
      title: block.title.trim() || `第 ${index + 1} 块`,
      order_index: Number.isFinite(block.order_index) ? block.order_index : index,
      has_teaching: block.has_teaching !== false,
    }))
    .sort((left, right) => left.order_index - right.order_index);
}

function normalizeProgress(progress: LearningProgress | undefined, blocks: number): LearningProgress {
  const total = Math.min(
    Math.max(0, Number.isFinite(progress?.total) ? Number(progress?.total) : blocks),
    blocks,
  );
  const done = Math.min(
    total,
    Math.max(0, Number.isFinite(progress?.done) ? Number(progress?.done) : 0),
  );
  return { done, total: total || blocks };
}

/** 新版 start 接口暂缺时，从既有课程数据组装可读的兼容学习入口。 */
async function loadCompatibleSession(subjectId: string): Promise<CompatibleResult> {
  const [subjects, courses] = await Promise.all([api.listSubjects(), api.courses()]);
  const subject = subjects.find((item) => item.id === subjectId);
  if (!subject) throw new ApiError("学科不存在或已被删除，请返回学科档案。", 404);
  const subjectCourses = courses.filter((course) => course.subject_id === subjectId);
  const candidate = subjectCourses.find(
    (course) => (course.completed_lessons ?? 0) < (course.total_lessons ?? 0),
  ) ?? subjectCourses[0];
  if (!candidate) return { kind: "no-course", subject, course: null };

  const course = await api.course(candidate.id);
  const lessons = (course.lessons ?? [])
    .filter((lesson) => (lesson.content_md ?? "").trim())
    .sort((left, right) => left.order_index - right.order_index);
  if (!lessons.length) return { kind: "no-content", subject, course };

  const progress = course.progress && typeof course.progress === "object" ? course.progress : null;
  const nextLessonId = progress?.next_lesson?.id ?? course.next_lesson_id ?? null;
  const activeLesson = lessons.find((lesson) => lesson.id === nextLessonId)
    ?? lessons.find((lesson) => lesson.status !== "completed")
    ?? lessons[0];
  const blocks = lessons.map((lesson, index) => ({
    id: `lesson:${lesson.id}`,
    title: lesson.title,
    order_index: index,
    has_teaching: true,
  }));
  const done = Math.min(
    lessons.length,
    progress?.completed ?? course.completed_lessons ?? 0,
  );

  return {
    kind: "ready",
    subject,
    initialBlockId: `lesson:${activeLesson.id}`,
    session: {
      subject,
      course,
      lesson: activeLesson,
      blocks,
      progress: { done, total: lessons.length },
      compatibility: true,
    },
  };
}

function Breadcrumb({ subjectId, subjectName }: { subjectId: string; subjectName: string }) {
  return (
    <nav aria-label="面包屑" className="mb-4 flex flex-wrap items-center gap-1.5 text-[13px] text-muted">
      <Link
        to={`/subjects/${encodeURIComponent(subjectId)}`}
        className="inline-flex min-h-11 max-w-full items-center break-words hover:text-text"
      >
        {subjectName || "学科"}
      </Link>
      <ChevronRight size={13} aria-hidden="true" className="shrink-0" />
      <span className="text-text">学习</span>
    </nav>
  );
}

function LearningSummary({
  session,
  visitedIds,
  results,
  elapsedMs,
  onSummarize,
  allCompleted,
  onBack,
  nextBlock,
  onNext,
}: {
  session: LearningSessionState;
  visitedIds: string[];
  results: LearningSubmitResult[];
  elapsedMs: number;
  onSummarize: () => void;
  allCompleted: boolean;
  onBack: () => void;
  nextBlock: LearningBlockSummary | null;
  onNext: () => void;
}) {
  const answers = results;
  const correct = answers.filter((item) => item.correct === true).length;
  const wrong = answers.filter((item) => item.correct === false).length;
  const pending = answers.filter((item) => item.correct === null).length;
  const learnedBlocks = session.blocks.filter((block) => visitedIds.includes(block.id));

  return (
    <Card className="min-w-0 animate-fade-up">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="flex items-center gap-2 text-[13px] text-muted">
            <CheckCircle2 size={16} aria-hidden="true" className="text-positive" />
            本次学习小结
          </p>
          <h2 className="mt-2 max-w-[32ch] break-words text-2xl font-normal text-text">
            {session.lesson?.title || "这一段学习完成了"}
          </h2>
          <p className="mt-2 text-[13px] leading-6 text-muted">
            学完 {learnedBlocks.length} 块，提交了 {answers.length} 次作答。
            {answers.length > 0 ? "作答已经写入学科学习档案。" : "还没有提交练习，记录里只会保留已提交的作答。"}
          </p>
        </div>
        <Badge tone={allCompleted ? "positive" : "neutral"}>{allCompleted ? "全部块完成" : "本次结束"}</Badge>
      </div>

      <dl className="mt-6 grid grid-cols-2 gap-2 sm:grid-cols-4 sm:gap-3">
        {[
          { label: "学了几块", value: learnedBlocks.length, tone: "text-text" },
          { label: "答对", value: correct, tone: "text-positive" },
          { label: "答错", value: wrong, tone: "text-negative" },
          { label: "用时", value: `${Math.floor(elapsedMs / 60000)}分${Math.floor(elapsedMs / 1000) % 60}秒`, tone: "text-text" },
        ].map((item) => (
          <div key={item.label} className="min-w-0 rounded-row bg-surface px-3 py-4 text-center">
            <dt className="text-[12px] text-muted">{item.label}</dt>
            <dd className={`num mt-1 text-2xl ${item.value ? item.tone : "text-text"}`}>
              {item.value}
            </dd>
          </div>
        ))}
      </dl>
      {pending > 0 && <p className="mt-3 text-[13px] text-muted">另有 {pending} 次作答待批改。</p>}

      <section aria-labelledby="learned-blocks-title" className="mt-6">
        <h3 id="learned-blocks-title" className="text-sm font-medium text-text">学完的块</h3>
        {learnedBlocks.length ? (
          <ol className="mt-2 space-y-2">
            {learnedBlocks.map((block) => (
              <li key={block.id} className="flex min-w-0 items-start gap-2.5 text-sm">
                <Check
                  size={15}
                  aria-hidden="true"
                  className="mt-1 shrink-0 text-positive"
                />
                <span className="min-w-0 break-words leading-6">{block.title}</span>
              </li>
            ))}
          </ol>
        ) : (
          <p className="mt-2 text-[13px] text-muted">这次还没有留下讲义块记录。</p>
        )}
      </section>

      <div className="mt-6 flex flex-wrap gap-2">
        <Button className="min-h-11" onClick={onSummarize}>让归纳师整理本次</Button>
        <Link
          to={`/subjects/${encodeURIComponent(session.subject.id)}?tab=records`}
          className="button-secondary inline-flex min-h-11 items-center justify-center rounded-control px-4 text-sm font-medium text-text"
        >
          去记录页看学情
        </Link>
        <Button className="min-h-11" variant="ghost" onClick={onBack}>回到讲义</Button>
        {nextBlock && <Button className="min-h-11" variant="secondary" onClick={onNext}>继续下一块</Button>}
      </div>
      <p className="mt-6 rounded-row bg-surface px-4 py-3 text-sm text-muted">明天学情师会给建议</p>
      <p className="num mt-4 text-[12px] text-muted">
        课时进度：服务器记录 {session.progress.done} / {session.progress.total} 课时
      </p>
    </Card>
  );
}

export function LearningPage() {
  const navigate = useNavigate();
  const [creatingTeaching, setCreatingTeaching] = useState(false);
  const [teachingError, setTeachingError] = useState("");
  const teachingLock = useRef(false);
  const { subjectId = "" } = useParams<{ subjectId: string }>();
  const { state } = useLocation();
  const suggested = state?.learningSuggestion as LearningSuggestion | undefined;
  const target = suggested?.subject_id === subjectId ? suggested : undefined;
  const courseId = target?.course_id;
  const lessonId = target?.lesson_id;
  const blockId = target?.block_id;
  const notify = useToast();
  const { ask } = useQuickAsk();
  const insight = useDailyInsight(subjectId);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [emptyKind, setEmptyKind] = useState<EmptyKind | null>(null);
  const [emptyCourse, setEmptyCourse] = useState<Course | null>(null);
  const [subjectName, setSubjectName] = useState("");
  const [session, setSession] = useState<LearningSessionState | null>(null);
  const [assistant, setAssistant] = useState<LearningAssistant | null>(null);
  const [activeBlockId, setActiveBlockId] = useState("");
  const [teach, setTeach] = useState<LearningTeach | null>(null);
  const [depth, setDepth] = useState<LearningDepth>(readLearningDepth);
  const [style, setStyle] = useState<LearningStyle>(readLearningStyle);
  const [teachLoading, setTeachLoading] = useState(false);
  const [teachError, setTeachError] = useState("");
  const [teachUnavailable, setTeachUnavailable] = useState(false);
  const [teachSource, setTeachSource] = useState<TeachSource>("api");
  const [teachNonce, setTeachNonce] = useState(0);
  const [results, setResults] = useState<Record<string, LearningSubmitResult>>({});
  const [attempts, setAttempts] = useState<{ blockId: string; result: LearningSubmitResult }[]>([]);
  const [completedIds, setCompletedIds] = useState<string[]>([]);
  const [lectureRead, setLectureRead] = useState(false);
  const lectureEnd = useRef<HTMLDivElement>(null);
  const [confirmDepth, setConfirmDepth] = useState<LearningDepth | null>(null);
  const [summarizingBlock, setSummarizingBlock] = useState(false);
  const blockSummaryLock = useRef(false);
  const blockSince = useRef(new Date().toISOString());
  const submitLock = useRef(false);
  const [elapsedMs, setElapsedMs] = useState(0);
  // 换讲法可能改变 ID 与顺序，按块及题目内容保留作答。
  const [checkpointStates, setCheckpointStates] = useState<Record<string, Record<string, CheckpointState>>>({});
  const [questionErrors, setQuestionErrors] = useState<Record<string, string>>({});
  const [submittingQuestion, setSubmittingQuestion] = useState<string | null>(null);
  const [visitedIds, setVisitedIds] = useState<string[]>([]);
  const [serverNext, setServerNext] = useState<Record<string, string>>({});
  const [finished, setFinished] = useState(false);
  const [summarizerOpen, setSummarizerOpen] = useState(false);
  const [sessionSince, setSessionSince] = useState(() => new Date().toISOString());
  const lectureRecords = useRef(new Map<string, Promise<unknown>>());
  const [reloadKey, setReloadKey] = useState(0);
  const [generating, setGenerating] = useState(false);
  const loadGeneration = useRef(0);
  const teachGeneration = useRef(0);
  const idempotencyKeys = useRef<Record<string, string>>({});

  const loadAssistant = useCallback(async () => {
    try {
      setAssistant(await api.learningAssistant(subjectId));
    } catch {
      // 人设卡片不是学习主流程的阻塞项；保留空态与编辑入口。
    }
  }, [subjectId]);

  useEffect(() => {
    const current = ++loadGeneration.current;
    let live = true;
    setLoading(true);
    setError("");
    setEmptyKind(null);
    setEmptyCourse(null);
    setSubjectName("");
    setSession(null);
    setAssistant(null);
    setActiveBlockId("");
    setTeach(null);
    setTeachError("");
    setTeachUnavailable(false);
    setResults({});
    setAttempts([]);
    setCompletedIds([]);
    setLectureRead(false);
    setConfirmDepth(null);
    setElapsedMs(0);
    setCheckpointStates({});
    setQuestionErrors({});
    setVisitedIds([]);
    setServerNext({});
    setFinished(false);
    setSummarizerOpen(false);
    setSessionSince(new Date().toISOString());
    lectureRecords.current.clear();

    async function load() {
      try {
        const data: LearningStart = await api.learningStart(subjectId, courseId, lessonId);
        if (!live || current !== loadGeneration.current) return;
        const name = data.subject?.name ?? "";
        setSubjectName(name);
        if (data.assistant) setAssistant(data.assistant);
        else void loadAssistant();
        const blocks = normalizeStartBlocks(data.blocks);
        if (!data.course) {
          setEmptyKind("no-course");
          return;
        }
        if (!blocks.length) {
          setEmptyKind("no-content");
          setEmptyCourse(data.course);
          return;
        }
        const progress = normalizeProgress(data.progress, blocks.length);
        const next: LearningSessionState = {
          subject: data.subject,
          course: data.course,
          lesson: data.lesson,
          blocks,
          progress,
          compatibility: false,
        };
        setSession(next);
        setActiveBlockId(blocks.find((block) => block.id === blockId)?.id ?? blocks[0].id);
      } catch (cause) {
        if (!live || current !== loadGeneration.current) return;
        if (!isUnavailable(cause)) {
          setError(errorMessage(cause, "学习页加载失败，请稍后重试。"));
          return;
        }
        try {
          const compatible = await loadCompatibleSession(subjectId);
          if (!live || current !== loadGeneration.current) return;
          setSubjectName(compatible.subject.name);
          if (!("session" in compatible)) {
            setEmptyKind(compatible.kind);
            setEmptyCourse(compatible.course);
            return;
          }
          setSession(compatible.session);
          setActiveBlockId(compatible.initialBlockId);
          void loadAssistant();
        } catch (fallbackCause) {
          if (live && current === loadGeneration.current) {
            setError(errorMessage(fallbackCause, "学习页加载失败，请稍后重试。"));
          }
        }
      } finally {
        if (live && current === loadGeneration.current) setLoading(false);
      }
    }

    void load();
    return () => {
      live = false;
      loadGeneration.current += 1;
    };
  }, [subjectId, courseId, lessonId, blockId, loadAssistant, reloadKey]);

  const activeIndex = session
    ? session.blocks.findIndex((block) => block.id === activeBlockId)
    : -1;
  const activeBlock = session && activeIndex >= 0 ? session.blocks[activeIndex] : null;
  async function startTeaching() {
    if (!session || !activeBlock || teachingLock.current) return;
    teachingLock.current = true;
    setCreatingTeaching(true);
    setTeachingError("");
    try {
      const result = await teachingApi.create(subjectId, activeBlock.id);
      const id = teachingText(result.session_id ?? result.id);
      if (!id) throw new Error("创建响应缺少会话编号，请稍后重试。");
      saveContext(id, { subjectId, blockId: activeBlock.id, title: activeBlock.title, since: new Date().toISOString() });
      navigate(`/teaching/${encodeURIComponent(id)}`, { state: { teachingSession: result } });
    } catch (cause) {
      setTeachingError(errorMessage(cause, "教学会话创建失败，请重试。"));
    } finally {
      teachingLock.current = false;
      setCreatingTeaching(false);
    }
  }
  const activeLesson = session
    ? (session.compatibility
        ? session.course?.lessons?.find((lesson) => `lesson:${lesson.id}` === activeBlockId)
          ?? session.lesson
        : session.lesson)
    : null;
  const nextBlock = useMemo(() => {
    if (!session || activeIndex < 0) return null;
    const suggested = serverNext[activeBlockId];
    const byServer = suggested
      ? session.blocks.find((block) => block.id === suggested && block.id !== activeBlockId)
      : null;
    return byServer ?? session.blocks[activeIndex + 1] ?? null;
  }, [session, activeIndex, serverNext, activeBlockId]);

  useQuickAskRegister(
    session
      ? {
          page: "lesson",
          subject_id: session.subject.id,
          ...(session.course?.id ? { course_id: session.course.id } : {}),
          ...(activeLesson?.id ? { lesson_id: activeLesson.id } : {}),
          label: `${session.subject.name} · ${activeBlock?.title ?? "学习"}`,
        }
      : { page: "lesson", subject_id: subjectId, label: subjectName || "学习" },
  );

  useEffect(() => {
    if (!activeBlockId) return;
    blockSince.current = new Date().toISOString();
    setVisitedIds((previous) => (
      previous.includes(activeBlockId) ? previous : [...previous, activeBlockId]
    ));
  }, [activeBlockId]);

  useEffect(() => {
    if (!session || !activeBlockId) {
      setTeach(null);
      setTeachLoading(false);
      return;
    }
    const current = ++teachGeneration.current;
    let live = true;
    setTeach(null);
    setLectureRead(false);
    setTeachError("");
    setTeachUnavailable(false);
    setTeachSource("api");

    if (session.compatibility) {
      const lesson = session.course?.lessons?.find(
        (item) => `lesson:${item.id}` === activeBlockId,
      );
      setTeach({
        block_id: activeBlockId,
        lecture_md: stripLeadingH1(lesson?.content_md ?? ""),
        questions: [],
      });
      setTeachSource("lesson");
      setTeachLoading(false);
      return () => {
        live = false;
      };
    }

    setTeachLoading(true);
    async function loadTeach() {
      try {
        const data = await api.learningTeach(activeBlockId, depth, style);
        if (!live || current !== teachGeneration.current) return;
        setTeach({
          block_id: data.block_id || activeBlockId,
          lecture_md: typeof data.lecture_md === "string" ? data.lecture_md : "",
          questions: normalizeLearningQuestions(data.questions),
          depth: data.depth,
          style: data.style,
          checkpoints: normalizeCheckpoints(data.checkpoints),
        });
        setTeachSource("api");
      } catch (cause) {
        if (!live || current !== teachGeneration.current) return;
        if (isUnavailable(cause)) {
          try {
            const block = await api.learningBlock(activeBlockId);
            if (!live || current !== teachGeneration.current) return;
            setTeach({
              block_id: block.id || activeBlockId,
              lecture_md: typeof block.content_md === "string" ? block.content_md : "",
              questions: normalizeLearningQuestions(block.questions),
            });
            setTeachSource("block");
          } catch {
            if (!live || current !== teachGeneration.current) return;
            setTeachUnavailable(true);
            setTeachError("这一块的讲解暂时还没有准备好。可以先进入下一块，稍后再回来。");
          }
        } else {
          setTeachError(errorMessage(cause, "讲义加载失败，请稍后重试。"));
        }
      } finally {
        if (live && current === teachGeneration.current) setTeachLoading(false);
      }
    }

    void loadTeach();
    return () => {
      live = false;
      teachGeneration.current += 1;
    };
  }, [session, activeBlockId, teachNonce, depth, style]);

  useEffect(() => {
    const marker = lectureEnd.current;
    if (!marker || teachLoading || !teach || finished) return;
    const generation = teachGeneration.current;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting && generation === teachGeneration.current) {
        setLectureRead(true);
        observer.disconnect();
      }
    });
    observer.observe(marker);
    return () => observer.disconnect();
  }, [teach, teachLoading, finished]);

  const checkpointGeneration = loadGeneration.current;
  const updateCheckpoint = useCallback((key: string, patch: Partial<CheckpointState>) => {
    setCheckpointStates((previous) => {
      if (checkpointGeneration !== loadGeneration.current) return previous;
      const blockStates = previous[activeBlockId] ?? {};
      return {
        ...previous,
        [activeBlockId]: {
          ...blockStates,
          [key]: { ...blockStates[key], ...patch },
        },
      };
    });
  }, [activeBlockId, checkpointGeneration]);

  function changeStyle(value: LearningStyle) {
    if (value === style) return;
    setTeach(null);
    setTeachLoading(true);
    setStyle(value);
    try {
      localStorage.setItem(LEARNING_STYLE_KEY, value);
    } catch {
      // 存储不可用时，本次切换仍有效。
    }
  }

  function changeDepth(value: LearningDepth) {
    if (value === depth) return;
    // 立即隐藏旧内容；effect 的请求序号保证快速切换时只有最后一次响应生效。
    setTeach(null);
    setTeachLoading(true);
    setDepth(value);
    try {
      localStorage.setItem(LEARNING_DEPTH_KEY, value);
    } catch {
      // 存储不可用不阻止本次切换。
    }
  }

  const questions = teach?.questions ?? [];
  const lectureMarkdown = teach
    ? stripDuplicateLectureHeading(teach.lecture_md, activeBlock?.title ?? "")
    : "";
  const currentAnswerCount = questions.filter(
    (question) => results[`${activeBlockId}:${question.id}`],
  ).length;
  const unansweredCurrent = Math.max(0, questions.length - currentAnswerCount);
  const checkpointsDone = (teach?.checkpoints ?? []).every((checkpoint) => {
    const state = checkpointStates[activeBlockId]?.[checkpointContentKey(checkpoint)];
    return !state?.busy && Boolean(state?.result || state?.skipped);
  });
  const blockComplete = Boolean(teach && teach.block_id === activeBlockId && !teachLoading && !teachError
    && lectureRead && checkpointsDone && unansweredCurrent === 0 && !submittingQuestion);
  const allCompleted = Boolean(session && session.blocks.every((block) => (
    block.id === activeBlockId ? blockComplete : completedIds.includes(block.id)
  )));
  const wrongAttempts = attempts.filter((attempt) => (
    attempt.blockId === activeBlockId && attempt.result.correct === false
  )).length;
  const effectiveDepth = depth === "auto" ? teach?.depth : depth;
  const alternateDepth = effectiveDepth === "deep" ? "concise" : "deep";

  useEffect(() => {
    if (!teach || teach.block_id !== activeBlockId || teachLoading) return;
    setCompletedIds((previous) => blockComplete
      ? previous.includes(activeBlockId) ? previous : [...previous, activeBlockId]
      : previous.filter((id) => id !== activeBlockId));
  }, [activeBlockId, blockComplete, teach, teachLoading]);
  const positionPercent = session?.blocks.length
    ? ((activeIndex + 1) / session.blocks.length) * 100
    : 0;
  const completedPercent = session?.blocks.length
    ? (Math.min(completedIds.length, session.blocks.length) / session.blocks.length) * 100
    : 0;

  function askWithContext(label: string, prompt?: string) {
    ask({
      page: "lesson",
      subject_id: subjectId,
      ...(session?.course?.id ? { course_id: session.course.id } : {}),
      ...(activeLesson?.id ? { lesson_id: activeLesson.id } : {}),
      label,
      ...(prompt ? { prompt } : {}),
    });
  }

  function submitAnswer(
    question: LearningQuestion,
    answer: string,
    usedHint: boolean,
    durationMs: number,
  ) {
    if (!activeBlockId || submitLock.current) return;
    const resultKey = `${activeBlockId}:${question.id}`;
    if (results[resultKey]) return;
    submitLock.current = true;
    const generation = loadGeneration.current;
    const key = idempotencyKeys.current[resultKey] ?? newIdempotencyKey();
    idempotencyKeys.current[resultKey] = key;
    setSubmittingQuestion(resultKey);
    setQuestionErrors((previous) => ({ ...previous, [resultKey]: "" }));
    void api
      .learningSubmit(activeBlockId, {
        answer,
        question_id: question.id,
        used_hint: usedHint,
        duration_ms: Math.max(0, Math.round(durationMs)),
        idempotency_key: key,
      })
      .then((result) => {
        if (generation !== loadGeneration.current) return;
        delete idempotencyKeys.current[resultKey];
        setResults((previous) => ({ ...previous, [resultKey]: result }));
        setAttempts((previous) => [...previous, { blockId: activeBlockId, result }]);
        if (result.next_block_id) {
          setServerNext((previous) => ({ ...previous, [activeBlockId]: result.next_block_id! }));
        }
      })
      .catch((cause) => {
        if (generation !== loadGeneration.current) return;
        setQuestionErrors((previous) => ({
          ...previous,
          [resultKey]: errorMessage(cause, "提交失败，请稍后重试。"),
        }));
      })
      .finally(() => {
        submitLock.current = false;
        setSubmittingQuestion((current) => current === resultKey ? null : current);
      });
  }

  function retryQuestion(question: LearningQuestion) {
    const resultKey = `${activeBlockId}:${question.id}`;
    delete idempotencyKeys.current[resultKey];
    setResults((previous) => {
      if (!(resultKey in previous)) return previous;
      const next = { ...previous };
      delete next[resultKey];
      return next;
    });
    setQuestionErrors((previous) => ({ ...previous, [resultKey]: "" }));
  }

  function scrollToTop() {
    const reduce = typeof window.matchMedia === "function"
      && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
  }

  const prepareSummary = useCallback(async () => {
    // 先写入实际浏览过的讲义事实，仅读讲义也能归纳；同一会话重开不重复记录。
    const records = session?.compatibility ? [] : (session?.blocks ?? [])
      .filter((block) => visitedIds.includes(block.id))
      .map((block) => {
        let record = lectureRecords.current.get(block.id);
        if (!record) {
          record = api.recordLearningLecture(subjectId, block.id, block.title).catch((cause) => {
            lectureRecords.current.delete(block.id);
            throw cause;
          });
          lectureRecords.current.set(block.id, record);
        }
        return record;
      });
    await Promise.all(records);
  }, [session, visitedIds, subjectId]);

  async function summarizeBlock() {
    if (!session || !activeBlock || blockSummaryLock.current) return;
    const since = blockSince.current;
    blockSummaryLock.current = true;
    setSummarizingBlock(true);
    try {
      if (!session.compatibility) {
        let record = lectureRecords.current.get(activeBlockId);
        if (!record) {
          record = api.recordLearningLecture(subjectId, activeBlockId, activeBlock.title).catch((cause) => {
            lectureRecords.current.delete(activeBlockId);
            throw cause;
          });
          lectureRecords.current.set(activeBlockId, record);
        }
        await record;
      }
      await api.learningSummarize(subjectId, since);
      notify("归纳师已整理这块", "success");
    } catch (cause) {
      notify(errorMessage(cause, "整理失败，请稍后重试。"), "error");
    } finally {
      blockSummaryLock.current = false;
      setSummarizingBlock(false);
    }
  }

  function goNext() {
    if (!nextBlock) {
      finish();
      return;
    }
    setFinished(false);
    setActiveBlockId(nextBlock.id);
    scrollToTop();
  }

  function finish() {
    setFinished(true);
    setElapsedMs(Math.max(0, Date.now() - Date.parse(sessionSince)));
    scrollToTop();
  }

  const summary = session && finished ? (
    <LearningSummary
      session={session}
      visitedIds={completedIds}
      results={attempts.map((attempt) => attempt.result)}
      elapsedMs={elapsedMs}
      allCompleted={allCompleted}
      onSummarize={() => setSummarizerOpen(true)}
      onBack={() => setFinished(false)}
      nextBlock={nextBlock}
      onNext={goNext}
    />
  ) : null;

  if (loading) {
    return (
      <div className="min-w-0">
        <Breadcrumb subjectId={subjectId} subjectName={subjectName} />
        <div role="status" aria-label="正在加载学习页" className="animate-fade-up">
          <span className="sr-only">正在加载学习页</span>
          <div aria-hidden="true" className="h-4 w-40 animate-pulse rounded bg-surface" />
          <div aria-hidden="true" className="mt-3 h-8 w-80 max-w-full animate-pulse rounded bg-surface" />
          <div aria-hidden="true" className="mt-6 h-20 animate-pulse rounded-panel bg-surface" />
          <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
            <Skeleton rows={3} rowClassName="h-56" label="正在加载讲义" />
            <Skeleton rows={2} rowClassName="h-36" label="正在加载助教信息" />
          </div>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="min-w-0">
        <Breadcrumb subjectId={subjectId} subjectName={subjectName} />
        <EmptyState
          title="学习页加载失败"
          description={error}
          action={(
            <div className="flex flex-wrap items-center justify-center gap-2">
              <Button className="min-h-11" onClick={() => setReloadKey((value) => value + 1)}>
                重试
              </Button>
              <Link
                to={`/subjects/${encodeURIComponent(subjectId)}`}
                className="button-secondary inline-flex h-9 items-center justify-center rounded-control px-4 text-sm font-medium text-text"
              >
                返回学科
              </Link>
            </div>
          )}
        />
      </div>
    );
  }

  if (!session) {
    return (
      <div className="min-w-0">
        <Breadcrumb subjectId={subjectId} subjectName={subjectName} />
        <h1 className="mt-2 text-2xl font-normal text-text">
          {emptyKind === "no-content" ? "生成讲义，开始这一节" : "开始学习"}
        </h1>
        <p className="mt-1 text-sm text-muted">{subjectName} · 学习</p>
        <EmptyState
          title={emptyKind === "no-content" ? "课程还没有讲义" : "还没有可学习的课程"}
          description={
            emptyKind === "no-content"
              ? "课程已经生成，但还没有可以逐块学习的讲义。可以先去课程页查看，或重新生成课程。"
              : "先去课程页生成课程，再回来开始学习。课程生成后，这里会按「讲义 → 练习 → 反馈」带你往下走。"
          }
          action={(
            <div className="flex flex-wrap items-center justify-center gap-2">
              {emptyKind === "no-content" && emptyCourse && (
                <Button
                  className="min-h-9"
                  busy={generating}
                  onClick={async () => {
                    setGenerating(true);
                    try {
                      const detail = await api.course(emptyCourse.id);
                      const first = detail.lessons?.[0];
                      if (!first) {
                        notify("这门课还没有课时，请先去课程页生成课程", "error");
                        return;
                      }
                      await generateLessonBlocks(emptyCourse.id, first.id);
                      notify("讲义已生成，正在加载", "success");
                      setReloadKey((value) => value + 1);
                    } catch (error) {
                      notify(error instanceof Error ? error.message : "生成讲义失败", "error");
                    } finally {
                      setGenerating(false);
                    }
                  }}
                >
                  {generating ? "生成中…" : "生成讲义"}
                </Button>
              )}
              <Link
                to="/courses"
                className="button-secondary inline-flex h-9 items-center justify-center rounded-control px-4 text-sm font-medium text-text"
              >
                去课程页
              </Link>
              {emptyCourse && (
                <Link
                  to={`/courses/${encodeURIComponent(emptyCourse.id)}`}
                  className="button-secondary inline-flex h-9 items-center justify-center rounded-control px-4 text-sm font-medium text-text"
                >
                  查看当前课程
                </Link>
              )}
              <Link
                to={`/subjects/${encodeURIComponent(subjectId)}`}
                className="button-secondary inline-flex h-9 items-center justify-center rounded-control px-4 text-sm font-medium text-text"
              >
                查看学科
              </Link>
            </div>
          )}
        />
      </div>
    );
  }

  const sourceNotice = teachSource === "lesson"
    ? "学习接口正在接通，当前为兼容模式：先展示课程里的课时讲义。配套练习会在讲解服务就绪后出现。"
    : teachSource === "block"
      ? "讲解生成接口暂未就绪，已加载已生成的讲义内容，配套题目仍可提交判分。"
      : "";

  return (
    <div className="min-w-0">
      <Breadcrumb subjectId={subjectId} subjectName={session.subject.name || subjectName} />

      <header className="mb-5 flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
        <div className="min-w-0">
          <p className="flex min-w-0 items-center gap-2 break-words text-[13px] text-muted">
            <BookOpen size={14} aria-hidden="true" className="shrink-0" />
            {session.course?.title || activeLesson?.title || "逐块学习"}
          </p>
          <h1 className="mt-1.5 max-w-[40ch] break-words text-2xl font-normal text-text">
            {finished ? "学习小结" : activeLesson?.title || activeBlock?.title || "学习"}
          </h1>
        </div>
        <div className="flex flex-wrap gap-2">
        {!finished && <Button className="min-h-11" busy={creatingTeaching} disabled={!activeBlock} onClick={() => void startTeaching()}>
          开始学习<ArrowRight size={16} aria-hidden="true" />
        </Button>}
        <Button
          className="min-h-11 w-full shrink-0 sm:w-auto md:mt-1"
          variant="secondary"
          onClick={() => askWithContext(
            `和助教确定教法 · ${session.subject.name}`,
            "我想先和你确定这门学科的学习方式。请先问我 2–3 个问题，再帮我整理一份简短教法契约：讲解要多详细、答错时先提示还是直接讲解、每块练几题。",
          )}
        >
          <GraduationCap size={16} aria-hidden="true" />
          和助教确定教法
        </Button>
        </div>
      </header>

      {teachingError && <p role="alert" className="mb-5 rounded-row border border-line bg-ground p-4 text-sm text-negative">{teachingError}</p>}

      <DailyInsightCard
        className="mb-5"
        data={insight.data}
        loading={insight.loading}
        error={insight.error}
        onRetry={insight.reload}
      />

      <div className="mb-6 rounded-panel border border-line bg-ground p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="num text-sm font-medium text-text">
            {finished
              ? `本次学习结束 · 学完 ${completedIds.length} / 共 ${session.blocks.length} 块`
              : `第 ${activeIndex + 1} / 共 ${session.blocks.length} 块`}
          </p>
          <p className="num text-[12px] text-muted">
            {session.progress.done > 0
              ? `已完成 ${session.progress.done} / ${session.progress.total} 课时`
              : "从这一块开始"}
          </p>
        </div>
        <ProgressBar
          className="mt-2.5"
          value={finished ? completedPercent : positionPercent}
          label={finished
            ? `本次学习结束，学完 ${completedIds.length} 块，共 ${session.blocks.length} 块`
            : `学习进度：第 ${activeIndex + 1} 块，共 ${session.blocks.length} 块`}
        />
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0 space-y-5">
          {summary}

          {!finished && (
            <>
              <Card className="!p-0 overflow-hidden">
                <div className="border-b border-line px-5 py-4">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-[12px] text-muted">讲义 · 第 {activeIndex + 1} 块</p>
                      <h2 className="mt-1 max-w-[36ch] break-words text-xl font-normal text-text">
                        {activeBlock?.title || "本块讲义"}
                      </h2>
                    </div>
                    {teachSource !== "api" && <Badge tone="warning">兼容讲义</Badge>}
                  </div>
                  <LearningDepthControl value={depth} onChange={changeDepth} />
                  <LearningStyleControl value={style} onChange={changeStyle}
                    disabled={session.compatibility || teachSource !== "api" || !!submittingQuestion || summarizingBlock} />
                  {depth === "auto" && teach?.depth && ["concise", "standard", "deep"].includes(teach.depth) && !teachLoading && (
                    <p className="mt-2 text-sm text-muted">本次自动选择：{teach.depth === "concise" ? "速览" : teach.depth === "deep" ? "深入" : "标准"}</p>
                  )}
                </div>
                <div className="px-5 py-5 sm:px-6" aria-busy={teachLoading}>
                  {teachLoading && <div role="status"><p className="mb-3 text-sm text-muted">正在准备讲解…</p><Skeleton rows={3} rowClassName="h-24" label="正在加载讲义" /></div>}

                  {!teachLoading && teachUnavailable && (
                    <div className="py-8 text-center">
                      <CircleHelp size={26} aria-hidden="true" className="mx-auto text-muted" />
                      <p className="mt-3 text-sm font-medium text-text">讲义正在准备中</p>
                      <p className="mx-auto mt-1 max-w-[42ch] break-words text-[13px] leading-6 text-muted">
                        {teachError}
                      </p>
                      <div className="mt-4 flex flex-wrap justify-center gap-2">
                        <Button
                          className="min-h-11"
                          variant="secondary"
                          onClick={() => setTeachNonce((value) => value + 1)}
                        >
                          重新加载
                        </Button>
                        {nextBlock && (
                          <Button className="min-h-11" onClick={goNext}>
                            先看下一块
                            <ArrowRight size={15} aria-hidden="true" />
                          </Button>
                        )}
                      </div>
                    </div>
                  )}

                  {!teachLoading && !teachUnavailable && teachError && (
                    <div role="alert" className="py-8 text-center">
                      <p className="text-sm font-medium text-text">讲义加载失败</p>
                      <p className="mx-auto mt-1 max-w-[42ch] break-words text-[13px] leading-6 text-muted">
                        {teachError}
                      </p>
                      <Button
                        className="mt-4 min-h-11"
                        variant="secondary"
                        onClick={() => setTeachNonce((value) => value + 1)}
                      >
                        重试
                      </Button>
                    </div>
                  )}

                  {!teachLoading && !teachUnavailable && !teachError && teach && (
                    <>
                      {sourceNotice && (
                        <p className="mb-4 rounded-row bg-surface px-3 py-2.5 text-[12px] leading-5 text-muted">
                          {sourceNotice}
                        </p>
                      )}
                      {lectureMarkdown.trim() ? (
                        <article aria-label="讲义内容" className="min-w-0">
                          <LearningLecture
                            key={`${activeBlockId}:${depth}:${style}:${teachNonce}`}
                            content={teach.checkpoints?.length ? teach.lecture_md : lectureMarkdown}
                            hideLeadingHeading={lectureMarkdown !== teach.lecture_md.replace(/\r\n/g, "\n").trimStart()}
                            checkpoints={teach.checkpoints ?? []}
                            blockId={activeBlockId}
                            checkpointStates={checkpointStates[activeBlockId]}
                            onCheckpointChange={updateCheckpoint}
                          />
                          <div ref={lectureEnd} className="h-1" aria-hidden="true" />
                        </article>
                      ) : (
                        <div className="rounded-row bg-surface px-4 py-8 text-center">
                          <BookOpen size={22} aria-hidden="true" className="mx-auto text-muted" />
                          <p className="mt-2 text-sm font-medium text-text">这一块暂时没有讲义正文</p>
                          <p className="mt-1 text-[13px] text-muted">可以先去下一块，或者稍后再回来。</p>
                        </div>
                      )}
                    </>
                  )}
                </div>
              </Card>

              {!teachLoading && !teachUnavailable && !teachError && teach && (
                <section aria-labelledby="learning-questions-title" className="min-w-0">
                  <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
                    <div className="min-w-0">
                      <h2 id="learning-questions-title" className="text-lg font-normal text-text">
                        配套练习
                      </h2>
                      <p className="mt-0.5 text-[13px] text-muted">
                        {questions.length
                          ? `共 ${questions.length} 题 · 已提交 ${currentAnswerCount} 题`
                          : "本块暂无配套题"}
                      </p>
                    </div>
                    {!!questions.length && (
                      <span className="num text-[12px] text-muted">
                        {currentAnswerCount} / {questions.length}
                      </span>
                    )}
                  </div>
                  {questions.length ? (
                    <div className="space-y-3">
                      {questions.map((question, index) => {
                        const resultKey = `${activeBlockId}:${question.id}`;
                        return (
                          <LearningQuestionCard
                            key={resultKey}
                            question={question}
                            index={index}
                            result={results[resultKey] ?? null}
                            submitting={submittingQuestion === resultKey}
                            error={questionErrors[resultKey] ?? ""}
                            onSubmit={(answer, usedHint, durationMs) => submitAnswer(
                              question,
                              answer,
                              usedHint,
                              durationMs,
                            )}
                            onRetry={() => retryQuestion(question)}
                            onAsk={() => askWithContext(
                              `请助教讲解 · ${session.subject.name} · 第 ${activeIndex + 1} 块`,
                              `请先不要直接给答案，用提问引导我理解这道题：\n\n${question.stem}\n\n先告诉我它在考什么，再给我一个最小提示。`,
                            )}
                          />
                        );
                      })}
                    </div>
                  ) : (
                    <div className="rounded-panel border border-dashed border-line bg-surface px-5 py-8 text-center">
                      <Sparkles size={22} aria-hidden="true" className="mx-auto text-muted" />
                      <p className="mt-2 text-sm font-medium text-text">
                        {session.compatibility ? "配套练习还在准备中" : "这一块没有配套题"}
                      </p>
                      <p className="mx-auto mt-1 max-w-[42ch] text-[13px] leading-6 text-muted">
                        {session.compatibility
                          ? "当前是兼容讲义模式。讲解接口接通后，这里会自动出现讲完即练的题目。"
                          : "可以先读讲义、向助教提问，或进入下一块继续学习。"}
                      </p>
                      <Button
                        className="mt-4 min-h-11"
                        variant="secondary"
                        onClick={() => askWithContext(
                          `请助教补充练习 · ${session.subject.name}`,
                          "请结合本块讲义，给我出一道更简单的确认题，先不要给答案；我回答后请只给错因和提示。",
                        )}
                      >
                        <Sparkles size={15} aria-hidden="true" />
                        请助教出题
                      </Button>
                    </div>
                  )}
                </section>
              )}

              {wrongAttempts >= 2 && !teachLoading && (
                <div role="status" className="flex flex-col gap-3 rounded-panel bg-surface p-4 sm:flex-row sm:items-center sm:justify-between">
                  <p className="text-sm text-text">建议换 deep 档再听一遍</p>
                  <Button
                    variant="secondary"
                    className="min-h-11 shrink-0"
                    disabled={!!submittingQuestion || summarizingBlock}
                    onClick={() => {
                      if (depth === "deep") {
                        setTeach(null);
                        setTeachLoading(true);
                        setTeachNonce((value) => value + 1);
                      } else {
                        changeDepth("deep");
                      }
                      scrollToTop();
                    }}
                  >
                    {effectiveDepth === "deep" ? "再听一遍 deep 讲解" : "切换 deep 档"}
                  </Button>
                </div>
              )}

              {blockComplete ? (
                <Card>
                  <p role="status" className="flex items-center gap-2 text-sm font-medium text-text">
                    <CheckCircle2 size={18} aria-hidden="true" className="shrink-0 text-positive" />
                    本块完成
                  </p>
                  <p className="mt-2 break-words text-[13px] text-muted">
                    {nextBlock ? `下一块 · ${nextBlock.title}` : allCompleted ? "全部块已完成，看看本次学了什么。" : "本节已到最后一块，可以查看本次小结。"}
                  </p>
                  <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:flex-wrap">
                    <Button className="min-h-11" disabled={summarizingBlock} onClick={goNext}>
                      {nextBlock ? "下一块" : "查看小结"}
                      <ArrowRight size={15} aria-hidden="true" />
                    </Button>
                    {teachSource === "api" && (
                      <Button
                        className="min-h-11"
                        variant="secondary"
                        disabled={summarizingBlock}
                        onClick={() => setConfirmDepth(alternateDepth)}
                      >
                        {effectiveDepth === "deep" ? "换浅一点" : "再讲深一点"}
                      </Button>
                    )}
                    <Button className="min-h-11" variant="secondary" busy={summarizingBlock} onClick={() => void summarizeBlock()}>
                      {summarizingBlock ? "归纳师整理中…" : "让归纳师整理这块"}
                    </Button>
                  </div>
                </Card>
              ) : (
                <Card>
                  <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-text">
                        {nextBlock ? "学完这一块，继续往下走" : "这是本节的最后一块"}
                      </p>
                      <p className="mt-1 text-[13px] leading-5 text-muted">
                        {teachLoading ? "讲义准备中…" : questions.length
                          ? unansweredCurrent
                            ? `本块还有 ${unansweredCurrent} 题未提交，随时可以提交后再走。`
                            : "本块题目已全部提交。"
                          : "可以随时结束，查看本次学习小结。"}
                        {nextBlock ? ` 下一块：${nextBlock.title}` : ""}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <Button
                        className="min-h-11"
                        variant="secondary"
                        disabled={!!submittingQuestion}
                        onClick={finish}
                      >
                        完成本节
                      </Button>
                      {nextBlock ? (
                        <Button
                          className="min-h-11"
                          disabled={!!submittingQuestion}
                          onClick={goNext}
                        >
                          下一块
                          <ArrowRight size={15} aria-hidden="true" />
                        </Button>
                      ) : (
                        <Button
                          className="min-h-11"
                          disabled={!!submittingQuestion}
                          onClick={finish}
                        >
                          查看小结
                        </Button>
                      )}
                    </div>
                  </div>
                </Card>
              )}
            </>
          )}
        </div>

        <aside className="min-w-0 space-y-4 xl:sticky xl:top-8">
          <AssistantCard
            subjectId={session.subject.id || subjectId}
            subjectName={session.subject.name || subjectName}
            assistant={assistant}
            onUpdated={setAssistant}
            onAsk={() => askWithContext(
              `问助教 · ${session.subject.name}`,
              "请用这门学科助教的身份，先问我一个关于当前学习目标的问题，再决定接下来怎么讲。",
            )}
          />

          <Card className="min-w-0">
            <div className="flex items-center gap-2">
              <Layers size={16} aria-hidden="true" className="text-muted" />
              <h2 className="text-sm font-semibold text-text">本节路线</h2>
            </div>
            <ol className="mt-3 space-y-1">
              {session.blocks.map((block, index) => {
                const current = block.id === activeBlockId;
                const visited = visitedIds.includes(block.id);
                return (
                  <li
                    key={block.id}
                    aria-current={current ? "step" : undefined}
                    className={`flex min-w-0 items-start gap-2.5 rounded-row px-2 py-2 ${
                      current ? "bg-surface" : ""
                    }`}
                  >
                    <span
                      aria-hidden="true"
                      className={`num mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[11px] ${
                        current
                          ? "border-accent bg-accent text-accent-ink"
                          : visited
                            ? "border-positive text-positive"
                            : "border-control text-muted"
                      }`}
                    >
                      {visited && !current ? <Check size={11} /> : index + 1}
                    </span>
                    <span
                      className={`min-w-0 break-words text-[13px] leading-5 ${
                        current ? "font-medium text-text" : "text-muted"
                      }`}
                    >
                      {block.title}
                    </span>
                  </li>
                );
              })}
            </ol>
            {session.course && (
              <p className="mt-3 border-t border-line pt-3 text-[12px] leading-5 text-muted">
                {session.course.title}
              </p>
            )}
          </Card>
        </aside>
      </div>

      {confirmDepth && (
        <Modal title={confirmDepth === "deep" ? "再讲深一点" : "换浅一点"} compact onClose={() => setConfirmDepth(null)}>
          <p className="text-sm leading-6 text-text">
            将切换到{confirmDepth === "deep" ? "深入" : "速览"}档并重新生成本块讲义和配套题，请重新阅读。确认继续吗？
          </p>
          <div className="mt-5 flex flex-wrap justify-end gap-2">
            <Button className="min-h-11" variant="secondary" onClick={() => setConfirmDepth(null)}>取消</Button>
            <Button className="min-h-11" onClick={() => {
              changeDepth(confirmDepth);
              setConfirmDepth(null);
              scrollToTop();
            }}>确认并重新生成</Button>
          </div>
        </Modal>
      )}

      {summarizerOpen && (
        <SummarizerPanel
          subjectId={session.subject.id || subjectId}
          since={sessionSince}
          preparation={prepareSummary}
          onClose={() => setSummarizerOpen(false)}
        />
      )}
    </div>
  );
}

// Domain: 教 (learning).
import { useCallback, useEffect } from "react";
import type { Dispatch, MutableRefObject, RefObject, SetStateAction } from "react";
import { api } from "../../api/client";
import type { LearningDepth, LearningStyle, LearningTeach } from "../../api/types";
import type { CheckpointState } from "../../components/learning/LearningCheckpointCard";
import { LEARNING_DEPTH_KEY } from "../../components/learning/LearningDepthControl";
import { LEARNING_STYLE_KEY, normalizeCheckpoints } from "../../components/learning/LearningLecture";
import { normalizeVisualizations } from "../../components/visualization/spec";
import { normalizeLearningQuestions } from "../../utils/learning";
import { errorMessage, isUnavailable, stripLeadingH1 } from "./helpers";
import type { LearningSessionState, TeachSource } from "./helpers";

interface LearningTeachOptions {
  session: LearningSessionState | null;
  activeBlockId: string;
  teachNonce: number;
  depth: LearningDepth;
  style: LearningStyle;
  teach: LearningTeach | null;
  teachLoading: boolean;
  finished: boolean;
  lectureEnd: RefObject<HTMLDivElement>;
  teachGeneration: MutableRefObject<number>;
  loadGeneration: MutableRefObject<number>;
  setTeach: Dispatch<SetStateAction<LearningTeach | null>>;
  setTeachLoading: Dispatch<SetStateAction<boolean>>;
  setLectureRead: Dispatch<SetStateAction<boolean>>;
  setTeachError: Dispatch<SetStateAction<string>>;
  setTeachUnavailable: Dispatch<SetStateAction<boolean>>;
  setTeachSource: Dispatch<SetStateAction<TeachSource>>;
  setCheckpointStates: Dispatch<SetStateAction<Record<string, Record<string, CheckpointState>>>>;
  setStyle: Dispatch<SetStateAction<LearningStyle>>;
  setDepth: Dispatch<SetStateAction<LearningDepth>>;
}

export function useLearningTeach({
  session,
  activeBlockId,
  teachNonce,
  depth,
  style,
  teach,
  teachLoading,
  finished,
  lectureEnd,
  teachGeneration,
  loadGeneration,
  setTeach,
  setTeachLoading,
  setLectureRead,
  setTeachError,
  setTeachUnavailable,
  setTeachSource,
  setCheckpointStates,
  setStyle,
  setDepth,
}: LearningTeachOptions) {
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
        ...normalizeVisualizations({}),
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
          ...normalizeVisualizations(data),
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
              ...normalizeVisualizations({}),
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
  }, [session, activeBlockId, teachNonce, depth, style, teachGeneration, setTeach,
    setTeachLoading, setLectureRead, setTeachError, setTeachUnavailable, setTeachSource]);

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
  }, [teach, teachLoading, finished, lectureEnd, teachGeneration, setLectureRead]);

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
  }, [activeBlockId, checkpointGeneration, loadGeneration, setCheckpointStates]);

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

  return { updateCheckpoint, changeStyle, changeDepth };
}

import { useCallback, useEffect, useState } from "react";
import type { ChatSession, Subject } from "../../api/types";

export const UNASSIGNED_GROUP_KEY = "__unassigned__";
export const UNASSIGNED_GROUP_LABEL = "随手问";
const UNKNOWN_SUBJECT_PREFIX = "__unknown__:";

/** 与 Sidebar 在学学科一致的矿物四色圆点序列 */
const SUBJECT_DOT_VARS = [
  "var(--accent)",
  "var(--jade)",
  "var(--amber)",
  "var(--cinnabar)",
];

export interface SessionGroup {
  key: string;
  label: string;
  dotColor: string;
  isUnassigned: boolean;
  sessions: ChatSession[];
}

/**
 * 将历史对话按所属学科笔记本（subject_id）分组：
 * - 已知学科按 `subjects` 列表顺序排列，并与「在学学科」共享矿物四色点；
 * - 未匹配到现存学科但带 subject_id 的归入「其他学科」；
 * - 无 subject_id 的归入「随手问」并置于末尾；
 * - 组内保持调用方既有的排序（流式中 / 置顶 / 最近更新）。
 */
export function groupSessionsBySubject(
  sessions: ChatSession[],
  subjects: Subject[],
): SessionGroup[] {
  const subjectIndex = new Map<string, { subject: Subject; index: number }>();
  subjects.forEach((subject, index) => {
    subjectIndex.set(subject.id, { subject, index });
  });

  const buckets = new Map<string, SessionGroup>();
  const ensureBucket = (
    key: string,
    label: string,
    dotColor: string,
    isUnassigned: boolean,
  ): SessionGroup => {
    let bucket = buckets.get(key);
    if (!bucket) {
      bucket = { key, label, dotColor, isUnassigned, sessions: [] };
      buckets.set(key, bucket);
    }
    return bucket;
  };

  for (const session of sessions) {
    const rawSubjectId = session.subject_id?.trim() || "";
    if (!rawSubjectId) {
      ensureBucket(UNASSIGNED_GROUP_KEY, UNASSIGNED_GROUP_LABEL, "var(--muted)", true).sessions.push(session);
      continue;
    }
    const matched = subjectIndex.get(rawSubjectId);
    if (matched) {
      const dotColor = SUBJECT_DOT_VARS[matched.index % SUBJECT_DOT_VARS.length];
      ensureBucket(matched.subject.id, matched.subject.name, dotColor, false).sessions.push(session);
    } else {
      ensureBucket(`${UNKNOWN_SUBJECT_PREFIX}${rawSubjectId}`, "其他学科", "var(--muted)", false).sessions.push(session);
    }
  }

  const ordered: SessionGroup[] = [];
  for (const subject of subjects) {
    const bucket = buckets.get(subject.id);
    if (bucket) ordered.push(bucket);
  }
  for (const [key, bucket] of buckets) {
    if (key.startsWith(UNKNOWN_SUBJECT_PREFIX)) ordered.push(bucket);
  }
  const unassigned = buckets.get(UNASSIGNED_GROUP_KEY);
  if (unassigned) ordered.push(unassigned);

  return ordered;
}

function readCollapsedKeys(storageKey: string): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(storageKey) ?? "[]");
    return Array.isArray(raw) ? raw.filter((v): v is string => typeof v === "string") : [];
  } catch {
    return [];
  }
}

function readGroupMode(storageKey: string): boolean {
  try {
    return localStorage.getItem(storageKey) !== "flat";
  } catch {
    return true;
  }
}

/** 持久化侧栏会话分组模式与各学科笔记本折叠状态（按 userId 隔离）。 */
export function useSessionGroupPrefs(userId: string) {
  const modeKey = `ai_learner_sidebar_session_view_v1:${userId}`;
  const collapsedKey = `ai_learner_sidebar_session_groups_v1:${userId}`;

  const [groupBySubject, setGroupBySubject] = useState<boolean>(() => readGroupMode(modeKey));
  const [collapsedKeys, setCollapsedKeys] = useState<string[]>(() => readCollapsedKeys(collapsedKey));

  useEffect(() => {
    setGroupBySubject(readGroupMode(modeKey));
    setCollapsedKeys(readCollapsedKeys(collapsedKey));
  }, [modeKey, collapsedKey]);

  const toggleGroupBySubject = useCallback(() => {
    setGroupBySubject((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(modeKey, next ? "grouped" : "flat");
      } catch {
        // ignore storage errors
      }
      return next;
    });
  }, [modeKey]);

  const toggleGroupCollapsed = useCallback(
    (groupKey: string) => {
      setCollapsedKeys((prev) => {
        const next = prev.includes(groupKey)
          ? prev.filter((item) => item !== groupKey)
          : [...prev, groupKey];
        try {
          localStorage.setItem(collapsedKey, JSON.stringify(next));
        } catch {
          // ignore storage errors
        }
        return next;
      });
    },
    [collapsedKey],
  );

  return {
    groupBySubject,
    collapsedSet: new Set(collapsedKeys),
    toggleGroupBySubject,
    toggleGroupCollapsed,
  };
}

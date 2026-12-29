import { masteryStatuses, normalizeMasteryStatus } from "../MasteryStatusBadge";
import { api } from "../../api/client";
import type {
  ProfileCalibrationState,
  ReportKnowledgePoint,
  WisdomReportPayload,
} from "../../api/types";

const CALIBRATION_STORAGE_KEY = "mindnook.profile_calibration.v1";

export function readStoredCalibration(): Partial<ProfileCalibrationState> | null {
  try {
    const raw = localStorage.getItem(CALIBRATION_STORAGE_KEY);
    if (!raw) return null;
    return JSON.parse(raw) as Partial<ProfileCalibrationState>;
  } catch {
    return null;
  }
}

export function writeStoredCalibration(state: ProfileCalibrationState): void {
  try {
    localStorage.setItem(
      CALIBRATION_STORAGE_KEY,
      JSON.stringify({
        difficulty_level: state.difficulty_level,
        primary_goal: state.primary_goal,
        teaching_preference: state.teaching_preference,
        locked_fields: state.locked_fields,
      }),
    );
  } catch {
    // ignore storage errors
  }
}

/**
 * 优雅降级：当 /api/wisdom/report 尚未就绪或部分字段为空时，
 * 聚合真实存在的 /api/knowledge 与 /api/review/due 数据，绝不伪造假时间线。
 */
export async function buildFallbackWisdomReport(subjectId?: string): Promise<WisdomReportPayload> {
  const [kps, dueItems] = await Promise.all([
    api.listKnowledgePoints(subjectId ? { subject_id: subjectId } : {}).catch(() => []),
    api.retentionDue(subjectId || undefined).catch(() => []),
  ]);

  const reportKps: ReportKnowledgePoint[] = kps.map((kp) => {
    const label = normalizeMasteryStatus(kp.understanding_status);
    const level = masteryStatuses.indexOf(label);
    const status = level >= 4 ? "resolved" : level >= 2 ? "disputed" : "active";
    return {
      id: kp.id,
      name: kp.name,
      subject_id: subjectId || null,
      subject_name: null,
      status,
      mastery_level: level,
      mastery_label: label,
      evidence_count: kp.evidence_count ?? 0,
      due_retest: false,
      last_evidence_at: null,
      note: null,
    };
  });

  return {
    subject_id: subjectId || null,
    summary: {
      active_weak_points: reportKps.filter((k) => k.status === "active").length,
      disputed_conflicts: reportKps.filter((k) => k.status === "disputed").length,
      mastered_transitions: reportKps.filter((k) => k.status === "resolved").length,
      due_retest_count: dueItems.length,
      total_evidence_count: reportKps.reduce((sum, item) => sum + item.evidence_count, 0),
    },
    timeline: [],
    knowledge_points: reportKps,
    updated_at: null,
    degraded: true,
  };
}

export async function buildFallbackCalibrationState(): Promise<ProfileCalibrationState> {
  const stored = readStoredCalibration();
  return {
    difficulty_level: stored?.difficulty_level ?? 3,
    primary_goal: stored?.primary_goal ?? "daily",
    teaching_preference: stored?.teaching_preference ?? "examples_first",
    locked_fields: stored?.locked_fields ?? [],
    adjustments: [],
    updated_at: null,
  };
}

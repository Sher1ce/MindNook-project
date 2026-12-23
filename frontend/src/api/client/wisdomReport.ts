// API 客户端：R3 智慧报告、人机双向画像调节阀与双轨学科工作区。由 ../client（barrel）统一导出。
import { asRecord, booleanValue, id, json, numberValue, recordArray, request, stringList, textValue } from "./core";
import type { EnglishStage, MineralTone, OnboardingGoalType, TeachingPreference } from "../types/home";
import type {
  CognitiveEvolutionItem,
  EvolutionActType,
  EvolutionEvidenceItem,
  EvidenceSourceKind,
  KnowledgePointReportStatus,
  NotebookMode,
  ProfileAdjustmentAction,
  ProfileAdjustmentCreatePayload,
  ProfileAdjustmentRecord,
  ProfileCalibrationState,
  ReportKnowledgePoint,
  SubjectLayoutModule,
  SubjectLayoutModuleKey,
  SubjectQuickCard,
  SubjectStageModuleCard,
  SubjectTrackType,
  SubjectWorkspaceCourse,
  SubjectWorkspaceDocument,
  SubjectWorkspaceMaterial,
  SubjectWorkspacePayload,
  SubjectWorkspaceSession,
  SubjectWorkspaceWeakPoint,
  WisdomReportPayload,
} from "../types/wisdomReport";

const ENGLISH_STAGES: readonly EnglishStage[] = ["cet4", "cet6", "kaoyan", "ielts", "toefl"];
const MINERAL_TONES = new Set<MineralTone>(["accent", "jade", "amber", "cinnabar"]);

export const DEFAULT_SUBJECT_LAYOUT: readonly SubjectLayoutModule[] = [
  { key: "learning_path", title: "学习路径", description: "当前学科的课程进度与下一课时入口", enabled: true, order: 0 },
  { key: "materials", title: "课件资料", description: "已上传的讲义、教材与 PDF 资料", enabled: true, order: 1 },
  { key: "formula_cards", title: "公式速查卡", description: "高频定理、公式与易混对比速查", enabled: true, order: 2 },
  { key: "mistake_retest", title: "错题复测", description: "待验证与到期的薄弱点定向复测", enabled: true, order: 3 },
  { key: "paper_reading", title: "论文精读区", description: "与本学科相关的前沿文献与精读入口", enabled: false, order: 4 },
  { key: "exam_countdown", title: "备考倒计时", description: "阶段目标日期与剩余天数组件", enabled: true, order: 5 },
];

const LAYOUT_KEYS = new Set<SubjectLayoutModuleKey>(DEFAULT_SUBJECT_LAYOUT.map((m) => m.key));

function normalizeTone(value: unknown, fallback: MineralTone = "accent"): MineralTone {
  return typeof value === "string" && MINERAL_TONES.has(value as MineralTone) ? (value as MineralTone) : fallback;
}

function normalizeActType(raw: unknown): EvolutionActType {
  const s = (textValue(raw) ?? "").toLowerCase();
  if (s.includes("reject") || s.includes("false") || s.includes("illusion") || s.includes("虚假")) {
    return "reject_false_mastery";
  }
  if (s.includes("overturn") || s.includes("revise") || s.includes("推翻")) {
    return "overturn_judgment";
  }
  if (s.includes("jump") || s.includes("promot") || s.includes("master") || s.includes("跃迁")) {
    return "mastery_transition";
  }
  if (s.includes("verify") || s.includes("cross") || s.includes("验证")) {
    return "cross_verify";
  }
  return "suspect_cause";
}

export function evolutionActLabel(act: EvolutionActType): string {
  switch (act) {
    case "suspect_cause":
      return "发现可疑错因";
    case "cross_verify":
      return "跨题验证";
    case "reject_false_mastery":
      return "拒绝虚假掌握";
    case "overturn_judgment":
      return "推翻旧判断";
    case "mastery_transition":
      return "掌握度跃迁";
  }
}

function normalizeSourceKind(raw: unknown): EvidenceSourceKind {
  const s = (textValue(raw) ?? "").toLowerCase();
  if (s.includes("photo") || s.includes("ocr") || s.includes("拍")) return "photo";
  if (s.includes("retest") || s.includes("复测")) return "retest";
  if (s.includes("review") || s.includes("复习") || s.includes("错题")) return "review";
  if (s.includes("micro") || s.includes("微检验")) return "micro_check";
  if (s.includes("chat") || s.includes("对话")) return "chat";
  if (s.includes("quiz") || s.includes("测验") || s.includes("exam")) return "quiz";
  return "other";
}

function sourceKindLabel(kind: EvidenceSourceKind): string {
  switch (kind) {
    case "quiz":
      return "测验作答";
    case "retest":
      return "跨时复测";
    case "review":
      return "错题复测";
    case "photo":
    case "ocr":
      return "拍题答疑";
    case "micro_check":
      return "单步微检验";
    case "chat":
      return "对话核验";
    default:
      return "学习证据";
  }
}

function normalizeEvidenceItem(raw: unknown): EvolutionEvidenceItem | null {
  const rec = asRecord(raw);
  if (!rec) return null;
  const source = normalizeSourceKind(rec.source ?? rec.origin_kind ?? rec.kind);
  const independent = booleanValue(rec.independent ?? rec.is_independent) ?? !(booleanValue(rec.assisted) ?? false);
  const usedHint = booleanValue(rec.used_hint ?? rec.hint_used ?? rec.assisted) ?? false;
  return {
    id: textValue(rec.id ?? rec.evidence_id) ?? null,
    source,
    source_label: textValue(rec.source_label) ?? sourceKindLabel(source),
    question_stem: textValue(rec.question_stem ?? rec.prompt ?? rec.excerpt ?? rec.question) ?? null,
    user_answer: textValue(rec.user_answer ?? rec.raw_answer) ?? null,
    error_signature: textValue(rec.error_signature ?? rec.diagnosis) ?? null,
    independent,
    used_hint: usedHint,
    occurred_at: textValue(rec.occurred_at ?? rec.timestamp ?? rec.created_at) ?? null,
    locator: textValue(rec.locator) ?? null,
  };
}

function normalizeKpStatus(raw: unknown): KnowledgePointReportStatus {
  const s = (textValue(raw) ?? "").toLowerCase();
  if (s === "disputed" || s === "conflict" || s === "pending") return "disputed";
  if (s === "resolved" || s === "mastered" || s === "solid" || s === "dismissed") return "resolved";
  return "active";
}

function normalizeTimeline(raw: unknown): CognitiveEvolutionItem[] {
  return recordArray(raw).flatMap((item, idx) => {
    const act = normalizeActType(item.act ?? item.stage ?? item.event_type ?? item.type);
    const title = textValue(item.title ?? item.headline ?? item.knowledge_point_name) ?? "";
    const summary = textValue(item.summary ?? item.description ?? item.detail) ?? "";
    if (!title && !summary) return [];
    const evList = recordArray(item.evidence ?? item.evidences)
      .map(normalizeEvidenceItem)
      .filter((e): e is EvolutionEvidenceItem => e !== null);
    const singleEv = !evList.length ? normalizeEvidenceItem(item.evidence) : null;
    return [{
      id: textValue(item.id) ?? `evo-${idx}`,
      act,
      act_label: textValue(item.act_label) ?? evolutionActLabel(act),
      title: title || evolutionActLabel(act),
      summary: summary || "基于真实作答证据自动更新认知判断。",
      subject_id: textValue(item.subject_id) ?? null,
      subject_name: textValue(item.subject_name) ?? null,
      knowledge_point_id: textValue(item.knowledge_point_id) ?? null,
      knowledge_point_name: textValue(item.knowledge_point_name) ?? null,
      from_state: textValue(item.from_state ?? item.previous_state) ?? null,
      to_state: textValue(item.to_state ?? item.next_state) ?? null,
      created_at: textValue(item.created_at ?? item.occurred_at ?? item.timestamp) ?? null,
      evidence: singleEv ? [singleEv] : evList,
    } satisfies CognitiveEvolutionItem];
  });
}

function normalizeKnowledgePoints(raw: unknown): ReportKnowledgePoint[] {
  return recordArray(raw).flatMap((item, idx) => {
    const name = textValue(item.name ?? item.title ?? item.knowledge_point_name) ?? "";
    if (!name) return [];
    const level = Math.max(0, Math.min(5, numberValue(item.mastery_level ?? item.level) ?? 0));
    return [{
      id: textValue(item.id ?? item.knowledge_point_id) ?? `kp-${idx}`,
      name,
      subject_id: textValue(item.subject_id) ?? null,
      subject_name: textValue(item.subject_name) ?? null,
      status: normalizeKpStatus(item.status),
      mastery_level: level,
      mastery_label: textValue(item.mastery_label) ?? (level >= 4 ? "熟练稳定" : level >= 3 ? "能独立做" : level >= 2 ? "能跟做" : "待巩固"),
      evidence_count: Math.max(0, numberValue(item.evidence_count) ?? 0),
      due_retest: booleanValue(item.due_retest ?? item.is_due) ?? false,
      last_evidence_at: textValue(item.last_evidence_at ?? item.updated_at) ?? null,
      note: textValue(item.note ?? item.reason) ?? null,
    } satisfies ReportKnowledgePoint];
  });
}

export function normalizeWisdomReport(raw: unknown): WisdomReportPayload {
  const rec = asRecord(raw) ?? {};
  const summaryRec = asRecord(rec.summary ?? rec.metrics ?? rec.overview) ?? rec;
  const timeline = normalizeTimeline(rec.timeline ?? rec.evolutions ?? rec.events);
  const kps = normalizeKnowledgePoints(rec.knowledge_points ?? rec.points ?? rec.weaknesses);
  return {
    subject_id: textValue(rec.subject_id) ?? null,
    summary: {
      active_weak_points: Math.max(0, numberValue(summaryRec.active_weak_points ?? summaryRec.active_weak_count) ?? kps.filter((k) => k.status === "active").length),
      disputed_conflicts: Math.max(0, numberValue(summaryRec.disputed_conflicts ?? summaryRec.disputed_count ?? summaryRec.pending_conflicts) ?? kps.filter((k) => k.status === "disputed").length),
      mastered_transitions: Math.max(0, numberValue(summaryRec.mastered_transitions ?? summaryRec.resolved_count ?? summaryRec.promoted_count) ?? kps.filter((k) => k.status === "resolved").length),
      due_retest_count: Math.max(0, numberValue(summaryRec.due_retest_count ?? summaryRec.due_count) ?? kps.filter((k) => k.due_retest).length),
      total_evidence_count: Math.max(0, numberValue(summaryRec.total_evidence_count ?? summaryRec.evidence_count) ?? timeline.reduce((acc, item) => acc + Math.max(1, item.evidence.length), 0)),
    },
    timeline,
    knowledge_points: kps,
    updated_at: textValue(rec.updated_at) ?? null,
    degraded: rec.degraded === true,
  };
}

function normalizeAdjustmentRecord(raw: unknown, idx: number): ProfileAdjustmentRecord | null {
  const rec = asRecord(raw);
  if (!rec) return null;
  const field = textValue(rec.field ?? rec.target_field ?? rec.key) ?? "difficulty";
  const rawAction = (textValue(rec.action) ?? "auto").toLowerCase();
  const action: ProfileAdjustmentAction = rawAction === "lock" || rawAction === "prefer" || rawAction === "dismiss" ? rawAction : "auto";
  const rawActor = (textValue(rec.actor ?? rec.source) ?? "").toLowerCase();
  const actor: "ai" | "user" = rawActor === "user" || rawActor === "manual" || action === "lock" || action === "prefer" || action === "dismiss" ? "user" : "ai";
  const undone = booleanValue(rec.undone ?? rec.is_undone ?? rec.reverted) ?? false;
  const fieldLabelMap: Record<string, string> = {
    difficulty: "题目难度",
    difficulty_level: "题目难度",
    primary_goal: "主攻目标",
    goal_type: "主攻目标",
    teaching_preference: "教学偏好",
    weakness: "薄弱项状态",
  };
  return {
    id: textValue(rec.id) ?? `adj-${idx}`,
    actor,
    action,
    field,
    field_label: textValue(rec.field_label) ?? fieldLabelMap[field] ?? field,
    title: textValue(rec.title ?? rec.summary) ?? `${fieldLabelMap[field] ?? field}调整`,
    old_value: textValue(rec.old_value ?? rec.previous_value) ?? null,
    new_value: textValue(rec.new_value ?? rec.value) ?? null,
    reason: textValue(rec.reason ?? rec.note) ?? null,
    created_at: textValue(rec.created_at ?? rec.updated_at) ?? null,
    undone,
    can_undo: booleanValue(rec.can_undo) ?? !undone,
  };
}

export function normalizeProfileCalibration(raw: unknown): ProfileCalibrationState {
  const rec = asRecord(raw) ?? {};
  const stateRec = asRecord(rec.state ?? rec.current ?? rec.profile) ?? rec;
  const rawDifficulty = numberValue(stateRec.difficulty_level ?? stateRec.difficulty) ?? 3;
  const rawGoal = textValue(stateRec.primary_goal ?? stateRec.goal_type);
  const primaryGoal: OnboardingGoalType =
    rawGoal === "final_sprint" || rawGoal === "kaoyan" || rawGoal === "certificate" || rawGoal === "daily"
      ? rawGoal
      : "daily";
  const rawPref = textValue(stateRec.teaching_preference);
  const teachingPreference: TeachingPreference =
    rawPref === "examples_first" || rawPref === "principles_first" || rawPref === "guided"
      ? rawPref
      : "examples_first";
  const rawList = rec.adjustments ?? rec.items ?? rec.auto_adjustments ?? (Array.isArray(raw) ? raw : []);
  const adjustments = recordArray(rawList)
    .map(normalizeAdjustmentRecord)
    .filter((item): item is ProfileAdjustmentRecord => item !== null);
  return {
    difficulty_level: Math.max(1, Math.min(5, Math.round(rawDifficulty))),
    primary_goal: primaryGoal,
    teaching_preference: teachingPreference,
    locked_fields: stringList(stateRec.locked_fields) ?? [],
    adjustments,
    updated_at: textValue(rec.updated_at) ?? null,
  };
}

export function detectSubjectTrackType(name: string, code?: string | null, isGeneral?: boolean): SubjectTrackType {
  const lowered = `${name} ${code ?? ""}`.toLowerCase();
  if (lowered.includes("英语") || lowered.includes("english") || lowered.includes("cet") || lowered.includes("ielts") || lowered.includes("toefl")) {
    return "general_english";
  }
  if (lowered.includes("高等数学") || lowered.includes("高数") || lowered.includes("微积分") || lowered.includes("线性代数") || lowered.includes("概率论") || lowered.includes("math")) {
    return "general_math";
  }
  if (lowered.includes("程序设计") || lowered.includes("数据结构") || lowered.includes("算法") || lowered.includes("计算机") || lowered.includes("python") || lowered.includes("c语言") || lowered.includes("cs")) {
    return "general_cs";
  }
  if (isGeneral) return "general_other";
  return "custom";
}

export function normalizeLayoutModules(raw: unknown): SubjectLayoutModule[] {
  const incoming = recordArray(raw);
  if (!incoming.length) return DEFAULT_SUBJECT_LAYOUT.map((m) => ({ ...m }));
  const map = new Map<SubjectLayoutModuleKey, SubjectLayoutModule>();
  DEFAULT_SUBJECT_LAYOUT.forEach((item) => map.set(item.key, { ...item }));
  incoming.forEach((item, idx) => {
    const key = (textValue(item.key ?? item.id ?? item.module) ?? "") as SubjectLayoutModuleKey;
    if (!LAYOUT_KEYS.has(key)) return;
    const base = map.get(key)!;
    map.set(key, {
      key,
      title: textValue(item.title ?? item.label) ?? base.title,
      description: textValue(item.description) ?? base.description,
      enabled: booleanValue(item.enabled ?? item.visible) ?? base.enabled,
      order: numberValue(item.order ?? item.position) ?? idx,
    });
  });
  return Array.from(map.values()).sort((a, b) => a.order - b.order).map((item, idx) => ({ ...item, order: idx }));
}

export function normalizeSubjectWorkspace(raw: unknown, fallbackSubjectId: string): SubjectWorkspacePayload {
  const rec = asRecord(raw) ?? {};
  const subj = asRecord(rec.subject) ?? rec;
  const subjectId = textValue(subj.id ?? rec.subject_id) ?? fallbackSubjectId;
  const name = textValue(subj.name ?? rec.name) ?? "未命名学科";
  const code = textValue(subj.code ?? rec.code) ?? null;
  const isGeneral = booleanValue(subj.is_general ?? rec.is_general) ?? false;
  const rawTrack = textValue(subj.track_type ?? rec.track_type);
  const trackType: SubjectTrackType =
    rawTrack === "general_english" || rawTrack === "general_math" || rawTrack === "general_cs" || rawTrack === "general_other" || rawTrack === "custom"
      ? rawTrack
      : detectSubjectTrackType(name, code, isGeneral);
  const rawStage = textValue(subj.stage ?? subj.english_stage ?? rec.stage ?? rec.current_stage);
  const stage: EnglishStage | null = ENGLISH_STAGES.includes(rawStage as EnglishStage) ? (rawStage as EnglishStage) : (trackType === "general_english" ? "cet4" : null);
  const stageModules: SubjectStageModuleCard[] = recordArray(rec.stage_modules ?? rec.modules).flatMap((m, idx) => {
    const title = textValue(m.title) ?? "";
    if (!title) return [];
    return [{
      id: textValue(m.id) ?? `mod-${idx}`,
      title,
      subtitle: textValue(m.subtitle ?? m.description) ?? "",
      badge: textValue(m.badge) ?? null,
      tone: normalizeTone(m.tone, "accent"),
      metric: textValue(m.metric) ?? null,
      action_label: textValue(m.action_label) ?? "进入练习",
      action_href: textValue(m.action_href ?? m.href) ?? "/practice",
    }];
  });
  const courses: SubjectWorkspaceCourse[] = recordArray(rec.courses).flatMap((c) => {
    const cid = textValue(c.id) ?? "";
    const title = textValue(c.title) ?? "";
    if (!cid || !title) return [];
    const total = Math.max(0, numberValue(c.total_lessons) ?? 0);
    const completed = Math.max(0, numberValue(c.completed_lessons) ?? 0);
    const pct = numberValue(c.progress_percent ?? c.percent) ?? (total > 0 ? Math.round((completed / total) * 100) : 0);
    const nextLessonId = textValue(c.next_lesson_id) ?? null;
    return [{
      id: cid,
      title,
      progress_percent: Math.max(0, Math.min(100, Math.round(pct))),
      completed_lessons: completed,
      total_lessons: total,
      next_lesson_id: nextLessonId,
      next_lesson_title: textValue(c.next_lesson_title) ?? null,
      href: textValue(c.href) ?? (nextLessonId ? `/courses/${encodeURIComponent(cid)}/lessons/${encodeURIComponent(nextLessonId)}` : `/courses/${encodeURIComponent(cid)}`),
    }];
  });
  const documents: SubjectWorkspaceDocument[] = recordArray(rec.documents).flatMap((d) => {
    const did = textValue(d.id) ?? "";
    const title = textValue(d.title) ?? "";
    if (!did || !title) return [];
    return [{
      id: did,
      title,
      status: textValue(d.status) ?? "ready",
      chunk_count: Math.max(0, numberValue(d.chunk_count) ?? 0),
      updated_at: textValue(d.updated_at ?? d.created_at) ?? null,
    }];
  });
  const weakPoints: SubjectWorkspaceWeakPoint[] = recordArray(rec.weak_points ?? rec.weaknesses).flatMap((w, idx) => {
    const wName = textValue(w.name ?? w.title) ?? "";
    if (!wName) return [];
    return [{
      id: textValue(w.id) ?? `wp-${idx}`,
      name: wName,
      status: normalizeKpStatus(w.status),
      mastery_label: textValue(w.mastery_label) ?? "待巩固",
      due_retest: booleanValue(w.due_retest ?? w.is_due) ?? false,
    }];
  });
  const quickCards: SubjectQuickCard[] = recordArray(rec.quick_cards ?? rec.formulas).flatMap((q, idx) => {
    const qTitle = textValue(q.title) ?? "";
    const content = textValue(q.content ?? q.formula ?? q.summary) ?? "";
    if (!qTitle && !content) return [];
    return [{
      id: textValue(q.id) ?? `qc-${idx}`,
      title: qTitle || "核心要点",
      content,
      tag: textValue(q.tag) ?? null,
    }];
  });
  const countdownRec = asRecord(rec.countdown ?? rec.exam_countdown);
  const rawNotebookMode = textValue(subj.notebook_mode ?? rec.notebook_mode);
  const notebookMode: NotebookMode | undefined =
    rawNotebookMode === "study" || rawNotebookMode === "project" ? rawNotebookMode : undefined;
  const sessions: SubjectWorkspaceSession[] | undefined = Array.isArray(rec.sessions)
    ? recordArray(rec.sessions).flatMap((s) => {
        const sid = textValue(s.id) ?? "";
        if (!sid) return [];
        return [{
          id: sid,
          title: textValue(s.title) ?? "未命名对话",
          updated_at: textValue(s.updated_at ?? s.created_at) ?? "",
          message_count: Math.max(0, numberValue(s.message_count) ?? 0),
          scope_mode: textValue(s.scope_mode) ?? undefined,
        }];
      })
    : undefined;
  const materials: SubjectWorkspaceMaterial[] | undefined = Array.isArray(rec.materials)
    ? recordArray(rec.materials).flatMap((m) => {
        const mid = textValue(m.id) ?? "";
        const mTitle = textValue(m.title) ?? "";
        if (!mid || !mTitle) return [];
        return [{
          id: mid,
          title: mTitle,
          status: textValue(m.status) ?? "ready",
          page_count: numberValue(m.page_count) ?? null,
          has_pdf: booleanValue(m.has_pdf) ?? undefined,
          created_at: textValue(m.created_at ?? m.updated_at) ?? "",
        }];
      })
    : undefined;
  const notesCount = numberValue(rec.notes_count);
  const aiDraftNotesCount = numberValue(rec.ai_draft_notes_count);
  return {
    subject_id: subjectId,
    name,
    code,
    description: textValue(subj.description ?? rec.description) ?? null,
    track_type: trackType,
    is_general: isGeneral || trackType !== "custom",
    stage,
    stage_label: textValue(subj.stage_label ?? rec.stage_label) ?? null,
    stage_progress_percent: Math.max(0, Math.min(100, Math.round(numberValue(subj.stage_progress_percent ?? rec.stage_progress_percent) ?? 0))),
    available_stages: [...ENGLISH_STAGES],
    stage_modules: stageModules,
    layout: normalizeLayoutModules(rec.layout ?? rec.layout_modules),
    courses,
    documents,
    weak_points: weakPoints,
    quick_cards: quickCards,
    countdown: countdownRec
      ? {
          label: textValue(countdownRec.label) ?? "阶段目标",
          target_date: textValue(countdownRec.target_date) ?? null,
          days_left: numberValue(countdownRec.days_left) ?? null,
        }
      : null,
    ...(notebookMode ? { notebook_mode: notebookMode } : {}),
    ...(sessions !== undefined ? { sessions } : {}),
    ...(materials !== undefined ? { materials } : {}),
    ...(notesCount !== null ? { notes_count: Math.max(0, Math.round(notesCount)) } : {}),
    ...(aiDraftNotesCount !== null ? { ai_draft_notes_count: Math.max(0, Math.round(aiDraftNotesCount)) } : {}),
    degraded: rec.degraded === true,
  };
}

export const wisdomReportApi = {
  async getWisdomReport(subjectId?: string): Promise<WisdomReportPayload> {
    const qs = subjectId ? `?subject_id=${encodeURIComponent(subjectId)}` : "";
    const raw = await request<unknown>(`/wisdom/report${qs}`);
    return normalizeWisdomReport(raw);
  },

  async getProfileAdjustments(): Promise<ProfileCalibrationState> {
    const raw = await request<unknown>("/profile/adjustments");
    return normalizeProfileCalibration(raw);
  },

  async createProfileAdjustment(payload: ProfileAdjustmentCreatePayload): Promise<ProfileAdjustmentRecord | ProfileCalibrationState> {
    const raw = await request<unknown>("/profile/adjustments", json("POST", payload));
    const rec = asRecord(raw);
    if (rec && ("adjustments" in rec || "state" in rec || "difficulty_level" in rec)) {
      return normalizeProfileCalibration(raw);
    }
    return normalizeAdjustmentRecord(raw, 0) ?? {
      id: `local-${Date.now()}`,
      actor: "user",
      action: payload.action,
      field: payload.field,
      field_label: payload.field,
      title: "已更新偏好设置",
      new_value: payload.value != null ? String(payload.value) : null,
      reason: payload.reason ?? null,
      created_at: new Date().toISOString(),
      undone: false,
      can_undo: false,
    };
  },

  async undoProfileAdjustment(adjustmentId: string): Promise<ProfileAdjustmentRecord | ProfileCalibrationState> {
    const raw = await request<unknown>(`/profile/adjustments/${id(adjustmentId)}/undo`, json("POST", {}));
    const rec = asRecord(raw);
    if (rec && ("adjustments" in rec || "state" in rec || "difficulty_level" in rec)) {
      return normalizeProfileCalibration(raw);
    }
    return normalizeAdjustmentRecord(raw, 0) ?? {
      id: adjustmentId,
      actor: "ai",
      action: "auto",
      field: "difficulty",
      field_label: "自动校准",
      title: "已撤销自动校准",
      undone: true,
      can_undo: false,
    };
  },

  async getSubjectWorkspace(subjectId: string): Promise<SubjectWorkspacePayload> {
    const raw = await request<unknown>(`/subjects/${id(subjectId)}/workspace`);
    return normalizeSubjectWorkspace(raw, subjectId);
  },

  async updateSubjectStage(subjectId: string, stage: EnglishStage): Promise<SubjectWorkspacePayload> {
    const raw = await request<unknown>(`/subjects/${id(subjectId)}/stage`, json("PUT", { stage }));
    return normalizeSubjectWorkspace(raw, subjectId);
  },

  async updateSubjectMode(subjectId: string, notebookMode: NotebookMode): Promise<SubjectWorkspacePayload> {
    const raw = await request<unknown>(`/subjects/${id(subjectId)}/mode`, json("PUT", { notebook_mode: notebookMode }));
    const rec = asRecord(raw);
    const ws = rec && rec.workspace ? rec.workspace : raw;
    return normalizeSubjectWorkspace(ws, subjectId);
  },

  async updateSubjectLayout(subjectId: string, layout: SubjectLayoutModule[]): Promise<SubjectWorkspacePayload> {
    const payload = {
      layout: layout.map((item, idx) => ({
        key: item.key,
        title: item.title,
        enabled: item.enabled,
        order: idx,
      })),
    };
    const raw = await request<unknown>(`/subjects/${id(subjectId)}/layout`, json("PUT", payload));
    return normalizeSubjectWorkspace(raw, subjectId);
  },
};

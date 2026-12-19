// 共享类型：chat 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
import type { Classification, Document } from "./document";
import type { WisdomStreamEvent } from "./wisdom";
import type { AutoRetestScheduled, MicroLessonProposal } from "./automation";

export type SessionScopeMode = "auto" | "selected" | "off" | "pinned" | "library";

export type ChatSkill = "draw" | "quiz" | "summary" | "course" | "wrong_review";

export type SessionBatchAction = "delete" | "archive" | "restore";

export interface UpdateSessionScopeInput {
  document_ids: string[];
  scope_mode?: SessionScopeMode;
  excluded_ids?: string[];
  subject_id?: string | null;
}

export interface SessionBatchInput {
  session_ids: string[];
  action: SessionBatchAction;
}

export interface SessionBatchResult {
  ok?: boolean;
  affected?: number;
  affected_ids?: string[];
  deleted_ids?: string[];
  archived_ids?: string[];
  restored_ids?: string[];
  sessions?: ChatSession[];
}

export interface CleanupEmptySessionsResult {
  ok?: boolean;
  deleted_count?: number;
  removed_count?: number;
  deleted_ids?: string[];
}

export interface RestoreSessionResult {
  ok?: boolean;
  id?: string;
  session?: ChatSession;
}

export interface ChatSession {
  id: string;
  title: string;
  document_ids: string[];
  excluded_ids?: string[];
  scope_mode?: SessionScopeMode | null;
  subject_id?: string | null;
  archived?: boolean;
  archived_at?: string | null;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface Citation {
  index: number;
  document_id: string;
  document_title: string;
  locator?: string | null;
  quote: string;
  chunk_id?: string | null;
  page?: number | null;
}

export type RetrievalSourceStatus = "cited" | "used" | "searched";

export interface RetrievalSourceItem {
  id: string | number;
  source_type?: string;
  title: string;
  page?: number | null;
  chunk_id?: string | null;
  status: RetrievalSourceStatus;
  locator?: string | null;
  quote?: string | null;
}

export interface RetrievalSnapshot {
  mode?: string;
  rounds?: number;
  expanded?: boolean;
  reason?: string | null;
  items: RetrievalSourceItem[];
}

/** 流式接口接受的联网策略：off 不联网；auto 由后端按覆盖度判定；fallback 为旧版「联网兜底」取值。 */
export type WebSearchMode = "auto" | "off" | "fallback";

/** 旧版非流式接口仍只接受 off / fallback。 */
export type LegacyWebSearchMode = "off" | "fallback";

export type ResponseStyle = "auto" | "concise" | "detailed" | "visual";
export type ThoughtDetail = "minimal" | "standard" | "full";

export type ResearchMode = "auto" | "material" | "tutor";

type ResearchStageName = "local_search" | "query_rewrite" | "web_search" | "fetch" | "generate";

export interface ResearchStage {
  stage: ResearchStageName | string;
  detail?: string;
  tools?: string[];
  status?: string;
  reason_code?: string;
  current?: number;
  total?: number;
  page?: number;
  at?: number;
}

export interface SuggestIngest {
  url: string;
  title?: string;
  domain?: string;
  snippet?: string;
  reason?: string;
  subject_id?: string | null;
  subject_name?: string | null;
}

export interface MathVerificationReceipt {
  input: string;
  operation: "diff" | "equals" | "solve" | "simplify";
  engine: "SymPy";
  exact_result: string | boolean;
  variable: string;
}

export interface ChatToolTrace {
  tool: string;
  status: string;
  duration_ms: number;
  truncated?: boolean;
  reason_code?: string | null;
  verification_status?: "verified" | "unknown" | "timeout" | "skipped" | null;
  verify_first?: boolean;
  receipt?: MathVerificationReceipt | null;
}

export interface ResearchMeta {
  web_search_used?: boolean;
  web_searches?: number;
  pages_read?: number;
  coverage?: number;
  skip_reason?: string | null;
  usage_today?: number;
  usage_limit?: number;
  suggest_ingest?: SuggestIngest[];
  tool_trace?: ChatToolTrace[];
  /** 后端实际生效的回答模式；旧后端可能不返回。 */
  mode_used?: ResearchMode;
  retrieval_snapshot?: RetrievalSnapshot | null;
}

/**
 * 「问 AI」随消息提交的页面上下文。只携带 id 与页面标识，不携带正文；
 * 具体校验与去重由后端负责，前端不做假设。
 */
export type ChatContextPage = "library" | "subjects" | "knowledge" | "courses" | "lesson"
  | "english" | "cram" | "chat" | "quiz" | "ocr" | "review" | "cards" | "today" | "papers";

export interface ChatContext {
  page: ChatContextPage;
  subject_id?: string;
  knowledge_point_id?: string;
  question_id?: string;
  course_id?: string;
  lesson_id?: string;
}

export interface SendMessageInput {
  client_turn_id?: string;
  content: string;
  document_ids: string[];
  exclude_document_ids?: (number | string)[];
  web_search?: WebSearchMode;
  mode?: ResearchMode;
  response_style?: ResponseStyle;
  context?: ChatContext;
  images?: string[];
  skill?: ChatSkill;
  skill_args?: Record<string, unknown>;
}

export interface LegacySendMessageInput {
  client_turn_id?: string;
  content: string;
  document_ids: string[];
  exclude_document_ids?: (number | string)[];
  web_search?: LegacyWebSearchMode;
  mode?: ResearchMode;
  response_style?: ResponseStyle;
  context?: ChatContext;
  images?: string[];
  skill?: ChatSkill;
  skill_args?: Record<string, unknown>;
}

export interface WebCitation {
  index: number;
  title: string;
  url: string;
  domain: string;
  fetched_at: string;
}

export interface WorkspaceAction {
  kind: string;
  target_id?: string | null;
  route?: string;
  label: string;
  reason_code?: string;
  prompt?: string | null;
}

export interface InChatDrill {
  drill_id: string;
  question_id: string;
  stem: string;
  options: { key: string; text: string }[];
  expires_at: string;
}

export interface DrillGrade {
  drill_id: string;
  question_id: string;
  correct: boolean;
  score: number;
  independent: boolean;
  evidence_ids: string[];
  redo_verified: boolean;
}

export interface AgentConfirmationPreview {
  path?: string;
  diff?: string;
  format?: string;
  title?: string;
  preview_excerpt?: string;
  target_label?: string;
  changes?: Record<string, unknown>;
  reversible?: boolean;
  replaces_entire_outline?: boolean;
  current_lessons?: Array<{ lesson_id: string; title: string }>;
  expected_version?: string;
  result_hash?: string;
}

export interface AgentConfirmationRequired {
  run_id: string;
  step_id: string;
  confirmation_id: string;
  action_id: string;
  tool_name: string;
  expires_at: string;
  preview: AgentConfirmationPreview;
}

export interface AgentRunVerification {
  verified: boolean;
  path?: string;
  content_hash?: string;
  summary?: string;
  result?: Record<string, unknown>;
}

export interface AgentRunEvent {
  id?: string;
  seq: number;
  event_type: string;
  payload?: Record<string, unknown>;
}

export interface AgentRunStep {
  step_id: string;
  seq: number;
  tool_name: string;
  status: string;
  entity_ref?: string;
  confirmation_status?: string;
  verification?: AgentRunVerification | null;
}

export interface AgentRunSummary {
  run_id: string;
  session_id: string;
  message_id?: string | null;
  goal: string;
  status: string;
  summary?: string | null;
  created_at: string;
  updated_at: string;
}

export interface AgentRunDetail extends AgentRunSummary {
  steps: AgentRunStep[];
  events: AgentRunEvent[];
  pending_confirmation?: AgentConfirmationRequired | null;
  steps_total?: number;
  steps_completed?: number;
  confirmation_status?: string | null;
  verification?: AgentRunVerification | null;
}

export interface AgentRunActionResult {
  status: string;
  events?: AgentRunEvent[];
  verification?: AgentRunVerification | null;
  next_confirmation?: AgentConfirmationRequired | null;
  confirmation?: AgentConfirmationRequired | null;
  pending_confirmation?: AgentConfirmationRequired | null;
  preview?: AgentConfirmationPreview | null;
}

export interface AgentRunReviseInput {
  confirmation_id?: string;
  step_id?: string;
  title?: string;
  outline?: string;
  note?: string;
  changes?: Record<string, unknown>;
}

export interface WorkflowItem {
  id?: string;
  workflow_id?: string;
  run_id?: string;
  session_id?: string | null;
  title?: string;
  goal?: string;
  kind?: string;
  status: string;
  summary?: string | null;
  steps_total?: number;
  steps_completed?: number;
  created_at?: string;
  updated_at?: string;
}

export interface ChatMessage {
  client_turn_id?: string | null;
  saved_targets?: ("note" | "knowledge_point")[];
  steps_total?: number | null;
  steps_completed?: number | null;
  run_id?: string | null;
  run_status?: string | null;
  confirmation_status?: string | null;
  confirmation_required?: AgentConfirmationRequired | null;
  verification?: AgentRunVerification | null;
  id: string;
  session_id: string;
  role: "user" | "assistant";
  images?: string[];
  content: string;
  citations?: Citation[];
  web_citations?: WebCitation[];
  agent_actions_json?: { message_id: string; items: WorkspaceAction[] } | null;
  agent_drills_json?: InChatDrill[] | null;
  tool_trace?: ChatToolTrace[];
  web_search_used?: boolean;
  web_search_skipped_reason?: string | null;
  /** 研究过程与额度由流式事件补充，历史消息可能没有这些字段。 */
  stages?: ResearchStage[];
  suggest_ingest?: SuggestIngest[];
  web_searches?: number;
  pages_read?: number;
  coverage?: number;
  usage_today?: number;
  usage_limit?: number;
  stream_error?: string;
  trace_elapsed_ms?: number;
  /** 回答实际采用的模式（本地发送时记录，或由后端 meta 补全）。 */
  mode_used?: ResearchMode;
  retrieval_snapshot?: RetrievalSnapshot | null;
  micro_lesson_proposal?: MicroLessonProposal | null;
  auto_retest_scheduled?: AutoRetestScheduled | boolean | null;
  created_at: string;
}

export interface SendMessageResponse {
  micro_lesson_proposal?: MicroLessonProposal | null;
  confirmation_required?: AgentConfirmationRequired | null;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  web_search_used?: boolean;
  web_search_skipped_reason?: string | null;
  wisdom?: WisdomStreamEvent | null;
  retrieval_snapshot?: RetrievalSnapshot | null;
}

export interface ResearchIngestInput {
  url: string;
  subject_id?: string | null;
  tags?: string[];
}

/** 契约是 Document + classification；同时兼容 {document, classification} 包装。 */
export interface ResearchIngestResult extends Partial<Document> {
  document?: Document;
  classification?: Classification | null;
  already_exists?: boolean;
}

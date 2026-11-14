// 共享类型：paper 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
import type { Option, QuestionType, Quiz } from "./quiz";

interface PaperContent {
  research_question: string;
  methods: string;
  data_and_experiments: string;
  main_findings: string[];
  limitations: string[];
  reproducibility: string[];
  glossary: { term: string; explanation: string }[];
  key_formulas: { formula: string; explanation: string; variables: string }[];
}

export interface PaperAnalysis {
  id: string;
  document_id: string | null;
  title: string;
  source_url: string;
  subject_id: string | null;
  analysis: PaperContent;
  warnings: string[];
  quiz_id: string | null;
  created_at: string;
}

interface PaperCheckQuestion {
  type: QuestionType;
  stem: string;
  options: Option[];
  answer: string;
  explanation: string;
  source_document_id: string;
  source_quote: string;
}

export interface PaperChecks {
  questions: PaperCheckQuestion[];
  quiz: Quiz | null;
}

export type CompareFieldKey = "research_question" | "methods" | "data" | "metrics" | "conclusions" | "limitations";

export interface PaperEvidence {
  ref_no: number;
  locator: string;
  quote: string;
}

interface CompareCell {
  ref_no: number;
  text: string;
  status: "reported" | "missing" | "inferred";
  comparability: "comparable" | "not_comparable" | "unknown";
  reason: string | null;
  evidence: PaperEvidence[];
  metric_context: Record<"metric" | "dataset" | "split" | "task" | "unit" | "direction" | "setting", string> | null;
}

export interface CompareClaim {
  text: string;
  ref_nos: number[];
  evidence: PaperEvidence[];
  kind: "reported" | "inferred";
}

export interface PaperComparison {
  id: string;
  title: string;
  subject_id: string | null;
  created_at: string;
  papers: {
    ref_no: number;
    analysis_id: string;
    document_id: string | null;
    title: string;
    source_url: string;
    source_available: boolean;
    warnings: string[];
    analysis_snapshot: Record<string, unknown>;
  }[];
  rows: { key: CompareFieldKey; label: string; cells: CompareCell[] }[];
  review: { differences: CompareClaim[]; consensus: CompareClaim[]; applicability: CompareClaim[] };
  review_md: string;
  warnings: string[];
  note_document_id: string | null;
}

// F1 论文四阶段导读（docs/tasks/F1_paper_four_stage_guide.md）：
// 与 backend/app/paper_schemas.py 的 GuideOut / GuideStageOut 一一对应。

export interface GuideBlock {
  kind: "text" | "math";
  text: string;
}

export interface GuideRef {
  quote: string;
  locator: string;
}

export interface GuideCheckpoint {
  question: string;
  answered: boolean;
  revealed: boolean;
  attempts: number;
  answer: string | null;
  explanation: string | null;
  misconception: string | null;
}

export interface GuideStage {
  stage: number;
  title: string;
  locked: boolean;
  goal: string | null;
  content_blocks: GuideBlock[] | null;
  analogy: string | null;
  checkpoint: GuideCheckpoint | null;
  source_refs: GuideRef[] | null;
  passed: boolean;
}

export interface PaperGuide {
  id: string;
  analysis_id: string;
  title: string;
  degraded: boolean;
  current_stage: number;
  completed: boolean;
  created_at: string;
  stages: GuideStage[];
}

export interface GuideAnswerResult {
  stage: number;
  verdict: string;
  passed: boolean;
  feedback: string;
  misconception: string;
  suggestion: string;
  current_stage: number;
  completed: boolean;
}

export interface GuideRevealResult {
  stage: number;
  answer: string;
  explanation: string;
}

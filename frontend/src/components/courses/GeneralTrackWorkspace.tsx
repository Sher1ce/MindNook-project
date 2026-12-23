import { Link } from "react-router-dom";
import {
  ArrowRight, BookOpen, Calculator, Code2, FileText, ShieldAlert, Sparkles, Terminal,
} from "lucide-react";
import type { EnglishStage, MineralTone, NotebookMode, SubjectWorkspacePayload } from "../../api/types";
import { englishStageLabel } from "../onboarding/onboardingOptions";
import { EnglishStageDropdown } from "./EnglishStageDropdown";
import { NotebookMaterialsStrip } from "./NotebookMaterialsStrip";
import { NotebookModePill } from "./NotebookModePill";
import { NotebookSessionsList } from "./NotebookSessionsList";
import { buildEnglishStageModules } from "./subjectWorkspaceFallback";

interface GeneralTrackWorkspaceProps {
  workspace: SubjectWorkspacePayload;
  notebookMode: NotebookMode;
  savingMode: boolean;
  savingStage: boolean;
  onChangeMode: (mode: NotebookMode) => void;
  onChangeStage: (stage: EnglishStage) => void;
  onMaterialsUploaded: () => void;
}

const TONE_BADGE: Record<MineralTone, string> = {
  accent: "bg-accent-soft text-accent",
  jade: "bg-jade-soft text-jade",
  amber: "bg-amber-soft text-amber",
  cinnabar: "bg-cinnabar-soft text-cinnabar",
};

const TONE_BORDER_TOP: Record<MineralTone, string> = {
  accent: "bg-accent",
  jade: "bg-jade",
  amber: "bg-amber",
  cinnabar: "bg-cinnabar",
};

export function GeneralTrackWorkspace({
  workspace,
  notebookMode,
  savingMode,
  savingStage,
  onChangeMode,
  onChangeStage,
  onMaterialsUploaded,
}: GeneralTrackWorkspaceProps) {
  const isEnglish = workspace.track_type === "general_english";
  const isMath = workspace.track_type === "general_math";
  const isCs = workspace.track_type === "general_cs";
  const activeStage: EnglishStage = workspace.stage ?? "cet4";

  const englishModules = isEnglish
    ? (workspace.stage_modules.length > 0
        ? workspace.stage_modules
        : buildEnglishStageModules(activeStage, workspace.subject_id, workspace.weak_points.length))
    : [];

  return (
    <div className="space-y-5">
      {/* 顶部专题头部 */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-rule pb-4">
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-[22px] font-medium tracking-tight text-text">
                {isEnglish ? "英语专题" : workspace.name}
              </h1>
              <NotebookModePill mode={notebookMode} saving={savingMode} onToggle={onChangeMode} />
              <span className="rounded-full bg-surface px-2.5 py-0.5 text-[11px] font-medium text-muted">
                通识精装专题
              </span>
            </div>
            <p className="mt-1 text-[13px] text-muted">
              {isEnglish
                ? `聚焦 ${englishStageLabel(activeStage)} 阶段训练：词汇复测、阅读精析、写作反馈与同步薄弱点`
                : isMath
                  ? "公式定理速查、拍题手写诊断、课程路径与薄弱点同步联动"
                  : isCs
                    ? "边界用例自查、代码追踪、课程路径与薄弱点同步联动"
                    : (workspace.description || "通识专题学习路径、资料与薄弱点复测工作区")}
            </p>
          </div>

          {isEnglish && (
            <EnglishStageDropdown
              stage={activeStage}
              availableStages={workspace.available_stages}
              saving={savingStage}
              onSelect={onChangeStage}
            />
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="num inline-flex h-8 items-center gap-1.5 rounded-full border border-line bg-right-pane px-3 text-[12px] font-medium text-text">
            <span className="h-2 w-2 rounded-full bg-jade" aria-hidden="true" />
            {isEnglish ? `${englishStageLabel(activeStage)} 阶段进度` : "专题进度"}{" "}
            <strong className="text-jade">{workspace.stage_progress_percent}%</strong>
          </span>
          <Link
            to={`/chat?subject_id=${encodeURIComponent(workspace.subject_id)}`}
            className="mn-press button-secondary inline-flex h-8 items-center gap-1.5 rounded-control px-3 text-[12px] font-medium"
          >
            <Sparkles size={13} className="text-accent" aria-hidden="true" />
            <span>专题助教</span>
          </Link>
        </div>
      </header>

      <NotebookMaterialsStrip
        subjectId={workspace.subject_id}
        materials={workspace.materials}
        documents={workspace.documents}
        onUploaded={onMaterialsUploaded}
      />

      {notebookMode === "project" && (
        <NotebookSessionsList
          sessions={workspace.sessions}
          notesCount={workspace.notes_count}
          aiDraftNotesCount={workspace.ai_draft_notes_count}
        />
      )}

      {/* 英语专题主区：仅展示当前阶段的 4 个定制模块 */}
      {isEnglish && (
        <section aria-label={`${englishStageLabel(activeStage)} 阶段定制模块`}>
          <div className="mb-3 flex items-center justify-between gap-2">
            <h2 className="font-sans text-[14px] font-semibold text-text">
              {englishStageLabel(activeStage)} 阶段定制训练
            </h2>
            <span className="text-[12px] text-muted">切换上方阶段下拉器即可切换全套训练内容</span>
          </div>
          <div className="mn-stagger grid grid-cols-1 gap-3.5 md:grid-cols-2">
            {englishModules.map((mod) => (
              <div
                key={mod.id}
                className="mn-card-lift relative flex flex-col justify-between overflow-hidden rounded-panel border border-line bg-ground p-4"
              >
                <span aria-hidden="true" className={`absolute inset-x-0 top-0 h-[2.5px] ${TONE_BORDER_TOP[mod.tone]}`} />
                <div>
                  <div className="flex items-center justify-between gap-2">
                    {mod.badge && (
                      <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${TONE_BADGE[mod.tone]}`}>
                        {mod.badge}
                      </span>
                    )}
                    {mod.metric && <span className="num text-[11px] text-muted">{mod.metric}</span>}
                  </div>
                  <h3 className="mt-2 font-sans text-[15px] font-semibold text-text">{mod.title}</h3>
                  <p className="mt-1 text-[13px] leading-relaxed text-muted">{mod.subtitle}</p>
                </div>
                <div className="mt-4 flex justify-end">
                  <Link
                    to={mod.action_href}
                    className="inline-flex items-center gap-1 text-[12px] font-medium text-accent hover:underline"
                  >
                    {mod.action_label}
                    <ArrowRight size={13} aria-hidden="true" />
                  </Link>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 高等数学 / 程序设计定制概览 */}
      {!isEnglish && (
        <section aria-label="学科定制工具入口" className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
          <div className="rounded-panel border border-line bg-ground p-4">
            <div className="flex items-center gap-2">
              {isCs ? (
                <Code2 size={16} className="text-accent" aria-hidden="true" />
              ) : (
                <Calculator size={16} className="text-accent" aria-hidden="true" />
              )}
              <h2 className="font-sans text-[14px] font-semibold text-text">
                {isCs ? "边界用例与代码追踪" : "公式与定理速查"}
              </h2>
            </div>
            {workspace.quick_cards.length > 0 ? (
              <ul className="mt-3 space-y-2">
                {workspace.quick_cards.slice(0, 4).map((card) => (
                  <li key={card.id} className="rounded-row border border-rule bg-right-pane px-3 py-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[13px] font-medium text-text">{card.title}</span>
                      {card.tag && <span className="rounded-full bg-accent-soft px-2 py-0.5 text-[10px] text-accent">{card.tag}</span>}
                    </div>
                    <p className="mt-1 text-[12px] text-muted">{card.content}</p>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="mt-3 rounded-row border border-dashed border-control bg-right-pane px-3.5 py-3 text-[12px] text-muted">
                {isCs
                  ? "暂无已沉淀的边界用例卡片。可在练习或对话中将高频易错边界条件保存至知识卡。"
                  : "暂无已沉淀的公式速查卡。上传讲义或完成课时后，核心定理将自动归集于此。"}
                <div className="mt-2">
                  <Link to="/cards" className="inline-flex items-center gap-1 font-medium text-accent hover:underline">
                    前往知识卡片 <ArrowRight size={12} aria-hidden="true" />
                  </Link>
                </div>
              </div>
            )}
          </div>

          <div className="rounded-panel border border-line bg-ground p-4">
            <div className="flex items-center gap-2">
              <Terminal size={16} className="text-jade" aria-hidden="true" />
              <h2 className="font-sans text-[14px] font-semibold text-text">
                {isCs ? "手写题与边界自测入口" : "手写推导与拍题诊断"}
              </h2>
            </div>
            <p className="mt-2 text-[13px] leading-relaxed text-muted">
              {isCs
                ? "把易漏空指针、越界或复杂度陷阱直接丢进专题测验与拍题分析，由真实作答记录推进掌握度。"
                : "上传手写演算步骤或错题照片，AI 逐步核对等价变形与边界条件，不直接剧透答案。"}
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              <Link
                to={`/ocr?subject_id=${encodeURIComponent(workspace.subject_id)}`}
                className="mn-press button-primary inline-flex h-8 items-center gap-1.5 rounded-control px-3 text-[12px] font-medium"
              >
                拍题 / 手写诊断 <ArrowRight size={13} aria-hidden="true" />
              </Link>
              <Link
                to={`/practice?tab=quiz&subject_id=${encodeURIComponent(workspace.subject_id)}`}
                className="mn-press button-secondary inline-flex h-8 items-center gap-1.5 rounded-control px-3 text-[12px] font-medium"
              >
                专题定向出题
              </Link>
            </div>
          </div>
        </section>
      )}

      {/* 课程路径 + 同步薄弱点 双栏 */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <section aria-label="专题课程路径" className="rounded-panel border border-line bg-ground p-4 lg:col-span-2">
          <div className="flex items-center justify-between gap-2 border-b border-rule pb-2.5">
            <div className="flex items-center gap-2">
              <BookOpen size={15} className="text-accent" aria-hidden="true" />
              <h2 className="font-sans text-[14px] font-semibold text-text">课程学习路径</h2>
            </div>
            <Link to="/courses" className="text-[12px] text-accent hover:underline">
              全部课程
            </Link>
          </div>
          {workspace.courses.length > 0 ? (
            <div className="mt-3 divide-y divide-rule">
              {workspace.courses.map((course) => (
                <div key={course.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-1 last:pb-0">
                  <div className="min-w-0 flex-1">
                    <Link
                      to={`/courses/${encodeURIComponent(course.id)}`}
                      className="text-[14px] font-medium text-text hover:text-accent"
                    >
                      {course.title}
                    </Link>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-[12px] text-muted">
                      <span className="num">已完成 {course.completed_lessons} / {course.total_lessons} 节</span>
                      <span className="num font-medium text-accent">{course.progress_percent}%</span>
                      {course.next_lesson_title && (
                        <span className="truncate">· 下一节：{course.next_lesson_title}</span>
                      )}
                    </div>
                  </div>
                  <Link
                    to={course.href}
                    className="button-secondary inline-flex h-8 shrink-0 items-center gap-1 rounded-control px-3 text-[12px] font-medium"
                  >
                    继续学习 <ArrowRight size={12} aria-hidden="true" />
                  </Link>
                </div>
              ))}
            </div>
          ) : (
            <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-row border border-dashed border-control bg-right-pane px-3.5 py-4 text-[13px] text-muted">
              <span>本专题还没有关联课程，可以从课件资料一键生成课时路径。</span>
              <Link to="/courses" className="button-secondary inline-flex h-8 items-center rounded-control px-3 text-[12px] font-medium">
                去生成课程
              </Link>
            </div>
          )}
        </section>

        <aside aria-label="同步薄弱点" className="rounded-panel border border-line bg-right-pane p-4 lg:col-span-1">
          <div className="flex items-center justify-between gap-2 border-b border-rule pb-2.5">
            <div className="flex items-center gap-1.5">
              <ShieldAlert size={15} className="text-cinnabar" aria-hidden="true" />
              <h2 className="font-sans text-[14px] font-semibold text-text">同步薄弱点</h2>
            </div>
            <Link to={`/report?subject_id=${encodeURIComponent(workspace.subject_id)}`} className="text-[12px] text-accent hover:underline">
              完整报告
            </Link>
          </div>
          {workspace.weak_points.length > 0 ? (
            <ul className="mt-3 space-y-2">
              {workspace.weak_points.slice(0, 6).map((wp) => (
                <li key={wp.id} className="flex items-center justify-between gap-2 rounded-row border border-line bg-ground px-3 py-2">
                  <div className="min-w-0">
                    <div className="truncate text-[13px] font-medium text-text">{wp.name}</div>
                    <div className="mt-0.5 text-[11px] text-muted">{wp.mastery_label}</div>
                  </div>
                  <span
                    className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                      wp.due_retest
                        ? "bg-cinnabar-soft text-cinnabar"
                        : wp.status === "disputed"
                          ? "bg-amber-soft text-amber"
                          : "bg-jade-soft text-jade"
                    }`}
                  >
                    {wp.due_retest ? "到期复测" : wp.status === "disputed" ? "待验证" : "跟进中"}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <div className="mt-3 rounded-row border border-dashed border-control bg-ground px-3 py-4 text-[12px] text-muted">
              当前专题暂无活跃薄弱点。完成一次独立测验或拍题后，证据会自动同步到这里。
            </div>
          )}

          {workspace.documents.length > 0 && (
            <div className="mt-4 border-t border-rule pt-3">
              <div className="mb-2 flex items-center justify-between text-[12px] text-muted">
                <span className="inline-flex items-center gap-1 font-medium text-text">
                  <FileText size={13} aria-hidden="true" /> 专题资料
                </span>
                <span className="num">{workspace.documents.length} 份</span>
              </div>
              <div className="space-y-1">
                {workspace.documents.slice(0, 3).map((doc) => (
                  <Link
                    key={doc.id}
                    to={`/library/document/${encodeURIComponent(doc.id)}`}
                    className="block truncate rounded-row px-2 py-1 text-[12px] text-muted transition-colors hover:bg-ground hover:text-accent"
                  >
                    {doc.title}
                  </Link>
                ))}
              </div>
            </div>
          )}
        </aside>
      </div>

      {notebookMode === "study" && (
        <NotebookSessionsList
          sessions={workspace.sessions}
          notesCount={workspace.notes_count}
          aiDraftNotesCount={workspace.ai_draft_notes_count}
        />
      )}
    </div>
  );
}

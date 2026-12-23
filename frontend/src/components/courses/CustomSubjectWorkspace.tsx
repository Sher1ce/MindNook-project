import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight, BookOpen, CalendarClock, FileText, GraduationCap, Settings2, ShieldAlert, Sparkles,
} from "lucide-react";
import type { NotebookMode, SubjectLayoutModule, SubjectWorkspacePayload } from "../../api/types";
import { LayoutCustomizerDrawer } from "./LayoutCustomizerDrawer";
import { NotebookMaterialsStrip } from "./NotebookMaterialsStrip";
import { NotebookModePill } from "./NotebookModePill";
import { NotebookSessionsList } from "./NotebookSessionsList";

interface CustomSubjectWorkspaceProps {
  workspace: SubjectWorkspacePayload;
  notebookMode: NotebookMode;
  savingMode: boolean;
  savingLayout: boolean;
  onChangeMode: (mode: NotebookMode) => void;
  onSaveLayout: (layout: SubjectLayoutModule[]) => Promise<void>;
  onMaterialsUploaded: () => void;
}

/**
 * 自定义学科「积木式排版」笔记本工作区：
 * 融入模式切换胶囊、本笔记本资料条与过往对话列表，右上角保留「自定义模块排版」抽屉。
 */
export function CustomSubjectWorkspace({
  workspace,
  notebookMode,
  savingMode,
  savingLayout,
  onChangeMode,
  onSaveLayout,
  onMaterialsUploaded,
}: CustomSubjectWorkspaceProps) {
  const [drawerOpen, setDrawerOpen] = useState(false);

  const activeModules = [...workspace.layout]
    .sort((a, b) => a.order - b.order)
    .filter((mod) => mod.enabled);

  function renderBlock(mod: SubjectLayoutModule) {
    switch (mod.key) {
      case "learning_path":
        return (
          <section key={mod.key} className="rounded-panel border border-line bg-ground p-4">
            <div className="flex items-center justify-between gap-2 border-b border-rule pb-2.5">
              <div className="flex items-center gap-2">
                <BookOpen size={15} className="text-accent" aria-hidden="true" />
                <h2 className="font-sans text-[14px] font-semibold text-text">{mod.title}</h2>
              </div>
              <Link to="/courses" className="text-[12px] text-accent hover:underline">
                管理课程
              </Link>
            </div>
            {workspace.courses.length > 0 ? (
              <div className="mt-3 divide-y divide-rule">
                {workspace.courses.map((course) => (
                  <div key={course.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5 first:pt-1 last:pb-0">
                    <div className="min-w-0 flex-1">
                      <Link to={`/courses/${encodeURIComponent(course.id)}`} className="text-[14px] font-medium text-text hover:text-accent">
                        {course.title}
                      </Link>
                      <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[12px] text-muted">
                        <span className="num">已完成 {course.completed_lessons} / {course.total_lessons} 节</span>
                        <span className="num font-medium text-accent">{course.progress_percent}%</span>
                        {course.next_lesson_title && <span className="truncate">· {course.next_lesson_title}</span>}
                      </div>
                    </div>
                    <Link
                      to={course.href}
                      className="button-secondary inline-flex h-8 shrink-0 items-center gap-1 rounded-control px-3 text-[12px] font-medium"
                    >
                      进入学习 <ArrowRight size={12} aria-hidden="true" />
                    </Link>
                  </div>
                ))}
              </div>
            ) : (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-row border border-dashed border-control bg-right-pane px-3.5 py-3 text-[13px] text-muted">
                <span>还没有为该学科生成课程路径。</span>
                <Link to="/courses" className="text-[12px] font-medium text-accent hover:underline">
                  新建课程 →
                </Link>
              </div>
            )}
          </section>
        );

      case "materials":
        return (
          <section key={mod.key} className="rounded-panel border border-line bg-ground p-4">
            <div className="flex items-center justify-between gap-2 border-b border-rule pb-2.5">
              <div className="flex items-center gap-2">
                <FileText size={15} className="text-jade" aria-hidden="true" />
                <h2 className="font-sans text-[14px] font-semibold text-text">{mod.title}</h2>
              </div>
              <Link to={`/library?subject_id=${encodeURIComponent(workspace.subject_id)}`} className="text-[12px] text-accent hover:underline">
                上传与管理
              </Link>
            </div>
            {workspace.documents.length > 0 ? (
              <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
                {workspace.documents.slice(0, 6).map((doc) => (
                  <Link
                    key={doc.id}
                    to={`/library/document/${encodeURIComponent(doc.id)}`}
                    className="mn-card-lift mn-press flex items-center justify-between gap-2 rounded-row border border-rule bg-right-pane px-3 py-2 text-[13px]"
                  >
                    <span className="min-w-0 truncate text-text">{doc.title}</span>
                    <span className="num shrink-0 text-[11px] text-muted">{doc.chunk_count} 段</span>
                  </Link>
                ))}
              </div>
            ) : (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-row border border-dashed border-control bg-right-pane px-3.5 py-3 text-[13px] text-muted">
                <span>暂无已上传课件或教材，上传 PDF/Markdown 后自动切分索引。</span>
                <Link to={`/library?subject_id=${encodeURIComponent(workspace.subject_id)}`} className="text-[12px] font-medium text-accent hover:underline">
                  前往资料库 →
                </Link>
              </div>
            )}
          </section>
        );

      case "formula_cards":
        return (
          <section key={mod.key} className="rounded-panel border border-line bg-ground p-4">
            <div className="flex items-center justify-between gap-2 border-b border-rule pb-2.5">
              <div className="flex items-center gap-2">
                <Sparkles size={15} className="text-amber" aria-hidden="true" />
                <h2 className="font-sans text-[14px] font-semibold text-text">{mod.title}</h2>
              </div>
              <Link to="/cards" className="text-[12px] text-accent hover:underline">
                全部卡片
              </Link>
            </div>
            {workspace.quick_cards.length > 0 ? (
              <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {workspace.quick_cards.slice(0, 4).map((card) => (
                  <div key={card.id} className="rounded-row border border-rule bg-right-pane px-3 py-2.5">
                    <div className="text-[13px] font-medium text-text">{card.title}</div>
                    <p className="mt-1 text-[12px] text-muted">{card.content}</p>
                  </div>
                ))}
              </div>
            ) : (
              <div className="mt-3 rounded-row border border-dashed border-control bg-right-pane px-3.5 py-3 text-[12px] text-muted">
                暂无公式或核心概念速查卡，学习过程中收藏的重点会集中显示于此。
              </div>
            )}
          </section>
        );

      case "mistake_retest":
        return (
          <section key={mod.key} className="rounded-panel border border-line bg-ground p-4">
            <div className="flex items-center justify-between gap-2 border-b border-rule pb-2.5">
              <div className="flex items-center gap-2">
                <ShieldAlert size={15} className="text-cinnabar" aria-hidden="true" />
                <h2 className="font-sans text-[14px] font-semibold text-text">{mod.title}</h2>
              </div>
              <Link to={`/practice?tab=review&subject_id=${encodeURIComponent(workspace.subject_id)}`} className="text-[12px] text-accent hover:underline">
                开始复测
              </Link>
            </div>
            {workspace.weak_points.length > 0 ? (
              <div className="mt-3 flex flex-wrap gap-2">
                {workspace.weak_points.slice(0, 8).map((wp) => (
                  <Link
                    key={wp.id}
                    to={`/practice?tab=review&subject_id=${encodeURIComponent(workspace.subject_id)}`}
                    className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[12px] font-medium ${
                      wp.due_retest
                        ? "bg-cinnabar-soft text-cinnabar"
                        : "bg-amber-soft text-amber"
                    }`}
                  >
                    <span>{wp.name}</span>
                    <span className="text-[11px] opacity-80">· {wp.due_retest ? "到期" : wp.mastery_label}</span>
                  </Link>
                ))}
              </div>
            ) : (
              <div className="mt-3 rounded-row border border-dashed border-control bg-right-pane px-3.5 py-3 text-[12px] text-muted">
                当前没有积压的错题或到期复测项。
              </div>
            )}
          </section>
        );

      case "paper_reading":
        return (
          <section key={mod.key} className="rounded-panel border border-line bg-ground p-4">
            <div className="flex items-center justify-between gap-2 border-b border-rule pb-2.5">
              <div className="flex items-center gap-2">
                <GraduationCap size={15} className="text-accent" aria-hidden="true" />
                <h2 className="font-sans text-[14px] font-semibold text-text">{mod.title}</h2>
              </div>
              <Link to="/papers" className="text-[12px] text-accent hover:underline">
                论文精读工作台
              </Link>
            </div>
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-row border border-rule bg-right-pane px-3.5 py-3 text-[13px] text-muted">
              <span>上传学术 PDF，按方法、实验与局限性结构化精读，并支持跨论文对照。</span>
              <Link to="/papers" className="button-secondary inline-flex h-8 items-center gap-1 rounded-control px-3 text-[12px] font-medium">
                打开精读 <ArrowRight size={12} aria-hidden="true" />
              </Link>
            </div>
          </section>
        );

      case "exam_countdown":
        return (
          <section key={mod.key} className="rounded-panel border border-line bg-right-pane p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <CalendarClock size={16} className="text-amber" aria-hidden="true" />
                <div>
                  <h2 className="font-sans text-[14px] font-semibold text-text">{mod.title}</h2>
                  <p className="text-[12px] text-muted">
                    {workspace.countdown?.target_date
                      ? `${workspace.countdown.label} · 目标日期 ${workspace.countdown.target_date}`
                      : "尚未设定该学科的阶段考试日期，可在学习报告或档案中配置。"}
                  </p>
                </div>
              </div>
              {typeof workspace.countdown?.days_left === "number" ? (
                <span className="num rounded-full bg-amber-soft px-3 py-1 text-[13px] font-semibold text-amber">
                  剩余 {workspace.countdown.days_left} 天
                </span>
              ) : (
                <Link to="/report" className="text-[12px] font-medium text-accent hover:underline">
                  去设定目标 →
                </Link>
              )}
            </div>
          </section>
        );
    }
  }

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-rule pb-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-[22px] font-medium tracking-tight text-text">{workspace.name}</h1>
            <NotebookModePill mode={notebookMode} saving={savingMode} onToggle={onChangeMode} />
          </div>
          <p className="mt-1 text-[13px] text-muted">
            {workspace.description ||
              (notebookMode === "project"
                ? "以本笔记本上传资料为依据，按主题分组对话并梳理知识。"
                : "按学习目标推进路径、做题追踪掌握度与 24h 复测。")}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            to={`/subjects/${encodeURIComponent(workspace.subject_id)}`}
            className="mn-press button-secondary inline-flex h-8 items-center rounded-control px-3 text-[12px] font-medium"
          >
            完整档案
          </Link>
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            className="mn-press button-primary inline-flex h-8 items-center gap-1.5 rounded-control px-3 text-[12px] font-medium"
          >
            <Settings2 size={13} aria-hidden="true" />
            <span>自定义模块排版</span>
          </button>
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

      {activeModules.length > 0 ? (
        <div className="mn-stagger space-y-4">
          {activeModules.map((mod) => renderBlock(mod))}
        </div>
      ) : (
        <div className="rounded-panel border border-dashed border-control bg-right-pane p-6 text-center">
          <p className="text-[14px] text-text">当前所有模块已隐藏</p>
          <p className="mt-1 text-[12px] text-muted">点击右上角「自定义模块排版」重新开启需要的学习积木。</p>
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            className="button-secondary mt-3 inline-flex h-8 items-center gap-1.5 rounded-control px-3 text-[12px] font-medium"
          >
            <Settings2 size={13} aria-hidden="true" />
            自定义模块排版
          </button>
        </div>
      )}

      {notebookMode === "study" && (
        <NotebookSessionsList
          sessions={workspace.sessions}
          notesCount={workspace.notes_count}
          aiDraftNotesCount={workspace.ai_draft_notes_count}
        />
      )}

      <LayoutCustomizerDrawer
        open={drawerOpen}
        layout={workspace.layout}
        saving={savingLayout}
        onClose={() => setDrawerOpen(false)}
        onSave={async (nextLayout) => {
          await onSaveLayout(nextLayout);
          setDrawerOpen(false);
        }}
      />
    </div>
  );
}

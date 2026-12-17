import { BookOpen, Check, ClipboardCheck, FileText, GraduationCap, HelpCircle, ListChecks, PenTool } from "lucide-react";
import type { ChatSkill, Document } from "../../api/types";

export interface ComposerTrigger {
  kind: "slash" | "mention";
  query: string;
  start: number;
  end: number;
}

export interface SlashCommandItem {
  skill: ChatSkill;
  trigger: string;
  label: string;
  description: string;
  defaultPrompt: string;
}

export const SLASH_COMMANDS: readonly SlashCommandItem[] = [
  {
    skill: "draw",
    trigger: "/画图",
    label: "画图演示",
    description: "用可视化原理图或交互图示直观讲解",
    defaultPrompt: "请用可视化图示帮我讲解当前主题",
  },
  {
    skill: "quiz",
    trigger: "/出题",
    label: "出题自测",
    description: "基于当前资料或主题生成练习题并附解析",
    defaultPrompt: "请基于当前资料出 3 道练习题",
  },
  {
    skill: "summary",
    trigger: "/总结",
    label: "结构总结",
    description: "提炼核心要点、知识框架与易错点",
    defaultPrompt: "请帮我提炼当前内容的核心要点与结构框架",
  },
  {
    skill: "course",
    trigger: "/建课",
    label: "创建课程",
    description: "围绕主题设计循序渐进的学习课程大纲",
    defaultPrompt: "请帮我设计一门循序渐进的学习课程大纲",
  },
  {
    skill: "wrong_review",
    trigger: "/错题抽查",
    label: "错题抽查",
    description: "针对薄弱点与历史错题发起快速抽查",
    defaultPrompt: "请针对我的薄弱点和错题发起一轮抽查",
  },
];

export function getSlashCommand(skill: ChatSkill): SlashCommandItem {
  return SLASH_COMMANDS.find((item) => item.skill === skill) ?? SLASH_COMMANDS[0];
}

export type TriggerOption =
  | { kind: "command"; key: string; command: SlashCommandItem }
  | { kind: "subject"; key: string; subjectId: string; name: string; docIds: string[] }
  | { kind: "document"; key: string; document: Document };

export function detectComposerTrigger(text: string, cursor: number): ComposerTrigger | null {
  const before = text.slice(0, cursor);
  const match = /(^|\s)([/@])([^\s/@]*)$/.exec(before);
  if (!match) return null;
  const symbol = match[2];
  const query = match[3];
  const start = before.length - symbol.length - query.length;
  return {
    kind: symbol === "/" ? "slash" : "mention",
    query,
    start,
    end: cursor,
  };
}

export function buildTriggerOptions(
  trigger: ComposerTrigger | null,
  documents: Document[],
): TriggerOption[] {
  if (!trigger) return [];
  const q = trigger.query.trim().toLowerCase();

  if (trigger.kind === "slash") {
    return SLASH_COMMANDS.filter((cmd) => (
      !q
      || cmd.skill.includes(q)
      || cmd.trigger.toLowerCase().includes(q)
      || cmd.label.toLowerCase().includes(q)
      || cmd.description.toLowerCase().includes(q)
    )).map((command) => ({ kind: "command", key: `cmd-${command.skill}`, command }));
  }

  const subjectMap = new Map<string, { name: string; docIds: string[] }>();
  for (const doc of documents) {
    if (!doc.subject_id || !doc.subject_name) continue;
    const entry = subjectMap.get(doc.subject_id) ?? { name: doc.subject_name, docIds: [] };
    entry.docIds.push(doc.id);
    subjectMap.set(doc.subject_id, entry);
  }

  const subjectOptions: TriggerOption[] = [...subjectMap.entries()]
    .filter(([, info]) => !q || info.name.toLowerCase().includes(q))
    .slice(0, 4)
    .map(([subjectId, info]) => ({
      kind: "subject",
      key: `sub-${subjectId}`,
      subjectId,
      name: info.name,
      docIds: info.docIds,
    }));

  const docOptions: TriggerOption[] = documents
    .filter((doc) => (
      !q
      || doc.title.toLowerCase().includes(q)
      || (doc.subject_name?.toLowerCase().includes(q) ?? false)
    ))
    .slice(0, 8)
    .map((document) => ({ kind: "document", key: `doc-${document.id}`, document }));

  return [...subjectOptions, ...docOptions];
}

export function SlashSkillIcon({ skill, size = 14 }: { skill: ChatSkill; size?: number }) {
  if (skill === "draw") return <PenTool size={size} className="shrink-0 text-accent" aria-hidden="true" />;
  if (skill === "quiz") return <HelpCircle size={size} className="shrink-0 text-accent" aria-hidden="true" />;
  if (skill === "summary") return <ListChecks size={size} className="shrink-0 text-accent" aria-hidden="true" />;
  if (skill === "wrong_review") return <ClipboardCheck size={size} className="shrink-0 text-accent" aria-hidden="true" />;
  return <GraduationCap size={size} className="shrink-0 text-accent" aria-hidden="true" />;
}

export function ComposerTriggerMenu({
  trigger,
  options,
  activeIndex,
  scope,
  onHover,
  onSelect,
}: {
  trigger: ComposerTrigger;
  options: TriggerOption[];
  activeIndex: number;
  scope: string[];
  onHover: (index: number) => void;
  onSelect: (option: TriggerOption) => void;
}) {
  if (options.length === 0) return null;

  return (
    <div
      role="listbox"
      aria-label={trigger.kind === "slash" ? "快捷指令" : "选择资料或学科"}
      className="absolute inset-x-0 bottom-full z-30 mb-2 max-h-64 overflow-y-auto rounded-panel border border-line bg-ground p-1.5 shadow-float"
    >
      <div className="px-2 py-1 text-[11px] font-medium text-muted">
        {trigger.kind === "slash" ? "快捷指令 · Enter 选择" : "引用资料或学科范围 · Enter 加入"}
      </div>
      <ul className="space-y-0.5">
        {options.map((option, index) => {
          const active = index === activeIndex;
          const rowClass = `flex w-full items-center gap-2.5 rounded-control px-2.5 py-2 text-left text-[13px] transition-colors ${
            active ? "bg-active text-text" : "text-text hover:bg-surface"
          }`;

          if (option.kind === "command") {
            return (
              <li key={option.key} role="option" aria-selected={active}>
                <button
                  type="button"
                  onMouseDown={(e) => e.preventDefault()}
                  onMouseEnter={() => onHover(index)}
                  onClick={() => onSelect(option)}
                  className={rowClass}
                >
                  <SlashSkillIcon skill={option.command.skill} />
                  <span className="shrink-0 font-medium text-accent">{option.command.trigger}</span>
                  <span className="min-w-0 flex-1 truncate text-xs text-muted">{option.command.description}</span>
                </button>
              </li>
            );
          }

          if (option.kind === "subject") {
            const allSelected = option.docIds.every((id) => scope.includes(id));
            return (
              <li key={option.key} role="option" aria-selected={active}>
                <button
                  type="button"
                  onMouseDown={(e) => e.preventDefault()}
                  onMouseEnter={() => onHover(index)}
                  onClick={() => onSelect(option)}
                  className={rowClass}
                >
                  <BookOpen size={14} className="shrink-0 text-accent" aria-hidden="true" />
                  <span className="min-w-0 flex-1 truncate font-medium">学科：{option.name}</span>
                  <span className="shrink-0 text-[11px] text-muted">{option.docIds.length} 份资料</span>
                  {allSelected && <Check size={13} className="shrink-0 text-accent" aria-hidden="true" />}
                </button>
              </li>
            );
          }

          const selected = scope.includes(option.document.id);
          return (
            <li key={option.key} role="option" aria-selected={active}>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onMouseEnter={() => onHover(index)}
                onClick={() => onSelect(option)}
                className={rowClass}
              >
                <FileText size={14} className="shrink-0 text-muted" aria-hidden="true" />
                <span className="min-w-0 flex-1 truncate">{option.document.title}</span>
                {option.document.subject_name && (
                  <span className="shrink-0 rounded bg-surface px-1.5 py-0.5 text-[11px] text-muted">
                    {option.document.subject_name}
                  </span>
                )}
                {selected && <Check size={13} className="shrink-0 text-accent" aria-hidden="true" />}
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

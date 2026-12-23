import { Link } from "react-router-dom";
import {
  BookOpen,
  Camera,
  FileSpreadsheet,
  FileText,
  Layers,
  MessageSquare,
  RotateCcw,
  Upload,
} from "lucide-react";

interface ToolItem {
  id: string;
  label: string;
  hint: string;
  to: string;
  Icon: typeof Upload;
  toneClass: string;
}

const ALL_TOOLS: readonly ToolItem[] = [
  { id: "upload", label: "上传资料", hint: "PDF / 课件 / 讲义", to: "/library", Icon: Upload, toneClass: "text-accent" },
  { id: "ocr", label: "拍题答疑", hint: "截图识题与分步讲", to: "/ocr", Icon: Camera, toneClass: "text-amber" },
  { id: "mistakes", label: "错题复做", hint: "按遗忘曲线复测", to: "/practice?tab=review", Icon: RotateCcw, toneClass: "text-cinnabar" },
  { id: "cards", label: "复习卡片", hint: "轻量翻转记忆", to: "/cards", Icon: Layers, toneClass: "text-jade" },
  { id: "quiz", label: "生成练习", hint: "围绕考点即时出题", to: "/practice?tab=quiz", Icon: FileSpreadsheet, toneClass: "text-accent" },
  { id: "notes", label: "课程笔记", hint: "回顾与整理卡片", to: "/notes/archive", Icon: BookOpen, toneClass: "text-jade" },
  { id: "papers", label: "论文精读", hint: "结构拆解与对比", to: "/papers", Icon: FileText, toneClass: "text-amber" },
  { id: "chat", label: "自由对话", hint: "随时向 AI 导师提问", to: "/chat", Icon: MessageSquare, toneClass: "text-accent" },
];

function inferSubjectToolOrder(subjectName?: string | null): string[] {
  const name = (subjectName ?? "").toLowerCase();
  if (!name) return [];
  if (name.includes("英语") || name.includes("english")) {
    return ["cards", "quiz", "mistakes", "upload", "notes", "chat", "papers", "ocr"];
  }
  if (name.includes("数学") || name.includes("微积分") || name.includes("代数") || name.includes("概率") || name.includes("物理")) {
    return ["mistakes", "ocr", "quiz", "upload", "notes", "cards", "chat", "papers"];
  }
  if (name.includes("论文") || name.includes("科研") || name.includes("文献")) {
    return ["papers", "notes", "upload", "chat", "cards", "quiz", "mistakes", "ocr"];
  }
  return [];
}

interface HomeToolsGridProps {
  toolOrder?: string[];
  activeSubjectName?: string | null;
}

const TOOL_ID_ALIAS: Record<string, string> = {
  photo: "ocr",
  wrong: "mistakes",
  paper: "papers",
};

export function HomeToolsGrid({ toolOrder = [], activeSubjectName }: HomeToolsGridProps) {
  const normalizedOrder = toolOrder.map((id) => TOOL_ID_ALIAS[id] ?? id);
  const priorityOrder = normalizedOrder.length > 0 ? normalizedOrder : inferSubjectToolOrder(activeSubjectName);
  const rank = new Map(priorityOrder.map((id, index) => [id, index]));
  const sortedTools = [...ALL_TOOLS].sort((a, b) => {
    const ra = rank.get(a.id) ?? 99;
    const rb = rank.get(b.id) ?? 99;
    return ra - rb;
  });

  return (
    <section aria-label="常用学习工具">
      <div className="mb-2.5 flex items-center justify-between gap-2">
        <h2 className="font-sans text-[15px] font-semibold text-text">常用学习工具</h2>
        {activeSubjectName && (
          <span className="text-[12px] text-muted">已按「{activeSubjectName}」常用顺序排列</span>
        )}
      </div>

      <div className="mn-stagger grid grid-cols-2 overflow-hidden rounded-panel border border-line bg-ground md:grid-cols-4">
        {sortedTools.map(({ id, label, hint, to, Icon, toneClass }) => (
          <Link
            key={id}
            to={to}
            className="mn-press group flex items-center gap-2.5 border-b border-r border-rule px-3.5 py-3 transition-colors hover:bg-surface/75 [&:nth-child(2n)]:border-r-0 md:[&:nth-child(2n)]:border-r md:[&:nth-child(4n)]:border-r-0 [&:nth-last-child(-n+2)]:border-b-0 md:[&:nth-last-child(-n+4)]:border-b-0"
          >
            <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-control bg-right-pane ${toneClass}`}>
              <Icon size={15} aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <div className="truncate text-[13px] font-medium text-text group-hover:text-accent">
                {label}
              </div>
              <div className="truncate text-[11px] text-muted">{hint}</div>
            </div>
          </Link>
        ))}
      </div>
    </section>
  );
}

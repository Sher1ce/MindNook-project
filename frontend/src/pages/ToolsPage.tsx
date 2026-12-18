import { Link } from "react-router-dom";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Camera,
  FileSpreadsheet,
  FileText,
  Layers,
  MessageSquare,
  RotateCcw,
  Upload,
} from "lucide-react";
import { PageHeader } from "../components/PageHeader";

const TOOLS = [
  { id: "ocr", label: "拍题识图", hint: "上传或粘贴题目、板书与公式截图，识别并提问", to: "/ocr", Icon: Camera, toneClass: "text-amber bg-amber-soft" },
  { id: "upload", label: "资料库", hint: "导入 PDF / 课件 / 讲义并智能归类", to: "/library", Icon: Upload, toneClass: "text-accent bg-accent-soft" },
  { id: "quiz", label: "考试自测", hint: "围绕考点与资料范围即时生成模拟卷", to: "/practice?tab=quiz", Icon: FileSpreadsheet, toneClass: "text-accent bg-accent-soft" },
  { id: "mistakes", label: "错题复做", hint: "按遗忘曲线复测错题，巩固薄弱环节", to: "/practice?tab=review", Icon: RotateCcw, toneClass: "text-cinnabar bg-cinnabar-soft" },
  { id: "cards", label: "学习卡片", hint: "提炼重点问答，轻量翻转记忆", to: "/cards", Icon: Layers, toneClass: "text-jade bg-jade-soft" },
  { id: "notes", label: "课程笔记", hint: "回顾与整理课程草稿、定稿与工作区文件", to: "/notes/archive", Icon: BookOpen, toneClass: "text-jade bg-jade-soft" },
  { id: "papers", label: "论文精读", hint: "论文结构拆解、四阶段导读与多篇对比", to: "/papers", Icon: FileText, toneClass: "text-amber bg-amber-soft" },
  { id: "chat", label: "自由对话", hint: "随时向 AI 导师提问并关联学习资料", to: "/chat", Icon: MessageSquare, toneClass: "text-accent bg-accent-soft" },
] as const;

export function ToolsPage() {
  return (
    <>
      <div className="mb-4">
        <Link
          to="/"
          className="inline-flex h-8 items-center gap-1.5 rounded-control px-2 text-[13px] font-medium text-muted transition-colors hover:bg-surface hover:text-text"
        >
          <ArrowLeft size={14} aria-hidden="true" />
          <span>返回今天学什么</span>
        </Link>
      </div>
      <PageHeader title="学习工具" description="常用效率与辅助工具入口，点击直达对应工作区" />
      <ul
        aria-label="可用工具"
        className="grid grid-cols-1 overflow-hidden rounded-panel border border-line bg-ground sm:grid-cols-2"
      >
        {TOOLS.map(({ id, label, hint, to, Icon, toneClass }) => (
          <li
            key={id}
            className="border-b border-rule last:border-b-0 sm:border-r sm:[&:nth-child(2n)]:border-r-0 sm:[&:nth-last-child(-n+2)]:border-b-0"
          >
            <Link
              to={to}
              className="group flex min-h-16 items-center gap-3 px-4 py-3.5 transition-colors hover:bg-surface/75"
            >
              <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-control ${toneClass}`}>
                <Icon size={16} aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <h2 className="font-sans text-sm font-semibold text-text group-hover:text-accent">{label}</h2>
                <p className="mt-0.5 truncate text-xs text-muted">{hint}</p>
              </div>
              <ArrowRight size={15} aria-hidden="true" className="shrink-0 text-muted transition-colors group-hover:text-accent" />
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}

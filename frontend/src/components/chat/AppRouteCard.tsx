import { Link } from "react-router-dom";
import {
  Activity,
  ArrowUpRight,
  BookMarked,
  BookOpen,
  Brain,
  ClipboardCheck,
  FileText,
  FolderOpen,
  GitCompare,
  Layers,
  NotebookPen,
  ScanText,
  type LucideIcon,
} from "lucide-react";

interface RouteMeta {
  pattern: RegExp;
  label: string;
  Icon: LucideIcon;
}

const ROUTE_CATALOG: RouteMeta[] = [
  { pattern: /^\/papers\/compare$/i, label: "前往试卷对比", Icon: GitCompare },
  { pattern: /^\/papers$/i, label: "前往试卷分析", Icon: FileText },
  { pattern: /^\/knowledge\/heatmap$/i, label: "查看知识热力图", Icon: Activity },
  { pattern: /^\/knowledge$/i, label: "前往知识图谱", Icon: Activity },
  { pattern: /^\/courses\/[a-z0-9_-]+(?:\/lessons\/[a-z0-9_-]+)?$/i, label: "前往课程学习", Icon: BookOpen },
  { pattern: /^\/courses$/i, label: "浏览课程列表", Icon: BookOpen },
  { pattern: /^\/english$/i, label: "前往英语学习", Icon: BookMarked },
  { pattern: /^\/practice$/i, label: "前往练习与复习", Icon: ClipboardCheck },
  { pattern: /^\/library(?:\/document\/[a-z0-9_-]+)?$/i, label: "前往资料库", Icon: FolderOpen },
  { pattern: /^\/memories$/i, label: "查看学习记忆", Icon: Brain },
  { pattern: /^\/notes\/archive$/i, label: "前往笔记归档", Icon: NotebookPen },
  { pattern: /^\/subjects(?:\/[a-z0-9_-]+)?$/i, label: "前往学科管理", Icon: Layers },
  { pattern: /^\/ocr$/i, label: "前往图文识别", Icon: ScanText },
  { pattern: /^\/cards$/i, label: "前往知识卡片", Icon: Layers },
];

export const INTERNAL_ROUTE_SOURCE =
  "\\/(?:papers\\/compare|papers|knowledge\\/heatmap|courses\\/[a-z0-9_-]+(?:\\/lessons\\/[a-z0-9_-]+)?|english|practice|library(?:\\/document\\/[a-z0-9_-]+)?|memories|notes\\/archive|subjects(?:\\/[a-z0-9_-]+)?|ocr|cards)(?:\\?[a-z0-9_=&%.-]+)?";

export function normalizeAppRoute(value: unknown): string | undefined {
  if (typeof value !== "string") return undefined;
  const trimmed = value.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//")) return undefined;
  try {
    const parsed = new URL(trimmed, "https://mindnook.local");
    if (parsed.origin !== "https://mindnook.local") return undefined;
    const cleanPath = parsed.pathname.replace(/\/+$/, "") || "/";
    const matched = ROUTE_CATALOG.find((item) => item.pattern.test(cleanPath));
    if (!matched) return undefined;
    return `${cleanPath}${parsed.search}${parsed.hash}`;
  } catch {
    return undefined;
  }
}

export function resolveRouteMeta(path: string): RouteMeta {
  const cleanPath = path.split(/[?#]/)[0].replace(/\/+$/, "") || "/";
  return ROUTE_CATALOG.find((item) => item.pattern.test(cleanPath))
    ?? { pattern: /.*/, label: "前往功能页", Icon: ArrowUpRight };
}

export function AppRouteCard({
  to,
  label,
  title,
}: {
  to: string;
  label?: string;
  title?: string;
}) {
  const meta = resolveRouteMeta(to);
  const Icon = meta.Icon;
  const trimmedLabel = label?.trim();
  const displayLabel = trimmedLabel && !trimmedLabel.startsWith("/")
    ? trimmedLabel
    : title
      ? `${meta.label} · ${title}`
      : meta.label;

  return (
    <Link
      to={to}
      className="my-1.5 inline-flex min-h-10 max-w-full items-center gap-2 rounded-control border border-line bg-surface px-3 py-2 text-[13px] font-medium text-accent no-underline transition-colors hover:border-accent hover:bg-active focus-visible:outline focus-visible:outline-accent"
    >
      <Icon size={15} className="shrink-0" aria-hidden="true" />
      <span className="min-w-0 break-words">{displayLabel}</span>
      <ArrowUpRight size={14} className="shrink-0" aria-hidden="true" />
    </Link>
  );
}

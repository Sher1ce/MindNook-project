import { Link } from "react-router-dom";
import { ScanText, ArrowRight } from "lucide-react";
import { PageHeader } from "../components/PageHeader";

export function ToolsPage() {
  return <>
    <PageHeader title="工具" description="处理学习资料的常用工具" />
    <ul aria-label="可用工具" className="border-y border-line">
      <li>
        <Link to="/ocr" className="group flex min-h-14 items-center gap-3 px-2 py-3 transition-colors hover:bg-surface sm:px-3">
          <ScanText size={18} aria-hidden="true" className="shrink-0 text-muted" />
          <div className="min-w-0 flex-1 sm:flex sm:items-baseline sm:gap-4">
            <h2 className="shrink-0 text-base font-semibold text-text">识图</h2>
            <p className="text-sm text-muted">识别图片中的文字、公式与题目</p>
          </div>
          <ArrowRight size={16} aria-hidden="true" className="shrink-0 text-muted group-hover:text-accent" />
        </Link>
      </li>
    </ul>
  </>;
}

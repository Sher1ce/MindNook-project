import { Link } from "react-router-dom";
import { ScanText, ArrowRight } from "lucide-react";
import { PageHeader } from "../components/PageHeader";

export function ToolsPage() {
  return <>
    <PageHeader title="工具" description="处理学习资料的常用工具" />
    <Link to="/ocr" className="b-card b-card-hover flex max-w-xl items-center gap-4 p-6">
      <ScanText size={20} aria-hidden="true" />
      <div className="min-w-0 flex-1"><h2 className="text-base font-medium">识图</h2><p className="mt-2 text-sm text-muted">识别图片中的文字、公式与题目</p></div>
      <ArrowRight size={16} aria-hidden="true" />
    </Link>
  </>;
}

import { useEffect, useRef, useState } from "react";
import { Download } from "lucide-react";
import { api } from "../../api/client";
import type { LearningReport } from "../../api/types";
import { Button } from "../Button";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { Modal } from "../Modal";
import { Skeleton } from "../Skeleton";
import { useToast } from "../Toast";

export function LearningReportPanel({ subjectId, onClose }: {
  subjectId: string;
  onClose: () => void;
}) {
  const [range, setRange] = useState("30");
  const [report, setReport] = useState<LearningReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [exporting, setExporting] = useState(false);
  const exportController = useRef<AbortController | null>(null);
  const toast = useToast();

  useEffect(() => {
    const controller = new AbortController();
    setExporting(false);
    setLoading(true);
    setReport(null);
    setError("");
    const end = new Date(Date.now() + 8 * 60 * 60 * 1000);
    const start = new Date(end);
    start.setUTCDate(start.getUTCDate() - (Number(range) - 1));
    api.learningReport(subjectId, start.toISOString().slice(0, 10), end.toISOString().slice(0, 10), controller.signal)
      .then(result => {
        if (!controller.signal.aborted) setReport(result);
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "报告加载失败，请重试。");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => {
      controller.abort();
      exportController.current?.abort();
    };
  }, [subjectId, range, retry]);

  function download() {
    if (!report || loading || error) return;
    const url = URL.createObjectURL(new Blob([report.markdown], { type: "text/markdown;charset=utf-8" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = report.filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function downloadPdf() {
    if (!report || loading || error || exporting) return;
    const controller = new AbortController();
    exportController.current = controller;
    setExporting(true);
    try {
      const result = await api.learningReportPdf(subjectId, report.stats.since, report.stats.until, controller.signal);
      if (controller.signal.aborted) return;
      const url = URL.createObjectURL(result.blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = report.filename.replace(/\.md$/i, `.${result.extension}`);
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      if (result.extension === "html") {
        toast("未找到 Edge，已下载 HTML 报告；可用浏览器打开后打印为 PDF。", "success");
      }
    } catch (cause) {
      if (!controller.signal.aborted) toast(cause instanceof Error ? cause.message : "PDF 导出失败，请重试。");
    } finally {
      if (!controller.signal.aborted) setExporting(false);
    }
  }

  return (
    <Modal title="导出学习报告" onClose={onClose}>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <label className="flex flex-col gap-2 text-sm text-muted">
          时间范围
          <select
            aria-label="时间范围"
            className="min-h-11 rounded-control border border-control bg-ground px-3 text-base text-text"
            value={range}
            onChange={event => { setRange(event.target.value); setReport(null); setLoading(true); }}
          >
            <option value="7">近 7 天</option>
            <option value="30">近 30 天</option>
            <option value="365">全部</option>
          </select>
        </label>
        <p className="text-sm text-muted">按北京时间统计，全部最多包含近 365 天。</p>
      </div>
      <section className="mt-4" aria-label="学习报告预览" aria-busy={loading}>
        {loading && <Skeleton rows={3} label="正在生成学习报告预览" />}
        {!loading && error && (
          <div role="alert" className="rounded-panel border border-line p-4">
            <p className="break-words text-sm text-negative">{error}</p>
            <Button className="mt-4 min-h-11" variant="secondary" onClick={() => setRetry(value => value + 1)}>
              重试
            </Button>
          </div>
        )}
        {!loading && !error && report && (
          <div className="max-h-[45vh] overflow-auto rounded-panel border border-line bg-surface p-4 [&_th]:whitespace-nowrap" tabIndex={0}>
            <MarkdownAnswer content={report.markdown} />
          </div>
        )}
      </section>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-4">
        <p className="text-sm text-muted" role="status">{exporting ? "正在生成 PDF，最多需要 60 秒。" : "可保存为 Markdown 或 PDF 文件。"}</p>
        <div className="flex flex-wrap gap-3">
          <Button className="min-h-11" variant="secondary" disabled={loading || !!error || !report} onClick={download}>
            <Download size={16} aria-hidden="true" />
            下载 .md
          </Button>
          <Button className="min-h-11" busy={exporting} disabled={loading || !!error || !report} onClick={downloadPdf}>
            <Download size={16} aria-hidden="true" />
            {exporting ? "正在导出…" : "下载 PDF"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

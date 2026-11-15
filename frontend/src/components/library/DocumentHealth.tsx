import { useState } from "react";
import { AlertTriangle, CheckCircle2, Scissors, ShieldCheck } from "lucide-react";
import type { DocumentDetail } from "../../api/types";
import { cleanSummary, healthItems, OCR_UNCERTAIN_LIMIT, type CleanSummary } from "../../utils/documentHealth";
import { Badge } from "../Badge";

const statusLabel: Record<DocumentDetail["status"], string> = { ready: "已就绪", processing: "处理中", failed: "解析失败" };
const statusTone: Record<DocumentDetail["status"], "positive" | "warning" | "negative"> = {
  ready: "positive", processing: "warning", failed: "negative",
};

function Metric({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-[13px] text-muted">{label}</dt>
      <dd className="num mt-0.5 break-words text-sm text-text">{value}</dd>
      {hint && <p className="mt-0.5 text-[13px] text-muted">{hint}</p>}
    </div>
  );
}

/** 清洗统计块：数字来自后端 clean_stats；没有就明确说「未启用」，不显示假 0。 */
function CleanBlock({ clean }: { clean: CleanSummary | null }) {
  const [openPositions, setOpenPositions] = useState(false);
  if (!clean) {
    return (
      <section aria-labelledby="health-clean-title" className="rounded-panel border border-line bg-ground p-4">
        <h2 id="health-clean-title" className="flex items-center gap-2 text-sm font-medium text-text">
          <Scissors size={15} aria-hidden="true" className="text-muted" />清洗统计
        </h2>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          这份资料还没有净化稿（老数据未回填）。当前展示原文；等后端回填清洗层后，这里会显示删除的 emoji / 页眉页脚与未识别字形数。
        </p>
      </section>
    );
  }
  const removed = clean.emoji + clean.decor + clean.headers;
  return (
    <section aria-labelledby="health-clean-title" className="rounded-panel border border-line bg-ground p-4">
      <h2 id="health-clean-title" className="flex items-center gap-2 text-sm font-medium text-text">
        <Scissors size={15} aria-hidden="true" className="text-muted" />清洗统计
      </h2>
      <dl className="mt-3 grid min-w-0 grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4">
        <Metric label="删除 emoji" value={`${clean.emoji}`} />
        <Metric label="删除装饰/颜文字" value={`${clean.decor}`} />
        <Metric label="去页眉页脚" value={`${clean.headers}`} />
        <Metric label="未识别字形" value={`${clean.glyphs}`} hint={clean.glyphs > OCR_UNCERTAIN_LIMIT ? `超过 ${OCR_UNCERTAIN_LIMIT} 处` : undefined} />
      </dl>
      <p className="num mt-3 text-[13px] text-muted">
        共删除 {removed} 处装饰 · 字数 {clean.charsBefore.toLocaleString()} → {clean.charsAfter.toLocaleString()}
      </p>
      {clean.positions.length > 0 && (
        <div className="mt-2">
          <button
            type="button"
            aria-expanded={openPositions}
            onClick={() => setOpenPositions((value) => !value)}
            className="inline-flex min-h-9 items-center text-[13px] text-accent underline underline-offset-4"
          >
            {openPositions ? "收起未识别字形位置" : `查看 ${clean.positions.length} 处未识别字形位置`}
          </button>
          {openPositions && (
            <ul className="mt-2 max-h-56 space-y-1 overflow-y-auto rounded-row bg-surface px-3 py-2 text-[13px] leading-5">
              {clean.positions.map((position, index) => (
                <li key={`${position.page}-${position.line}-${position.column}-${index}`} className="num break-words text-muted">
                  {position.page !== null ? `第 ${position.page} 页 ` : ""}
                  {position.line !== null ? `第 ${position.line} 行 ` : ""}
                  {position.column !== null ? `第 ${position.column} 列` : ""}
                  <span className="ml-2 text-warning">{position.glyph}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}

const levelTone: Record<"ok" | "warn" | "bad", "positive" | "warning" | "negative"> = {
  ok: "positive", warn: "warning", bad: "negative",
};

/** L1 体检区：基础信息 / 清洗统计 / 异常提示，三块封顶。 */
export function DocumentHealth({
  document, linkedPoints, duplicate,
}: {
  document: DocumentDetail;
  linkedPoints: number;
  duplicate: boolean;
}) {
  const clean = cleanSummary(document.clean_stats);
  const issues = healthItems(document, { clean, linkedPoints, duplicate });

  return (
    <div className="space-y-4">
      <section aria-labelledby="health-base-title" className="rounded-panel border border-line bg-ground p-4">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <ShieldCheck size={15} aria-hidden="true" className="text-muted" />
          <h2 id="health-base-title" className="min-w-0 flex-1 text-sm font-medium text-text">基础</h2>
          <Badge tone={statusTone[document.status]}>{statusLabel[document.status]}</Badge>
          <Badge>{document.source_type}</Badge>
        </div>
        <dl className="mt-3 grid min-w-0 grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3 lg:grid-cols-5">
          <Metric label="片段数" value={document.chunk_count.toLocaleString()} />
          <Metric label="字符数" value={document.char_count.toLocaleString()} />
          <Metric label="学科" value={document.subject_name?.trim() || "未分类"} />
          <Metric label="讲次" value={document.chapter_name?.trim() || "未分讲次"} />
          <Metric label="导入时间" value={new Date(document.created_at).toLocaleDateString("zh-CN")} />
        </dl>
        {document.tags.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1">{document.tags.map((tag) => <Badge key={tag}>{tag}</Badge>)}</div>
        )}
      </section>

      <CleanBlock clean={clean} />

      <section aria-labelledby="health-issues-title" className="rounded-panel border border-line bg-ground p-4">
        <h2 id="health-issues-title" className="flex items-center gap-2 text-sm font-medium text-text">
          <AlertTriangle size={15} aria-hidden="true" className="text-muted" />异常提示
        </h2>
        {issues.length === 0 ? (
          <p className="mt-2 flex items-start gap-2 text-[13px] leading-6 text-muted">
            <CheckCircle2 size={15} aria-hidden="true" className="mt-0.5 shrink-0 text-positive" />
            <span className="min-w-0 break-words">没发现影响使用的问题：片段、知识点关联和归类都正常。</span>
          </p>
        ) : (
          <ul className="mt-2 space-y-2">
            {issues.map((issue) => (
              <li key={issue.key} className="flex min-w-0 flex-wrap items-start gap-2 text-[13px] leading-6">
                <Badge tone={levelTone[issue.level]}>{issue.label}</Badge>
                <span className="min-w-0 flex-1 break-words text-muted">{issue.detail}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

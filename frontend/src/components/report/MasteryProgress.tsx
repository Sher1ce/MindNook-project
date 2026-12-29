import { Link } from "react-router-dom";
import type { WisdomReportPayload } from "../../api/types";
import { masteryStatuses } from "../MasteryStatusBadge";

export function MasteryProgress({ report }: { report: WisdomReportPayload }) {
  const points = report.knowledge_points;
  const counts = masteryStatuses.map((_, i) => points.filter(p => p.mastery_level === i).length);
  const due = report.summary.due_retest_count;
  const next = points.find(p => p.status === "disputed") ?? points.find(p => p.mastery_level === 2);
  const review = "/review" + (report.subject_id ? "?subject_id=" + encodeURIComponent(report.subject_id) : "");
  return (
    <section aria-label="掌握分布和下一步" className="grid gap-5 rounded-panel border border-line bg-ground p-4 sm:grid-cols-2">
      <div>
        <h2 className="mb-3 text-[15px] font-semibold text-text">六档掌握分布 · {points.length} 个知识点</h2>
        {points.length ? masteryStatuses.map((label, i) => (
          <div key={label} className="flex items-center gap-3 text-[13px] text-text">
            <span className="w-20">{label}</span>
            <svg aria-hidden="true" className="h-2 min-w-0 flex-1 rounded-full" viewBox="0 0 100 1" preserveAspectRatio="none">
              <rect width="100" height="1" className="fill-current text-surface" />
              <rect width={100 * counts[i] / points.length} height="1" className={i >= 3 ? "fill-current text-jade" : "fill-current text-accent"} />
            </svg>
            <span className="num w-10 text-right">{counts[i]}</span>
          </div>
        )) : <p className="text-sm text-muted">还没有知识点记录。先选一章课件，定一个能用题目检验的目标。</p>}
      </div>
      <div className="self-center space-y-2">
        <h3 className="text-sm font-semibold text-text">{due ? "先复习到期的 " + due + " 题" : points.length ? "试试不看提示做一道题" : "从第一份课件开始"}</h3>
        <p className="break-words text-[13px] leading-6 text-muted">
          {due ? "先独立作答，再对照之前的错误，看看哪一步还会卡住。"
            : next ? "建议练习「" + next.name + "」。换一道同类题，检查自己能否独立完成。"
            : points.length ? "完成后隔几天再试一次，看看能否记住解题方法。" : "例如，上传高数讲义，写下“我想独立判断何时用分部积分”。"}
        </p>
        <Link className="inline-block text-sm font-medium text-accent underline underline-offset-4"
          to={due ? review : points.length ? "/practice?tab=quiz" : "/courses"}>
          {due ? "打开错题复习" : points.length ? "去选择练习" : "打开我的课程"} →
        </Link>
      </div>
    </section>
  );
}

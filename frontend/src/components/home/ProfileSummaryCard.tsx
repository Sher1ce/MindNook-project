import { Link } from "react-router-dom";
import { ArrowRight, CheckCircle2, Flame, ShieldAlert, Target } from "lucide-react";
import type { HomeProfileSummary } from "../../api/types";
import { CountUpNumber } from "../ui/MotionPrimitives";

interface ProfileSummaryCardProps {
  summary: HomeProfileSummary;
}

export function ProfileSummaryCard({ summary }: ProfileSummaryCardProps) {
  const { self_reported: self, evidence } = summary;

  return (
    <aside
      aria-label="我的学习画像摘要"
      className="flex flex-col justify-between rounded-panel border border-line bg-right-pane p-4 lg:col-span-1"
    >
      <div>
        <div className="flex items-center justify-between gap-2 border-b border-rule pb-2.5">
          <h2 className="font-sans text-[13px] font-semibold text-text">我的学习画像</h2>
          <Link
            to="/report"
            className="inline-flex items-center gap-0.5 text-[12px] font-medium text-accent hover:underline"
          >
            完整画像
            <ArrowRight size={12} aria-hidden="true" />
          </Link>
        </div>

        {/* 自述目标 */}
        <div className="mt-3">
          <div className="flex items-center gap-1 text-[11px] font-medium text-muted">
            <Target size={11} aria-hidden="true" />
            <span>自述目标</span>
          </div>
          <dl className="mt-1.5 space-y-1.5 rounded-row border border-line bg-ground px-3 py-2 text-[12px]">
            <div className="flex items-center justify-between gap-2">
              <dt className="text-muted">我的目标</dt>
              <dd className="truncate font-medium text-text">{self.goal_label}</dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-muted">教学偏好</dt>
              <dd className="truncate font-medium text-text">{self.teaching_preference_label}</dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-muted">每日节奏</dt>
              <dd className="num font-medium text-accent">{self.daily_budget_minutes} 分钟</dd>
            </div>
          </dl>
        </div>

        {/* 真实证据 */}
        <div className="mt-3.5">
          <div className="flex items-center gap-1 text-[11px] font-medium text-muted">
            <Flame size={11} aria-hidden="true" />
            <span>真实证据</span>
          </div>
          <div className="mt-1.5 grid grid-cols-2 gap-2">
            <Link
              to="/practice?tab=review"
              className="mn-card-lift mn-press flex flex-col rounded-row border border-line bg-ground px-2.5 py-2 hover:border-cinnabar/50"
            >
              <span className="inline-flex items-center gap-1 text-[11px] text-muted">
                <ShieldAlert size={11} className="text-cinnabar" aria-hidden="true" />
                到期复测
              </span>
              <span className="num mt-1 inline-flex w-fit items-center rounded-full bg-cinnabar-soft px-2 py-0.5 text-[12px] font-semibold text-cinnabar">
                <CountUpNumber value={evidence.due_retest_count} suffix=" 项" />
              </span>
            </Link>

            <Link
              to="/report"
              className="mn-card-lift mn-press flex flex-col rounded-row border border-line bg-ground px-2.5 py-2 hover:border-jade/50"
            >
              <span className="inline-flex items-center gap-1 text-[11px] text-muted">
                <CheckCircle2 size={11} className="text-jade" aria-hidden="true" />
                近期跃迁
              </span>
              <span className="num mt-1 inline-flex w-fit items-center rounded-full bg-jade-soft px-2 py-0.5 text-[12px] font-semibold text-jade">
                <CountUpNumber value={evidence.recent_promotion_count} suffix=" 项" />
              </span>
            </Link>
          </div>

          {(evidence.weak_points.length > 0 || evidence.recent_promotions.length > 0) && (
            <div className="mt-2.5 flex flex-wrap gap-1">
              {evidence.weak_points.slice(0, 2).map((point) => (
                <span
                  key={`weak-${point}`}
                  className="max-w-full truncate rounded-full bg-cinnabar-soft px-2 py-0.5 text-[11px] text-cinnabar"
                  title={`待巩固：${point}`}
                >
                  待巩固 · {point}
                </span>
              ))}
              {evidence.recent_promotions.slice(0, 2).map((point) => (
                <span
                  key={`promo-${point}`}
                  className="max-w-full truncate rounded-full bg-jade-soft px-2 py-0.5 text-[11px] text-jade"
                  title={`已晋级：${point}`}
                >
                  已晋级 · {point}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="mt-3 border-t border-rule pt-2.5 text-[11px] text-muted">
        仅独立作答与跨时复测推进掌握度，自评不替代证据。
      </div>
    </aside>
  );
}

import { useEffect, useState } from "react";
import { Award, CheckCircle2, Download, Flame, Share2, Sparkles } from "lucide-react";
import { api } from "../../api/client";
import type { CheckinPoster, CheckinSummary } from "../../api/types";
import { Button } from "../Button";
import { Modal } from "../Modal";
import { useToast } from "../Toast";

const WEEKDAYS = ["日", "一", "二", "三", "四", "五", "六"];

function dayLabel(isoDate: string): string {
  const parts = isoDate.split("-").map(Number);
  if (parts.length !== 3) return "";
  const dt = new Date(parts[0], parts[1] - 1, parts[2]);
  return WEEKDAYS[dt.getDay()] ?? "";
}

function drawPosterPng(poster: CheckinPoster): string | null {
  const canvas = document.createElement("canvas");
  canvas.width = 960;
  canvas.height = 1200;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;

  const grad = ctx.createLinearGradient(0, 0, 960, 1200);
  grad.addColorStop(0, "#184d27");
  grad.addColorStop(0.55, "#1f6132");
  grad.addColorStop(1, "#133a1e");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 960, 1200);

  ctx.fillStyle = "rgba(255,255,255,0.06)";
  ctx.beginPath();
  ctx.arc(840, 140, 210, 0, Math.PI * 2);
  ctx.fill();
  ctx.beginPath();
  ctx.arc(110, 1080, 170, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = "rgba(255,255,255,0.96)";
  ctx.beginPath();
  ctx.roundRect(56, 56, 848, 1088, 36);
  ctx.fill();

  ctx.fillStyle = "#14801b";
  ctx.font = "600 28px 'Instrument Sans', 'Microsoft YaHei', sans-serif";
  ctx.fillText("MindNook · 学习打卡周报", 104, 134);

  ctx.fillStyle = "#637259";
  ctx.font = "400 22px 'Instrument Sans', 'Microsoft YaHei', sans-serif";
  ctx.fillText(`${poster.since} — ${poster.until}`, 104, 174);

  ctx.fillStyle = "#1f241b";
  ctx.font = "700 84px 'Instrument Sans', 'Microsoft YaHei', sans-serif";
  ctx.fillText(`${poster.current_streak}`, 104, 294);
  const streakWidth = ctx.measureText(`${poster.current_streak}`).width;
  ctx.font = "500 28px 'Instrument Sans', 'Microsoft YaHei', sans-serif";
  ctx.fillStyle = "#515f47";
  ctx.fillText("天连续学习", 118 + streakWidth, 286);

  const metrics: [string, string][] = [
    ["近 7 天活跃", `${poster.total_active_days} 天`],
    ["作答题量", `${poster.question_count} 题`],
    ["正确率", poster.accuracy_rate !== null ? `${Math.round(poster.accuracy_rate)}%` : "—"],
    ["新掌握知识点", `${poster.new_independent_points + poster.new_proficient_points} 个`],
  ];
  metrics.forEach(([label, val], idx) => {
    const col = idx % 2;
    const row = Math.floor(idx / 2);
    const x = 104 + col * 384;
    const y = 348 + row * 144;
    ctx.fillStyle = "#f2f7ec";
    ctx.beginPath();
    ctx.roundRect(x, y, 360, 120, 20);
    ctx.fill();
    ctx.fillStyle = "#515f47";
    ctx.font = "500 22px 'Instrument Sans', 'Microsoft YaHei', sans-serif";
    ctx.fillText(label, x + 28, y + 46);
    ctx.fillStyle = "#1f241b";
    ctx.font = "700 38px 'Instrument Sans', 'Microsoft YaHei', sans-serif";
    ctx.fillText(val, x + 28, y + 96);
  });

  ctx.fillStyle = "#515f47";
  ctx.font = "600 22px 'Instrument Sans', 'Microsoft YaHei', sans-serif";
  ctx.fillText("近 7 天节奏", 104, 680);
  const days = poster.calendar.slice(-7);
  days.forEach((day, i) => {
    const x = 104 + i * 108;
    const y = 706;
    ctx.fillStyle = day.checked_in ? "#14801b" : "#e5eee0";
    ctx.beginPath();
    ctx.roundRect(x, y, 88, 88, 20);
    ctx.fill();
    ctx.fillStyle = day.checked_in ? "#ffffff" : "#6b7962";
    ctx.font = "600 24px 'Instrument Sans', 'Microsoft YaHei', sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(`周${dayLabel(day.date)}`, x + 44, y + 52);
  });
  ctx.textAlign = "left";

  const quote = poster.highlight_quote || "把零散的资料，沉淀成真正掌握的知识。";
  ctx.fillStyle = "#eff5e7";
  ctx.beginPath();
  ctx.roundRect(104, 838, 752, 164, 22);
  ctx.fill();
  ctx.fillStyle = "#1f241b";
  ctx.font = "500 25px 'Instrument Sans', 'Microsoft YaHei', sans-serif";
  const maxChars = 24;
  const line1 = quote.slice(0, maxChars);
  const line2 = quote.length > maxChars ? quote.slice(maxChars, maxChars * 2) : "";
  ctx.fillText(`“${line1}${line2 ? "" : "”"}`, 136, 902);
  if (line2) ctx.fillText(`${line2}”`, 136, 944);

  ctx.fillStyle = "#7a8970";
  ctx.font = "400 20px 'Instrument Sans', 'Microsoft YaHei', sans-serif";
  ctx.fillText("mindnook.cn · 你的专属 AI 学习空间", 104, 1088);
  return canvas.toDataURL("image/png");
}

export function CheckinCard({
  xp,
  xpGoal,
  fallbackStreak,
  fallbackWeekDays,
}: {
  xp: number;
  xpGoal: number;
  fallbackStreak: number;
  fallbackWeekDays: number;
}) {
  const toast = useToast();
  const [summary, setSummary] = useState<CheckinSummary | null>(null);
  const [poster, setPoster] = useState<CheckinPoster | null>(null);
  const [posterOpen, setPosterOpen] = useState(false);
  const [loadingPoster, setLoadingPoster] = useState(false);

  useEffect(() => {
    let active = true;
    void api.checkinSummary(7)
      .then((res) => { if (active) setSummary(res); })
      .catch(() => { if (active) setSummary(null); });
    return () => { active = false; };
  }, []);

  async function openPoster() {
    setPosterOpen(true);
    if (poster) return;
    setLoadingPoster(true);
    try {
      const data = await api.checkinPoster(7);
      setPoster(data);
    } catch (err) {
      toast(err);
      setPosterOpen(false);
    } finally {
      setLoadingPoster(false);
    }
  }

  function handleDownloadPoster() {
    if (!poster) return;
    const dataUrl = drawPosterPng(poster);
    if (!dataUrl) {
      toast("当前浏览器暂不支持导出海报图片", "error");
      return;
    }
    const link = document.createElement("a");
    link.href = dataUrl;
    link.download = `MindNook-学习打卡-${poster.until}.png`;
    link.click();
    toast("已保存学习打卡海报", "success");
  }

  const streak = summary?.current_streak ?? fallbackStreak;
  const activeDays = summary?.total_active_days ?? fallbackWeekDays;
  const todayDone = summary?.today_checked_in ?? xp > 0;
  const xpPct = Math.min(100, Math.round((xp / Math.max(1, xpGoal)) * 100));
  const recentDays = summary?.calendar.slice(-7) ?? [];

  return (
    <section className="border-b border-line/70 pb-4">
      <div className="mb-2 flex items-center justify-between gap-2">
        <span className="flex items-center gap-1 text-[11px] font-medium uppercase tracking-wide text-muted">
          <Flame size={12} className="text-accent" /> 每日打卡
        </span>
        <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${
          todayDone ? "bg-accent/12 text-accent" : "bg-surface text-muted"
        }`}>
          {todayDone && <CheckCircle2 size={11} aria-hidden="true" />}
          {todayDone ? "今日已打卡" : "今日待打卡"}
        </span>
      </div>

      <div className="flex items-baseline justify-between gap-2">
        <p className="num text-lg font-semibold text-text">
          {streak} <span className="text-xs font-normal text-muted">天连续 · 本周 {activeDays} 天</span>
        </p>
        <span className="num text-[11px] text-muted">{xp}/{xpGoal} XP</span>
      </div>

      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-ground">
        <div className="h-full rounded-full bg-accent transition-all duration-300" style={{ width: `${xpPct}%` }} />
      </div>

      {recentDays.length > 0 && (
        <div className="mt-3 grid grid-cols-7 gap-1" aria-label="近 7 天打卡记录">
          {recentDays.map((day) => {
            const intense = day.activity_count >= 5;
            return (
              <div
                key={day.date}
                title={`${day.date}：${day.checked_in ? `活跃 ${day.activity_count} 次` : "未打卡"}`}
                className="flex flex-col items-center gap-1"
              >
                <span
                  className={`flex h-6 w-6 items-center justify-center rounded-md text-[10px] font-semibold transition-colors ${
                    day.checked_in
                      ? intense
                        ? "bg-accent text-accent-ink shadow-sm"
                        : "bg-accent/20 text-accent"
                      : "border border-line bg-ground text-muted/70"
                  }`}
                >
                  {dayLabel(day.date)}
                </span>
              </div>
            );
          })}
        </div>
      )}

      <button
        type="button"
        onClick={() => void openPoster()}
        className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-control border border-line bg-ground px-2.5 py-1.5 text-xs font-medium text-text transition-colors hover:border-accent hover:text-accent"
      >
        <Share2 size={12} aria-hidden="true" />
        生成学习打卡海报
      </button>

      {posterOpen && (
        <Modal title="MindNook 学习打卡海报" onClose={() => setPosterOpen(false)}>
          {loadingPoster || !poster ? (
            <p className="py-10 text-center text-sm text-muted">正在生成你的专属学习海报…</p>
          ) : (
            <div className="space-y-4">
              <div className="overflow-hidden rounded-panel border border-accent/25 bg-gradient-to-br from-accent/12 via-ground to-canvas p-5 shadow-card">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <img src="/icon.svg" alt="" aria-hidden="true" width={24} height={24} className="rounded" />
                    <span className="text-sm font-semibold text-text">MindNook 学习周报</span>
                  </div>
                  <span className="num text-xs text-muted">{poster.since} ~ {poster.until}</span>
                </div>

                <div className="mt-4 flex items-end justify-between gap-4">
                  <div>
                    <p className="text-xs text-muted">当前连续打卡</p>
                    <p className="num text-4xl font-bold tracking-tight text-accent">
                      {poster.current_streak}
                      <span className="ml-1 text-sm font-normal text-text">天</span>
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="inline-flex items-center gap-1 rounded-full bg-ground px-2.5 py-1 text-xs font-medium text-text shadow-sm">
                      <Award size={13} className="text-accent" aria-hidden="true" />
                      历史最长 {poster.longest_streak} 天
                    </p>
                  </div>
                </div>

                <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                  <div className="rounded-row border border-line/80 bg-ground/90 p-2.5">
                    <p className="text-[11px] text-muted">近 7 天活跃</p>
                    <p className="num mt-0.5 text-base font-semibold text-text">{poster.total_active_days} 天</p>
                  </div>
                  <div className="rounded-row border border-line/80 bg-ground/90 p-2.5">
                    <p className="text-[11px] text-muted">作答题量</p>
                    <p className="num mt-0.5 text-base font-semibold text-text">{poster.question_count} 题</p>
                  </div>
                  <div className="rounded-row border border-line/80 bg-ground/90 p-2.5">
                    <p className="text-[11px] text-muted">判分正确率</p>
                    <p className="num mt-0.5 text-base font-semibold text-text">
                      {poster.accuracy_rate !== null ? `${Math.round(poster.accuracy_rate)}%` : "—"}
                    </p>
                  </div>
                  <div className="rounded-row border border-line/80 bg-ground/90 p-2.5">
                    <p className="text-[11px] text-muted">新攻克要点</p>
                    <p className="num mt-0.5 text-base font-semibold text-accent">
                      +{poster.new_independent_points + poster.new_proficient_points}
                    </p>
                  </div>
                </div>

                {poster.subject_breakdown.length > 0 && (
                  <div className="mt-4 space-y-1.5">
                    <p className="text-[11px] font-medium text-muted">本周投入学科</p>
                    <div className="flex flex-wrap gap-1.5">
                      {poster.subject_breakdown.slice(0, 5).map((sub) => (
                        <span
                          key={sub.subject_id}
                          className="inline-flex items-center gap-1 rounded-full border border-line bg-ground px-2.5 py-0.5 text-xs text-text"
                        >
                          <Sparkles size={11} className="text-accent" aria-hidden="true" />
                          {sub.name}
                          <span className="num text-muted">· {sub.activity_count}次</span>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {poster.highlight_quote && (
                  <blockquote className="mt-4 rounded-row border-l-2 border-accent bg-ground/80 px-3 py-2 text-xs leading-relaxed text-muted">
                    “{poster.highlight_quote}”
                  </blockquote>
                )}
              </div>

              <div className="flex justify-end gap-2">
                <Button variant="secondary" onClick={() => setPosterOpen(false)}>关闭</Button>
                <Button onClick={handleDownloadPoster}>
                  <Download size={14} aria-hidden="true" />
                  保存海报 PNG
                </Button>
              </div>
            </div>
          )}
        </Modal>
      )}
    </section>
  );
}

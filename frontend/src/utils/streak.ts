// 学习激励的本地记录：连续学习天数、本周学习天数与今日 XP。
// 数据只保存在浏览器 localStorage，不依赖后端；用于资料库首页的闯关卡片。
// 学习日按北京时间划分，与后端 /today 的口径一致。

const KEY = "ai_learner.streak.v1";

interface StreakRecord {
  /** 访问过的学习日（yyyy-mm-dd，去重排序）。 */
  dates: string[];
  /** 每个学习日累计的 XP。 */
  xp: Record<string, number>;
}

function todayISO(): string {
  const now = new Date();
  const offset = now.getTimezoneOffset();
  const beijing = new Date(now.getTime() + (offset + 8 * 60) * 60000);
  return beijing.toISOString().slice(0, 10);
}

function addDaysISO(iso: string, delta: number): string {
  const [year, month, day] = iso.split("-").map(Number);
  const date = new Date(Date.UTC(year, month - 1, day + delta));
  return date.toISOString().slice(0, 10);
}

function readRecord(): StreakRecord {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (raw && typeof raw === "object") {
      const record = raw as Partial<StreakRecord>;
      const dates = Array.isArray(record.dates) ? record.dates.filter((d): d is string => typeof d === "string") : [];
      const xp = record.xp && typeof record.xp === "object" ? record.xp : {};
      return { dates, xp };
    }
  } catch {
    // 存储不可用时仍按空记录工作。
  }
  return { dates: [], xp: {} };
}

function writeRecord(record: StreakRecord): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(record));
  } catch {
    // 存储不可用时放弃持久化，不影响本次显示。
  }
}

/** 记录今天的访问，返回连续学习天数与本周学习天数。 */
export function touchToday(): { streak: number; weekDays: number } {
  const record = readRecord();
  const today = todayISO();
  const dates = new Set(record.dates);
  dates.add(today);
  const sorted = [...dates].sort();

  let streak = 0;
  let cursor = today;
  while (dates.has(cursor)) {
    streak += 1;
    cursor = addDaysISO(cursor, -1);
  }

  const todayWeekday = new Date(`${today}T00:00:00Z`).getUTCDay();
  const daysSinceMonday = (todayWeekday + 6) % 7;
  let weekDays = 0;
  for (let i = 0; i <= daysSinceMonday; i++) {
    if (dates.has(addDaysISO(today, -i))) weekDays += 1;
  }

  writeRecord({ ...record, dates: sorted });
  return { streak: Math.max(1, streak), weekDays: Math.max(1, weekDays) };
}

export const DAILY_XP_GOAL = 50;

export function readTodayXp(): number {
  const xp = readRecord().xp[todayISO()];
  return typeof xp === "number" && Number.isFinite(xp) ? Math.max(0, Math.round(xp)) : 0;
}

export function addTodayXp(amount: number): number {
  const record = readRecord();
  const today = todayISO();
  const xp = { ...record.xp, [today]: Math.max(0, (record.xp[today] ?? 0) + amount) };
  writeRecord({ ...record, xp });
  return xp[today];
}

/** 本周目标：7 天里打卡 5 天即达标。 */
export const WEEK_GOAL = 5;

export interface WeekActivityDay {
  /** yyyy-mm-dd */
  iso: string;
  /** 周一…周日 */
  label: string;
  active: boolean;
  isToday: boolean;
}

export interface WeekActivity {
  days: WeekActivityDay[];
  /** 本周已打卡天数。 */
  checked: number;
  /** 是否已有任何打卡数据；无数据时前端展示占位样式。 */
  hasData: boolean;
  /** 是否达到 WEEK_GOAL。 */
  reached: boolean;
}

/** 读取本周（周一至周日）的打卡圆点数据；无记录时返回全空的占位周。 */
export function readWeekActivity(): WeekActivity {
  const record = readRecord();
  const dates = new Set(record.dates);
  const today = todayISO();
  const weekday = new Date(`${today}T00:00:00Z`).getUTCDay();
  const monday = addDaysISO(today, -((weekday + 6) % 7));
  const labels = ["一", "二", "三", "四", "五", "六", "日"];
  const days = labels.map((label, index) => {
    const iso = addDaysISO(monday, index);
    return { iso, label, active: dates.has(iso), isToday: iso === today };
  });
  const checked = days.filter((day) => day.active).length;
  return { days, checked, hasData: record.dates.length > 0, reached: checked >= WEEK_GOAL };
}

// 共享类型：checkin 域（S4 每日打卡与学习海报）。

export interface CheckinDay {
  date: string;
  checked_in: boolean;
  activity_count: number;
}

export interface CheckinSubject {
  subject_id: string;
  name: string;
  activity_count: number;
  active_days: number;
}

export interface CheckinSummary {
  since: string;
  until: string;
  today_checked_in: boolean;
  current_streak: number;
  longest_streak: number;
  total_active_days: number;
  calendar: CheckinDay[];
  subject_breakdown: CheckinSubject[];
}

export interface CheckinPoster extends CheckinSummary {
  question_count: number;
  graded_count: number;
  correct_count: number;
  accuracy_rate: number | null;
  new_independent_points: number;
  new_proficient_points: number;
  highlight_quote: string;
}

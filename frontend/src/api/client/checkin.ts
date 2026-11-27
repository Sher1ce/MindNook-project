import type { CheckinPoster, CheckinSummary } from "../types";
import { request } from "./core";

export const checkinApi = {
  checkinSummary: (days = 7) =>
    request<CheckinSummary>(`/api/checkin/summary?days=${encodeURIComponent(String(days))}`),
  checkinPoster: (days = 7) =>
    request<CheckinPoster>(`/api/checkin/poster?days=${encodeURIComponent(String(days))}`),
};

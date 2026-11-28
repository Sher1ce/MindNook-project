import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";
import type { AnomalyKind, DocumentFilters, DocumentSort, StatusFilter } from "../../utils/documentGroups";

export function useLibraryFilters(setCreatingChapter: (value: boolean) => void) {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const tag = params.get("tag") ?? "";
  const subjectId = params.get("subject") || undefined;
  const categoryId = params.get("category") || undefined;
  const chapterId = params.get("chapter") ?? "";
  const requestedDocument = params.get("document");
  // 分组列表的筛选/排序进 URL：详情页返回时靠 from 原样复原，链接也可分享。
  const statusFilter = (params.get("status") ?? "") as StatusFilter;
  const typeFilter = params.get("type") ?? "";
  const anomalies = (params.get("anomaly") ?? "").split(",").filter(Boolean) as AnomalyKind[];
  const sort = (params.get("sort") ?? "recent") as DocumentSort;

  const filter = useCallback((key: string, value: string) => {
    if (key === "subject") setCreatingChapter(false);
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        // 学科 / 分类是两个互斥的浏览维度：任一为空（「全部资料」）也回到全局。
        if (key === "subject") {
          next.delete("chapter");
          next.delete("category");
        }
        if (key === "category") {
          next.delete("subject");
          next.delete("chapter");
        }
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );
  }, [setParams, setCreatingChapter]);

  function setLibraryParam(key: string, value: string) {
    setParams((old) => {
      const next = new URLSearchParams(old);
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    }, { replace: true });
  }
  // 默认排序不写进 URL，保持链接干净。
  const setSort = (value: DocumentSort) => setLibraryParam("sort", value === "recent" ? "" : value);
  function clearSearchFilters() {
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        next.delete("q");
        next.delete("tag");
        return next;
      },
      { replace: true },
    );
  }

  // 三个筛选项必须一次性写进 URL：分三次 setParams 会各自从旧参数重建，互相覆盖。
  function applyFilters(next: DocumentFilters) {
    setParams((old) => {
      const params = new URLSearchParams(old);
      const put = (key: string, value: string) => { if (value) params.set(key, value); else params.delete(key); };
      put("status", next.status);
      put("type", next.type);
      put("anomaly", next.anomalies.join(","));
      return params;
    }, { replace: true });
  }

  const resetFilters = () => {
    setParams((old) => {
      const next = new URLSearchParams(old);
      ["status", "type", "anomaly"].forEach((key) => next.delete(key));
      return next;
    }, { replace: true });
  };
  const activeFilterCount = (statusFilter ? 1 : 0) + (typeFilter ? 1 : 0) + anomalies.length;

  return {
    q, tag, subjectId, categoryId, chapterId, requestedDocument,
    statusFilter, typeFilter, anomalies, sort, activeFilterCount,
    filter, setSort, applyFilters, resetFilters, clearSearchFilters,
  };
}

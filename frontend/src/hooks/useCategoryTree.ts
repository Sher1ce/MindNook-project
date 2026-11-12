import { useCallback, useEffect, useState } from "react";
import { categoryTree, type CategoryNode } from "../api/categories";

/**
 * 资料库分类树数据：一次取全量（含聚合计数），写操作后调用 reload 刷新。
 * loading 只在首次/无数据时参与骨架展示；loaded 供「按分类加载资料」判断是否可以开始请求。
 */
export function useCategoryTree() {
  const [categories, setCategories] = useState<CategoryNode[]>([]);
  const [loading, setLoading] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0);

  const reload = useCallback(() => setVersion((value) => value + 1), []);

  useEffect(() => {
    let live = true;
    setLoading(true);
    void categoryTree(true, 12)
      .then((data) => {
        if (!live) return;
        setCategories(Array.isArray(data.items) ? data.items : []);
        setError("");
      })
      .catch((cause) => {
        if (!live) return;
        setError(cause instanceof Error ? cause.message : "分类加载失败，请重试。");
      })
      .finally(() => {
        if (!live) return;
        setLoading(false);
        setLoaded(true);
      });
    return () => { live = false; };
  }, [version]);

  return { categories, loading, loaded, error, reload };
}

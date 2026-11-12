import { listDocuments, request } from "./client";
import type { Document, Subject } from "./types";

/** 后端 GET /api/subjects 在 S2 起额外返回 category_id；旧接口字段保持不变。 */
export type CategorizedSubject = Subject & { category_id?: string | null };

/** S2 分类树节点（邻接表；children 按 depth 返回，include_counts 时带聚合计数）。 */
export interface CategoryNode {
  id: string;
  parent_id: string | null;
  name: string;
  sort: number;
  note: string | null;
  created_at: string;
  updated_at: string;
  children: CategoryNode[];
  has_children: boolean;
  children_truncated: boolean;
  direct_subject_count?: number;
  subject_count?: number;
  doc_count?: number;
  document_count?: number;
  course_count?: number;
}

export interface CategoryTree {
  items: CategoryNode[];
  total?: number;
  offset?: number;
  limit?: number;
  has_more?: boolean;
  next_offset?: number;
  node_count?: number;
  truncated?: boolean;
  unassigned_subject_count?: number | null;
}

type CategoryRow = Pick<CategoryNode, "id" | "parent_id" | "name" | "sort" | "note">;
const json = (method: string, body?: unknown): RequestInit => ({
  method,
  ...(body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
});
const id = encodeURIComponent;

/** 前端一次取全量（后端默认 depth=2，这里加深到配置上限 12）。 */
export const categoryTree = (includeCounts = true, depth = 12) => {
  const query = new URLSearchParams({ include_counts: String(includeCounts), depth: String(depth) });
  return request<CategoryTree>(`/categories/tree?${query}`);
};

export const createCategory = (body: { parent_id?: string | null; name: string; note?: string | null }) =>
  request<CategoryRow>("/categories", json("POST", body));
export const updateCategory = (key: string, body: { name?: string; note?: string | null; sort?: number }) =>
  request<CategoryRow>(`/categories/${id(key)}`, json("PATCH", body));
export const moveCategory = (key: string, parentId: string | null) =>
  request<CategoryRow>(`/categories/${id(key)}/move`, json("POST", { parent_id: parentId }));
export const deleteCategory = (key: string) =>
  request<{ ok: boolean }>(`/categories/${id(key)}`, { method: "DELETE" });
export const assignSubjectCategory = (subjectId: string, categoryId: string | null) =>
  request<{ ok: boolean; subject_ids: string[]; category_id: string | null }>(
    "/categories/assign", json("POST", { subject_id: subjectId, category_id: categoryId }),
  );

/**
 * 分类筛选的资料：把分类子树下的学科 id 用逗号连成 key，逐学科取回后按 id 去重，
 * 保持与服务端 subject_id 筛选一致（含搜索 / 标签参数）。
 */
export async function documentsForSubjects(subjectKey: string, q: string, tag: string): Promise<Document[]> {
  const ids = subjectKey ? subjectKey.split(",") : [];
  if (!ids.length) return [];
  const groups = await Promise.all(ids.map((subjectId) => listDocuments({ q, tag, subjectId })));
  return [...new Map(groups.flat().map((doc) => [doc.id, doc])).values()];
}

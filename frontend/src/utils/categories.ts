import type { CategoryNode, CategorizedSubject } from "../api/categories";

export interface FlatCategory {
  node: CategoryNode;
  depth: number;
}

/** 深度优先展开整棵树，供下拉选择与查找使用。 */
export function flattenCategories(nodes: CategoryNode[], depth = 0, output: FlatCategory[] = []): FlatCategory[] {
  for (const node of nodes) {
    output.push({ node, depth });
    flattenCategories(node.children, depth + 1, output);
  }
  return output;
}

export function findCategory(nodes: CategoryNode[], id: string | null | undefined): CategoryNode | null {
  if (!id) return null;
  for (const node of nodes) {
    if (node.id === id) return node;
    const found = findCategory(node.children, id);
    if (found) return found;
  }
  return null;
}

/** 从根到目标节点的路径（含目标），用于展开祖先。 */
export function categoryPath(nodes: CategoryNode[], id: string, trail: CategoryNode[] = []): CategoryNode[] {
  for (const node of nodes) {
    const next = [...trail, node];
    if (node.id === id) return next;
    const found = categoryPath(node.children, id, next);
    if (found.length) return found;
  }
  return [];
}

/** 节点自身及全部子孙的 id。 */
export function categorySubtreeIds(node: CategoryNode): string[] {
  return [node.id, ...node.children.flatMap(categorySubtreeIds)];
}

/** 分类子树下已挂载的学科 id（含子分类）。 */
export function categorySubjectIds(node: CategoryNode, subjects: CategorizedSubject[]): string[] {
  const scope = new Set(categorySubtreeIds(node));
  return subjects.filter((subject) => subject.category_id && scope.has(subject.category_id)).map((subject) => subject.id);
}

export function categoryCounts(node: CategoryNode): { subjects: number; documents: number; courses: number } {
  return {
    subjects: node.subject_count ?? 0,
    documents: node.document_count ?? node.doc_count ?? 0,
    courses: node.course_count ?? 0,
  };
}

/** 根节点的合计计数（「全部资料」用）。 */
export function rootCounts(nodes: CategoryNode[]): { subjects: number; documents: number; courses: number } {
  return nodes.reduce((total, node) => {
    const own = categoryCounts(node);
    return {
      subjects: total.subjects + own.subjects,
      documents: total.documents + own.documents,
      courses: total.courses + own.courses,
    };
  }, { subjects: 0, documents: 0, courses: 0 });
}

/** 移动目标候选：排除自身与整棵子树，可选根级（null 由调用方额外提供）。 */
export function movableTargets(nodes: CategoryNode[], id: string): FlatCategory[] {
  const target = findCategory(nodes, id);
  const blocked = new Set(target ? categorySubtreeIds(target) : [id]);
  return flattenCategories(nodes).filter((entry) => !blocked.has(entry.node.id));
}

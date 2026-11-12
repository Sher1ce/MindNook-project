import { useThemeCopy } from "../../hooks/useTheme";
import { Button } from "../Button";
import { EmptyState } from "../EmptyState";

/** 资料列表空态：区分「分类缺学科」「分类缺资料」「搜索无结果」和真正的空书架。 */
export function LibraryEmptyState({
  categoryName, categoryEmpty, hasCategory, filtered,
  onClearSearch, onClearCategory, onUpload, onCreateSubject,
}: {
  categoryName?: string;
  categoryEmpty: boolean;
  hasCategory: boolean;
  filtered: boolean;
  onClearSearch: () => void;
  onClearCategory: () => void;
  onUpload: () => void;
  onCreateSubject: () => void;
}) {
  const copy = useThemeCopy();
  if (categoryEmpty) {
    return (
      <EmptyState
        title={`「${categoryName ?? "该分类"}」下还没有学科`}
        description="在分类树的「未分类学科」里归类，或先新建学科再归到这个分类。"
        action={<Button variant="secondary" onClick={onCreateSubject}>新建学科</Button>}
      />
    );
  }
  return (
    <EmptyState
      title={filtered ? "没有匹配的资料" : hasCategory ? "这个分类下还没有资料" : "开始建立你的资料库"}
      description={filtered ? "换个关键词或标签再试试" : hasCategory ? "换个分类看看，或返回全部资料。" : copy.empty}
      action={filtered
        ? <Button variant="secondary" onClick={onClearSearch}>清除筛选</Button>
        : hasCategory
          ? <Button variant="secondary" onClick={onClearCategory}>返回全部资料</Button>
          : <Button onClick={onUpload}>上传资料</Button>}
    />
  );
}

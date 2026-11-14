// Domain: assets - subject detail views and resource state.
import { Button } from "../../components/Button";
import { EmptyState } from "../../components/EmptyState";
import { ResourceState } from "./ResourceState";
import type { SubjectData } from "./useSubjectData";
import type { RefObject } from "react";
import type { DocumentDetail } from "../../api/types";
import { SubjectDocumentRow } from "../../components/subject/SubjectDocumentRow";

type Props = {
documents: SubjectData["documents"]; busy: string; setImporting: (value: boolean) => void; fileInput: RefObject<HTMLInputElement>; perform: (label: string, action: () => Promise<void>) => Promise<void>; setPreview: (value: DocumentDetail) => void;
};

export function SubjectDocumentsTab({ documents, busy, setImporting, fileInput, perform, setPreview }: Props) {
  return (
    <section id="subject-documents" aria-label="资料">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-medium">学科资料</h2>
        <Button
          className="min-h-11"
          variant="ghost"
          disabled={!!busy}
          onClick={() => setImporting(true)}
        >
          粘贴文本导入
        </Button>
      </div>
      <ResourceState {...documents}>
        {!documents.data?.length ? (
          <EmptyState
            title="还没有学习资料"
            description="导入讲义、教材或笔记，再从资料中生成知识点与课程。"
            action={<Button variant="secondary" disabled={!!busy} onClick={() => fileInput.current?.click()}>上传资料</Button>}
          />
        ) : (
          <ul className="divide-y divide-line rounded-panel border border-line bg-ground">
            {documents.data.map((document) => <SubjectDocumentRow key={document.id} document={document} busy={!!busy} perform={perform} onPreview={setPreview} />)}
          </ul>
        )}
      </ResourceState>
    </section>
  );
}

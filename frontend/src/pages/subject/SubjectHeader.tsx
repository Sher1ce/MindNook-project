// Domain: assets - subject detail views and resource state.
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Button } from "../../components/Button";
import { PageHeader } from "../../components/PageHeader";
import type { SubjectData } from "./useSubjectData";
import type { SubjectTab } from "./SubjectTabs";

type Props = {
  documents: SubjectData["documents"];
  knowledge: SubjectData["knowledge"];
  courses: SubjectData["courses"];
  due: SubjectData["due"];
  subject: NonNullable<SubjectData["subject"]["data"]>;
  uploadButton: ReactNode; children: ReactNode; busy: string; generateKnowledge: () => void; generateQuiz: () => void; requireDocuments: (action: () => void) => void; setWizard: (value: boolean) => void; setImporting: (value: boolean) => void; setTab: (tab: SubjectTab) => void;
};

export function SubjectHeader({ subject, documents, knowledge, courses, due, uploadButton, children, busy, generateKnowledge, generateQuiz, requireDocuments, setWizard, setImporting, setTab }: Props) {
  const stats = [
    {
      label: "资料数",
      value: documents.data?.length ?? subject.document_count,
      error: documents.error,
      loading: documents.loading,
      reload: documents.reload,
    },
    {
      label: "知识点数",
      value: knowledge.data?.length,
      error: knowledge.error,
      loading: knowledge.loading,
      reload: knowledge.reload,
    },
    {
      label: "课程数",
      value: courses.data?.length,
      error: courses.error,
      loading: courses.loading,
      reload: courses.reload,
    },
    {
      label: "到期复习数",
      value: due.data,
      error: due.error,
      loading: due.loading,
      reload: due.reload,
    },
  ];

  return (
    <>
      <PageHeader
        title={subject.name}
        description={
          subject.description ||
          "导入这门学科的资料，逐步建立知识点与课程。"
        }
        backTo="/subjects"
        breadcrumbs={<Link to="/subjects" className="text-accent">学科档案</Link>}
        primaryAction={uploadButton}
        overflowActions={<>
          <Button variant="ghost" disabled={!!busy || documents.loading} onClick={generateKnowledge}>生成知识点</Button>
          <Button variant="ghost" disabled={!!busy || documents.loading} onClick={() => requireDocuments(() => setWizard(true))}>生成课程</Button>
          <Button variant="ghost" disabled={!!busy || documents.loading} onClick={generateQuiz}>生成自测</Button>
          <Button variant="ghost" disabled={!!busy} onClick={() => setImporting(true)}>导入文本</Button>
          <Button variant="ghost" onClick={() => setTab("learning")}>学习方式</Button>
        </>}
      />
      {children}
      <dl className="mb-6 grid grid-cols-2 gap-4 rounded-panel border border-line bg-ground p-4 sm:grid-cols-4 sm:p-6">
        {stats.map((stat) => (
          <div key={stat.label} className="min-w-0">
            <dt className="text-sm text-muted">{stat.label}</dt>
            <dd className="num mt-2 text-2xl text-text">
              {stat.loading ? (
                <span className="text-sm text-muted">加载中…</span>
              ) : stat.error ? (
                <button
                  className="min-h-11 text-sm text-negative underline"
                  title={stat.error}
                  onClick={() => void stat.reload()}
                >
                  加载失败，重试
                </button>
              ) : (
                (stat.value ?? "—")
              )}
            </dd>
          </div>
        ))}
      </dl>
    </>
  );
}

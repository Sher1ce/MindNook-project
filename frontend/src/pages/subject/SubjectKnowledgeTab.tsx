// Domain: assets - subject detail views and resource state.
import { Button } from "../../components/Button";
import { EmptyState } from "../../components/EmptyState";
import { ResourceState } from "./ResourceState";
import type { SubjectData } from "./useSubjectData";
import { UnderstandingState } from "../../components/UnderstandingState";

type Props = {
knowledge: SubjectData["knowledge"]; documents: SubjectData["documents"]; busy: string; generateKnowledge: () => void; setPointId: (id: string) => void;
};

export function SubjectKnowledgeTab({ knowledge, documents, busy, generateKnowledge, setPointId }: Props) {
  return (
    <section id="subject-knowledge" aria-label="知识点">
      <h2 className="mb-4 text-lg font-medium">知识点与理解状态</h2>
      <ResourceState {...knowledge}>
        {!knowledge.data?.length ? (
          <EmptyState
            title="还没有知识点"
            description="从已解析的资料提炼知识点，通过学习证据记录六档掌握状态。"
            action={
              <Button
                className="min-h-11"
                variant="secondary"
                disabled={!!busy || documents.loading}
                onClick={generateKnowledge}
              >
                从资料生成
              </Button>
            }
          />
        ) : (
          <ul className="divide-y divide-line rounded-panel border border-line bg-ground">
            {knowledge.data.map((point) => (
              <li
                key={point.id}
                className="flex min-w-0 flex-wrap items-center justify-between gap-4 p-4"
              >
                <div className="min-w-0 flex-1">
                  <button
                    className="min-h-11 break-words text-left text-base font-medium text-accent hover:underline"
                    onClick={() => setPointId(point.id)}
                  >
                    {point.name}
                  </button>
                  <p className="break-words text-sm text-muted">
                    {point.summary || "点击查看解析与来源资料"}
                  </p>
                </div>
                <UnderstandingState
                  status={point.understanding_status}
                  mastery={point.mastery}
                />
              </li>
            ))}
          </ul>
        )}
      </ResourceState>
    </section>
  );
}

// Domain: assets - subject detail views and resource state.
import { Button } from "../../components/Button";
import { EmptyState } from "../../components/EmptyState";
import { ResourceState } from "./ResourceState";
import type { SubjectData } from "./useSubjectData";
import type { ArchiveJob } from "../../api/types";
import { archiveMarkdownUrl } from "../../api/client";
import { archiveStatus } from "../../components/ArchiveDialog";

type Props = {
archives: SubjectData["archives"]; documents: SubjectData["documents"]; busy: string; generateArchive: () => void; setArchiveJob: (job: ArchiveJob) => void;
};

export function SubjectArchivesTab({ archives, documents, busy, generateArchive, setArchiveJob }: Props) {
  return (
    <section id="subject-archives" aria-label="归档历史">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-medium">归档历史</h2>
        <Button
          className="min-h-11"
          variant="secondary"
          disabled={!!busy || documents.loading}
          onClick={generateArchive}
        >
          生成学科归档
        </Button>
      </div>
      <ResourceState {...archives}>
        {!archives.data?.length ? (
          <EmptyState
            title="还没有学科归档"
            description="将这门学科的资料汇总成归档，保留每次生成的历史记录。"
            action={
              <Button
                className="min-h-11"
                variant="secondary"
                disabled={!!busy || documents.loading}
                onClick={generateArchive}
              >
                生成归档
              </Button>
            }
          />
        ) : (
          <>
            <p className="mb-3 text-sm text-muted">
              显示最近最多 20 条归档任务，可查看内容与生成进度。
            </p>
            <ul className="divide-y divide-line rounded-panel border border-line bg-ground">
              {archives.data.map((job) => (
                <li
                  key={job.id}
                  className="flex flex-wrap items-center justify-between gap-4 p-4"
                >
                  <div>
                    <p className="num text-sm">
                      {new Date(job.created_at).toLocaleString("zh-CN")}
                    </p>
                    <p className="mt-1 text-sm text-muted">
                      {archiveStatus[job.status]} · {job.doc_count} 份资料
                    </p>
                    {job.error && (
                      <p className="mt-1 break-words text-sm text-negative">
                        {job.error}
                      </p>
                    )}
                  </div>
                  <div className="flex gap-2">
                    <Button
                      className="min-h-11"
                      variant="secondary"
                      onClick={() => setArchiveJob(job)}
                    >
                      查看归档
                    </Button>
                    {job.status === "ready" && (
                      <a
                        className="inline-flex min-h-11 items-center px-3 text-sm text-accent hover:underline"
                        href={archiveMarkdownUrl(job.id)}
                        download
                      >
                        下载
                      </a>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
      </ResourceState>
    </section>
  );
}

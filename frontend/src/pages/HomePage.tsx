import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, FileText } from "lucide-react";
import { api } from "../api/client";
import type { Course, Document, Stats, WordbookStats } from "../api/types";
import { AssistantHints } from "../components/assistant/AssistantHints";
import { HomeFocusHero } from "../components/home/HomeFocusHero";
import { HomeOverview } from "../components/home/HomeOverview";
import { PendingPanel } from "../components/home/PendingPanel";
import { OnboardingGuide } from "../components/OnboardingGuide";
import { PageHeader } from "../components/PageHeader";
import { SubjectModal } from "../components/SubjectModal";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";

/** 首页（/）：今日学习聚焦台，只呈现今天该学什么与关键待办，不堆叠全库管理控件。 */
export function HomePage() {
  const navigate = useNavigate();
  useQuickAskRegister(null);
  const [courses, setCourses] = useState<Course[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [statsChecked, setStatsChecked] = useState(false);
  const [knowledgeCount, setKnowledgeCount] = useState<number | null>(null);
  const [wordbookStats, setWordbookStats] = useState<WordbookStats | null>(null);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [subjectCount, setSubjectCount] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [creatingSubject, setCreatingSubject] = useState(false);

  const loadHome = useCallback(async () => {
    setLoading(true);
    const [docsRes, subjectsRes, coursesRes, statsRes, kpRes, wbRes] = await Promise.allSettled([
      api.listDocuments(),
      api.listSubjects(),
      api.courses(),
      api.stats(),
      api.listKnowledgePoints(),
      api.wordbookStats(),
    ]);
    if (docsRes.status === "fulfilled") setDocuments(docsRes.value);
    if (subjectsRes.status === "fulfilled") setSubjectCount(subjectsRes.value.length);
    if (coursesRes.status === "fulfilled") setCourses(coursesRes.value);
    if (statsRes.status === "fulfilled") setStats(statsRes.value);
    if (kpRes.status === "fulfilled") setKnowledgeCount(kpRes.value.length);
    if (wbRes.status === "fulfilled") setWordbookStats(wbRes.value);
    setStatsChecked(true);
    setLoading(false);
  }, []);

  useEffect(() => { void loadHome(); }, [loadHome]);

  const pendingConfirm = documents.filter((d) => d.needs_confirmation || d.classification?.needs_confirmation).length;
  const failedDocs = documents.filter((d) => d.status === "failed").length;
  const recentDocs = [...documents]
    .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
    .slice(0, 3);

  return (
    <>
      <PageHeader
        title="首页"
        description="今天该学什么、从哪继续"
        secondaryActions={
          <Link to="/library" className="button-secondary inline-flex min-h-11 items-center justify-center rounded-control px-4 py-2 text-sm font-medium">
            前往资料库
          </Link>
        }
      />
      <OnboardingGuide
        documentCount={stats?.documents ?? null}
        subjectCount={subjectCount}
        loading={loading || !statsChecked}
        onCreateSubject={() => setCreatingSubject(true)}
        onImport={() => navigate("/library", { state: { onboardingImport: true } })}
      />
      <HomeFocusHero courses={courses} />
      <HomeOverview stats={stats} statsChecked={statsChecked} knowledgeCount={knowledgeCount} wordbookStats={wordbookStats} />
      <AssistantHints />
      <PendingPanel
        reviewDue={stats?.review_due ?? 0}
        pendingConfirm={pendingConfirm}
        failedDocuments={failedDocs}
      />
      <section aria-labelledby="home-recent-docs" className="rounded-panel border border-line bg-ground p-5">
        <div className="mb-3 flex items-center justify-between gap-3">
          <h2 id="home-recent-docs" className="text-base font-semibold text-text">最近资料</h2>
          <Link to="/library" className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
            管理全部资料（{documents.length}）<ArrowRight size={13} aria-hidden="true" />
          </Link>
        </div>
        {!recentDocs.length ? (
          <p className="text-sm text-muted">
            还没有导入学习资料，前往<Link to="/library" className="mx-1 text-accent underline">资料库</Link>上传讲义、PDF 或笔记即可开始学习。
          </p>
        ) : (
          <ul className="divide-y divide-line">
            {recentDocs.map((doc) => (
              <li key={doc.id} className="flex min-w-0 items-center justify-between gap-3 py-2.5">
                <Link
                  to={`/library/document/${encodeURIComponent(doc.id)}`}
                  title={doc.title}
                  className="flex min-w-0 flex-1 items-center gap-2.5 text-sm font-medium text-text hover:text-accent hover:underline"
                >
                  <FileText size={15} className="shrink-0 text-muted" aria-hidden="true" />
                  <span className="min-w-0 truncate">{doc.title}</span>
                </Link>
                <span className="shrink-0 text-xs text-muted">
                  {doc.status === "ready" ? "已就绪" : doc.status === "failed" ? "解析失败" : "处理中"}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
      {creatingSubject && (
        <SubjectModal
          onClose={() => setCreatingSubject(false)}
          onSaved={() => { setCreatingSubject(false); void loadHome(); }}
        />
      )}
    </>
  );
}

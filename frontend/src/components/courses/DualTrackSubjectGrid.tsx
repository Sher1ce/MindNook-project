import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, BookMarked, Layers, Plus } from "lucide-react";
import { api, detectSubjectTrackType } from "../../api/client";
import type { Subject } from "../../api/types";
import { englishStageLabel } from "../onboarding/onboardingOptions";
import { readStoredStage } from "./subjectWorkspaceFallback";

/**
 * 双轨学科工作区目录：展示在「我的课程」页上方，区分「通识精装专题」与「自定义学科」，
 * 点击直达 /courses/:subjectId 学科工作区。
 */
export function DualTrackSubjectGrid() {
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let alive = true;
    const load = () => {
      void api
        .listSubjects()
        .then((list) => {
          if (alive) setSubjects(list);
        })
        .catch(() => undefined)
        .finally(() => {
          if (alive) setLoaded(true);
        });
    };
    load();
    window.addEventListener("mindnook:subjects-changed", load);
    return () => {
      alive = false;
      window.removeEventListener("mindnook:subjects-changed", load);
    };
  }, []);

  if (!loaded || subjects.length === 0) return null;

  const generalSubjects = subjects.filter((s) => detectSubjectTrackType(s.name) !== "custom");
  const customSubjects = subjects.filter((s) => detectSubjectTrackType(s.name) === "custom");

  return (
    <section aria-label="双轨学科工作区" className="mb-7 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-sans text-[15px] font-semibold text-text">在学学科工作区</h2>
          <p className="text-[12px] text-muted">通识精装专题与自定义积木排版学科，点选即可进入专属工作区</p>
        </div>
        <Link
          to="/subjects"
          className="inline-flex h-7 items-center gap-1 rounded-control border border-line bg-ground px-2.5 text-[12px] text-muted transition-colors hover:border-control hover:text-text"
        >
          <Plus size={12} aria-hidden="true" />
          管理学科
        </Link>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {generalSubjects.map((subject) => {
          const track = detectSubjectTrackType(subject.name);
          const isEnglish = track === "general_english";
          const stage = isEnglish ? (readStoredStage(subject.id) ?? "cet4") : null;
          return (
            <Link
              key={subject.id}
              to={`/courses/${encodeURIComponent(subject.id)}`}
              className="group relative flex flex-col justify-between overflow-hidden rounded-panel border border-line bg-ground p-4 transition-colors hover:border-accent/50"
            >
              <span
                aria-hidden="true"
                className={`absolute inset-x-0 top-0 h-[2.5px] ${isEnglish ? "bg-amber" : "bg-accent"}`}
              />
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">
                    <BookMarked size={11} aria-hidden="true" />
                    通识专题
                  </span>
                  {stage && (
                    <span className="rounded-full bg-amber-soft px-2 py-0.5 text-[11px] font-medium text-amber">
                      {englishStageLabel(stage)}
                    </span>
                  )}
                </div>
                <h3 className="mt-2 font-sans text-[15px] font-semibold text-text group-hover:text-accent">
                  {subject.name}
                </h3>
                <p className="mt-1 line-clamp-1 text-[12px] text-muted">
                  {isEnglish
                    ? "阶段折叠切换 · 词汇 / 阅读 / 写作与同步薄弱点"
                    : track === "general_math"
                      ? "公式定理速查 · 手写拍题与课程路径"
                      : "边界用例自查 · 代码追踪与课程路径"}
                </p>
              </div>
              <div className="mt-3 flex items-center justify-between text-[11px] text-muted">
                <span className="num">{subject.document_count ?? 0} 份资料</span>
                <span className="inline-flex items-center gap-0.5 font-medium text-accent">
                  进入专题 <ArrowRight size={11} aria-hidden="true" />
                </span>
              </div>
            </Link>
          );
        })}

        {customSubjects.map((subject) => (
          <Link
            key={subject.id}
            to={`/courses/${encodeURIComponent(subject.id)}`}
            className="group relative flex flex-col justify-between overflow-hidden rounded-panel border border-line bg-ground p-4 transition-colors hover:border-jade/50"
          >
            <span aria-hidden="true" className="absolute inset-x-0 top-0 h-[2.5px] bg-jade" />
            <div>
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1 rounded-full bg-jade-soft px-2 py-0.5 text-[11px] font-medium text-jade">
                  <Layers size={11} aria-hidden="true" />
                  积木排版
                </span>
              </div>
              <h3 className="mt-2 font-sans text-[15px] font-semibold text-text group-hover:text-accent">
                {subject.name}
              </h3>
              <p className="mt-1 line-clamp-1 text-[12px] text-muted">
                {subject.description || "可自由开关与排序学习路径、资料、公式卡与错题复测"}
              </p>
            </div>
            <div className="mt-3 flex items-center justify-between text-[11px] text-muted">
              <span className="num">{subject.document_count ?? 0} 份资料</span>
              <span className="inline-flex items-center gap-0.5 font-medium text-accent">
                打开工作区 <ArrowRight size={11} aria-hidden="true" />
              </span>
            </div>
          </Link>
        ))}
      </div>
    </section>
  );
}

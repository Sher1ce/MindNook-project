import { Link } from "react-router-dom";
import {
  DETAIL_MAX, studyIntents, TOPIC_MAX, topicSuggestions, type CourseSource,
} from "../../utils/courseWizard";

type Props = {
  source: CourseSource;
  topic: string;
  intentId: string | null;
  detail: string;
  learnerLevel: string;
  topicError: string;
  materialTitles: string[];
  libraryHref: string;
  noDocuments: boolean;
  onTopic: (value: string) => void;
  onIntent: (id: string | null) => void;
  onDetail: (value: string) => void;
  onLearnerLevel: (value: string) => void;
  onSubmit: () => void;
};

const chip = "min-h-9 rounded-control border px-3 text-[13px] transition-colors duration-150 motion-reduce:transition-none";

export function CourseWizardGoal(props: Props) {
  const { source, topic, intentId, detail, topicError, materialTitles, libraryHref, noDocuments } = props;
  const topicMode = source === "topic";
  return (
    <section aria-labelledby="wizard-goal-title">
      <h3 id="wizard-goal-title" className="text-[15px] font-medium text-text">{topicMode ? "想学什么？" : "这门课要帮你做到什么？"}</h3>
      {topicMode && noDocuments && (
        <p className="mt-1 text-[13px] leading-5 text-muted">
          资料库还是空的，先按主题生成。之后在<Link to={libraryHref} className="mx-0.5 text-accent underline underline-offset-2">资料库</Link>上传教材或讲义，课程会更贴合你的资料。
        </p>
      )}
      {!topicMode && (
        <p className="mt-1 truncate text-[13px] text-muted" title={materialTitles.join("、")}>
          基于 {materialTitles.length} 份资料：{materialTitles.slice(0, 2).join("、")}{materialTitles.length > 2 ? " 等" : ""}
        </p>
      )}

      {topicMode && (
        <div className="mt-4">
          <label htmlFor="wizard-topic" className="mb-1.5 block text-[13px] font-medium text-text">学习主题</label>
          <input
            id="wizard-topic"
            type="text"
            maxLength={TOPIC_MAX}
            value={topic}
            autoFocus
            aria-required="true"
            aria-invalid={topicError ? true : undefined}
            aria-describedby={topicError ? "wizard-topic-error" : undefined}
            onChange={(event) => props.onTopic(event.target.value)}
            onKeyDown={(event) => { if (event.key === "Enter" && !event.nativeEvent.isComposing) { event.preventDefault(); props.onSubmit(); } }}
            placeholder="例如：线性代数——特征值与对角化"
            className="w-full"
          />
          {topicError
            ? <p id="wizard-topic-error" role="alert" className="mt-1.5 text-[13px] text-negative">{topicError}</p>
            : !topic.trim() && (
              <div className="mt-2 flex flex-wrap gap-1.5" aria-label="常见主题">
                {topicSuggestions.slice(0, 6).map((item) => (
                  <button key={item} type="button" onClick={() => props.onTopic(item)} className={`${chip} border-line text-muted hover:border-control hover:text-text`}>{item}</button>
                ))}
              </div>
            )}
        </div>
      )}

      <div className="mt-5">
        <p id="wizard-intent-label" className="mb-1.5 text-[13px] font-medium text-text">学习方式 <span className="font-normal text-muted">（可选，会同时推荐学时）</span></p>
        <div role="group" aria-labelledby="wizard-intent-label" className="flex flex-wrap gap-1.5">
          {studyIntents.map((intent) => {
            const active = intentId === intent.id;
            return (
              <button
                key={intent.id}
                type="button"
                aria-pressed={active}
                onClick={() => props.onIntent(active ? null : intent.id)}
                className={`${chip} ${active ? "border-accent bg-surface font-medium text-text" : "border-line text-muted hover:border-control hover:text-text"}`}
              >
                {intent.label}
              </button>
            );
          })}
        </div>
      </div>

      <div className="mt-5">
        <label htmlFor="wizard-level" className="mb-1.5 block text-[13px] font-medium text-text">已有基础</label>
        <select id="wizard-level" className="w-full" value={props.learnerLevel} onChange={(event) => props.onLearnerLevel(event.target.value)}>
          <option value="">不限</option>
          <option>零基础</option>
          <option>学过基础，想巩固</option>
          <option>能做基础练习，想进阶</option>
        </select>
      </div>

      <div className="mt-5">
        <label htmlFor="wizard-detail" className="mb-1.5 block text-[13px] font-medium text-text">补充说明 <span className="font-normal text-muted">（可选）</span></label>
        <textarea
          id="wizard-detail"
          rows={3}
          maxLength={DETAIL_MAX}
          value={detail}
          onChange={(event) => props.onDetail(event.target.value)}
          placeholder={topicMode ? "已有基础、考试时间、想重点弄懂的章节……" : "想重点弄懂什么、打算怎么用；留空则按资料内容安排。"}
          className="w-full"
        />
        <p className="num mt-1 text-right text-[13px] text-muted">{detail.length}/{DETAIL_MAX}</p>
      </div>
    </section>
  );
}

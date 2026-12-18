import type { Dispatch, SetStateAction } from "react";
import type { Document, QuestionType } from "../../api/types";
import { Button } from "../Button";
import { Card } from "../Card";
import { DocumentSelect } from "../DocumentSelect";
import { ExamEntryNotice } from "../exam/ExamMode";

const typeLabels: { value: QuestionType; label: string }[] = [
  { value: "single_choice", label: "单选" },
  { value: "true_false", label: "判断" },
  { value: "short_answer", label: "简答" },
  { value: "calculation", label: "计算" },
];
export type QuizDifficulty = "easy" | "medium" | "hard";
const quizPresets: { label: string; count: number; difficulty: QuizDifficulty; types: QuestionType[] }[] = [
  { label: "快速小测", count: 5, difficulty: "easy", types: ["single_choice", "true_false"] },
  { label: "标准自测", count: 10, difficulty: "medium", types: ["single_choice", "short_answer"] },
  { label: "考前模拟", count: 15, difficulty: "hard", types: typeLabels.map(({ value }) => value) },
];

type QuizGenerationFormProps = {
  documents: Document[];
  scope: string[];
  count: string;
  types: QuestionType[];
  difficulty: QuizDifficulty;
  busy: boolean;
  setScope: (scope: string[]) => void;
  setCount: (count: string) => void;
  setTypes: Dispatch<SetStateAction<QuestionType[]>>;
  setDifficulty: (difficulty: QuizDifficulty) => void;
  generate: () => Promise<void>;
};

export function QuizGenerationForm({
  documents, scope, count, types, difficulty, busy,
  setScope, setCount, setTypes, setDifficulty, generate,
}: QuizGenerationFormProps) {
  return (
    <Card className="mb-6">
      <h2 className="font-semibold">生成自测</h2>
      <p className="mb-4 mt-1 text-sm text-muted">选择资料范围与题型，一键生成自测或模拟考卷</p>
      <form
        id="quiz-generation"
        noValidate
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void generate();
        }}
      >
        <div role="group" aria-label="快捷出题预设" className="flex flex-wrap gap-2">
          {quizPresets.map((preset) => (
            <Button key={preset.count} variant="secondary" disabled={busy} onClick={() => {
              setCount(String(preset.count));
              setDifficulty(preset.difficulty);
              setTypes(preset.types);
            }}>
              {preset.label} · {preset.count} 题
            </Button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-3 text-sm">
              题目数量
              <input
                type="number"
                min={1}
                max={50}
                step={1}
                className="num h-9 w-20 rounded-control border-control"
                value={count}
                disabled={busy}
                onChange={(event) => setCount(event.target.value)}
              />
            </label>
            <div role="group" aria-label="常用题量" className="flex flex-wrap gap-1.5">
              {[5, 10, 15, 20, 30].map((amount) => {
                const active = count !== "" && Number(count) === amount;
                return (
                  <Button
                    key={amount}
                    variant={active ? "secondary" : "ghost"}
                    aria-pressed={active}
                    aria-label={`${amount} 题`}
                    className={`filter-pill num min-w-9 !px-2 tabular-nums ${active ? "border-transparent bg-accent-soft font-semibold text-accent" : ""}`}
                    disabled={busy}
                    onClick={() => setCount(String(amount))}
                  >
                    {amount}
                  </Button>
                );
              })}
            </div>
          </div>
          <label className="flex items-center text-sm">
            难度
            <select
              className="ml-3 h-9 rounded-control border-control !py-0"
              value={difficulty}
              disabled={busy}
              onChange={(e) => setDifficulty(e.target.value as typeof difficulty)}
            >
              <option value="easy">易</option>
              <option value="medium">中</option>
              <option value="hard">难</option>
            </select>
          </label>
        </div>
        <fieldset disabled={busy}>
          <legend className="mb-2 text-sm">题型（可多选）</legend>
          <div className="flex flex-wrap gap-x-4 gap-y-2">
            {typeLabels.map((t) => (
              <label key={t.value} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={types.includes(t.value)}
                  onChange={(e) => setTypes((old) => (e.target.checked ? [...old, t.value] : old.filter((v) => v !== t.value)))}
                />
                {t.label}
              </label>
            ))}
          </div>
        </fieldset>
        <DocumentSelect documents={documents} value={scope} onChange={setScope} disabled={busy} />
        <ExamEntryNotice />
        <Button type="submit" busy={busy} disabled={!types.length}>
          {busy ? "生成中…" : "立即生成自测题"}
        </Button>
      </form>
    </Card>
  );
}

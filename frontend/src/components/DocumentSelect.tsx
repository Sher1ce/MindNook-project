import type { Document } from "../api/types";
export function DocumentSelect({
  documents,
  value,
  onChange,
  disabled,
}: {
  documents: Document[];
  value: string[];
  onChange: (ids: string[]) => void;
  disabled?: boolean;
}) {
  return (
    <label className="block text-sm text-slate-600">
      资料范围（不选为全库）
      <select
        multiple
        disabled={disabled}
        value={value}
        onChange={(e) => onChange(Array.from(e.target.selectedOptions, (o) => o.value))}
        className="mt-1 h-24 w-full"
        aria-label="资料范围，可多选"
      >
        {documents.map((d) => (
          <option key={d.id} value={d.id}>
            {d.title}
          </option>
        ))}
      </select>
      <span className="text-xs text-slate-400">按 Ctrl / Command 多选或取消选择</span>
    </label>
  );
}

export type ExpiryMode = "preset" | "duration" | "datetime" | "never";
export type DurationUnit = "hours" | "days";

export interface InviteExpiryValue {
  mode: ExpiryMode;
  presetHours: number;
  amount: string;
  unit: DurationUnit;
  datetimeLocal: string;
}

const PRESETS: { label: string; hours: number }[] = [
  { label: "1 小时", hours: 1 },
  { label: "1 天", hours: 24 },
  { label: "3 天", hours: 72 },
  { label: "7 天", hours: 168 },
  { label: "30 天", hours: 720 },
];

export function defaultExpiryValue(): InviteExpiryValue {
  return {
    mode: "preset",
    presetHours: 72,
    amount: "7",
    unit: "days",
    datetimeLocal: toDatetimeLocal(new Date(Date.now() + 72 * 3600 * 1000)),
  };
}

export function toDatetimeLocal(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function expiryFromExisting(expiresAt: string | null): InviteExpiryValue {
  if (!expiresAt) {
    return { ...defaultExpiryValue(), mode: "never" };
  }
  const iso = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(expiresAt) ? expiresAt : `${expiresAt}Z`;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime()) || parsed.getTime() <= Date.now()) {
    return defaultExpiryValue();
  }
  return {
    ...defaultExpiryValue(),
    mode: "datetime",
    datetimeLocal: toDatetimeLocal(parsed),
  };
}

export function resolveExpiryIso(value: InviteExpiryValue): { iso: string | null; error?: string } {
  if (value.mode === "never") return { iso: null };
  if (value.mode === "preset") {
    return { iso: new Date(Date.now() + value.presetHours * 3600 * 1000).toISOString() };
  }
  if (value.mode === "duration") {
    const num = Number.parseInt(value.amount.trim(), 10);
    if (!Number.isFinite(num) || num < 1) {
      return { iso: null, error: "有效时长须为正整数" };
    }
    const ms = num * (value.unit === "hours" ? 3600 : 86400) * 1000;
    return { iso: new Date(Date.now() + ms).toISOString() };
  }
  if (!value.datetimeLocal.trim()) {
    return { iso: null, error: "请选择结束日期与时间" };
  }
  const parsed = new Date(value.datetimeLocal);
  if (Number.isNaN(parsed.getTime()) || parsed.getTime() <= Date.now()) {
    return { iso: null, error: "结束时间须晚于当前时间" };
  }
  return { iso: parsed.toISOString() };
}

export function formatInviteExpiry(expiresAt: string | null): string {
  if (!expiresAt) return "长期有效";
  const iso = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(expiresAt) ? expiresAt : `${expiresAt}Z`;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return expiresAt.slice(0, 16);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function InviteExpiryPicker({
  value,
  disabled = false,
  onChange,
}: {
  value: InviteExpiryValue;
  disabled?: boolean;
  onChange: (next: InviteExpiryValue) => void;
}) {
  const preview = resolveExpiryIso(value);
  const pillClass = (active: boolean) =>
    `rounded-control border px-2.5 py-1 text-xs transition-colors ${
      active
        ? "border-accent bg-accent/10 font-medium text-accent"
        : "border-line bg-ground text-text hover:bg-surface"
    }`;

  return (
    <div className="space-y-2.5">
      <span className="block text-xs font-medium text-text">有效期（多久后结束）</span>
      <div className="flex flex-wrap gap-1.5">
        {PRESETS.map((p) => (
          <button
            key={p.hours}
            type="button"
            disabled={disabled}
            onClick={() => onChange({ ...value, mode: "preset", presetHours: p.hours })}
            className={pillClass(value.mode === "preset" && value.presetHours === p.hours)}
          >
            {p.label}
          </button>
        ))}
        <button
          type="button"
          disabled={disabled}
          onClick={() => onChange({ ...value, mode: "duration" })}
          className={pillClass(value.mode === "duration")}
        >
          自定义时长
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={() => onChange({ ...value, mode: "datetime" })}
          className={pillClass(value.mode === "datetime")}
        >
          指定结束时间
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={() => onChange({ ...value, mode: "never" })}
          className={pillClass(value.mode === "never")}
        >
          长期有效
        </button>
      </div>

      {value.mode === "duration" && (
        <div className="flex items-center gap-2">
          <input
            type="number"
            min={1}
            max={3650}
            disabled={disabled}
            aria-label="有效时长数值"
            value={value.amount}
            onChange={(e) => onChange({ ...value, amount: e.target.value })}
            className="w-28"
          />
          <select
            disabled={disabled}
            aria-label="有效时长单位"
            value={value.unit}
            onChange={(e) => onChange({ ...value, unit: e.target.value as DurationUnit })}
            className="h-9 rounded-control border border-control bg-ground px-2.5 text-xs text-text"
          >
            <option value="hours">小时</option>
            <option value="days">天</option>
          </select>
        </div>
      )}

      {value.mode === "datetime" && (
        <input
          type="datetime-local"
          disabled={disabled}
          aria-label="结束日期时间"
          value={value.datetimeLocal}
          onChange={(e) => onChange({ ...value, datetimeLocal: e.target.value })}
          className="w-full"
        />
      )}

      <p className="text-[11px] text-muted">
        {value.mode === "never"
          ? "长期有效（除非手动停用或次数用完）。"
          : preview.error
            ? preview.error
            : preview.iso
              ? `将于 ${formatInviteExpiry(preview.iso)} 自动结束`
              : ""}
      </p>
    </div>
  );
}

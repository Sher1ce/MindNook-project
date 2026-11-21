import { Button } from "../Button";

/**
 * 错题本左下角「还是不会？」求助卡片：
 * 主动放弃盲猜，立即揭示解析并请求防蒙对诊断与同类强化题。
 */
export function StuckHelpCard({
  busy,
  disabled,
  hasDiagnosis,
  onTrigger,
}: {
  busy: boolean;
  disabled?: boolean;
  hasDiagnosis: boolean;
  onTrigger: () => void;
}) {
  return (
    <section aria-label="不会求助" className="rounded-panel border border-line bg-ground p-4 space-y-2.5">
      <h2 className="text-sm font-semibold text-text">还是不会？</h2>
      <p className="text-xs leading-5 text-muted">
        免盲猜污染正确率，直接看解析并推送同类强化题
      </p>
      <Button
        variant="secondary"
        className="w-full"
        busy={busy}
        disabled={disabled || busy}
        onClick={onTrigger}
      >
        查看解析并推同类题
      </Button>
      {hasDiagnosis && !busy && (
        <p className="text-xs text-positive">已展示解析并推送同类强化题</p>
      )}
    </section>
  );
}

/**
 * Route-level Suspense fallback.
 *
 * Rendered inside Layout's content column while a lazy page chunk loads, so the
 * sidebar/header stay mounted and the screen never goes blank. It mirrors the
 * usual page rhythm (title, subtitle, cards) and reserves height to keep the
 * layout from jumping when the real page arrives. All colors come from the
 * theme tokens (`bg-control`, `bg-surface`, `border-line`).
 */
export function RouteFallback() {
  return (
    <div role="status" aria-live="polite" aria-label="页面加载中" className="min-h-[60vh] animate-fade-in">
      <span className="sr-only">页面加载中，请稍候…</span>
      <div aria-hidden="true" className="space-y-3">
        <div className="h-7 w-44 animate-pulse rounded-row bg-control" />
        <div className="h-4 w-72 max-w-full animate-pulse rounded-row bg-control opacity-70" />
      </div>
      <div aria-hidden="true" className="mt-6 grid grid-cols-1 gap-4 md:grid-cols-3">
        {[0, 1, 2].map((item) => (
          <div
            key={item}
            className="h-28 animate-pulse rounded-panel border border-line bg-surface"
            style={{ animationDelay: `${item * 90}ms` }}
          />
        ))}
      </div>
      <div aria-hidden="true" className="mt-4 space-y-3 rounded-panel border border-line bg-surface p-5">
        <div className="h-5 w-1/3 animate-pulse rounded-row bg-control" />
        <div className="h-4 w-11/12 animate-pulse rounded-row bg-control opacity-70" />
        <div className="h-4 w-2/3 animate-pulse rounded-row bg-control opacity-70" />
      </div>
    </div>
  );
}

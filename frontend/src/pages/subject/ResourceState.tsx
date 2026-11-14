// Domain: assets - subject detail views and resource state.
import type { ReactNode } from "react";
import { Skeleton } from "../../components/Skeleton";
import { EmptyState } from "../../components/EmptyState";
import { Button } from "../../components/Button";

export function ResourceState({
  loading,
  error,
  reload,
  children,
}: {
  loading: boolean;
  error: string;
  reload: () => Promise<void>;
  children: ReactNode;
}) {
  if (loading) return <Skeleton label="正在加载学科内容…" />;
  if (error)
    return (
      <div role="alert">
        <EmptyState
          title="内容加载失败"
          description={error}
          action={
            <Button
              className="min-h-11"
              variant="secondary"
              onClick={() => void reload()}
            >
              重试
            </Button>
          }
        />
      </div>
    );
  return <>{children}</>;
}


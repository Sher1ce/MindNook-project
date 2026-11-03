import { Loader2 } from "lucide-react";
export function Spinner() {
  return <Loader2 className="inline-block h-4 w-4 animate-spin motion-reduce:animate-none" aria-label="加载中" role="status" />;
}

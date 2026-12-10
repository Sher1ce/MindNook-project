import MarkdownAnswerBody from "./MarkdownAnswerBody";
import type { Citation } from "../api/types";

// 注：markdown/KaTeX 保持静态引入。
// 曾尝试用 lazy() 把渲染器拆成按需 chunk（首屏 1.30MB→421KB），
// 但 Node 端回归脚本用 renderToStaticMarkup 同步渲染，无法等待 Suspense，
// 会导致 KaTeX 断言与 useLayoutEffect 告警。等测试脚手架支持异步后再拆。
export function MarkdownAnswer({
  content,
  citations = [],
  variant = "default",
}: {
  content: string;
  citations?: Citation[];
  variant?: "default" | "tutor" | "lesson";
}) {
  return <MarkdownAnswerBody content={content} citations={citations} variant={variant} />;
}

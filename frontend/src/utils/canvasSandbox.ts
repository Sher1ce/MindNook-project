import {
  buildVizPreviewStyle,
  buildVizSdkScript,
  readVizThemeState,
} from "../components/vizHostRuntime";

const HTML_ELEMENTS = new Set(
  "title style script div section article header footer main span p br hr h1 h2 h3 h4 strong em small sub sup ol ul li dl dt dd figure figcaption table thead tbody tr th td details summary label input output button select option canvas".split(" "),
);
const SVG_ELEMENTS = new Set(
  "svg title desc defs g rect circle ellipse line polyline polygon path text tspan lineargradient radialgradient stop pattern clippath mask marker use animate animatetransform animatemotion mpath".split(" "),
);
const SVG_ANIMATIONS = new Set(["animate", "animatetransform", "animatemotion", "mpath"]);
const ALLOWED_SCRIPT_TYPES = new Set([
  "text/javascript",
  "application/javascript",
  "text/ecmascript",
]);
const BLOCKED_ATTR_RE = /^(?:src|srcset|action|formaction|data|poster|ping|target|background|xml:base)$/;
const INTERNAL_SVG_REF_RE = /^#[\w.:-]+$/;

/** 统一交互画板沙箱 CSP：完全禁止外网请求、表单提交、外部脚本/样式与嵌套帧。 */
export const CANVAS_SANDBOX_CSP =
  "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-src 'none'; object-src 'none';";

export const CANVAS_IFRAME_SANDBOX = "allow-scripts";
export const CANVAS_IFRAME_REFERRER_POLICY = "no-referrer" as const;

export interface SanitizedCanvasPreview {
  html: string;
  title: string;
}

export type CanvasSandboxResult =
  | { ok: true; preview: SanitizedCanvasPreview }
  | { ok: false; reason: string };

export interface BuildCanvasSandboxOptions {
  source: string;
  canvasId: string;
  reduceMotion?: boolean;
  fallbackTitle?: string;
  /** 是否要求至少包含 svg/canvas/style/script 之一（默认 true）。 */
  requireVizElement?: boolean;
}

/**
 * 统一交互画板 HTML 清洗与受控 srcDoc 构造：
 * - 拒绝 iframe/object/embed/link/外链 script；
 * - 预检内联脚本类型与语法；
 * - 白名单过滤 HTML/SVG 元素及危险属性（on*、外链 href/src 等）；
 * - 注入统一 CSP、书院纸墨主题变量与 MindNookViz SDK。
 */
export function buildSandboxedCanvasPreview({
  source,
  canvasId,
  reduceMotion = false,
  fallbackTitle = "交互演示",
  requireVizElement = true,
}: BuildCanvasSandboxOptions): CanvasSandboxResult {
  const template = document.createElement("template");
  template.innerHTML = source;

  const title =
    (
      source.match(/<!--\s*title:\s*(.*?)\s*-->/i)?.[1] ??
      template.content.querySelector("title")?.textContent
    )
      ?.trim()
      .slice(0, 60) || fallbackTitle;

  if (template.content.querySelector("iframe, object, embed, link, script[src]")) {
    return { ok: false, reason: "内容包含受限标签或外部资源引用（iframe / link / 外链 script），已被沙箱拦截。" };
  }
  if (/<svg\b/i.test(source) && !/<\/svg\s*>/i.test(source) && !/<svg\b[^>]*\/\s*>/i.test(source)) {
    return { ok: false, reason: "SVG 标签未正常闭合，无法安全预览。" };
  }

  for (const scriptEl of template.content.querySelectorAll("script")) {
    const scriptType = (scriptEl.getAttribute("type") ?? "").trim().toLowerCase();
    if (scriptType && !ALLOWED_SCRIPT_TYPES.has(scriptType)) {
      return { ok: false, reason: `不支持的脚本类型（${scriptType}），仅允许标准内联 JavaScript。` };
    }
    const code = scriptEl.textContent ?? "";
    if (code.trim()) {
      try {
        // Pre-validate inline script syntax before mounting into the sandboxed iframe.
        new Function(code);
      } catch {
        return { ok: false, reason: "内联脚本存在语法错误，请修正后再预览。" };
      }
    }
  }

  for (const element of template.content.querySelectorAll("*")) {
    const tag = element.localName.toLowerCase();
    const isSvg = element.namespaceURI === "http://www.w3.org/2000/svg";
    if (!(isSvg ? SVG_ELEMENTS : HTML_ELEMENTS).has(tag) || (reduceMotion && isSvg && SVG_ANIMATIONS.has(tag))) {
      element.remove();
      continue;
    }
    if (tag === "script") {
      for (const attribute of Array.from(element.attributes)) {
        if (attribute.name.toLowerCase() !== "type") element.removeAttributeNode(attribute);
      }
      continue;
    }
    for (const attribute of Array.from(element.attributes)) {
      const name = attribute.name.toLowerCase();
      if (name === "href" || name === "xlink:href") {
        if (!isSvg || !INTERNAL_SVG_REF_RE.test(attribute.value)) {
          element.removeAttributeNode(attribute);
        }
      } else if (name.startsWith("on") || BLOCKED_ATTR_RE.test(name)) {
        element.removeAttributeNode(attribute);
      }
    }
  }

  const hasVisibleNode = Boolean(template.content.querySelector(":not(style, title)"));
  const hasVizElement = Boolean(template.content.querySelector("svg, canvas, style, script"));
  if (!hasVisibleNode || (requireVizElement && !hasVizElement)) {
    return { ok: false, reason: "未检测到可安全渲染的 HTML 或 SVG 内容。" };
  }

  const theme = readVizThemeState();
  const html =
    `<!doctype html><html lang="zh-CN"${theme.isDark ? "" : ' data-mn-light="1"'}><head><meta charset="utf-8">` +
    `<meta http-equiv="Content-Security-Policy" content="${CANVAS_SANDBOX_CSP}">` +
    `<style>${buildVizPreviewStyle(theme.css)}</style>` +
    `${buildVizSdkScript(canvasId, theme.tokens, theme.isDark)}` +
    `</head><body>${template.innerHTML}</body></html>`;

  return { ok: true, preview: { html, title } };
}

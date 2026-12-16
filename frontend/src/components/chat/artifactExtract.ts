import type { ArtifactContent, ArtifactKind, ArtifactSummary, ChatMessage } from "../../api/types";

export interface CanvasDraftCandidate {
  key: string;
  kind: ArtifactKind;
  title: string;
  content: ArtifactContent;
  excerpt: string;
  messageId: string;
}

export interface DiffLine {
  type: "equal" | "add" | "remove";
  text: string;
}

export const ARTIFACT_KIND_LABELS: Record<ArtifactKind, string> = {
  lecture: "讲义",
  "note-draft": "笔记草稿",
  "interactive-html": "交互画板",
  "viz-scene": "可视化场景",
  "workspace-document": "工作区文档",
};

const STORAGE_PREFIX = "mindnook_canvas_artifacts_v1:";

export function loadSavedArtifacts(sessionId: string): ArtifactSummary[] {
  const key = `${STORAGE_PREFIX}${sessionId || "global"}`;
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (item): item is ArtifactSummary =>
        Boolean(item) &&
        typeof item === "object" &&
        typeof (item as ArtifactSummary).id === "string" &&
        typeof (item as ArtifactSummary).title === "string" &&
        typeof (item as ArtifactSummary).kind === "string" &&
        typeof (item as ArtifactSummary).current_revision_id === "string",
    );
  } catch {
    return [];
  }
}

export function persistSavedArtifacts(sessionId: string, items: ArtifactSummary[]): void {
  const key = `${STORAGE_PREFIX}${sessionId || "global"}`;
  try {
    localStorage.setItem(key, JSON.stringify(items.slice(0, 24)));
  } catch {
    // 忽略存储配额限制
  }
}

export function serializeArtifactContent(content: ArtifactContent): string {
  if (typeof content === "string") return content;
  try {
    return JSON.stringify(content, null, 2);
  } catch {
    return String(content);
  }
}

export function parseArtifactContentForSave(kind: ArtifactKind, text: string): ArtifactContent {
  if (kind === "viz-scene") {
    const trimmed = text.trim();
    if (trimmed.startsWith("{") || trimmed.startsWith("[")) {
      try {
        const parsed: unknown = JSON.parse(trimmed);
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
          return parsed as Record<string, unknown>;
        }
      } catch {
        // 允许暂存未完成 JSON 为纯文本
      }
    }
  }
  return text;
}

function firstHeadingOrLine(text: string, fallback: string): string {
  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  for (const line of lines) {
    const cleaned = line.replace(/^#+\s*/, "").replace(/[*_`]/g, "").trim();
    if (cleaned.length >= 2) return cleaned.slice(0, 42);
  }
  return fallback;
}

function stripFencedBlocks(text: string): string {
  return text.replace(/```(?:interactive-html|viz-scene)[\s\S]*?```/gi, "").trim();
}

/** 从当前对话消息中提取可一键存为 Artifact 的讲义、笔记草稿、交互 HTML 与可视化场景。 */
export function extractCanvasCandidates(messages: ChatMessage[]): CanvasDraftCandidate[] {
  const candidates: CanvasDraftCandidate[] = [];
  const fenceRegex = /```(interactive-html|viz-scene)\s*\r?\n([\s\S]*?)```/gi;

  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const msg = messages[i];
    if (msg.role !== "assistant" || !msg.content.trim()) continue;

    let matchIndex = 0;
    fenceRegex.lastIndex = 0;
    let match: RegExpExecArray | null = fenceRegex.exec(msg.content);
    while (match) {
      const lang = match[1].toLowerCase() as "interactive-html" | "viz-scene";
      const code = (match[2] ?? "").trim();
      if (code.length >= 20) {
        let content: ArtifactContent = code;
        let title = lang === "interactive-html" ? "交互演示画板" : "可视化场景";
        if (lang === "viz-scene") {
          try {
            const parsed = JSON.parse(code) as Record<string, unknown>;
            if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
              content = parsed;
              if (typeof parsed.title === "string" && parsed.title.trim()) {
                title = parsed.title.trim().slice(0, 42);
              }
            }
          } catch {
            // 保留原始文本
          }
        } else {
          const titleMatch = code.match(/<title>([^<]{2,42})<\/title>/i);
          if (titleMatch?.[1]) title = titleMatch[1].trim();
        }
        candidates.push({
          key: `${msg.id}:${lang}:${matchIndex}`,
          kind: lang,
          title,
          content,
          excerpt: code.slice(0, 90).replace(/\s+/g, " "),
          messageId: msg.id,
        });
      }
      matchIndex += 1;
      match = fenceRegex.exec(msg.content);
    }

    const prose = stripFencedBlocks(msg.content);
    if (prose.length >= 80) {
      const isLecture = /^#{1,3}\s/m.test(prose) || prose.length >= 360;
      const kind: ArtifactKind = isLecture ? "lecture" : "note-draft";
      candidates.push({
        key: `${msg.id}:${kind}`,
        kind,
        title: firstHeadingOrLine(prose, isLecture ? "对话讲义草稿" : "对话学习笔记"),
        content: prose,
        excerpt: prose.slice(0, 96).replace(/\s+/g, " "),
        messageId: msg.id,
      });
    }

    if (candidates.length >= 10) break;
  }

  return candidates;
}

/** 轻量行级 LCS Diff（限制在合理行数内以保证编辑器实时响应）。 */
export function computeLineDiff(baseText: string, currentText: string): DiffLine[] {
  const a = baseText.split(/\r?\n/);
  const b = currentText.split(/\r?\n/);
  const maxLines = 400;
  if (a.length > maxLines || b.length > maxLines) {
    const out: DiffLine[] = [];
    const len = Math.max(a.length, b.length);
    for (let i = 0; i < len; i += 1) {
      const left = a[i];
      const right = b[i];
      if (left === right && left !== undefined) out.push({ type: "equal", text: left });
      else {
        if (left !== undefined) out.push({ type: "remove", text: left });
        if (right !== undefined) out.push({ type: "add", text: right });
      }
    }
    return out;
  }

  const m = a.length;
  const n = b.length;
  const dp: number[][] = Array.from({ length: m + 1 }, () => new Array<number>(n + 1).fill(0));
  for (let i = m - 1; i >= 0; i -= 1) {
    for (let j = n - 1; j >= 0; j -= 1) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }

  const lines: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (a[i] === b[j]) {
      lines.push({ type: "equal", text: a[i] });
      i += 1;
      j += 1;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      lines.push({ type: "remove", text: a[i] });
      i += 1;
    } else {
      lines.push({ type: "add", text: b[j] });
      j += 1;
    }
  }
  while (i < m) {
    lines.push({ type: "remove", text: a[i] });
    i += 1;
  }
  while (j < n) {
    lines.push({ type: "add", text: b[j] });
    j += 1;
  }
  return lines;
}

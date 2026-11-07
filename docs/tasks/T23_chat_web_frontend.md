# T23 —— 前端对话联网开关与网页来源（热修，Codex 执行）

前置：读 `docs/API.md` 第 14 节。只改 `frontend/src/`，不改后端，**禁止 git commit**。

## 1. 类型与 API

`api/types.ts`：
- `ChatMessage` 增加 `web_citations?: {index:number;title:string;url:string;domain:string;fetched_at:string}[]`；
- 发送消息响应增加 `web_search_used?: boolean`、`web_search_skipped_reason?: string | null`；
- 发送消息参数增加 `web_search?: "off" | "fallback"`。

`api/client.ts`：`sendMessage` 透传 `webSearch`。

## 2. 对话页开关

- 位置：资料范围行下方（截图里的「资料范围：已选 N 份」下面）。
- 形态：两态开关「联网补充」：`关` / `兜底`（默认 **关**，`localStorage` key `chat_web_search` 持久化）。
- hover 提示：「开启后，仅当你的资料里没有相关内容时才联网搜索（每次最多 1 次）」。
- 开启时在输入框旁显示小字提示「本地无结果时会联网」。

## 3. 发送与展示

- 发送时按开关传 `web_search: "fallback" | "off"`。
- 助手消息在引用区下方新增「网页来源」折叠区（仅当 `web_citations` 非空）：
  - 每条：`[W1]` + 标题（截断显示）+ 域名 + 「打开」链接（`target="_blank" rel="noopener noreferrer"`）；
  - 每条尾部「导入资料库」按钮：调用 `/documents/ingest-url`（传 url 与标签 `["联网"]`），成功后 Toast「已导入资料库」；
  - 安全：不渲染 HTML，标题与摘要按纯文本处理。
- 消息气泡下显示一行状态小字（仅当本次请求开启联网时）：
  - `web_search_used=true` → 「本次已联网检索」；
  - 否则按 `web_search_skipped_reason` 显示：`hit_local`→「本地资料已覆盖，未联网」、`no_config`→「未配置 Tavily，未联网」、`timeout`→「联网超时，已用资料回答」、`no_results`→「联网无结果」、`error`→「联网失败，已用资料回答」。
- 开关关闭时不显示任何联网相关 UI。

## 4. 兼容

- 历史消息没有 `web_citations` 字段 → 不显示网页来源区，不报错。
- 关闭开关时保持现有全部行为（不受影响）。

## 5. 验收

```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
全绿、`dist/index.html` 更新。汇报：改动点、构建结果、遗留问题。

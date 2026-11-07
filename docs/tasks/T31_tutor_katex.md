# T31 —— S1-B 对话双模式 + KaTeX（Codex 执行）

前置：`docs/tasks/T30_research_stream.md` 已实现（流式 SSE、研究助理）。**禁止 git commit**。只改 backend/、frontend/src/、tests/。

## 一、模式（后端）

`POST /api/chat/sessions/{id}/messages/stream` 与非流式接口 body 增加：
```json
{"mode":"auto|material|tutor"}
```
- `auto`（默认）：请求带 `document_ids` 非空 → material；否则 tutor
- `material`：现状提示词——只依据资料、[1][2] 引用、没有就说没有；可联网（研究助理）但回答仍以资料为主
- `tutor`：老师式解题，不要求资料覆盖：
  - 输出结构：`## 审题` / `## 思路` / `## 分步解答` / `## 答案` / `## 易错点` / `## 涉及知识点`
  - 依据标注：来自资料的句子后加 `[1]`；通用知识标注 `[通用]`
  - 仍保留网页来源 `[W1]` 能力（研究助理）
  - 不触发"资料中没有"话术
- 响应 meta 增加 `mode_used`（实际生效模式）

提示词集中在 `services/prompts.py`：新增 `TUTOR_SYSTEM`、`MATERIAL_SYSTEM`，共用引用规则与安全规则。

## 二、KaTeX（前端）

1. 依赖：`remark-math`、`rehype-katex`、`katex`（npm 安装，版本锁定）。
2. `MarkdownAnswer` 接入：`remarkPlugins=[remarkMath]`、`rehypePlugins=[rehypeKatex]`；支持行内 `$...$` 与块 `$$...$$`。
3. KaTeX CSS 与字体本地化：从 node_modules 复制 `katex.min.css` 与 fonts 到 `frontend/public/katex/`，改 CSS 内字体路径；**不依赖 CDN**（离线可用）。
4. 样式：公式块 `overflow-x:auto`、不撑破气泡；暗色不需要（当前仅亮色）。

## 三、前端交互

- 对话页输入区上方：模式选择器（`自动 / 资料答疑 / 解题辅导`，默认自动，localStorage 持久化）；选资料范围时自动提示"当前按资料答疑回答"。
- tutor 模式的回答按 6 段结构渲染（markdown 标题层级放大 15px 加粗，步骤有序列表）。
- 回答动作条（仅 tutor）：`涉及知识点`（chips，点击跳知识点页/显示详情）、`存入笔记`（调文档 text 入库，弹标题确认）、`加入错题`（调错题接口，自动带题面与答案）、`来一道变式题`（用当前题面+答案生成 1 道同类题，继续在同一会话追加）。
- 所有动作需用户确认，不自动写库。

## 四、测试

- 后端：auto 判定（有/无 document_ids）、material 不出现"资料中没有"当资料有内容、tutor 输出含 6 段标题、mode_used 正确、旧请求（无 mode 字段）行为不变。
- 前端：tsc/build 通过；markdown+公式渲染不引入 XSS（react-markdown 默认安全）。
- 全部现有测试保持通过。

## 五、验收

真实问一道数学题（本地资料外）：选 tutor → 分步解答 + 公式正常 + 涉及知识点 chips；切 material → 带 [1] 引用或明确说没有。汇报实现与测试结果。

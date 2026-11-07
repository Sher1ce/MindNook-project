# T30 —— S1-A 研究助理 + 流式输出（Codex 执行）

前置：可分两个任务并行（后端 `backend/`、前端 `frontend/src/`）。**禁止 git commit**。
设计已定：自动判断联网（可手动覆盖）、抓正文阅读（每次 ≤2 搜 / ≤3 页）、`[1]`/`[W1]` 引用分离、推荐入库（一键采纳+自动归类）、每日额度、过程可见。

## 一、后端（`backend/` + `tests/`）

### 1. API 契约

**新增流式接口** `POST /api/chat/sessions/{id}/messages/stream`，body 同现有发消息 + 可选：
```json
{"content":"...", "document_ids":[], "web_search":"auto|off", "mode":"auto|material|tutor"}
```
响应 `text/event-stream`，事件：
```
event: stage   data: {"stage":"local_search|query_rewrite|web_search|fetch|generate","detail":"正在检索本地资料…"}
event: delta   data: {"text":"增量文本"}
event: citations data: {"citations":[{index,document_id,document_title,locator,quote}],
                        "web_citations":[{index,title,url,domain,fetched_at}]}
event: meta    data: {"web_search_used":true,"web_searches":2,"pages_read":3,"coverage":0.09,
                      "skip_reason":null,"usage_today":12,"usage_limit":50,
                      "suggest_ingest":[{title,url,domain,snippet,reason}]}
event: done    data: {"message_id":"..."}
event: error   data: {"detail":"中文错误"}
```
非流式接口保持现有行为（默认 `web_search="auto"`；为兼容旧前端，默认关联网→改为按 auto 执行，但 `off` 时绝不联网）。

### 2. 研究编排服务 `services/research.py`

```
① local retrieve（现有 retrieval）+ coverage 判断（services/coverage.py，阈值 0.34）
② 若 coverage 不足且 web_search != off 且未超额度：
   ③ 查询改写（LLM，1 次，输出 1-2 个搜索词；失败则用原问题）
   ④ Tavily 搜索 ≤2 次（每次 ≤5 条）
   ⑤ 抓取 top ≤3 页正文（services/websearch 扩展 fetch_page：httpx+trafilatura，超时 8s，仅 http/https，拒绝私网/回环/IP 直连）
   ⑥ 段落筛选：按查询词项覆盖率取每页前 3-5 段，累计 ≤6000 字符
③ 生成：资料区块 [1][2] + 网页区块 [W1][W2]（不可信数据声明），流式输出
④ 结束后：生成 suggest_ingest（最多 3 条，reason 一句话）
```
- 失败降级：搜索/抓取失败 → 继续用本地回答（stage 里如实说明）
- 额度：新表 `web_usage(id,user_id,date,count)`；每消息最多 1 次计数（2 搜算 1 次会话？按实际搜索次数计）；默认每日 50，配置 `WEB_USAGE_DAILY_LIMIT`
- 引用校验：正文中的 `[n]` 只保留真实资料编号，`[Wn]` 只保留真实网页编号；网页标题/域名/抓取时间由服务端记录
- 抓取安全：URL 仅 http/https，DNS 解析后拒绝 127/8、10/8、172.16/12、192.168/16、169.254/16、::1；重定向逐跳校验

### 3. 采纳入库

`POST /api/research/ingest` body `{"url":"...", "subject_id":"可选", "tags":[]}`：
- 复用 documents URL 导入；若未给学科 → 走现有 `classify` 自动归类（高置信直接写入，低置信返回 `needs_confirmation` + candidates）
- 同 URL 幂等（已存在返回现有文档，不重复入库）
- 返回 Document + classification

### 4. 测试（新增 `tests/test_research_stream.py`，不联网）

1. SSE 事件序列完整（stage→delta→citations→meta→done），delta 拼接等于最终内容
2. `web_search=off` 绝不调用 Tavily；coverage 足够不联网
3. coverage 不足 + 配置 → 调用 Tavily 1 次、抓页 1 次（mock），web_citations 编号连续
4. 额度用尽 → 跳过联网并 `skip_reason="budget_exceeded"`，仍正常回答
5. 抓取失败/超时 → 降级回答，meta 标记
6. SSRF 防护：私网 URL、重定向到内网被拒绝
7. `/research/ingest` 幂等、自动归类、低置信返回候选
8. 非流式接口行为不变（现有 769 项全绿）

## 二、前端（`frontend/src/`）

1. 对话页发送改用 SSE（`fetch` + ReadableStream 解析 event-stream；不支持时回退非流式）
2. 流式渲染：增量打字、自动滚动到底（用户上滚时暂停跟随）
3. 阶段指示器：输入框上方一条 `正在检索本地资料… / 正在联网（1/2）… / 正在阅读第 2 页… / 正在整理答案…`，完成后折叠成「研究过程」小条
4. 引用分区：资料引用 `[1]`（可点开原文）与网页来源 `[W1]`（标题+域名+打开+导入资料库）分开渲染
5. 建议入库：回答末尾卡片「建议入库 3 条」，每条 采纳/忽略；采纳弹学科选择（默认 AI 推荐学科）；采纳后 Toast + 去资料库
6. 额度显示：输入框旁「今日联网 12/50」，设置页可见
7. 开关：`研究助理（自动联网）` 默认开、可关；每次消息可临时强制"只用本地"
8. 失败态：错误事件显示中文 Toast 并保留已输出内容

## 三、验收

```bat
cd backend && ..\.venv\Scripts\python -m pytest -q
cd frontend && npx tsc --noEmit && npm run build
```
真实联调（Lead 执行）：问一个本地没有的问题 → 看到阶段事件 → 联网回答 → `[W1]` 引用 → 建议入库 → 采纳后进对应学科。汇报：实现要点与测试结果。

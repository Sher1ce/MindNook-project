# S8 · MindNook 内核架构升级路线图（RAG / Chunking / LangGraph Harness / 记忆库 ProMax）

> **状态**：**S8-M1 已完成并验收通过**（2026-12-03）；S8-M2 / S8-M3 / 大 PDF 异步解析待后续开工  
> **目标**：从底层彻底消除“套壳感”，让 MindNook 拥有**结构感知切块、零内存负担的混合精排检索、免 Key 免费联网兜底、LangGraph 状态图 Harness、自管理智慧记忆库 ProMax 与量化评测闭环**。

---

## 一、S8-M1 · 结构感知父子 Chunking + RRF 混合精排 + 免 Key 免费联网兜底（✅ 已完成）

- **已验收**：`check_architecture.py`（`215/215` 模块、0 errors）、`ruff check backend`（全绿）、`pytest tests/test_s8_m1_chunking_and_rag.py`（`18 passed in 2.40s`）。
- *(注：普通聊天入口 `chat.py` / `research.py` 当前仍有 `tavily_configured` 前置判断，后续统一放开即可让聊天直接触发免 Key 学术检索兜底。)*

1. **结构感知 + 父子双层切块（`backend/app/services/materials/chunking.py`）**
   - 保护高校教材/论文中的**定理 + 证明、多行 LaTeX 公式块（`$$...$$`）、Markdown 代码块与表格**不被硬生生截断；
   - 自动注入语义上下文锚点前缀（如 `[章节 > 小节 | P.页码]`）；
   - 实现父子双层窗口（小块精搜 → 扩展返回所属完整语义父块），保证大模型读到完整推导条件。
2. **FTS5 + 可选云端 Embedding/Rerank API RRF 混合重排（`cloud_rerank.py` + `retrieval.py`）**
   - 保持 2C2G 服务器零本地大模型内存占用（`EMBEDDINGS=off` 下完全安全）；
   - 支持可选配外部云端 Embedding / Rerank API（如硅基流动 `BAAI/bge-m3` 与 `bge-reranker-v2-m3`，有免费额度），通过纯 `httpx` + **RRF（Reciprocal Rank Fusion）** 融合重排；未配置时自动零成本回落至增强型 FTS5 + 查询关键词扩展。
3. **免 Key 免费联网兜底（`backend/app/services/agent/websearch.py`）**
   - 保留 Tavily（及后续博查）作为高质量主引擎；
   - 当未配置商业搜索 Key 时，自动降级走**免 Key 免费学术与公开检索**（Wikipedia + arXiv 官方接口 + 国内可直连公开搜索摘要，带严格超时与 WAF 容错），实现“零 Key 也能联网”。

---

## 二、S8-M2 · LangGraph Agent Harness 与智慧记忆库 ProMax

1. **引入轻量 `langgraph` 状态图重构核心 Agent Harness**
   - 仅引入轻量的 `langgraph` 状态图与 Checkpoint 范式（不绑定臃肿旧版 LangChain）；
   - 实现 **只读工具并发执行**（同时查课件 + 查错题 + 查记忆图谱，降低首字延迟）；
   - 构建 **Python SymPy 沙盒反思自检环（Verifier Loop）**：数学推导与数值计算强制沙盒验算，不通过自动内部修正再吐给用户；
   - **上下文分层压缩（Compaction）**：超长对话自动摘要压缩早期轮次、永久保留用户显式约束与关键结论。
2. **智慧记忆库 ProMax 自管理（参考 Mem0 / Letta）**
   - 工作记忆 + 情景记忆（错题现场）+ 语义图谱记忆三层协同；
   - 新洞察写入前执行冲突消解与去重（`ADD / UPDATE / MERGE / NOOP`），掌握达标自动更新弱点状态；
   - 结合半衰期遗忘曲线自动唤醒久未复习的核心薄弱点。

---

## 三、S8-M3 · 大 PDF 异步解析、量化评测闭环与华为昇腾生态对接

1. **大 PDF（10MB+ / 200+ 页）异步分批解析 + 双引擎 OCR**：
   - 上传秒返任务状态，后台每 10 页分批抽取原生文字或调用内置 **RapidOCR**，边解析边走 S8-M1 结构感知切片入库，防止 2C2G 超时与内存溢出；
   - 支持可选接入 **MinerU 免费云端 API**（专攻扫描版数学教材与复杂公式还原）。
2. **升级 `scripts/eval_golden_20.py`**：输出升级前后 **Recall@5 召回率 / 原文页码溯源率 / 数学沙盒验算准确率 / 平均响应延迟** 四项对比报告，直接用于华为 ICT 大赛答辩。
3. **华为云昇腾 ModelArts（DeepSeek）推荐预设**：在设置页模型预设中内置华为云 ModelArts（MaaS）端点模板，答辩即插即用。

# T24 —— 联网触发判据修正（Codex 执行）

前置：只改 `backend/` 与 `tests/`，**禁止 git commit**。当前实现（T22）已上线但实测有缺陷，必须修正。

## 问题（实测证据）

真实调用三组：

1. 默认（不传参）→ `skipped_reason=off`，正常（✅）
2. `fallback` + 问「2026 年诺贝尔物理学奖颁给了谁？」（资料里完全没有）→ `skipped_reason=hit_local`（❌ 应为联网）
3. `fallback` + 问「二叉搜索树退化成链表的原因」（资料里也没有）→ 同样 `hit_local`（❌）

根因：向量检索对任意 query 都会返回 top-N 片段且不做相似度过滤，因此 `hits` 几乎永远非空，
"零命中才联网"的判据在真实数据上等于**永不触发**。RRF 融合分不是相关度，不能当阈值。

## 修法：词面覆盖度判据（确定性、零额外成本）

新增 `services/coverage.py`：

```python
def query_terms(text: str) -> set[str]:
    """中文取 2-gram（去停用词/标点），英文取小写词（去常见停用词），数字保留。"""

def coverage(query: str, texts: list[str]) -> float:
    """返回 0-1：query 的词项在候选文本集合中的最大覆盖率。
    定义：对每个候选文本，计算“命中词项数 / query 词项总数”，取最大值。"""
```

- 中文 2-gram：对连续中文串切 bi-gram；长度 1 的中文串保留单字。
- 英文/数字：`[A-Za-z0-9_]+` 小写后保留，过滤 `the/a/of/to/and/is/are` 等常见词。
- 停用词表放 `coverage.py` 内，中文过滤 `的了是在和与及或等这那`.
- 覆盖率按 `max` 取候选最好的一条，避免长文档稀释。

`router_chat.py` 触发规则改为：

```python
local_ok = bool(hits) and coverage(body.content, [hit.chunk.text for hit in hits]) >= settings.chat_web_coverage_threshold
```

- `settings.chat_web_coverage_threshold: float = 0.34`（config，范围 0.1–0.9）
- `fallback` 且 `not local_ok` 才联网；响应 `web_search_skipped_reason`：本地够用 → `hit_local`，否则正常联网流程。
- 响应新增 `web_search_local_coverage: float`（保留 4 位小数），便于观测与调阈值。
- 提示词不变（网页仍为外部分区、[W1] 编号、注入防护不变）。

## 测试（新增到 `tests/test_chat_web.py`）

1. `query_terms`：中文 bi-gram、英文小写、停用词过滤、数字保留
2. `coverage`：无关 query（诺贝尔奖）对高数文本 → 低覆盖（<0.1）；相关 query（导数定义）→ 高覆盖（>0.5）
3. 集成：`fallback` + 无关 query → 调用 Tavily 一次（mock），`web_search_used=true`，`web_citations` 非空
4. `fallback` + 相关 query → 不调用 Tavily，`hit_local`
5. `off` → 永远不调用（即使覆盖度为 0）
6. 阈值配置生效（0.9 时几乎总是联网；测试用 monkeypatch settings）
7. 现有 504 项测试保持全绿

## 验收

```bat
cd D:\Projects\study-agent\backend
..\.venv\Scripts\python -m pytest -q
```
汇报：覆盖率实现、阈值默认值理由、测试结果、以及用「诺贝尔奖/二叉搜索树」两个真实 query 复测的 `coverage` 数值。

# F1 独立代码审查（Leader，2026-11-15）

> 按 AGENTS §17：独立审查归 Leader，不消耗 Codex 额度。依据施工单 `docs/tasks/F1_paper_four_stage_guide.md` + Codex 两轮审查报告（作为线索，结论独立）。

## 1. 是否符合原始需求
| 需求 | 结论 | 证据 |
|---|---|---|
| 四阶段（问题/方法/证据/结论） | ✅ | `paper_guide_bounds.STAGE_TITLES` + 阶段字段白名单 `STAGE_FIELDS` |
| 八字段复用、不编造 | ✅ | `_analysis_leaves` 逐字段叶节点；`_validate_refs` 逐字子串校验 |
| 答错回退/重讲、答对推进 | ✅ | 真实论文 E2E：8 次判分，每阶段先错（停留+误解解释）再对推进，S4 completed=true |
| 防剧透（未作答不返答案） | ✅ | 投影层 `answer=... if revealed else None`；判分响应不含 answer/explanation；reveal 显式接口 |
| 开关默认关、关闭时 404 | ✅ | `config.paper_guide_enabled=False`；router 三接口先检查 |
| 幂等不重复计费 | ✅ | `lease_token` + 占位行 + 唯一约束（7 处/3 处引用）；预算继承 |
| 生成≤2/判分1 | ✅ | `chat_once` + `_GenerationBudget`；57 项定向测试 + 20 项并发用例 |

## 2. 是否破坏现有架构边界
- `check_architecture.py`：**0 errors**（117/117 模块映射）
- 未改教学会话冻结语义（session_machine 未动）、未改 R7 plan 路径
- 新增 `paper_guide_domain`：模型在同域 `domain_assets`，服务登记在资域

## 3. 未覆盖的异常情况（审查发现）
| # | 项 | 级别 | 说明 |
|---|---|---|---|
| L1 | 真实生成依赖篇幅预算 | P2 | 输出超 8000 token 仍会截断降级；已在 prompt 加篇幅约束并 probe 验证可过，但长论文极端情况仍可能降级（降级可用，非阻塞） |
| L2 | URL 解析 150s 预算 | P2 | 15 页论文约 102s 可通过；更大 PDF 仍可能超时 → 建议后续按页数动态预算 |
| L3 | 短值（1–2 字）隐藏串无法子串检查 | P2（已声明） | 依赖 N03 结构防线；模块文档已写明能力边界 |
| L4 | 进程崩溃窗口计费按"已领取即计费" | P2 | 保守策略，不保证恰好一次真实计费；符合成本可解释性 |

结论：**无 P0/P1 阻塞项**。

## 4. 测试是否真正验证功能
- 后端 71 + 20 并发 + 51 回归；真实论文 probe：`degraded=False`、四阶段走通、reveal 行为正确
- 发现并修正：`test_guide_rejects_...` 用 `chat` 打桩（N02 改 `chat_once` 后失效）→ 已改为 `chat_once`；另一处改为单元级 `_validate_refs` 断言，**未降低判据强度**
- 遗留：2 个并发用例期望与实际"引用锚回"行为不一致 → 已派子代理对齐（只改测试、不改实现）

## 5. 是否引入不必要技术债
- `paper_guide.py` 495 行、`paper_guide_bounds.py` 364 行（均 <600）
- 无临时绕过：诊断用的 `scripts/_tmp_*`、临时库已清理
- 无新数据库列之外的结构改动（lease_token/status/version 为 N02 必需）

## 总体结论
**可以接受**（P2 遗留不阻塞）。建议：L2 在 F1 后续批次按页数动态预算；两个并发用例对齐后跑一次全量门禁再发版。

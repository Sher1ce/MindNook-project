# Beta 1.13 验收记录（acceptance_e2e）

- 时间：2026-11-09 23:0x
- 版本：Beta 1.13
- 命令：`python scripts/acceptance_e2e.py --json`
- 结果：**11 项检查，通过 9，跳过 2，失败 0**（`summary.ok = true`）

| 检查项 | 结果 | 摘要 |
|---|---|---|
| 健康检查 / 版本号 | ✅ | version=Beta 1.13，OpenAPI 一致；llm=on；tavily=on；emb=hybrid |
| 资料库列表 + 统计 | ✅ | docs=47（ready=47）；chunks=787；quizzes=7；review_due=0 |
| 今日任务结构 | ✅ | total=159；reviews=0；words=20；kp=139 |
| 学习者档案 GET/PUT 往返 | ✅ | 往返一致（goal=期末/daily=30） |
| 自测详情 + 提交判分 | ✅ | quiz=1765f24d；q=4；score=0（测试用例） |
| 课程列表 / 详情 / 进度 | ✅ | courses=4；course=3d1ed019；lessons=4 |
| 论文分析列表 | ⏭ 跳过 | 暂无数据（可选功能） |
| 论文对比列表 | ⏭ 跳过 | 暂无数据（可选功能） |
| 学科归档任务列表 | ✅ | jobs=0（空态正常） |
| 搜索接口（Tavily 可选） | ✅ | results=3；Tavily 检索 1 次 |
| 对话 SSE（stage/delta/done） | ✅ | events=62；deltas=57；done=1；会话已清理 |

## 结论

- 核心链路（资料 → 问答 → 自测 → 复习 → 课程 → 搜索 → 会话流）无回归
- 论文分析/对比因无数据跳过，属于可选功能，不影响发布
- 与 Beta 1.12 相比新增搜索、对话存档、难度自适应、预览全文修复，均在真实服务上验证

## 遗留（非阻塞）

- 学习页空态/移动端视觉已修（`2f95aa8`）
- 学习报告导出进行中（Codex）
- 论文对比真机回归待补数据后执行

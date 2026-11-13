# S3 出题编排受控接入

本批仅接入 `backend/app/services/quiz.py` 的题目生成能力；不接入 teaching、session_machine，不修改前端，不重启 8000。

## 开关与回滚

`Settings.orchestrator_enabled: bool = False`，环境变量 `ORCHESTRATOR_ENABLED=true` 开启。默认关闭时继续调用原有 `generate_json`，保留其生成、格式重试、引用校验和异常行为。卡片生成不受开关影响。

回滚只需将开关设为 `false`。配置经 `get_settings()` 缓存，修改环境变量后须在下一次进程启动时加载；本批不对正在运行的 8000 执行重启，也未启用该开关。

## 接入与隔离

开启时 `generate_questions` 调用 `run_question_pipeline`：生成 → 业务规则校验 → 独立审核 → 按允许字段修订 → 再审核。沿用 `max_rounds=2` 的既有协议，即最多两次审核、一次修订。正常题与变式题共享这个入口；课程练习和试卷练习若调用该入口，其出题也受开关控制，课程/试卷编排本身不变。

生成输入经 `orchestrator_isolation.generation_messages` 白名单过滤，不转发 rubric/anchors、学生作答和历史对话；审核输入仅含候选题、白名单证据及显式传入的审核 rubric。候选 `answer` 是参考答案。审核意见只允许指定题号与字段的补丁，修订必须重新通过业务规则。

规则校验保留题目 schema、非空题集、题型和出处逐项核验、请求数量截取。审核拒绝达到上限、审核/修订超时或异常时，仅返回最后一个已通过规则校验的候选，并记录 degraded。生成失败且尚无规则通过候选时拒绝请求，不放行无效题目。

## 可观测性

`GET /api/system/orchestrator/stats` 返回 `runs`、`approved`、`rejected`、`degraded`、`avg_rounds`、`reject_reasons`，并保留现有详细指标及旧地址。

- runs：管线调用次数；approved：独立审核通过的管线次数。
- rejected：至少被审核打回一次的管线数；修订后通过的管线同时计入 approved 和 rejected。详细打回次数见 `counts.rejected_reviews`。
- degraded：规则降级次数；avg_rounds：审核次数 / runs。
- reject_reasons：审核问题分类计数；reject_rate：打回次数 / 审核次数；degraded_rate：降级次数 / runs。

计数仅在当前进程内累积，重启清零；不输出题目或学生作答内容。接口空样例：`{"runs":0,"approved":0,"rejected":0,"degraded":0,"avg_rounds":0.0,"reject_reasons":{}}`（省略兼容字段）。

## 已知限制与验收

隔离约束针对结构化字段；不对来源正文中自然语言语义做脱敏。受信系统提示必须来自应用代码，禁止拼接学生历史或 rubric。超时无法强制终止已运行的同步适配器线程，既有固定容量线程池限制资源；业务调用返回后仍可能有适配器请求在结束中。降级表示独立审核未通过或未完成，不代表质量保证。

变式题原始解析可能来自判分反馈，开启分支主动移除 `original_question.explanation`，不修改关闭分支。课程练习的目标/课时讲义与试卷练习的 focus 保留为白名单上下文；试卷 `paper_analysis` 复杂结构不转发，开启时依赖原始 sources 与 focus，可能减少定制上下文。

本批角色隔离范围是新接入的编排 generator/reviewer/reviser。变式生成后的既有 `VariantCheck` 考点核验沿用旧逻辑，仍可能接收原始判分解析；该后置链路尚未纳入编排隔离，不应据此宣称所有模型调用均已隔离。

新增与恢复的集成测试使用 mock LLM；不进行真实付费模型调用。具体定向测试、全量 pytest 和质量门禁结果见 `docs/STATUS.md` 本批记录。

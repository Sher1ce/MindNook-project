## 2026-11-15 Q9 全局学习助手：后端交付，待 Lead 独立审查 / PO 验收

- 接口：POST /api/ai/assistant/ask、GET /api/ai/assistant/hints、GET/PUT /api/ai/assistant/settings；未接前端、未部署。设计：docs/design/q9-assistant-design.md（113行）。
- shared 新增 assistant_context（302行）/ assistant_ask / assistant_hints、schemas/assistant；既有 router_ai 接线；domain_shared 新增 AiHintLedger 与 UserSettings.ai_proactive_hints 默认 true，db.init_db 幂等升级旧库。设置升级向后兼容原复习配额。
- 五入口白名单剥离答案/kp_analysis/expect/rubric/内部笔记；公开笔记剥离例题/自测答案；资料只取显式范围。上下文含元信息≤8192 UTF-8字节，按优先级原子保留事实与去重来源。
- 固定只读配方；ToolBudget 跨生成及发布复核共享（≤8次、单回合≤5）；chat_once 无隐藏重试，实际LLM请求≤2。引用与动作目标白名单校验，发布前复核事实与版本。不写 KnowledgeEvidence、不改变六档、旧 quickAsk 不改。
- hints：近24h同点最近两条有效去重证据均错、全量到期≥10、解析失败或 unknown_glyphs整数>20。北京时间日账，复合主键+条件UPDATE+CHECK保证并发≤3次/日；开关关闭不签发。只在首页GET评估，无后台LLM/推送。
- 验证：扩展关联回归254 passed（含Q9专项46）；引用/统计类型等收紧后专项46 passed；最后发布事实一致性收紧后ask 16 passed。XML：q9-assistant-tests.xml、q9-assistant-final-tests.xml、q9-assistant-ask-final-tests.xml（均在本目录）。首次41项有1个测试长度常量错误，已改为按实际字符串长度断言，后续全绿。
- check_architecture.py：130/130、0 errors。quality_gate.py --fast：OVERALL PASS / exit0；Ruff/tsc/行数/架构PASS；ESLint未配置SKIP，pytest按fast SKIP。日志：q9-assistant-fast-gate.log。未运行完整门禁，外部任务持续改动/回填，不满足独占冻结条件；不声称全量或产品验收。
- CPU：扩展回归-n2期间观测到一次总CPU89%，发现外部回填；该轮随后完成，后续改用-n1；fast前采样25%。未终止外部任务或服务，未重启8000，未git commit，未修改前端。外部清洗/脚本/前端/测试改动均保留。
- 风险：无attempt级assistance绑定时，新ask在任意未结束TeachingSession/未交Quiz存在时全用户409（含home），hints抑制，可能阻止无关问答。提醒按本任务简化ledger合同，不含完整delivery去重/2h冷却/分类静音；持续信号重复GET可再领取，前端不得轮询。真实供应商和生产链路未验收。
- 前端：随页面传surface+anchors；引用展示出处；动作只导航/预览，练习/重讲/生成笔记等确认后走原接口；总开关走assistant/settings。action_clicked日志当前null，未伪报采纳。完整门禁与独立审查由Lead组织，最终产品验收归PO。

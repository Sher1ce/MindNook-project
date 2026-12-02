# MindNook v3.0 · 华为 ICT 大赛展示版

MindNook 是本地优先的学习助手。它把课程资料转化为可追溯的讲解、练习和间隔复习任务，并依据独立作答与跨时复测更新掌握度。桌面端和浏览器共用 FastAPI 后端。学习记录保存在本地 SQLite，启用远程模型或联网检索时会向所配置的服务发送相应请求。

## 程序入口与核心主循环导览（Where is the Main Loop?）

| 入口 | 职责 |
|---|---|
| [`desktop_main.py::main()`](desktop_main.py) | 选择本地端口，启动 Uvicorn，等待 `/api/health`，再打开桌面窗口。`--smoke-test` 在健康检查通过后退出。 |
| [`backend/app/main.py::create_app() / lifespan()`](backend/app/main.py) | 创建 FastAPI 应用并注册各域路由。Lifespan 初始化数据库、恢复后台任务，并在关闭时停止恢复循环。 |
| [`backend/app/services/agent/agent_engine.py::run_agent()`](backend/app/services/agent/agent_engine.py) | **核心 Agent ReAct 主循环。** 为模型筛选工具，迭代执行受预算约束的调用，把工具结果写回对话上下文，最后返回回答、引用或降级原因。 |
| [`wisdom_router.py`](backend/app/services/wisdom/wisdom_router.py) · [`wisdom_diagnosis.py`](backend/app/services/wisdom/wisdom_diagnosis.py) | 根据学习意图与诊断状态选择教学策略，维护诊断及检查点进度。 |
| [`orchestrator.py`](backend/app/services/teaching/orchestrator.py) · [`session_machine.py`](backend/app/services/teaching/session_machine.py) | 前者执行出题、审核、修订和降级，后者控制教学会话阶段、题目冻结与重试。 |
| [`AgentWorkspace.tsx`](frontend/src/components/chat/AgentWorkspace.tsx) · [`useAgentChatStream.ts`](frontend/src/components/chat/useAgentChatStream.ts) | 工作台经 `useAgentChat` 管理请求，流式 hook 消费 SSE 文本、阶段事件与诊断状态。 |

```mermaid
flowchart TD
    Desktop["desktop_main.py · main()"] --> App["backend/app/main.py · create_app()"]
    App --> Life["lifespan() · SQLite 与任务恢复"]
    App --> Chat["routers/agent/chat.py · stream_message()"]
    UI["AgentWorkspace.tsx"] --> Stream["useAgentChatStream.ts"]
    Stream -->|发送学习问题| Chat
    Chat --> Wisdom["wisdom_router.py · route_wisdom()"]
    Wisdom --> Diagnosis["wisdom_diagnosis.py · 诊断状态"]
    Chat --> Plan["research.py · prepare_agent()"]
    Plan --> Loop["agent_engine.py · run_agent()"]
    Loop --> Model["模型选择工具或直接回答"]
    Model -->|请求工具| Tool["校验预算并执行工具"]
    Tool -->|结果加入对话上下文| Model
    Model -->|回答| Reply["SSE 文本、引用和阶段"]
    Loop -->|预算耗尽或调用异常| Reply
    Reply --> Stream
    App --> Quiz["教学路由 · 测验"]
    Quiz --> Orch["orchestrator.py · 出题审核"]
    App --> Session["教学路由 · 会话"]
    Session --> Machine["session_machine.py · 阶段流转"]
```

## 项目目录结构

下图展开后端包与维护入口。前端、测试和文档列出目录及主要入口。

```text
MindNook/
├── backend/
│   ├── app/
│   │   ├── assets/
│   │   │   ├── teaching/
│   │   │   │   └── binomial_v1.json
│   │   │   └── icon.ico
│   │   ├── data/
│   │   │   ├── __init__.py
│   │   │   └── quotes_seed.py
│   │   ├── models/  # ORM 定义
│   │   │   ├── __init__.py
│   │   │   ├── auth_models.py
│   │   │   ├── base.py
│   │   │   ├── category_models.py
│   │   │   ├── curation_models.py
│   │   │   ├── domain_assets.py
│   │   │   ├── domain_chat.py
│   │   │   ├── domain_ingest.py
│   │   │   ├── domain_knowledge.py
│   │   │   ├── domain_review.py
│   │   │   ├── domain_shared.py
│   │   │   ├── domain_teaching.py
│   │   │   ├── memory_models.py
│   │   │   ├── wisdom_models.py
│   │   │   └── word_learning.py
│   │   ├── routers/
│   │   │   ├── agent/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── ai.py
│   │   │   │   ├── chat.py
│   │   │   │   ├── research.py
│   │   │   │   └── workspace.py
│   │   │   ├── knowledge/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── cards.py
│   │   │   │   ├── knowledge.py
│   │   │   │   ├── mastery.py
│   │   │   │   ├── memory.py
│   │   │   │   ├── notes.py
│   │   │   │   └── profile.py
│   │   │   ├── materials/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── archive.py
│   │   │   │   ├── categories.py
│   │   │   │   ├── chapters.py
│   │   │   │   ├── classify.py
│   │   │   │   ├── curation.py
│   │   │   │   ├── documents.py
│   │   │   │   ├── ocr.py
│   │   │   │   ├── packs.py
│   │   │   │   ├── papers.py
│   │   │   │   ├── search.py
│   │   │   │   └── subjects.py
│   │   │   ├── review/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── checkin.py
│   │   │   │   ├── cram.py
│   │   │   │   ├── mistakes.py
│   │   │   │   ├── retention.py
│   │   │   │   ├── review.py
│   │   │   │   ├── today.py
│   │   │   │   ├── word_plan.py
│   │   │   │   └── words.py
│   │   │   ├── system/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── auth.py
│   │   │   │   ├── data.py
│   │   │   │   ├── quotes.py
│   │   │   │   └── system.py
│   │   │   ├── teaching/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── analogies.py
│   │   │   │   ├── courses.py
│   │   │   │   ├── good_questions.py
│   │   │   │   ├── learning.py
│   │   │   │   ├── learning_plan.py
│   │   │   │   ├── questions.py
│   │   │   │   ├── quizzes.py
│   │   │   │   ├── teaching_session.py
│   │   │   │   └── writing.py
│   │   │   ├── wisdom/
│   │   │   │   ├── __init__.py
│   │   │   │   └── wisdom.py
│   │   │   └── __init__.py
│   │   ├── schemas/  # 公开输入与输出契约
│   │   │   ├── __init__.py
│   │   │   ├── agent_actions.py
│   │   │   ├── ai_assistant.py
│   │   │   ├── assistant.py
│   │   │   ├── category_schemas.py
│   │   │   ├── common.py
│   │   │   ├── content.py
│   │   │   ├── curation_schemas.py
│   │   │   ├── exam.py
│   │   │   ├── knowledge.py
│   │   │   ├── notes.py
│   │   │   ├── paper_compare_schemas.py
│   │   │   ├── paper_guide_bounds.py
│   │   │   ├── paper_schemas.py
│   │   │   ├── quiz.py
│   │   │   ├── review.py
│   │   │   ├── teaching.py
│   │   │   ├── visualization.py
│   │   │   └── wisdom_schemas.py
│   │   ├── services/
│   │   │   ├── agent/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── agent_actions.py
│   │   │   │   ├── agent_engine.py  # ReAct 主循环
│   │   │   │   ├── ai_contract.py
│   │   │   │   ├── ai_tool_code.py
│   │   │   │   ├── ai_tool_docs.py
│   │   │   │   ├── ai_tool_math.py
│   │   │   │   ├── ai_tool_paths.py
│   │   │   │   ├── ai_tool_router.py
│   │   │   │   ├── ai_tool_subjects.py
│   │   │   │   ├── ai_tools.py
│   │   │   │   ├── ai_tools_helpers.py
│   │   │   │   ├── assistant_ask.py
│   │   │   │   ├── assistant_context.py
│   │   │   │   ├── assistant_hints.py
│   │   │   │   ├── chat_context.py
│   │   │   │   ├── chat_images.py
│   │   │   │   ├── chat_router_helpers.py
│   │   │   │   ├── chat_save.py
│   │   │   │   ├── llm.py
│   │   │   │   ├── research.py
│   │   │   │   ├── research_web.py
│   │   │   │   ├── viz_template_catalog.py
│   │   │   │   ├── viz_templates.py
│   │   │   │   ├── websearch.py
│   │   │   │   └── workspace.py
│   │   │   ├── knowledge/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── insights.py
│   │   │   │   ├── knowledge.py
│   │   │   │   ├── knowledge_evidence.py
│   │   │   │   ├── knowledge_path.py
│   │   │   │   ├── knowledge_prerequisites.py
│   │   │   │   ├── learning_report.py
│   │   │   │   ├── mastery_map.py
│   │   │   │   ├── mastery_overview.py
│   │   │   │   ├── mastery_policy.py
│   │   │   │   ├── memory_bank.py
│   │   │   │   ├── memory_bank_ops.py
│   │   │   │   ├── memory_lifecycle.py
│   │   │   │   ├── notes_agent.py
│   │   │   │   ├── notes_context.py
│   │   │   │   ├── notes_merge.py
│   │   │   │   ├── profile.py
│   │   │   │   └── summarizer.py
│   │   │   ├── materials/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── archive.py
│   │   │   │   ├── archive_helpers.py
│   │   │   │   ├── arxiv.py
│   │   │   │   ├── categories.py
│   │   │   │   ├── category_migration.py
│   │   │   │   ├── chapters.py
│   │   │   │   ├── chunking.py
│   │   │   │   ├── classify.py
│   │   │   │   ├── content_search.py
│   │   │   │   ├── curation.py
│   │   │   │   ├── curation_changes.py
│   │   │   │   ├── curation_gc.py
│   │   │   │   ├── curation_queue.py
│   │   │   │   ├── curation_rules.py
│   │   │   │   ├── data_common.py
│   │   │   │   ├── data_export.py
│   │   │   │   ├── data_guard.py
│   │   │   │   ├── data_import.py
│   │   │   │   ├── data_portability.py
│   │   │   │   ├── document_assistant.py
│   │   │   │   ├── document_organizer.py
│   │   │   │   ├── document_profiles.py
│   │   │   │   ├── document_repair.py
│   │   │   │   ├── document_scope.py
│   │   │   │   ├── documents.py
│   │   │   │   ├── downloads.py
│   │   │   │   ├── embeddings.py
│   │   │   │   ├── ocr.py
│   │   │   │   ├── ocr_calibrate.py
│   │   │   │   ├── ocr_layout.py
│   │   │   │   ├── ocr_vision.py
│   │   │   │   ├── packs.py
│   │   │   │   ├── paper_compare.py
│   │   │   │   ├── paper_compare_helpers.py
│   │   │   │   ├── paper_guide.py
│   │   │   │   ├── papers.py
│   │   │   │   ├── parsing.py
│   │   │   │   ├── pdf_layout.py
│   │   │   │   ├── pdf_quality.py
│   │   │   │   ├── quotes.py
│   │   │   │   ├── retrieval.py
│   │   │   │   ├── search.py
│   │   │   │   ├── summarize.py
│   │   │   │   └── text_clean.py
│   │   │   ├── platform/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── auth_admin.py
│   │   │   │   ├── auth_context.py
│   │   │   │   ├── auth_service.py
│   │   │   │   ├── concurrency.py
│   │   │   │   ├── coverage.py
│   │   │   │   ├── entry_compat.py
│   │   │   │   ├── idempotency.py
│   │   │   │   ├── license_guard.py
│   │   │   │   ├── limits.py
│   │   │   │   ├── prompts.py
│   │   │   │   └── sections.py
│   │   │   ├── review/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── cram.py
│   │   │   │   ├── due_service.py
│   │   │   │   ├── mistake_migration.py
│   │   │   │   ├── mistake_redo.py
│   │   │   │   ├── mistake_states.py
│   │   │   │   ├── mistakes.py
│   │   │   │   ├── retention.py
│   │   │   │   ├── review_queue.py
│   │   │   │   ├── srs.py
│   │   │   │   ├── study_checkin.py
│   │   │   │   ├── word_plan.py
│   │   │   │   ├── word_sessions.py
│   │   │   │   └── wordbook.py
│   │   │   ├── teaching/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── adaptive.py
│   │   │   │   ├── analogies.py
│   │   │   │   ├── answer_key.py
│   │   │   │   ├── course_bootstrap.py
│   │   │   │   ├── courses.py
│   │   │   │   ├── daily_plan.py
│   │   │   │   ├── daily_plan_tasks.py
│   │   │   │   ├── exam_grading.py
│   │   │   │   ├── exam_guard.py
│   │   │   │   ├── exam_mode.py
│   │   │   │   ├── exam_projection.py
│   │   │   │   ├── good_questions.py
│   │   │   │   ├── learning_helpers.py
│   │   │   │   ├── learning_suggest.py
│   │   │   │   ├── orchestrator.py
│   │   │   │   ├── orchestrator_isolation.py
│   │   │   │   ├── orchestrator_runtime.py
│   │   │   │   ├── plan_completion.py
│   │   │   │   ├── plan_execution.py
│   │   │   │   ├── plan_policy.py
│   │   │   │   ├── quiz.py
│   │   │   │   ├── quiz_export.py
│   │   │   │   ├── session_machine.py
│   │   │   │   ├── teaching.py
│   │   │   │   ├── teaching_parsing.py
│   │   │   │   ├── teaching_prompts.py
│   │   │   │   ├── teaching_visualization.py
│   │   │   │   ├── variants.py
│   │   │   │   └── writing.py
│   │   │   ├── wisdom/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── wisdom_clustering.py
│   │   │   │   ├── wisdom_diagnosis.py
│   │   │   │   ├── wisdom_grader.py
│   │   │   │   ├── wisdom_graph_algo.py
│   │   │   │   ├── wisdom_links.py
│   │   │   │   ├── wisdom_memory_md.py
│   │   │   │   ├── wisdom_micro_checks.py
│   │   │   │   ├── wisdom_observations.py
│   │   │   │   ├── wisdom_policy.py
│   │   │   │   ├── wisdom_router.py
│   │   │   │   ├── wisdom_router_helpers.py
│   │   │   │   ├── wisdom_scoring.py
│   │   │   │   ├── wisdom_spine.py
│   │   │   │   └── wisdom_subskills_logic.py
│   │   │   └── __init__.py
│   │   ├── __init__.py
│   │   ├── config.py
│   │   ├── db.py
│   │   ├── exam_migration.py
│   │   ├── llm.py
│   │   ├── main.py  # FastAPI 应用工厂与生命周期
│   │   └── request_limits.py
│   ├── data/
│   │   ├── packs/
│   │   │   ├── cet4-translation.json
│   │   │   ├── cet4-writing.json
│   │   │   ├── gaoshu-formula.json
│   │   │   └── se-intro.json
│   │   ├── cet_words.json
│   │   └── WORDLIST_LICENSE.txt
│   ├── scripts/
│   │   ├── close_expired_attempts.py
│   │   └── migrate_exam_mode.py
│   ├── exam-quality-fast.log
│   ├── exam-quality-gate-initial.log
│   ├── exam-quality-gate.log
│   ├── pytest.ini
│   ├── requirements-embeddings.txt
│   └── requirements.txt
├── data/  # 运行数据与用户材料
├── docs/
│   ├── audit/
│   ├── checkpoints/
│   ├── design/
│   ├── design-mockups/
│   ├── evidence/
│   ├── guides/
│   ├── icon/
│   ├── ops/
│   ├── product/
│   ├── project-brain/
│   ├── reference/
│   ├── review/
│   ├── screenshots/
│   ├── tasks/
│   ├── ARCHITECTURE.md
│   └── QUALITY-EXEMPTIONS.md
├── frontend/  # React 18 + TypeScript + Vite
│   ├── public/
│   ├── src/
│   │   ├── api/
│   │   │   ├── client/
│   │   │   └── types/
│   │   ├── components/
│   │   │   ├── assistant/
│   │   │   ├── category/
│   │   │   ├── chat/
│   │   │   │   ├── AgentWorkspace.tsx
│   │   │   │   └── useAgentChatStream.ts
│   │   │   ├── exam/
│   │   │   ├── heatmap/
│   │   │   ├── home/
│   │   │   ├── illustrations/
│   │   │   ├── learning/
│   │   │   ├── library/
│   │   │   ├── notes/
│   │   │   ├── paper/
│   │   │   ├── practice/
│   │   │   ├── quickAsk/
│   │   │   ├── quiz/
│   │   │   ├── review/
│   │   │   ├── subject/
│   │   │   ├── teaching/
│   │   │   ├── visualization/
│   │   │   │   └── binomial/
│   │   │   ├── wisdom/
│   │   │   └── words/
│   │   ├── contexts/
│   │   ├── hooks/
│   │   ├── pages/
│   │   │   ├── learning/
│   │   │   └── subject/
│   │   ├── styles/
│   │   ├── utils/
│   │   ├── App.tsx
│   │   ├── index.css
│   │   ├── main.tsx
│   │   ├── tailwind.config.js
│   │   └── theme.ts
│   ├── eslint.config.js
│   ├── index.html
│   ├── package.json
│   ├── tsconfig.json
│   └── vite.config.ts
├── samples/
├── scripts/
│   ├── data/
│   │   └── learning-data-repair/
│   │       ├── applied.json
│   │       ├── before.db
│   │       ├── before.db-shm
│   │       ├── before.db-wal
│   │       ├── dry-run.json
│   │       ├── idempotency.json
│   │       ├── independent-audit.json
│   │       ├── plan-reverified.json
│   │       ├── pytest-reverify.log
│   │       ├── quality-gate-initial.log
│   │       ├── quality-gate-interrupted.log
│   │       ├── quality-gate-reverified.log
│   │       ├── quality-gate.log
│   │       ├── result.json
│   │       ├── reverify-apply-result.json
│   │       ├── reverify-dry-run.json
│   │       ├── review-agent-dry-run.json
│   │       ├── review-agent-fixed-dry-run.json
│   │       ├── rollback-rehearsal.db
│   │       ├── rollback-rehearsal.json
│   │       ├── rollback-reverified-result.json
│   │       ├── rollback-reverified.db
│   │       ├── rollback-reverified.db-shm
│   │       ├── rollback-reverified.db-wal
│   │       ├── rollback-reverified.json
│   │       └── verification.json
│   ├── prompts/
│   │   ├── f1_review.txt
│   │   ├── f2_impl.txt
│   │   ├── f2a_production.txt
│   │   ├── f2a_production_v2.txt
│   │   └── f2a_production_v3.txt
│   ├── tools/  # 维护、审计、OCR 与离线导入工具
│   │   ├── acceptance_e2e.py
│   │   ├── acceptance_e2e_checks.py
│   │   ├── audit_s2_tree.mjs
│   │   ├── audit_teaching_session.mjs
│   │   ├── auto_release_113.py
│   │   ├── auto_release_116.py
│   │   ├── auto_workflow.py
│   │   ├── auto_workflow_v2.py
│   │   ├── auto_workflow_v3.py
│   │   ├── auto_workflow_v4.py
│   │   ├── backfill_clean_text.py
│   │   ├── build_math_ocr_corrected.py
│   │   ├── build_math_ocr_md.py
│   │   ├── build_wordlist.py
│   │   ├── bulk_import.py
│   │   ├── check_r7_m3_request.cjs
│   │   ├── cleanup-browsers.bat
│   │   ├── cleanup_audit_data.py
│   │   ├── cleanup_learning_qa.py
│   │   ├── codex_pipeline.py
│   │   ├── coverage_report.py
│   │   ├── dedupe_chunks.py
│   │   ├── e2e_check.py
│   │   ├── fix_collab_codex_path.py
│   │   ├── import_cpp_profile.py
│   │   ├── import_legacy_chat.py
│   │   ├── import_math_ocr_corrected.py
│   │   ├── import_math_ocr_doc.py
│   │   ├── import_swe_profile.py
│   │   ├── learning_repair_store.py
│   │   ├── merge_knowledge_points.py
│   │   ├── ocr_benchmark.py
│   │   ├── ocr_compare.py
│   │   ├── ocr_math_57.py
│   │   ├── ocr_math_57_v2.py
│   │   ├── ocr_pdf_to_md.py
│   │   ├── ocr_perf.py
│   │   ├── ocr_triple_align.py
│   │   ├── r7_m3_smoke.cjs
│   │   ├── reindex_clean_chunks.py
│   │   ├── repair_learning_data.py
│   │   ├── report_math_ocr_corrected.py
│   │   ├── reset_test_data.py
│   │   ├── retest_teaching_depths.py
│   │   ├── teaching_eval.py
│   │   └── teaching_eval_metrics.py
│   ├── backup_cloud.sh
│   ├── backup_restore.py
│   ├── backup_restore_ops.py
│   ├── build_cloud_client.py
│   ├── build_desktop.py
│   ├── check_architecture.py
│   ├── close_stale_sessions.py
│   ├── eval_golden_20.py
│   ├── manage_cloud_users.py
│   ├── pack_cloud_release.py
│   ├── quality_gate.py
│   ├── release_all.py
│   └── verify_delta.py
├── tests/
│   ├── artifacts/
│   ├── fixtures/
│   ├── reports/
│   └── conftest.py
├── .env.cloud.example
├── .env.example
├── AGENTS.md
├── Caddyfile
├── desktop_client.py  # 连接远端服务的桌面入口
├── desktop_main.py  # 本地桌面入口
├── docker-compose.yml
├── Dockerfile
├── LICENSE
├── MindNook.spec
├── README.md
├── requirements-cloud.txt
├── ruff.toml
└── start.bat
```

各路由与服务的逻辑域、职责和跨域导入见 [架构清单](docs/ARCHITECTURE.md)。

## 本地运行

在项目根目录执行（Windows，Python 3.11+，Node.js）。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
.\.venv\Scripts\python.exe desktop_main.py
```

桌面启动器会优先使用原生 WebView。使用浏览器时，可运行 `desktop_main.py --browser`，或直接启动 Web 服务。

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

配置项以 [`.env.example`](.env.example) 与 [`backend/app/config.py`](backend/app/config.py) 为准。可在应用设置中填入 DeepSeek Key 以使用生成能力。联网搜索使用可选的 Tavily Key。启用 `ORCHESTRATOR_ENABLED` 后，出题可走审核与修订流程。

## 验收命令

```powershell
.\.venv\Scripts\python.exe scripts/quality_gate.py --fast
.\.venv\Scripts\python.exe scripts/eval_golden_20.py --mock --diff-last
.\.venv\Scripts\python.exe desktop_main.py --smoke-test
$env:QG_PYTEST_WORKERS = '4'
.\.venv\Scripts\python.exe scripts/quality_gate.py
```

快速门禁包含静态检查、架构清单和行数检查。完整门禁追加 pytest。使用真实模型的演示需要单独配置 Key，黄金样例的 mock 模式使用确定性契约检查。

[MIT 许可](LICENSE)

# 跨域依赖明细

<!-- architecture-dependencies:start -->
| `backend/app/services/review/quick_review.py` | 知 `backend/app/services/knowledge/memory_self_manage.py`<br>shared `backend/app/services/platform/auth_context.py`<br>教 `backend/app/services/teaching/exam_guard.py` |
| `backend/app/services/review/review_metadata.py` | 知 `backend/app/services/knowledge/knowledge.py` |
下表登记跨域直接导入，含函数内导入。域以模块清单为准。

| 调用方完整路径 | 跨域直接导入（目标域与完整路径） |
|---|---|
| `backend/app/routers/agent/ai.py` | shared `backend/app/services/agent/ai_contract.py`<br>shared `backend/app/services/agent/ai_tools.py`<br>shared `backend/app/services/agent/assistant_ask.py`<br>shared `backend/app/services/agent/assistant_hints.py`<br>shared `backend/app/services/platform/auth_context.py`<br>教 `backend/app/services/teaching/exam_guard.py` |
| `backend/app/routers/agent/chat.py` | 知 `backend/app/services/knowledge/profile.py`<br>资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/auth_service.py`<br>shared `backend/app/services/platform/coverage.py`<br>shared `backend/app/services/platform/prompts.py`<br>教 `backend/app/services/teaching/exam_guard.py`<br>shared `backend/app/services/wisdom/wisdom_micro_checks.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py`<br>shared `backend/app/services/wisdom/wisdom_router.py` |
| `backend/app/routers/agent/research.py` | 资 `backend/app/routers/materials/documents.py`<br>资 `backend/app/services/materials/document_ingest.py`<br>资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/limits.py` |
| `backend/app/routers/agent/workspace.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/knowledge/cards.py` | 资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/knowledge/knowledge.py` | 资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/knowledge/mastery.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/knowledge/memory.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/knowledge/notes.py` | 聊 `backend/app/services/agent/chat_save.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/knowledge/profile.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/archive.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/chapters.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/classify.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/curation.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/documents.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>入 `backend/app/services/materials/downloads.py`<br>入 `backend/app/services/materials/ocr.py`<br>入 `backend/app/services/materials/parsing.py`<br>入 `backend/app/services/materials/pdf_split.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/limits.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/routers/materials/ocr.py` | shared `backend/app/services/platform/limits.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/routers/materials/packs.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/papers.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/search.py` | 聊 `backend/app/services/agent/research.py`<br>聊 `backend/app/services/agent/websearch.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/subjects.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/review/cram.py` | shared `backend/app/services/platform/entry_compat.py` |
| `backend/app/routers/review/mistakes.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/idempotency.py`<br>教 `backend/app/services/teaching/plan_execution.py` |
| `backend/app/routers/review/retention.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/entry_compat.py`<br>shared `backend/app/services/platform/idempotency.py`<br>教 `backend/app/services/teaching/plan_execution.py` |
| `backend/app/routers/review/review.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py`<br>知 `backend/app/services/knowledge/memory_bank.py`<br>资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/concurrency.py`<br>shared `backend/app/services/platform/entry_compat.py`<br>shared `backend/app/services/platform/idempotency.py`<br>教 `backend/app/services/teaching/plan_execution.py`<br>教 `backend/app/services/teaching/quiz.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py` |
| `backend/app/routers/review/today.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/mastery_policy.py`<br>资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/entry_compat.py` |
| `backend/app/routers/review/word_plan.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/review/words.py` | 聊 `backend/app/services/agent/websearch.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/idempotency.py`<br>教 `backend/app/services/teaching/plan_execution.py` |
| `backend/app/routers/system/data.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/system/quotes.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/system/system.py` | 资 `backend/app/services/materials/embeddings.py`<br>复 `backend/app/services/review/review_queue.py`<br>教 `backend/app/services/teaching/orchestrator.py` |
| `backend/app/routers/teaching/analogies.py` | 资 `backend/app/services/materials/documents.py` |
| `backend/app/routers/teaching/courses.py` | 聊 `backend/app/services/agent/research.py`<br>资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/routers/teaching/good_questions.py` | 资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/teaching/learning.py` | 资 `backend/app/routers/materials/subjects.py`<br>知 `backend/app/services/knowledge/insights.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py`<br>知 `backend/app/services/knowledge/learning_report.py`<br>知 `backend/app/services/knowledge/profile.py`<br>知 `backend/app/services/knowledge/summarizer.py`<br>资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/search.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/idempotency.py`<br>复 `backend/app/services/review/mistake_states.py` |
| `backend/app/routers/teaching/learning_plan.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/teaching/questions.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>资 `backend/app/services/materials/chapters.py`<br>资 `backend/app/services/materials/documents.py` |
| `backend/app/routers/teaching/quizzes.py` | 聊 `backend/app/services/agent/workspace.py`<br>知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py`<br>知 `backend/app/services/knowledge/memory_bank.py`<br>资 `backend/app/services/materials/chapters.py`<br>资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/idempotency.py`<br>复 `backend/app/services/review/mistake_states.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py` |
| `backend/app/routers/teaching/teaching_session.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/idempotency.py` |
| `backend/app/routers/teaching/writing.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/idempotency.py` |
| `backend/app/routers/wisdom/wisdom.py` | 资 `backend/app/services/materials/document_profiles.py`<br>shared `backend/app/services/platform/auth_context.py`<br>教 `backend/app/services/teaching/exam_guard.py`<br>shared `backend/app/services/wisdom/wisdom_micro_checks.py`<br>shared `backend/app/services/wisdom/wisdom_router.py` |
| `backend/app/services/agent/agent_actions.py` | shared `backend/app/services/agent/ai_contract.py`<br>知 `backend/app/services/knowledge/memory_lifecycle.py`<br>教 `backend/app/services/teaching/exam_guard.py`<br>教 `backend/app/services/teaching/exam_mode.py`<br>知 `backend/app/services/wisdom/wisdom_memory_md.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py` |
| `backend/app/services/agent/agent_engine.py` | shared `backend/app/services/agent/ai_contract.py`<br>shared `backend/app/services/agent/ai_tools.py`<br>教 `backend/app/services/teaching/exam_guard.py`<br>教 `backend/app/services/teaching/exam_mode.py`<br>shared `backend/app/services/wisdom/wisdom_policy.py` |
| `backend/app/services/agent/agent_stream.py` | 无跨域直接导入 |
| `backend/app/services/agent/ai_tool_code.py` | 资 `backend/app/services/materials/search.py` |
| `backend/app/services/agent/ai_tool_docs.py` | 资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py`<br>资 `backend/app/services/materials/search.py`<br>聊 `backend/app/services/agent/ai_tool_course.py`<br>教 `backend/app/services/teaching/lesson_refiner.py` |
| `backend/app/services/agent/ai_tool_course.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/heavy_work.py`<br>教 `backend/app/services/teaching/course_creation.py`<br>教 `backend/app/services/teaching/course_evidence.py`<br>教 `backend/app/services/teaching/course_generation.py`<br>教 `backend/app/services/teaching/course_spec_drafts.py` |
| `backend/app/services/agent/ai_tool_paths.py` | 知 `backend/app/services/knowledge/knowledge_path.py`<br>知 `backend/app/services/knowledge/notes_context.py` |
| `backend/app/services/agent/ai_tool_subjects.py` | 复 `backend/app/services/review/wordbook.py`<br>教 `backend/app/services/teaching/writing.py`<br>知 `backend/app/services/wisdom/wisdom_diagnosis.py`<br>知 `backend/app/services/wisdom/wisdom_scoring.py`<br>知 `backend/app/services/wisdom/wisdom_spine.py` |
| `backend/app/services/agent/ai_tools.py` | 聊 `backend/app/services/agent/agent_actions.py`<br>聊 `backend/app/services/agent/chat_images.py`<br>聊 `backend/app/services/agent/viz_templates.py`<br>聊 `backend/app/services/agent/workspace.py`<br>知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/mastery_policy.py`<br>知 `backend/app/services/knowledge/memory_bank.py`<br>资 `backend/app/services/materials/retrieval.py`<br>资 `backend/app/services/materials/search.py` |
| `backend/app/services/agent/assistant_ask.py` | 知 `backend/app/services/wisdom/wisdom_observations.py` |
| `backend/app/services/agent/assistant_context.py` | 知 `backend/app/services/knowledge/mastery_overview.py`<br>知 `backend/app/services/knowledge/notes_context.py`<br>教 `backend/app/services/teaching/daily_plan.py` |
| `backend/app/services/agent/assistant_hints.py` | 复 `backend/app/services/review/srs.py` |
| `backend/app/services/agent/chat_context.py` | 资 `backend/app/services/materials/documents.py` |
| `backend/app/services/agent/chat_images.py` | shared `backend/app/services/agent/ai_contract.py`<br>入 `backend/app/services/materials/ocr.py`<br>入 `backend/app/services/materials/ocr_layout.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/agent/chat_router_helpers.py` | shared `backend/app/services/wisdom/wisdom_router.py`<br>教 `backend/app/services/teaching/teaching_visualization.py` |
| `backend/app/services/agent/chat_save.py` | 资 `backend/app/services/materials/documents.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py` |
| `backend/app/services/agent/research.py` | 知 `backend/app/services/knowledge/profile.py`<br>资 `backend/app/services/materials/retrieval.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/auth_service.py`<br>shared `backend/app/services/platform/coverage.py`<br>shared `backend/app/services/platform/prompts.py`<br>shared `backend/app/services/wisdom/wisdom_micro_checks.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py`<br>shared `backend/app/services/wisdom/wisdom_router.py` |
| `backend/app/services/agent/research_web.py` | shared `backend/app/services/platform/coverage.py` |
| `backend/app/services/agent/viz_template_extra.py` | 无跨域直接导入 |
| `backend/app/services/agent/viz_templates.py` | shared `backend/app/services/agent/ai_contract.py` |
| `backend/app/services/agent/web_search_sources.py` | 无跨域直接导入 |
| `backend/app/services/agent/websearch.py` | 入 `backend/app/services/materials/downloads.py`<br>入 `backend/app/services/materials/parsing.py`<br>shared `backend/app/services/platform/user_llm_secrets.py` |
| `backend/app/services/agent/workspace.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/knowledge/insights.py` | shared `backend/app/services/platform/auth_context.py`<br>复 `backend/app/services/review/mistake_states.py` |
| `backend/app/services/knowledge/knowledge.py` | shared `backend/app/services/platform/concurrency.py` |
| `backend/app/services/knowledge/knowledge_evidence.py` | shared `backend/app/services/platform/concurrency.py` |
| `backend/app/services/knowledge/mastery_map.py` | 资 `backend/app/services/materials/documents.py` |
| `backend/app/services/knowledge/mastery_overview.py` | shared `backend/app/services/agent/ai_contract.py`<br>复 `backend/app/services/review/mistake_states.py` |
| `backend/app/services/knowledge/mastery_policy.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/knowledge/memory_bank.py` | shared `backend/app/services/agent/ai_contract.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/knowledge/memory_bank_ops.py` | shared `backend/app/services/agent/ai_contract.py` |
| `backend/app/services/knowledge/notes_context.py` | shared `backend/app/services/agent/ai_contract.py` |
| `backend/app/services/knowledge/profile.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/knowledge/summarizer.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/materials/archive.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/materials/archive_helpers.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>入 `backend/app/services/materials/parsing.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/materials/arxiv.py` | 聊 `backend/app/services/agent/websearch.py` |
| `backend/app/services/materials/categories.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/materials/chapters.py` | 知 `backend/app/services/knowledge/knowledge.py` |
| `backend/app/services/materials/chunking.py` | shared `backend/app/services/platform/sections.py` |
| `backend/app/services/materials/classify.py` | shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/materials/curation_queue.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/materials/document_assistant.py` | 入 `backend/app/services/materials/chunking.py`<br>入 `backend/app/services/materials/parsing.py` |
| `backend/app/services/materials/document_ingest.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>入 `backend/app/services/materials/classify.py`<br>入 `backend/app/services/materials/pdf_split.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/user_llm_secrets.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/services/materials/document_profiles.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/materials/document_repair.py` | 入 `backend/app/services/materials/chunking.py`<br>入 `backend/app/services/materials/ocr.py`<br>入 `backend/app/services/materials/ocr_transcription.py`<br>入 `backend/app/services/materials/ocr_vision.py`<br>入 `backend/app/services/materials/parsing.py`<br>入 `backend/app/services/materials/pdf_layout.py`<br>入 `backend/app/services/materials/pdf_quality.py`<br>入 `backend/app/services/materials/text_clean.py`<br>shared `backend/app/services/platform/limits.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/services/materials/documents.py` | 入 `backend/app/services/materials/chunking.py`<br>入 `backend/app/services/materials/parsing.py`<br>入 `backend/app/services/materials/pdf_quality.py`<br>入 `backend/app/services/materials/text_clean.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/limits.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/services/materials/downloads.py` | shared `backend/app/services/platform/limits.py` |
| `backend/app/services/materials/ocr_transcription.py` | shared `backend/app/config.py`<br>shared `backend/app/llm.py` |
| `backend/app/services/materials/packs.py` | 资 `backend/app/services/materials/documents.py` |
| `backend/app/services/materials/paper_compare.py` | 入 `backend/app/services/materials/parsing.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/limits.py` |
| `backend/app/services/materials/paper_guide.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/materials/papers.py` | 教 `backend/app/routers/teaching/quizzes.py`<br>入 `backend/app/services/materials/downloads.py`<br>入 `backend/app/services/materials/parsing.py`<br>shared `backend/app/services/platform/auth_context.py`<br>教 `backend/app/services/teaching/quiz.py` |
| `backend/app/services/materials/parsing.py` | shared `backend/app/services/platform/limits.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/services/materials/pdf_split.py` | shared `backend/app/services/platform/limits.py` |
| `backend/app/services/materials/retrieval.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/sections.py` |
| `backend/app/services/materials/summarize.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/platform/entry_compat.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/mastery_policy.py`<br>资 `backend/app/services/materials/chapters.py`<br>复 `backend/app/services/review/review_queue.py`<br>复 `backend/app/services/review/srs.py`<br>复 `backend/app/services/review/wordbook.py`<br>教 `backend/app/services/teaching/plan_policy.py` |
| `backend/app/services/review/cram.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/mastery_policy.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/review/due_service.py` | 复 `backend/app/services/review/review_queue.py` |
| `backend/app/services/review/mistake_redo.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py` |
| `backend/app/services/review/mistake_states.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/review/mistakes.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py`<br>资 `backend/app/services/materials/chapters.py`<br>入 `backend/app/services/materials/classify.py`<br>资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/summarize.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/prompts.py`<br>教 `backend/app/services/teaching/answer_key.py`<br>教 `backend/app/services/teaching/good_questions.py` |
| `backend/app/services/review/retention.py` | 资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/review/review_queue.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/review/srs.py` | shared `backend/app/services/platform/concurrency.py` |
| `backend/app/services/review/study_checkin.py` | 知 `backend/app/services/knowledge/insights.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/review/word_sessions.py` | 知 `backend/app/services/knowledge/knowledge_evidence.py` |
| `backend/app/services/review/wordbook.py` | shared `backend/app/services/platform/concurrency.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/teaching/adaptive.py` | 知 `backend/app/services/knowledge/mastery_policy.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/teaching/analogies.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/summarize.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/teaching/answer_key.py` | 资 `backend/app/services/materials/retrieval.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/sections.py` |
| `backend/app/services/teaching/course_bootstrap.py` | 资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/teaching/course_creation.py` | 资 `backend/app/services/materials/documents.py`<br>shared `backend/app/llm.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/services/teaching/course_spec_drafts.py` | 资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/teaching/course_selection.py` | 无跨域直接导入 |
| `backend/app/services/teaching/course_evidence.py` | 资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py` |
| `backend/app/services/teaching/course_block_edit.py` | 聊 `backend/app/services/agent/harness_graph.py`<br>资 `backend/app/services/materials/documents.py`<br>shared `backend/app/llm.py` |
| `backend/app/services/teaching/course_workspace.py` | 资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/teaching/course_feedback.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py`<br>知 `backend/app/services/knowledge/mastery_policy.py`<br>知 `backend/app/services/knowledge/memory_lifecycle.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/teaching/course_lesson_jobs.py` | 聊 `backend/app/services/agent/harness_graph.py`<br>shared `backend/app/config.py`<br>shared `backend/app/db.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/heavy_work.py`<br>shared `backend/app/services/platform/user_llm_secrets.py` |
| `backend/app/services/teaching/course_lesson_writer.py` | shared `backend/app/llm.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/teaching/lecture_blocks.py` | 无跨域直接导入 |
| `backend/app/services/teaching/course_planning.py` | shared `backend/app/services/platform/prompts.py`<br>教 `backend/app/services/teaching/course_evidence.py`<br>教 `backend/app/services/teaching/course_generation.py`<br>教 `backend/app/services/teaching/course_quality.py` |
| `backend/app/services/teaching/course_quality.py` | 教 `backend/app/services/teaching/course_evidence.py` |
| `backend/app/services/teaching/courses.py` | 资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py`<br>shared `backend/app/services/platform/auth_context.py`<br>教 `backend/app/services/teaching/course_planning.py` |
| `backend/app/services/teaching/lesson_refiner.py` | 教：复用教域建课、课程进度和考试保护服务<br>教 `backend/app/services/teaching/course_generation.py` |
| `backend/app/services/teaching/daily_plan.py` | 知 `backend/app/services/knowledge/profile.py`<br>复 `backend/app/services/review/srs.py` |
| `backend/app/services/teaching/daily_plan_tasks.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/knowledge_prerequisites.py`<br>知 `backend/app/services/knowledge/mastery_policy.py`<br>复 `backend/app/services/review/mistake_states.py`<br>复 `backend/app/services/review/review_queue.py` |
| `backend/app/services/teaching/exam_grading.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py`<br>复 `backend/app/services/review/mistake_states.py` |
| `backend/app/services/teaching/exam_mode.py` | 资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/idempotency.py` |
| `backend/app/services/teaching/good_questions.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>资 `backend/app/services/materials/summarize.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/teaching/learning_helpers.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/teaching/learning_suggest.py` | 知 `backend/app/services/knowledge/mastery_policy.py` |
| `backend/app/services/teaching/plan_completion.py` | 复 `backend/app/services/review/mistake_states.py`<br>复 `backend/app/services/review/srs.py` |
| `backend/app/services/teaching/plan_execution.py` | 复 `backend/app/services/review/mistake_states.py`<br>复 `backend/app/services/review/retention.py`<br>复 `backend/app/services/review/srs.py` |
| `backend/app/services/teaching/plan_policy.py` | 知 `backend/app/services/knowledge/mastery_policy.py`<br>知 `backend/app/services/knowledge/profile.py`<br>shared `backend/app/services/review/due_service.py`<br>复 `backend/app/services/review/srs.py` |
| `backend/app/services/teaching/quiz.py` | shared `backend/app/services/platform/prompts.py`<br>复 `backend/app/services/review/srs.py` |
| `backend/app/services/teaching/quiz_export.py` | 聊 `backend/app/services/agent/workspace.py`<br>资 `backend/app/services/materials/documents.py` |
| `backend/app/services/teaching/session_machine.py` | 知 `backend/app/services/knowledge/knowledge_evidence.py` |
| `backend/app/services/teaching/teaching.py` | shared `backend/app/services/platform/coverage.py` |
| `backend/app/services/teaching/teaching_parsing.py` | shared `backend/app/services/platform/coverage.py` |
| `backend/app/services/teaching/variants.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py`<br>资 `backend/app/services/materials/summarize.py`<br>复 `backend/app/services/review/mistake_states.py` |
| `backend/app/services/teaching/writing.py` | 资 `backend/app/services/materials/summarize.py`<br>shared `backend/app/services/platform/prompts.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py` |
| `backend/app/services/wisdom/wisdom_clustering.py` | shared `backend/app/services/platform/auth_context.py`<br>教 `backend/app/services/teaching/exam_guard.py` |
| `backend/app/services/wisdom/wisdom_diagnosis.py` | shared `backend/app/services/platform/auth_context.py`<br>教 `backend/app/services/teaching/exam_guard.py`<br>shared `backend/app/services/wisdom/wisdom_micro_checks.py` |
| `backend/app/services/wisdom/wisdom_links.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/wisdom/wisdom_memory_md.py` | 聊 `backend/app/services/agent/workspace.py` |
| `backend/app/services/wisdom/wisdom_micro_checks.py` | 知 `backend/app/services/knowledge/knowledge_evidence.py`<br>教 `backend/app/services/teaching/exam_guard.py`<br>知 `backend/app/services/wisdom/wisdom_diagnosis.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py`<br>知 `backend/app/services/wisdom/wisdom_scoring.py`<br>知 `backend/app/services/wisdom/wisdom_spine.py` |
| `backend/app/services/wisdom/wisdom_observations.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/wisdom/wisdom_router.py` | 知 `backend/app/services/knowledge/memory_lifecycle.py`<br>资 `backend/app/services/materials/retrieval.py`<br>教 `backend/app/services/teaching/exam_mode.py`<br>知 `backend/app/services/wisdom/wisdom_diagnosis.py`<br>知 `backend/app/services/wisdom/wisdom_graph_algo.py`<br>知 `backend/app/services/wisdom/wisdom_links.py`<br>知 `backend/app/services/wisdom/wisdom_scoring.py`<br>知 `backend/app/services/wisdom/wisdom_spine.py` |
| `backend/app/services/wisdom/wisdom_router_helpers.py` | 资 `backend/app/services/materials/retrieval.py` |
| `backend/app/services/wisdom/wisdom_spine.py` | 资 `backend/app/services/materials/document_profiles.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/agent/ai_contract.py` | shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/services/teaching/course_generation.py` | shared `backend/app/llm.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/llm.py` | 资 `backend/app/services/materials/downloads.py`<br>shared `backend/app/services/platform/user_llm_secrets.py`<br>教 `backend/app/services/teaching/course_planning.py`、`backend/app/services/teaching/course_lesson_writer.py`（FakeLLM 测试分支） |
<!-- architecture-dependencies:end -->

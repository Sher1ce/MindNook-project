# 项目事实包（自动生成，供迁移文档引用）

- HEAD: `472208d 2026-11-15 docs(checkpoint): 16:20 收工留档——10 次验收/4 个真缺陷/未完成清单（考试模式前端、Q1 验收、发版）`
- commits: 285
- tags: （无 tag）


## API 路由（257 条）

| 方法 | 路径 |
|---|---|
| DELETE | `/api/analogies/{analogy_id}` |
| DELETE | `/api/archive/jobs/{job_id}` |
| DELETE | `/api/cards/{card_id}` |
| DELETE | `/api/categories/{category_id}` |
| DELETE | `/api/chapters/{chapter_id}` |
| DELETE | `/api/chat/sessions/{session_id}` |
| DELETE | `/api/courses/{course_id}` |
| DELETE | `/api/documents/{document_id}` |
| DELETE | `/api/knowledge-points/{point_id}` |
| DELETE | `/api/notes/archive/{event_id}` |
| DELETE | `/api/notes/{note_id}` |
| DELETE | `/api/quizzes/{quiz_id}` |
| DELETE | `/api/quotes/{quote_id}/favorite` |
| DELETE | `/api/review/items/{item_id}` |
| DELETE | `/api/subjects/{subject_id}` |
| DELETE | `/api/wordbook/{word}` |
| GET | `/api/ai/assistant/hints` |
| GET | `/api/ai/assistant/settings` |
| GET | `/api/analogies` |
| GET | `/api/analogies/relevant` |
| GET | `/api/archive/jobs` |
| GET | `/api/archive/jobs/{job_id}` |
| GET | `/api/archive/jobs/{job_id}/markdown` |
| GET | `/api/cards` |
| GET | `/api/categories/tree` |
| GET | `/api/chapters` |
| GET | `/api/chat/sessions` |
| GET | `/api/chat/sessions/{session_id}` |
| GET | `/api/chat/sessions/{session_id}/messages` |
| GET | `/api/courses` |
| GET | `/api/courses/generation/{request_id}` |
| GET | `/api/courses/page` |
| GET | `/api/courses/{course_id}` |
| GET | `/api/courses/{course_id}/progress` |
| GET | `/api/cram/today` |
| GET | `/api/curation/gc/runs` |
| GET | `/api/curation/items` |
| GET | `/api/curation/jobs` |
| GET | `/api/data/backups` |
| GET | `/api/data/export/info` |
| GET | `/api/documents` |
| GET | `/api/documents/scopes` |
| GET | `/api/documents/search` |
| GET | `/api/documents/{document_id}` |
| GET | `/api/documents/{document_id}/content` |
| GET | `/api/documents/{document_id}/raw` |
| GET | `/api/documents/{document_id}/summary` |
| GET | `/api/documents/{document_id}/versions` |
| GET | `/api/documents/{document_id}/versions/{version_id}` |
| GET | `/api/good-questions` |
| GET | `/api/health` |
| GET | `/api/knowledge-points` |
| GET | `/api/knowledge-points/{point_id}` |
| GET | `/api/knowledge-points/{point_id}/evidence` |
| GET | `/api/learning/blocks/{block_id}` |
| GET | `/api/learning/drafts` |
| GET | `/api/learning/events` |
| GET | `/api/learning/insights/daily` |
| GET | `/api/learning/insights/weekly` |
| GET | `/api/learning/insights/weekly-report` |
| GET | `/api/learning/plan` |
| GET | `/api/learning/plan/tasks/{task_id}/content` |
| GET | `/api/learning/report` |
| GET | `/api/learning/report.pdf` |
| GET | `/api/learning/start` |
| GET | `/api/learning/suggest` |
| GET | `/api/mastery/map` |
| GET | `/api/mastery/overview` |
| GET | `/api/mastery/weak` |
| GET | `/api/mistakes` |
| GET | `/api/mistakes/{mistake_id}` |
| GET | `/api/notes` |
| GET | `/api/notes/archive` |
| GET | `/api/notes/review/{item_id}` |
| GET | `/api/notes/{note_id}` |
| GET | `/api/packs` |
| GET | `/api/packs/{pack_id}` |
| GET | `/api/packs/{pack_id}/preview` |
| GET | `/api/papers` |
| GET | `/api/papers/comparisons` |
| GET | `/api/papers/comparisons/{comparison_id}` |
| GET | `/api/papers/comparisons/{comparison_id}/export` |
| GET | `/api/papers/{analysis_id}` |
| GET | `/api/papers/{analysis_id}/guide` |
| GET | `/api/profile` |
| GET | `/api/profile/insights` |
| GET | `/api/quizzes` |
| GET | `/api/quizzes/attempts/active` |
| GET | `/api/quizzes/{quiz_id}` |
| GET | `/api/quizzes/{quiz_id}/attempts/current` |
| GET | `/api/quizzes/{quiz_id}/attempts/{attempt_id}` |
| GET | `/api/quizzes/{quiz_id}/attempts/{attempt_id}/answers` |
| GET | `/api/quizzes/{quiz_id}/estimate` |
| GET | `/api/quotes/favorites` |
| GET | `/api/quotes/preferences` |
| GET | `/api/quotes/today` |
| GET | `/api/quotes/{quote_id}` |
| GET | `/api/retention/due` |
| GET | `/api/retention/summary` |
| GET | `/api/review/items` |
| GET | `/api/review/items/{item_id}/history` |
| GET | `/api/review/settings` |
| GET | `/api/review/stats` |
| GET | `/api/review/subjects` |
| GET | `/api/search` |
| GET | `/api/stats` |
| GET | `/api/subjects` |
| GET | `/api/subjects/{subject_id}/archives` |
| GET | `/api/subjects/{subject_id}/assistant` |
| GET | `/api/system/orchestrator/stats` |
| GET | `/api/teaching/sessions/{session_id}` |
| GET | `/api/today` |
| GET | `/api/variants/{variant_id}` |
| GET | `/api/wordbook` |
| GET | `/api/wordbook/stats` |
| GET | `/api/wordbook/today` |
| GET | `/api/words/plan` |
| GET | `/api/words/search` |
| GET | `/api/words/sessions/{identity}` |
| GET | `/api/words/{word}` |
| GET | `/api/writing/stats` |
| GET | `/api/writing/submissions` |
| GET | `/api/writing/submissions/{id}` |
| GET | `/api/writing/tasks` |
| GET | `/api/writing/tasks/{id}` |
| GET | `/docs` |
| GET | `/docs/oauth2-redirect` |
| GET | `/openapi.json` |
| GET | `/redoc` |
| PATCH | `/api/categories/{category_id}` |
| PATCH | `/api/chapters/{chapter_id}` |
| PATCH | `/api/chat/sessions/{session_id}` |
| PATCH | `/api/courses/{course_id}` |
| PATCH | `/api/courses/{course_id}/lessons/{lesson_id}` |
| PATCH | `/api/documents/{document_id}` |
| PATCH | `/api/knowledge-points/{point_id}` |
| PATCH | `/api/notes/{note_id}` |
| PATCH | `/api/questions/{question_id}` |
| PATCH | `/api/quizzes/{quiz_id}/attempts/{attempt_id}` |
| PATCH | `/api/subjects/{subject_id}` |
| POST | `/api/ai/assistant/ask` |
| POST | `/api/ai/tools/{name}` |
| POST | `/api/analogies` |
| POST | `/api/analogies/extract` |
| POST | `/api/cards/generate` |
| POST | `/api/categories` |
| POST | `/api/categories/assign` |
| POST | `/api/categories/migration/apply` |
| POST | `/api/categories/migration/preview` |
| POST | `/api/categories/migration/rollback` |
| POST | `/api/categories/{category_id}/move` |
| POST | `/api/chapters` |
| POST | `/api/chat/sessions` |
| POST | `/api/chat/sessions/{session_id}/messages` |
| POST | `/api/chat/sessions/{session_id}/messages/stream` |
| POST | `/api/chat/sessions/{session_id}/messages/{message_id}/save` |
| POST | `/api/classify` |
| POST | `/api/courses/generate` |
| POST | `/api/courses/{course_id}/lessons/{lesson_id}/blocks` |
| POST | `/api/courses/{course_id}/lessons/{lesson_id}/complete` |
| POST | `/api/courses/{course_id}/lessons/{lesson_id}/exercise` |
| POST | `/api/courses/{course_id}/lessons/{lesson_id}/master` |
| POST | `/api/courses/{course_id}/lessons/{lesson_id}/start` |
| POST | `/api/courses/{course_id}/tutor` |
| POST | `/api/curation/gc/retired-chunks` |
| POST | `/api/curation/items/{item_id}/accept` |
| POST | `/api/curation/items/{item_id}/reject` |
| POST | `/api/curation/jobs/{job_id}/rollback` |
| POST | `/api/curation/scan/{document_id}` |
| POST | `/api/data/backups/{name}/restore` |
| POST | `/api/data/export` |
| POST | `/api/data/import` |
| POST | `/api/documents/ingest-arxiv` |
| POST | `/api/documents/ingest-url` |
| POST | `/api/documents/text` |
| POST | `/api/documents/upload` |
| POST | `/api/documents/{document_id}/reindex` |
| POST | `/api/documents/{document_id}/reparse` |
| POST | `/api/documents/{document_id}/summarize` |
| POST | `/api/good-questions/scan` |
| POST | `/api/good-questions/{identifier}/accept` |
| POST | `/api/good-questions/{identifier}/reject` |
| POST | `/api/knowledge-points` |
| POST | `/api/knowledge-points/recompute` |
| POST | `/api/knowledge-points/{point_id}/explain` |
| POST | `/api/knowledge-points/{point_id}/recompute` |
| POST | `/api/learning/blocks/{block_id}/checkpoint/answer` |
| POST | `/api/learning/blocks/{block_id}/submit` |
| POST | `/api/learning/blocks/{block_id}/teach` |
| POST | `/api/learning/drafts/confirm-all` |
| POST | `/api/learning/drafts/{draft_id}/confirm` |
| POST | `/api/learning/drafts/{draft_id}/reject` |
| POST | `/api/learning/events` |
| POST | `/api/learning/plan/complete` |
| POST | `/api/learning/plan/tasks/{task_id}/complete` |
| POST | `/api/learning/summarize` |
| POST | `/api/mistakes` |
| POST | `/api/mistakes/{mistake_id}/correct` |
| POST | `/api/mistakes/{mistake_id}/correction` |
| POST | `/api/mistakes/{mistake_id}/redo` |
| POST | `/api/mistakes/{mistake_id}/redo-verification` |
| POST | `/api/notes/generate` |
| POST | `/api/notes/{note_id}/confirm` |
| POST | `/api/notes/{note_id}/review/{item_id}` |
| POST | `/api/ocr/preview` |
| POST | `/api/packs/{pack_id}/install` |
| POST | `/api/papers/analyze` |
| POST | `/api/papers/compare` |
| POST | `/api/papers/comparisons/{comparison_id}/note` |
| POST | `/api/papers/{analysis_id}/guide` |
| POST | `/api/papers/{analysis_id}/guide/{stage}/answer` |
| POST | `/api/papers/{analysis_id}/guide/{stage}/reveal` |
| POST | `/api/papers/{analysis_id}/questions` |
| POST | `/api/quizzes/generate` |
| POST | `/api/quizzes/{quiz_id}/attempts/start` |
| POST | `/api/quizzes/{quiz_id}/attempts/{attempt_id}/reconcile` |
| POST | `/api/quizzes/{quiz_id}/attempts/{attempt_id}/reveal` |
| POST | `/api/quizzes/{quiz_id}/attempts/{attempt_id}/submit` |
| POST | `/api/quizzes/{quiz_id}/questions/{qid}/answer-correction` |
| POST | `/api/quizzes/{quiz_id}/questions/{qid}/variant` |
| POST | `/api/quizzes/{quiz_id}/submit` |
| POST | `/api/quotes/{quote_id}/favorite` |
| POST | `/api/research/ingest` |
| POST | `/api/retention/check` |
| POST | `/api/retention/from-wrong` |
| POST | `/api/retention/{event_id}/answer` |
| POST | `/api/review/defer` |
| POST | `/api/review/items/{item_id}/attempt` |
| POST | `/api/review/items/{item_id}/check` |
| POST | `/api/search/arxiv` |
| POST | `/api/search/web` |
| POST | `/api/subjects` |
| POST | `/api/subjects/{subject_id}/archive` |
| POST | `/api/teaching/sessions` |
| POST | `/api/teaching/sessions/{session_id}/answer` |
| POST | `/api/teaching/sessions/{session_id}/finish` |
| POST | `/api/teaching/sessions/{session_id}/resume` |
| POST | `/api/teaching/sessions/{session_id}/reveal` |
| POST | `/api/today/knowledge/{point_id}/complete` |
| POST | `/api/wordbook` |
| POST | `/api/wordbook/{word}/review` |
| POST | `/api/words/goals` |
| POST | `/api/words/lookup` |
| POST | `/api/words/sessions` |
| POST | `/api/words/sessions/{identity}/answer` |
| POST | `/api/words/sessions/{identity}/finish` |
| POST | `/api/words/sessions/{identity}/self-check` |
| POST | `/api/words/stages/{identity}/quiz` |
| POST | `/api/words/{word}/examples` |
| POST | `/api/writing/submissions` |
| POST | `/api/writing/tasks` |
| POST | `/api/writing/tasks/generate` |
| PUT | `/api/ai/assistant/settings` |
| PUT | `/api/profile` |
| PUT | `/api/quotes/preferences` |
| PUT | `/api/review/settings` |
| PUT | `/api/subjects/{subject_id}/assistant` |

## 数据表（64 张，不含 FTS 内部表）

- **ai_hint_ledger**（4 列）: user_id:VARCHAR(100), date:VARCHAR(10), count:INTEGER, last_kind:VARCHAR(30)
- **ai_notes**（18 列）: subject_id:VARCHAR(36), course_id:VARCHAR(36), lesson_id:VARCHAR(36), chapter_key:VARCHAR(200), title:VARCHAR(200), content_json:JSON, citations_json:JSON, scope_json:JSON, status:VARCHAR(20), degraded:BOOLEAN, version:INTEGER, updated_at:DATETIME, generation_token:VARCHAR(36), generation_expires_at:DATETIME, llm_calls:INTEGER, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **analogies**（8 列）: subject_id:VARCHAR(36), knowledge_point_id:VARCHAR(36), concept:VARCHAR(40), analogy:VARCHAR(200), source:VARCHAR(20), id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **answer_corrections**（8 列）: question_hash:VARCHAR(64), question_text:TEXT, answer:TEXT, reason:TEXT, source:VARCHAR(20), id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **archive_jobs**（27 列）: subject_id:VARCHAR(36), status:VARCHAR(20), progress:INTEGER, stage:VARCHAR(100), max_batches:INTEGER, doc_count:INTEGER, chunk_count:INTEGER, error:TEXT, document_id:VARCHAR(36), result:JSON, elapsed_ms:INTEGER, updated_at:DATETIME, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME, lease_token:VARCHAR(36), lease_expires_at:DATETIME, heartbeat_at:DATETIME, incremental:BOOLEAN, mode:VARCHAR(20), base_job_id:VARCHAR(36), archive_version_id:VARCHAR(36), changed:INTEGER, unchanged:INTEGER, removed:INTEGER, fallback_reason:VARCHAR(30), input_snapshot:JSON
- **block_attempts**（9 列）: id:VARCHAR(36), block_id:VARCHAR(36), user_id:VARCHAR(100), question_id:VARCHAR(36), answer:TEXT, correct:BOOLEAN, used_hint:BOOLEAN, duration_ms:INTEGER, created_at:DATETIME
- **cards**（8 列）: front:TEXT, back:TEXT, tags:JSON, source_document_id:VARCHAR(36), source_quote:TEXT, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **categories**（8 列）: parent_id:VARCHAR(36), name:VARCHAR(200), sort:INTEGER, note:TEXT, updated_at:DATETIME, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **category_migrations**（6 列）: proposal_hash:VARCHAR(64), status:VARCHAR(20), snapshot:JSON, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **chapters**（6 列）: subject_id:VARCHAR(36), name:VARCHAR(200), order_index:INTEGER, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **chat_messages**（12 列）: session_id:VARCHAR(36), role:VARCHAR(20), content:TEXT, citations:JSON, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME, web_citations:JSON, web_search_used:BOOLEAN, web_search_local_coverage:FLOAT, web_search_query:TEXT, web_search_skipped_reason:VARCHAR(30)
- **chat_sessions**（6 列）: title:TEXT, document_ids:JSON, updated_at:DATETIME, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **chunks**（11 列）: document_id:VARCHAR(36), ordinal:INTEGER, text:TEXT, heading:TEXT, locator:TEXT, embedding:BLOB, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME, section_id:VARCHAR(40), source:VARCHAR(30)
- **course_lessons**（11 列）: course_id:VARCHAR(36), order_index:INTEGER, title:TEXT, objectives:JSON, content_md:TEXT, status:VARCHAR(20), quiz_id:VARCHAR(36), estimated_minutes:INTEGER, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **courses**（13 列）: request_id:VARCHAR(200), stable_version:INTEGER, title:TEXT, description:TEXT, subject_id:VARCHAR(36), source_document_ids:JSON, goal:TEXT, total_lessons:INTEGER, status:VARCHAR(20), updated_at:DATETIME, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **curation_gc_runs**（10 列）: document_id:VARCHAR(36), dry_run:BOOLEAN, scanned:INTEGER, reclaimable:INTEGER, deleted:INTEGER, protected:INTEGER, details:JSON, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **curation_items**（14 列）: job_id:VARCHAR(36), document_id:VARCHAR(36), kind:VARCHAR(30), risk:VARCHAR(10), status:VARCHAR(20), before:JSON, after:JSON, evidence:JSON, reason:TEXT, rolled_back_at:DATETIME, decided_at:DATETIME, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **curation_jobs**（17 列）: document_id:VARCHAR(36), status:VARCHAR(20), input_hash:VARCHAR(64), auto_key:VARCHAR(64), input_snapshot:JSON, summary:JSON, error:TEXT, lease_token:VARCHAR(36), lease_expires_at:DATETIME, heartbeat_at:DATETIME, rolled_back_at:DATETIME, finished_at:DATETIME, updated_at:DATETIME, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME, rescan_requested:BOOLEAN
- **curation_retired_chunks**（1 列）: chunk_id:VARCHAR(36)
- **daily_quotes**（8 列）: text:TEXT, author:VARCHAR(100), source:VARCHAR(200), category:VARCHAR(20), tags:JSON, active:BOOLEAN, id:VARCHAR(36), created_at:DATETIME
- **daily_task_completions**（6 列）: user_id:VARCHAR(100), day:DATE, task_id:VARCHAR(200), minutes:INTEGER, task_snapshot:JSON, completed_at:DATETIME
- **document_versions**（8 列）: document_id:VARCHAR(36), job_id:VARCHAR(36), reason:VARCHAR(40), content_hash:VARCHAR(64), snapshot:JSON, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **documents**（20 列）: title:TEXT, filename:TEXT, source_type:VARCHAR(20), source_url:TEXT, file_path:TEXT, tags:JSON, status:VARCHAR(20), char_count:INTEGER, error:TEXT, updated_at:DATETIME, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME, subject_id:VARCHAR(36), summary:TEXT, summary_status:VARCHAR(20), chapter_id:VARCHAR(36), warnings:JSON, content_clean:TEXT, clean_stats:JSON
- **good_questions**（12 列）: question_id:VARCHAR(36), subject_id:VARCHAR(36), knowledge_point_id:VARCHAR(36), category:VARCHAR(20), reason:TEXT, score:FLOAT, version:VARCHAR(30), status:VARCHAR(20), id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME, verified_knowledge_point_ids:JSON
- **idempotent_requests**（10 列）: scope:VARCHAR(60), key:VARCHAR(200), payload_hash:VARCHAR(64), token:VARCHAR(36), status:VARCHAR(20), lease_expires_at:DATETIME, response:JSON, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **knowledge_evidence**（14 列）: knowledge_point_id:VARCHAR(36), question_id:VARCHAR(36), correct:BOOLEAN, independent:BOOLEAN, used_hint:BOOLEAN, used_answer:BOOLEAN, duration_ms:INTEGER, difficulty:VARCHAR(20), source:VARCHAR(20), dedupe_key:VARCHAR(200), detail:JSON, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **knowledge_notes**（7 列）: id:VARCHAR(36), user_id:VARCHAR(100), subject_id:VARCHAR(36), batch_key:VARCHAR(200), note_md:TEXT, draft_count:INTEGER, created_at:DATETIME
- **knowledge_points**（21 列）: subject_id:VARCHAR(36), name:VARCHAR(200), summary:TEXT, detail:TEXT, importance:INTEGER, mastery:FLOAT, wrong_count:INTEGER, review_count:INTEGER, review_correct:INTEGER, last_activity_at:DATETIME, updated_at:DATETIME, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME, version:INTEGER, understanding_status:VARCHAR(20), legacy_understanding_status:VARCHAR(20), calibrated:BOOLEAN, explained_at:DATETIME, status_reason:TEXT, status_request_key:VARCHAR(64)
- **kp_documents**（3 列）: knowledge_point_id:VARCHAR(36), document_id:VARCHAR(36), id:VARCHAR(36)
- **kp_questions**（3 列）: knowledge_point_id:VARCHAR(36), question_id:VARCHAR(36), id:VARCHAR(36)
- **learning_events**（13 列）: id:VARCHAR(36), user_id:VARCHAR(100), subject_id:VARCHAR(36), kind:VARCHAR(20), knowledge_point_id:VARCHAR(36), block_id:VARCHAR(36), question_id:VARCHAR(36), correct:BOOLEAN, score:FLOAT, duration_ms:INTEGER, detail:JSON, idempotency_key:VARCHAR(200), created_at:DATETIME
- **lecture_blocks**（12 列）: id:VARCHAR(36), course_id:VARCHAR(36), lesson_id:VARCHAR(36), order_index:INTEGER, title:TEXT, content_md:TEXT, questions:JSON, source_doc_ids:JSON, version:INTEGER, status:VARCHAR(20), created_at:DATETIME, teaching_md:TEXT
- **lesson_points**（4 列）: lesson_id:VARCHAR(36), point_id:VARCHAR(36), order_index:INTEGER, id:VARCHAR(36)
- **mistake_states**（23 列）: item_key:VARCHAR(200), question_id:VARCHAR(36), block_id:VARCHAR(36), question_key:VARCHAR(200), subject_id:VARCHAR(36), point_ids:JSON, status:VARCHAR(20), cause:TEXT, fix:TEXT, cycle:INTEGER, version:INTEGER, origin_ref:JSON, last_wrong_ref:JSON, corrected_at:DATETIME, redo_at:DATETIME, redone_at:DATETIME, redo_evidence_id:VARCHAR(36), calibration_reason:TEXT, origin_snapshot:JSON, updated_at:DATETIME, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **paper_analyses**（10 列）: document_id:VARCHAR(36), title:TEXT, source_url:TEXT, result:JSON, warnings:JSON, questions:JSON, quiz_id:VARCHAR(36), id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **paper_comparisons**（8 列）: title:TEXT, subject_id:VARCHAR(36), source_analysis_ids:JSON, result:JSON, note_document_id:VARCHAR(36), id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **paper_guides**（11 列）: analysis_id:VARCHAR(36), result:JSON, degraded:BOOLEAN, llm_calls:INTEGER, status:VARCHAR(20), lease_expires_at:DATETIME, version:INTEGER, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME, lease_token:VARCHAR(36)
- **profiles**（5 列）: user_id:VARCHAR(100), goal:VARCHAR(20), level:VARCHAR(100), preference:VARCHAR(20), daily_minutes:INTEGER
- **question_variants**（6 列）: original_question_id:VARCHAR(36), quiz_id:VARCHAR(36), submitted:BOOLEAN, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **questions**（14 列）: quiz_id:VARCHAR(36), ordinal:INTEGER, type:VARCHAR(30), stem:TEXT, options:JSON, answer:TEXT, explanation:TEXT, source_document_id:VARCHAR(36), source_quote:TEXT, id:VARCHAR(36), user_id:VARCHAR(100), kp_analysis:TEXT, chapter_id:VARCHAR(36), difficulty:VARCHAR(20)
- **quiz_attempts**（27 列）: quiz_id:VARCHAR(36), score:FLOAT, submitted_at:DATETIME, id:VARCHAR(36), user_id:VARCHAR(100), answers:JSON, results:JSON, mode:VARCHAR(20), time_limit_seconds:INTEGER, started_at:DATETIME, submitted_mode:VARCHAR(20), timeout_unanswered:INTEGER, draft_json:JSON, judging_token:VARCHAR(36), version:INTEGER, status:VARCHAR(20), contract_version:INTEGER, activity_kind:VARCHAR(20), timing_choice:VARCHAR(20), deadline_at:DATETIME, finalized_at:DATETIME, draft_saved_at:DATETIME, question_snapshot:JSON, grading_state:VARCHAR(20), lease_expires_at:DATETIME, revealed_at:DATETIME, start_key:VARCHAR(200)
- **quizzes**（6 列）: title:TEXT, document_ids:JSON, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME, activity_kind:VARCHAR(20)
- **quote_favorites**（3 列）: user_id:VARCHAR(100), quote_id:VARCHAR(36), created_at:DATETIME
- **quote_preferences**（4 列）: user_id:VARCHAR(100), quote_categories:VARCHAR(20), quote_enabled:BOOLEAN, updated_at:DATETIME
- **review_history**（10 列）: review_item_id:VARCHAR(36), answer:TEXT, correct:BOOLEAN, quality:INTEGER, interval_days:FLOAT, due_at:DATETIME, status:VARCHAR(20), id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **review_items**（16 列）: question_id:VARCHAR(36), document_id:VARCHAR(36), wrong_count:INTEGER, interval_days:FLOAT, ease:FLOAT, due_at:DATETIME, last_reviewed_at:DATETIME, status:VARCHAR(20), id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME, version:INTEGER, consecutive_correct:INTEGER, last_review_date:DATE, reviews_today:INTEGER, note_id:VARCHAR(36)
- **session_turns**（7 列）: session_id:VARCHAR(36), idx:INTEGER, role:VARCHAR(10), kind:VARCHAR(20), payload:JSON, id:VARCHAR(36), created_at:DATETIME
- **subject_assistants**（7 列）: subject_id:VARCHAR(36), user_id:VARCHAR(100), persona:TEXT, style:JSON, contract:TEXT, version:INTEGER, updated_at:DATETIME
- **subjects**（8 列）: name:VARCHAR(100), description:TEXT, color:VARCHAR(20), icon:VARCHAR(8), id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME, category_id:VARCHAR(36)
- **teaching_sessions**（13 列）: subject_id:VARCHAR(36), block_id:VARCHAR(36), phase:VARCHAR(20), status:VARCHAR(20), goal:TEXT, hint_level:INTEGER, reveal_used:BOOLEAN, rubric:JSON, version:INTEGER, updated_at:DATETIME, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **today_knowledge_completions**（3 列）: user_id:VARCHAR(100), date:VARCHAR(10), knowledge_point_id:VARCHAR(36)
- **user_settings**（3 列）: user_id:VARCHAR(100), review_daily_quota:INTEGER, ai_proactive_hints:BOOLEAN
- **user_words**（17 列）: word:VARCHAR(100), status:VARCHAR(20), interval_days:FLOAT, ease:FLOAT, due_at:DATETIME, review_count:INTEGER, correct_count:INTEGER, wrong_count:INTEGER, mastery:FLOAT, updated_at:DATETIME, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME, version:INTEGER, phonetic_uk:VARCHAR(200), phonetic_us:VARCHAR(200), examples:JSON
- **users**（3 列）: id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **web_usage**（4 列）: date:VARCHAR(10), count:INTEGER, id:VARCHAR(36), user_id:VARCHAR(100)
- **word_example_cache**（4 列）: user_id:VARCHAR(100), word:VARCHAR(100), examples:JSON, updated_at:DATETIME
- **word_goals**（8 列）: book:VARCHAR(20), target_per_week:INTEGER, start_date:DATE, deadline:DATE, status:VARCHAR(20), id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **word_learning_sessions**（13 列）: goal_id:VARCHAR(36), date:DATE, group_index:INTEGER, kind:VARCHAR(20), stage:VARCHAR(20), words:JSON, self_checks:JSON, questions:JSON, answers:JSON, summary:JSON, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **word_plan_days**（6 列）: goal_id:VARCHAR(36), date:DATE, words:JSON, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **word_reviews**（6 列）: word:VARCHAR(100), result:VARCHAR(20), interval_days:FLOAT, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **word_stage_quizzes**（7 列）: goal_id:VARCHAR(36), week_start:DATE, quiz_id:VARCHAR(36), status:VARCHAR(20), id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **word_task_completions**（7 列）: goal_id:VARCHAR(36), date:DATE, words_done:INTEGER, groups_done:INTEGER, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **writing_submissions**（11 列）: task_id:VARCHAR(36), type:VARCHAR(20), level:VARCHAR(10), content:TEXT, word_count:INTEGER, score:FLOAT, band:VARCHAR(40), report:JSON, id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME
- **writing_tasks**（10 列）: type:VARCHAR(20), level:VARCHAR(10), prompt:TEXT, direction:VARCHAR(10), tips:TEXT, reference:TEXT, source:VARCHAR(10), id:VARCHAR(36), user_id:VARCHAR(100), created_at:DATETIME

## 后端服务文件（前 40，按行数）

- 1035 `backend\app\services\teaching.py`
-  848 `backend\app\services\mistake_states.py`
-  726 `backend\app\services\daily_plan.py`
-  684 `backend\app\services\archive.py`
-  673 `backend\app\services\paper_compare.py`
-  600 `backend\app\services\session_machine.py`
-  592 `backend\app\services\ai_tools.py`
-  576 `backend\app\services\text_clean.py`
-  547 `backend\app\services\data_import.py`
-  526 `backend\app\services\courses.py`
-  503 `backend\app\services\paper_guide.py`
-  486 `backend\app\services\due_service.py`
-  457 `backend\app\services\research.py`
-  430 `backend\app\services\insights.py`
-  396 `backend\app\services\knowledge_evidence.py`
-  392 `backend\app\services\curation.py`
-  389 `backend\app\services\summarizer.py`
-  387 `backend\app\services\prompts.py`
-  385 `backend\app\services\wordbook.py`
-  374 `backend\app\services\data_common.py`
-  371 `backend\app\services\learning_report.py`
-  364 `backend\app\services\knowledge.py`
-  357 `backend\app\services\assistant_context.py`
-  351 `backend\app\services\plan_policy.py`
-  336 `backend\app\services\data_guard.py`
-  318 `backend\app\services\plan_completion.py`
-  304 `backend\app\services\retention.py`
-  303 `backend\app\services\documents.py`
-  296 `backend\app\services\orchestrator.py`
-  289 `backend\app\services\mistake_migration.py`
-  263 `backend\app\services\ai_contract.py`
-  260 `backend\app\services\papers.py`
-  258 `backend\app\services\exam_mode.py`
-  255 `backend\app\services\quiz.py`
-  254 `backend\app\services\ocr_layout.py`
-  246 `backend\app\services\categories.py`
-  238 `backend\app\services\mastery_overview.py`
-  237 `backend\app\services\data_export.py`
-  234 `backend\app\services\plan_execution.py`
-  233 `backend\app\services\category_migration.py`

## 后端路由文件

-   67 `backend\app\router_ai.py`
-   62 `backend\app\router_analogies.py`
-   74 `backend\app\router_archive.py`
-   41 `backend\app\router_cards.py`
-   59 `backend\app\router_categories.py`
-   66 `backend\app\router_chapters.py`
-  289 `backend\app\router_chat.py`
-   20 `backend\app\router_classify.py`
-  223 `backend\app\router_courses.py`
-   19 `backend\app\router_cram.py`
-   67 `backend\app\router_curation.py`
-   67 `backend\app\router_data.py`
-  335 `backend\app\router_documents.py`
-   53 `backend\app\router_good_questions.py`
-  179 `backend\app\router_knowledge.py`
-  730 `backend\app\router_learning.py`
-   68 `backend\app\router_learning_plan.py`
-   28 `backend\app\router_mastery.py`
-  105 `backend\app\router_mistakes.py`
-  182 `backend\app\router_notes.py`
-   49 `backend\app\router_ocr.py`
-   47 `backend\app\router_packs.py`
-  112 `backend\app\router_papers.py`
-   31 `backend\app\router_profile.py`
-   27 `backend\app\router_questions.py`
-  454 `backend\app\router_quizzes.py`
-  121 `backend\app\router_quotes.py`
-   88 `backend\app\router_research.py`
-  117 `backend\app\router_retention.py`
-  207 `backend\app\router_review.py`
-  143 `backend\app\router_search.py`
-  105 `backend\app\router_subjects.py`
-   42 `backend\app\router_system.py`
-   80 `backend\app\router_teaching_session.py`
-  122 `backend\app\router_today.py`
-  103 `backend\app\router_word_plan.py`
-  127 `backend\app\router_words.py`
-   89 `backend\app\router_writing.py`

## 前端页面

-  202 `frontend\src\pages\CardsPage.tsx`
-  755 `frontend\src\pages\ChatPage.tsx`
-  203 `frontend\src\pages\CourseDetailPage.tsx`
-  140 `frontend\src\pages\CoursesPage.tsx`
-   88 `frontend\src\pages\CramPage.tsx`
-  205 `frontend\src\pages\DocumentDetailPage.tsx`
-   29 `frontend\src\pages\EnglishPage.tsx`
-  128 `frontend\src\pages\GoodQuestionsPage.tsx`
-  142 `frontend\src\pages\KnowledgeHeatmapPage.tsx`
-   71 `frontend\src\pages\KnowledgePage.tsx`
-  205 `frontend\src\pages\LearningPage.tsx`
-  359 `frontend\src\pages\LessonPage.tsx`
-  590 `frontend\src\pages\LibraryPage.tsx`
-  202 `frontend\src\pages\NoteDetailPage.tsx`
-  241 `frontend\src\pages\NotesArchivePage.tsx`
-  282 `frontend\src\pages\OcrPage.tsx`
-  188 `frontend\src\pages\PaperAnalysisPage.tsx`
-  224 `frontend\src\pages\PaperComparePage.tsx`
-  289 `frontend\src\pages\PracticePage.tsx`
-  330 `frontend\src\pages\QuizPage.tsx`
-  273 `frontend\src\pages\ReviewPage.tsx`
-  328 `frontend\src\pages\SettingsPage.tsx`
-  302 `frontend\src\pages\SubjectDetailPage.tsx`
-  141 `frontend\src\pages\SubjectsPage.tsx`
-   64 `frontend\src\pages\TeachingSessionPage.tsx`
-   90 `frontend\src\pages\TodayPage.tsx`
-   14 `frontend\src\pages\ToolsPage.tsx`

## 前端组件目录（tsx 数量）

- `assistant`: 2
- `category`: 3
- `exam`: 1
- `heatmap`: 3
- `home`: 2
- `illustrations`: 6
- `learning`: 9
- `library`: 11
- `notes`: 1
- `paper`: 1
- `quickAsk`: 3
- `subject`: 2
- `teaching`: 5
- `visualization`: 2
- `words`: 1

## 测试：118 个 pytest 文件 + 37 个 Node 脚本


## docs/ 顶层文档

- `docs\AI-learner-Beta1.0-开发日志.md`
- `docs\AI-learner-Beta1.1-开发日志.md`
- `docs\AI-learner-Beta1.10-开发日志.md`
- `docs\AI-learner-Beta1.11-开发日志.md`
- `docs\AI-learner-Beta1.12-开发日志.md`
- `docs\AI-learner-Beta1.13-开发日志.md`
- `docs\AI-learner-Beta1.14-开发日志.md`
- `docs\AI-learner-Beta1.15-开发日志.md`
- `docs\AI-learner-Beta1.16-开发日志.md`
- `docs\AI-learner-Beta1.17-开发日志.md`
- `docs\AI-learner-Beta1.18-开发日志.md`
- `docs\AI-learner-Beta1.19-开发日志.md`
- `docs\AI-learner-Beta1.2-开发日志.md`
- `docs\AI-learner-Beta1.20-开发日志.md`
- `docs\AI-learner-Beta1.20.1-开发日志.md`
- `docs\AI-learner-Beta1.21-开发日志.md`
- `docs\AI-learner-Beta1.22-开发日志.md`
- `docs\AI-learner-Beta1.23-开发日志.md`
- `docs\AI-learner-Beta1.3-开发日志.md`
- `docs\AI-learner-Beta1.4-开发日志.md`
- `docs\AI-learner-Beta1.5-开发日志.md`
- `docs\AI-learner-Beta1.6-开发日志.md`
- `docs\AI-learner-Beta1.7-开发日志.md`
- `docs\AI-learner-Beta1.8-开发日志.md`
- `docs\AI-learner-Beta1.9-开发日志.md`
- `docs\API.md`
- `docs\ARCHITECTURE.md`
- `docs\BACKLOG.md`
- `docs\DEVNOTES.md`
- `docs\DEVNOTES_FRONTEND.md`
- `docs\PROJECT-CHARTER.md`
- `docs\QUALITY-EXEMPTIONS.md`
- `docs\RELEASE-CRITERIA.md`
- `docs\ROADMAP.md`
- `docs\STATUS.md`

## docs 子目录

- `docs\audit`: 486 文件
- `docs\checkpoints`: 13 文件
- `docs\design`: 28 文件
- `docs\design-mockups`: 27 文件
- `docs\evidence`: 1 文件
- `docs\guides`: 2 文件
- `docs\icon`: 37 文件
- `docs\ops`: 1 文件
- `docs\product`: 28 文件
- `docs\project-brain`: 0 文件
- `docs\reference`: 138 文件
- `docs\review`: 17 文件
- `docs\screenshots`: 23 文件
- `docs\tasks`: 50 文件

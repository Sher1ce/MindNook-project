# S0 代码可靠性风险审计

审计日期为 2026-11-07。范围为 `backend/app` 的 51 个 Python 文件与 `frontend/src` 的 56 个 TS、TSX、CSS 文件，重点追踪路由、服务、数据库事务及前端请求调用链。

本次采用静态检查，并在内存中提取原函数进行隔离验证。验证覆盖畸形 URL、索引失败清理顺序、新词复习 404、HTML 响应头与无关联题目的写作报告。隔离验证使用替身对象，结论未经过真实并发压测、浏览器攻击验证或进程中断实验。未调用业务服务、真实网络接口或写入业务数据库。源码行号以本次工作区内容为准。

## 分级与数量

同一根因合并计数，跨文件调用链计为一项。条件性风险在问题或影响中注明触发条件。

| 严重度 | 判定口径 | 数量 |
| --- | --- | --- |
| P0 | 数据丢失、安全边界失守或页面崩溃 | 5 |
| P1 | 主要功能失败、明显变慢、状态错误或错误提示缺失 | 19 |
| P2 | 可维护性、资源回收或诊断能力问题 | 2 |
| 合计 | 独立根因 | 26 |

| 主类别 | P0 | P1 | P2 | 合计 |
| --- | --- | --- | --- | --- |
| 安全与输入边界 | 2 | 2 | 0 | 4 |
| 数据一致性、事务与后台任务 | 2 | 5 | 0 | 7 |
| 前端功能、竞态与错误提示 | 1 | 9 | 0 | 10 |
| 查询与模型性能 | 0 | 3 | 0 | 3 |
| 资源回收与诊断 | 0 | 0 | 2 | 2 |

## P0

| 编号 | 文件与行号 | 问题 | 影响 | 修复建议 |
| --- | --- | --- | --- | --- |
| P0-01 | `backend/app/router_documents.py:74`、`backend/app/router_documents.py:82`、`backend/app/router_documents.py:109` | URL 与 arXiv 导入仅检查 HTTP/HTTPS 和 netloc，接受任意主机、端口并自动跟随重定向，缺少 DNS/IP 与每一跳目标校验。 | 可访问后端所在机器的回环、内网及云元数据地址，公网 URL 也能重定向到内网，网页正文会进入文档库供读取，形成 SSRF 与内部信息泄露通道。 | 对解析结果和实际连接地址实施公网目标策略，拒绝回环、私网、链路本地等地址并逐跳重新校验重定向。 |
| P0-02 | `backend/app/router_documents.py:50`、`backend/app/router_documents.py:130`、`backend/app/services/documents.py:48` | 接受 HTML/HTM 上传后，raw 接口按 `text/html` 原样返回文件，缺少强制附件及脚本隔离。 | 打开含脚本的 HTML 原件会在 API 源下执行脚本，同源部署时能够读取资料并调用删除接口，开发分离部署时也能访问该 API 源的业务接口。 | 将 HTML 原件强制作为附件下载或置于独立隔离源，并为预览响应设置禁止脚本的 sandbox CSP。 |
| P0-03 | `backend/app/router_documents.py:181`、`backend/app/router_documents.py:186`、`backend/app/router_documents.py:188` | 删除文档先 unlink 原文件，随后才删除片段并提交数据库，文件操作没有补偿机制。 | unlink 成功后若 SQLite 写锁、约束或磁盘错误导致事务回滚，文档记录仍存在而原件已永久丢失。 | 先将原件原子移动至可恢复的隔离目录，在数据库提交成功后清理并在失败时恢复文件。 |
| P0-04 | `backend/app/services/documents.py:98`、`backend/app/services/documents.py:103`、`backend/app/services/documents.py:107` | 对已有文档重建索引失败时，异常分支回滚后再次调用 `clear_chunks` 并提交删除。 | 一次解析、向量化或写入故障会把原本可用的片段与 FTS 索引一并删除，使已有资料检索能力丢失，隔离验证确认了删除及提交顺序。 | 重建时保留旧片段和可用状态，在新索引完整生成后通过同一事务替换并独立记录失败原因。 |
| P0-05 | `backend/app/services/writing.py:167`、`backend/app/schemas.py:634`、`frontend/src/api/types.ts:40`、`frontend/src/components/WritingReport.tsx:18` | 后端支持直接携带题面提交并返回 `task=null`，前端把 task 声明为必填且直接访问 `report.task.type`、`level`、`prompt`。 | 查看通过受支持的内联题面接口创建的历史报告时抛出 TypeError，写作页面无法渲染，根组件也缺少错误边界恢复入口。 | 对齐 task 的可空契约并为内联题面持久化展示信息，在报告组件中处理无关联题目的记录。 |

## P1

| 编号 | 主类别 | 文件与行号 | 问题 | 影响 | 修复建议 |
| --- | --- | --- | --- | --- | --- |
| P1-01 | 前端功能、竞态与错误提示 | `backend/app/services/wordbook.py:132`、`backend/app/services/wordbook.py:100`、`frontend/src/components/WordPractice.tsx:86` | 今日任务从未加入生词本的词中生成 `mode=new`，前端却直接调用要求词条已存在的 review 接口。 | 默认新词任务提交稳定返回 404，空生词本用户无法完成首个学习任务，隔离验证确认该返回路径。 | 让后端以单个事务完成新词加入与首次复习，并让前端显式传递新词学习意图。 |
| P1-02 | 数据一致性、事务与后台任务 | `backend/app/router_quizzes.py:75`、`backend/app/router_quizzes.py:79`、`backend/app/services/knowledge.py:105`、`backend/app/services/quiz.py:110` | 测验逐题判分与写库交错，首个错题的插入或关联查询触发 autoflush 后，后续简答题仍在同一事务中同步请求模型。 | SQLite 写锁可能跨越多个模型调用，其他写请求等待并可能落入通用 500，测验并发时明显放大失败范围。 | 先在写事务之外完成全部判分，再用短事务一次性写入错题、知识点统计和测验成绩。 |
| P1-03 | 数据一致性、事务与后台任务 | `backend/app/services/packs.py:94`、`backend/app/services/packs.py:118`、`backend/app/services/documents.py:76` | 知识包安装通过 `BEGIN IMMEDIATE` 获取写锁后，仍在事务中解析文件并初始化或运行嵌入模型。 | 首次模型下载、推理或批量安装期间，整个 SQLite 数据库的其他写操作可能长时间等待或失败。 | 在获取写锁前完成解析和向量计算，再在短事务内重新检查去重并写入全部结果。 |
| P1-04 | 数据一致性、事务与后台任务 | `backend/app/router_archive.py:21`、`backend/app/router_archive.py:23`、`backend/app/services/archive.py:268`、`backend/app/models.py:105`、`backend/app/main.py:40` | 归档任务状态持久化但执行仅依赖进程内 BackgroundTasks，启动时没有接管 queued/running 任务的恢复或超时回收逻辑。 | 创建后或执行中重启进程会遗留永久活动状态，后续创建命中活动任务唯一约束或 409，界面持续轮询且无法通过普通重试恢复，需删除遗留任务。 | 为任务增加租约与心跳，并在启动时恢复排队任务或将过期运行任务转为可重试失败状态。 |
| P1-05 | 数据一致性、事务与后台任务 | `backend/app/services/wordbook.py:100`、`backend/app/services/wordbook.py:113`、`backend/app/services/knowledge.py:42`、`backend/app/router_review.py:40` | 复习次数、正确数、错题数与 SRS 状态采用读取旧值后覆盖写入，缺少原子增量或版本校验。 | 两个标签页并发复习同一对象时会丢失计数或覆盖新排期，WordReview 历史可以有两条而 UserWord 汇总只增加一次。 | 对计数使用数据库原子增量并对排期等复合状态增加版本条件更新及冲突处理。 |
| P1-06 | 数据一致性、事务与后台任务 | `frontend/src/api/client.ts:106`、`frontend/src/api/client.ts:113`、`backend/app/llm.py:25`、`backend/app/llm.py:35`、`backend/app/services/writing.py:43`、`backend/app/services/writing.py:156` | 前端出题与批改分别在 60/120 秒中止请求，后端具有多层同步重试且写入接口没有幂等键。 | 前端超时后后端仍可能继续生成并提交，用户重试会重复创建题目或批改记录、重复耗费模型调用，提示结果与真实持久化结果分离。 | 使用幂等请求标识和可查询任务状态，使超时后的重试复用同一结果并统一前后端时间预算。 |
| P1-07 | 前端功能、竞态与错误提示 | `frontend/src/api/client.ts:38`、`frontend/src/components/Layout.tsx:25`、`frontend/src/components/ArchiveDialog.tsx:63` | 通用 request 没有超时，健康检查固定间隔启动请求，归档轮询的 pending 标记也只能在请求完成后解除。 | 服务接受连接后迟迟不返回时，多数操作会一直 busy，健康检查请求可重叠积压，归档进度轮询会永久卡住且没有超时中文提示。 | 在通用请求层增加可组合的超时与取消信号，并让轮询在前次请求结束后调度下一次。 |
| P1-08 | 前端功能、竞态与错误提示 | `frontend/src/api/client.ts:45`、`frontend/src/api/client.ts:53`、`frontend/src/pages/ChatPage.tsx:80` | response.json 解析错误被吞成 null，即使 HTTP 200 返回 HTML、空响应或截断 JSON，request 仍将 null 强转为业务类型返回。 | 调用方可能把 null 写入列表状态后在渲染阶段抛错，或只显示英文 TypeError，缺少明确的中文响应异常提示。 | 对成功响应也验证 JSON 解析和必要结构，失败时统一抛出中文 ApiError 并保留诊断上下文。 |
| P1-09 | 前端功能、竞态与错误提示 | `backend/app/router_documents.py:84`、`backend/app/services/documents.py:104`、`frontend/src/components/ImportModal.tsx:40`、`frontend/src/components/ImportModal.tsx:65`、`frontend/src/pages/LibraryPage.tsx:157` | 下载与索引失败会以 HTTP 200 返回 `Document.status=failed`，导入弹窗及资料库批量上传没有检查该业务状态。 | 导入失败后弹窗直接关闭，搜索结果导入还会显示成功并禁用该条目的再次导入，批量上传也缺少即时逐文件失败提示。 | 各导入入口统一检查文档状态并用 document.error 显示中文失败原因及重试操作。 |
| P1-10 | 前端功能、竞态与错误提示 | `frontend/src/pages/KnowledgePage.tsx:23`、`backend/app/schemas.py:418`、`backend/app/services/knowledge.py:126` | 知识点页面按 `point.chapter_id` 做章节筛选，但知识点列表响应没有 chapter_id 或任何章节集合。 | 选择任意具体章节后所有知识点都会被过滤掉，即使其关联文档或题目属于该章节，页面也只显示空结果。 | 按文档与题目关联推导知识点章节并在后端支持章节筛选，同时明确一个知识点可属于多个章节的响应契约。 |
| P1-11 | 前端功能、竞态与错误提示 | `frontend/src/components/ClassifyConfirm.tsx:64`、`frontend/src/components/ClassificationFlow.tsx:24`、`backend/app/router_questions.py:15`、`backend/app/schemas.py:96` | 分类确认提供知识点多选，但文档分支发送前丢弃 knowledge_point_ids，题目分支后端只接收 chapter_id 并忽略 subject_id、knowledge_point_ids。 | 确认后界面显示归类成功，所选知识点关联实际没有持久化，题目仅选择学科且不选章节时也没有保存学科归属。 | 定义完整分类更新契约并在单个事务中校验和持久化学科、章节及知识点关联后返回实际结果。 |
| P1-12 | 前端功能、竞态与错误提示 | `frontend/src/pages/ReviewPage.tsx:48`、`frontend/src/pages/ReviewPage.tsx:53`、`backend/app/router_review.py:42` | 记得、模糊、忘了三个按钮仅改变成功提示文本，实际请求都发送相同答案，后端只按自动判分结果安排复习。 | 用户选择忘了仍可能被排到更远的日期，三个按钮的真实行为一致，复习排期与界面承诺不符。 | 将用户自评分纳入明确的复习 API 并按该评分更新排期，或将入口调整为与自动判分一致的单一提交操作。 |
| P1-13 | 查询与模型性能 | `backend/app/router_documents.py:38`、`backend/app/services/documents.py:33`、`backend/app/router_subjects.py:59`、`backend/app/router_quizzes.py:53`、`backend/app/services/knowledge.py:123`、`frontend/src/pages/SubjectsPage.tsx:43` | 文档、学科、测验、知识点列表逐项查询计数或关联，多个列表没有分页，前端还为每个学科额外发起归档列表请求。 | 文档列表约产生 1+N 至 1+3N 次查询，测验列表约 1+2N 次，资料与学科增长会使首屏延迟和 SQLite 连接占用持续上升。 | 使用批量聚合或预加载返回统计与关联，并在列表接口增加分页且批量提供学科归档数量。 |
| P1-14 | 查询与模型性能 | `backend/app/services/retrieval.py:87`、`backend/app/services/retrieval.py:95`、`backend/app/services/retrieval.py:96` | 向量检索在每个请求中读取范围内所有带向量片段，逐条反序列化、计算相似度并对全部候选排序。 | 全库对话的计算和数据读取随片段数增长，候选列表内存也随库大小增长，无法借助 FTS 的 LIMIT 限制向量侧成本。 | 使用持久化向量索引或先限制候选范围并采用有界 top-k，避免每次对话全量扫描和排序。 |
| P1-15 | 安全与输入边界 | `backend/app/router_documents.py:52`、`backend/app/router_documents.py:82`、`backend/app/services/parsing.py:97`、`backend/app/services/parsing.py:134`、`backend/app/router_ocr.py:17`、`backend/app/services/ocr.py:40` | 普通文件和远端下载全量读入且没有字节上限，PDF/DOCX 解析没有页数或解压预算，图片只限制压缩字节而未在 OCR 解码前验证像素预算和真实格式。 | 大文件、膨胀 DOCX 或高像素图片可占满内存、磁盘和处理线程，HTTP 超时也无法约束随后进行的本地解析工作。 | 为上传、下载、图片像素、压缩展开量及解析页数设置服务端预算，并在受限工作进程中执行高成本解析。 |
| P1-16 | 查询与模型性能 | `backend/app/router_system.py:21`、`backend/app/services/embeddings.py:21`、`backend/app/services/embeddings.py:36` | 健康检查调用 is_available 会同步初始化及下载模型，模型全局缓存初始化没有互斥保护。 | 冷启动健康检查可能长时间无响应，多次并发首请求还可能重复构造模型并增加内存占用，其他同步请求需要等待处理线程资源。 | 将模型加载移至有界后台初始化流程并使用单次初始化保护，健康检查仅读取已记录的就绪状态。 |
| P1-17 | 安全与输入边界 | `backend/app/router_documents.py:74`、`backend/app/router_documents.py:84`、`backend/app/main.py:99` | urlsplit 在异常捕获之外执行，且网络分支仅捕获 HTTPError，无法覆盖 ValueError 与 HTTPX InvalidURL。 | 例如 `http://[` 会直接触发通用 500，部分错误端口等非法 URL 也会变成服务器错误，用户无法得到具体的中文输入修正提示。 | 在网络请求前完整解析和验证主机及端口，并将 URL 解析异常和 InvalidURL 统一转换为中文 422。 |
| P1-18 | 前端功能、竞态与错误提示 | `frontend/src/pages/LibraryPage.tsx:97`、`frontend/src/pages/LibraryPage.tsx:163`、`frontend/src/pages/LibraryPage.tsx:175`、`frontend/src/pages/LibraryPage.tsx:295` | 上传及其他长操作保存了旧筛选条件对应的 load 闭包，操作完成后再次调用旧 load，此时搜索与标签筛选仍允许用户更改。 | 在上传期间切换筛选后，旧 load 会获得新的 generation 编号并覆盖当前结果，URL 与输入框显示新条件而列表展示旧条件。 | 操作完成后通过刷新版本触发绑定当前筛选条件的 effect，或校验请求条件标识后再接受响应。 |
| P1-19 | 前端功能、竞态与错误提示 | `backend/app/router_chat.py:141`、`backend/app/schemas.py:143`、`frontend/src/api/client.ts:175`、`frontend/src/pages/ChatPage.tsx:158`、`frontend/src/components/WebSources.tsx:15` | 联网成功及跳过原因放在 ChatOut 顶层，前端只保存两个 message 对象，却从 message 上读取 web_search_used 和 web_search_skipped_reason。 | 联网超时、未配置、无结果或失败时无法显示已有的中文状态文案，用户无法判断本次回答是否发生联网降级，重新加载历史同样缺少这些信息。 | 在前后端消息契约中明确存储并返回联网执行状态，将发送响应的顶层状态合并到消息展示模型。 |

## P2

| 编号 | 文件与行号 | 问题 | 影响 | 修复建议 |
| --- | --- | --- | --- | --- |
| P2-01 | `frontend/src/components/Toast.tsx:8`、`frontend/src/components/Toast.tsx:13` | 每次 Toast 都向 timers.current 添加句柄，定时器触发和手动关闭提示后均未移除句柄，仅在 Provider 卸载时遍历清理。 | 长时间运行且频繁提示时句柄数组持续增长，属于小幅但无界的内存保留，计时器本身会到期且不持续执行。 | 使用可删除的句柄集合，并在定时器执行、手动关闭及卸载时同步移除和清理对应句柄。 |
| P2-02 | `backend/app/db.py:43`、`backend/app/db.py:61`、`backend/app/router_system.py:15` | 数据库列迁移失败后仅记 warning 并继续启动，health 没有检查迁移完成状态或必要数据库结构。 | 运维界面可能显示后端正常，而访问依赖缺失列的功能时才出现 500，部分升级失败的定位和恢复成本较高。 | 将迁移结果纳入启动就绪判定和健康状态，并记录可追踪的 schema 版本与失败迁移项。 |

## 重点检查覆盖说明

- 异常与异步处理方面，后端已有 Exception 中文兜底、请求验证翻译及数据库依赖回滚，前端多数 Promise 有 catch，具体剩余问题见 P1-07、P1-08、P1-09、P1-17、P1-19，存在兜底的路径仍可能返回语义错误的 500。
- SQLite 已开启 WAL 和外键，归档任务已有活动任务唯一索引与原子领取，知识包也有写锁去重，但这些措施未消除 P1-02 至 P1-06 的事务长度、重启恢复和状态竞争问题。
- 上传文件名已剥离目录，普通文件落盘使用服务端生成的文档 ID，公共知识包有 ID 白名单，未在当前外部输入调用链中确认任意文件路径穿越；HTML 原件和资源预算问题分别计入 P0-02 与 P1-15。
- 密钥扫描范围限于上述源码，未发现明文真实 API Key，health 仅返回配置布尔值与模型名；该结论不覆盖 `.env`、日志、构建产物或 Git 历史。
- 已检查 ArchiveDialog、LibraryPage、Layout 的 setInterval 清理，DocumentSelect、Sidebar、OcrPage 的监听器清理，以及 OCR Blob URL 回收，具体发现的资源保留问题为 P2-01。
- 长任务主要位于同步路由和同步后台函数，风险集中于请求线程容量、模型初始化和持锁期间的慢调用，异步 OCR 校准已有超时降级与取消逻辑。

## Top 5 风险

1. **P0-01，URL 导入 SSRF。** 任意 HTTP/HTTPS 目标和未经校验的重定向能够触达后端内网并把响应正文导入资料库。
2. **P0-02，HTML 原件同源脚本执行。** HTML 上传原件以可执行文档返回，打开后可访问同源业务接口。
3. **P0-03，删除失败导致原件丢失。** 文件删除成功而数据库提交失败时，业务记录与磁盘状态不可恢复地分离。
4. **P0-04，索引重建失败删除旧索引。** 临时故障会被持久化成既有片段及 FTS 数据的删除。
5. **P0-05，无关联题目的写作报告导致页面崩溃。** 后端合法的 task=null 返回值会触发前端空值解引用。

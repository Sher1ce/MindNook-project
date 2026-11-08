# S2 课程模块只读审查

审查日期：2026-11-08。代码基线：`8bfc9de`；行号对应本次读取的工作区文件。

仅新增本报告，不修改代码、测试或实际业务数据，不执行 git commit。审查期间工作区有其他页面及截图发生变动，本审查未处理这些改动。

## 结论与分级

| 等级 | 数量 | 定义 |
| --- | ---: | --- |
| P0 | 0 | 已证实的跨用户数据泄露、大范围不可恢复损坏或全链路不可用 |
| P1 | 5 | 成绩、进度或操作结果错误，或常见重试/切换场景破坏核心流程 |
| P2 | 6 | 有触发条件且可绕行的内容质量、交互、容量问题 |

Top 3：**已有练习无成绩仍能完成；迟到的 start 请求撤销完成状态；旧请求响应覆盖新课程。**

覆盖文件：`backend/app/services/courses.py`、`backend/app/router_courses.py`、`backend/app/models.py` 的课程模型、`backend/app/schemas.py` 的课程契约、`tests/test_courses.py`、`frontend/src/pages/CoursesPage.tsx`、`frontend/src/pages/CourseDetailPage.tsx`、四个 `frontend/src/components/Course*.tsx`、`frontend/src/utils/courses.ts`。为确认调用关系，补读了数据库会话、归属校验、quiz/research 服务、API client、类型、LessonPage、Modal 和全局 CSS；未扩大为全站审查。

## P0

未发现可由当前课程 API 路径复现的跨用户/跨课程越权或不可恢复数据损坏。此结论适用于 README 声明的单用户本地部署；`default_user_id` 是配置隔离边界，现有隔离测试不等于多用户身份认证验证。

## P1

### P1-01 已关联练习但没有本人服务端成绩时，complete 仍接受客户端成绩或空值

- **位置**：`backend/app/services/courses.py:356-367`；`backend/app/router_courses.py:88-95`；`backend/app/schemas.py:337-338`；`tests/test_courses.py:607-616`。
- **问题**：只有查到当前 quiz 的本人 `QuizAttempt` 时才覆盖传入的 `score`。已生成练习、尚未提交时，`score=100` 或省略 score 都能使初始课时直接变为 `completed`。客户端分数由此仍能决定有练习课时的完成状态；过滤掉他人成绩或旧卷成绩后，也落入这个分支。
- **复现/证据**：临时库中生成练习，不调用 submit，直接 `POST .../complete {"score":100}`，返回 `status=completed`、`progress.completed=1`。已有测试第 616 行恰好断言“当前本人没有成绩时接受客户端 70 分”，因此测试全绿不能证明此边界已由服务端控制。
- **影响**：跳过判分即可增加课程进度；重生成后的新卷尚未作答也可能通过完成接口。前端禁用按钮不能保证服务端成绩权威。
- **建议**：明确区分“无练习的阅读完成”和“有练习的判分完成”。有 `quiz_id` 时只认当前卷、本人的服务端成绩；没有成绩应返回明确的待提交状态或业务错误。保留显式 `/master` 自我确认能力时，应将其标明为自评，不混称为通过练习。增加“有卷无提交、请求无 score/伪造高分、仅有旧卷/他人成绩”的测试。

### P1-02 start 缺少状态前置条件，迟到或重放请求会撤销已完成进度

- **位置**：`backend/app/services/courses.py:341-349`；`backend/app/router_courses.py:80-85`；`tests/test_courses.py:195-224`、`tests/test_courses.py:586-604`。
- **问题**：除 `needs_review` 外，任何状态都会被 start 改为 `in_progress`，包括 `completed`。该请求没有调用方期望版本或幂等操作标识，不能区分首次开始、历史请求重放和主动重新学习。
- **复现/证据**：同一课时 complete 成功后再次 POST start，返回 `completed → in_progress`，课程完成数由 1 变 0。现有测试验证正常 start/complete 以及 needs_review 的 start，没有验证完成后的迟到 start。
- **影响**：弱网重试、多标签页的旧操作可使已完成课程重新变为 active、进度倒退；服务端内部的版本锁无法拒绝在新请求中重新读取了最新版本的历史操作。
- **建议**：start 只允许 `not_started → in_progress`；对 `in_progress`、`completed`、`needs_review` 的重复开始返回当前状态。主动重学使用单独、明确的状态操作；需要防止旧操作覆盖时携带并校验 expected_version。补充 complete 后重放 start 和跨标签页乱序测试。

### P1-03 读取请求没有失效保护，且归一化丢弃版本，旧结果可覆盖当前路由/进度

- **位置**：`frontend/src/pages/CourseDetailPage.tsx:28-45`；`frontend/src/pages/CoursesPage.tsx:22-37`；`frontend/src/utils/courses.ts:77-108`、`frontend/src/utils/courses.ts:146-166`、`frontend/src/utils/courses.ts:229-235`。补充调用链：`frontend/src/pages/LessonPage.tsx:34-73`。
- **问题**：load 在 await 后无条件写入数据、错误和 loading；effect 没有清理标志、请求序号或取消机制。组件被路由复用时，旧参数的请求仍可更新当前页面。后端提供的 `stable_version` 在课程、课时和进度归一化时均被丢弃，进度的 status/各状态计数也未完整保留，无法据此淘汰同一课程的旧快照。
- **复现/证据**：使用当前 TSX 编译产物和最小 hooks 模拟器，发起 A 请求、将路由改为 B 并发起 B；先返回 B，再返回 A。结果依次为 `route=B, shown=B`、`route=B, shown=A`。这是逻辑级复现，不是浏览器端到端验证。另将 `stable_version=9` 的合法响应传入 normalizeCourse，输出不含该字段。
- **影响**：可能在 B 的地址下显示 A 的课程，并生成指向 A 的课时链接；上课页读取/refresh 的旧响应还可能覆盖刚完成的状态。旧请求的 finally 或错误也可能提前结束新请求的加载状态或显示错误空态。
- **建议**：为每次 load 建立请求序号或 effect 失效标志，数据、catch、finally 都只处理当前请求；API 支持时同时传 AbortSignal。保留 course_id、stable_version 和完整进度快照；同课程仅采纳不旧于已显示版本的响应，跨课程先校验路由标识。增加慢 A/快 B、慢 GET/快写入、旧 404/新成功的前端测试。

### P1-04 重新生成练习只防并发覆盖，无法幂等处理成功响应丢失后的重试

- **位置**：`backend/app/services/courses.py:382-385`、`backend/app/services/courses.py:414-429`；`backend/app/schemas.py:341-342`；`tests/test_courses.py:773-793`。补充调用链：`frontend/src/pages/LessonPage.tsx:94-108`。
- **问题**：`regenerate=true` 没有 request_id，也没有客户端期望替换的 quiz_id。版本检查保护的是模型调用期间的并发修改；成功提交后的同一操作重试会读取新版本，然后合法创建下一张卷并再次替换 lesson.quiz_id。
- **复现/证据**：同一课时连续发送两次相同的 `{"regenerate":true}`，均成功，quiz_id 不同。现有测试证明两个同时生成的请求中一个返回 409，但未覆盖“第一次已提交、响应丢失、随后重试”。
- **影响**：操作结果不确定时点重试会再次消耗生成成本，并把课时绑定到另一张未作答的新卷；用户此前看到或提交的卷不再是 complete 所依据的卷。旧 quiz 保留，属于关联结果和可见状态被替换，并非数据库物理删除。
- **建议**：为每次主动换卷分配并保存幂等键，重试复用原操作的 quiz_id；或要求 expected_quiz_id 并在已替换时返回可恢复的原结果/明确冲突。响应未知时先查询课时当前 quiz，提供恢复结果入口。增加“提交成功但响应丢失后重试”的测试。

### P1-05 课程生成的幂等键只存于弹窗内存，刷新/关闭后无法恢复未知结果

- **位置**：`frontend/src/components/CourseWizardModal.tsx:33-34`、`frontend/src/components/CourseWizardModal.tsx:81-112`、`frontend/src/components/CourseWizardModal.tsx:149-156`；`frontend/src/pages/CoursesPage.tsx:35-37`、`frontend/src/pages/CoursesPage.tsx:84-90`。后端关联：`backend/app/services/courses.py:108-113`、`backend/app/models.py:365-366`。
- **问题**：request_id 仅保存在 useRef；刷新、卸载或关闭后重新打开会生成新键。前端停止等待不会终止后端同步生成；关闭向导也不触发列表重新读取。任何捕获的错误都进入“课程尚未保存”提示，但网络失败可能发生在服务端 commit 之后；此时“返回修改”还会立即换键。
- **复现/证据**：这是由 ref 生命周期和后端提交顺序确认的控制流问题，未对实际业务请求做断网操作。同一弹窗内的原键重试有服务端去重保护；保护不覆盖弹窗重建。后端按不同 request_id 接受同样参数为新生成请求。
- **影响**：弱网、页面刷新或手机切后台恢复后，用户无法辨别上次是否成功，可能重复等待并生成重复课程；停止等待后留在列表，也可能一直看不到刚在后台生成的课程，直到手动刷新页面。
- **建议**：将未决生成的 request_id、请求参数和开始时间保存到 sessionStorage 等可恢复存储；恢复/重试继续使用原键。提供按请求键查询结果或明确的任务状态；关闭向导、页面重新可见时重新验证列表。未知响应使用“结果尚未确认”文案，确认旧请求失败/用户明确创建新课程后再换键。补充提交后断网、关闭重开、刷新恢复测试。

## P2

### P2-01 模型输出只核对宽泛数量，错误序号和大纲对应关系会被静默保存

- **位置**：`backend/app/services/courses.py:136-155`、`backend/app/services/courses.py:175-185`；`backend/app/schemas.py:356-370`；`tests/test_courses.py:99-103`、`tests/test_courses.py:152-164`。
- **问题**：大纲只要求 4–8 节，没有检查是否等于本次请求计算的 count。内容序号不是完整的 1..N 时，代码放弃排序并按数组顺序保存；重复、缺号以及与大纲不一致的非空标题不会被拒绝。
- **复现/证据**：临时 FakeLLM 将所有内容的 order_index 改成 1、标题改成同一个值，仍成功保存 6 节。另在 12 学时请求中让模型返回 4 节大纲，服务端成功保存 4 节，而 lesson_count_for 的预期为 8。现有“不一致数量”测试只覆盖内容节数和大纲节数不同。
- **影响**：生成请求成功但课程缺少预期主题、内容重复或映射错位；合法连续的持久化序号掩盖了模型原始输出错误，用户需人工检查或重新生成。
- **建议**：要求大纲节数等于 count；内容序号必须构成完整唯一集合，并按稳定的大纲项标识关联。若兼容缺省序号，应明确只接受全缺省且顺序可验证的形式，拒绝部分缺失或重复。验证标题/标识关系失败时走现有格式重试，最终不落库。

### P2-02 随堂练习没有向模型传递本课教学内容，检索回退后尤其容易偏题

- **位置**：`backend/app/services/courses.py:386-398`；相关编辑入口 `backend/app/services/courses.py:325-338`；`tests/test_courses.py:248-267`。
- **问题**：本课 title/objectives 仅用于检索 query；实际传入出题模型的 payload 只有 document_ids、count、types、difficulty，不含本课标题、目标、讲义或课程目标。未命中时又退回资料通用片段，模型无法知道应考查哪一节。
- **复现/证据**：在临时库中把课时标题、目标、讲义分别改成唯一标记并重新生成练习，捕获的出题消息三个标记均不存在。此证据证明缺少教学上下文，不声称真实模型每次都会偏题。现有测试只检查题量及可判分。
- **影响**：同一份资料生成多节课程时，练习可能重复考查相同片段；手工编辑后的课时尤其难得到与新目标相符的题目，判分对本课掌握程度的解释力下降。
- **建议**：将本课标题、目标、讲义及课程目标作为明确的出题范围传入，检索片段作为出处依据；对命中不足作显式提示或针对目标补检索。编辑教学内容后同时明确旧练习是否失效。增加出题提示词包含本课上下文的测试。

### P2-03 tutor 非流式回退没有传递取消信号，“停止”只停止界面等待

- **位置**：`frontend/src/components/CourseTutorPanel.tsx:56-64`、`frontend/src/components/CourseTutorPanel.tsx:108-121`。补充实现：`frontend/src/api/client.ts:566-574`。
- **问题**：SSE 请求接收 controller.signal；回退时 courseTutor 既不接收 signal，其 fetch 也没有 signal。stop/unmount 只能取消原 SSE 的 controller，并靠 aborted 判断忽略回退结果，无法取消已发出的回退 HTTP 请求。
- **触发**：环境不支持 ReadableStream 或服务返回非 SSE 后进入非流式回退，再点击停止或离开页面。
- **影响**：界面恢复可提问后，旧回退请求仍可能占用连接、服务端计算和模型费用；反复停止并重问可积累多个后台回答。正常 SSE 的取消清理不能证明回退链路同样可取消。
- **建议**：让 courseTutor 接受 AbortSignal 并传给 fetch；回退与 SSE 共享控制器，区分 AbortError 和业务错误。补充回退阶段停止/卸载以及立即发起下一问的测试。服务端同步模型调用的停止时机仍需单独说明。

### P2-04 tutor 正在输出的长回答不会随增量更新跟随到底部

- **位置**：`frontend/src/components/CourseTutorPanel.tsx:43-50`、`frontend/src/components/CourseTutorPanel.tsx:82-83`、`frontend/src/components/CourseTutorPanel.tsx:173-181`。
- **问题**：滚动 effect 只依赖 messages.length 和最后消息的 status。收到 delta 只改变 answer，两项依赖均不变；超过固定高度后，正在输出的后半段不会触发滚动逻辑，直到结束/停止改变 status 才重新滚动。
- **影响**：手机和窄屏上更快超过 52vh，用户无法持续看到最新输出；结束时又可能突然跳到底部，打断正在阅读的段落。
- **建议**：监听流式内容变化，在用户原本接近底部时按帧合并跟随；用户主动上滚时停止跟随并提供“回到最新”入口。用超过容器高度的多次 delta 验证，避免每个 token 都强制抢夺滚动位置。

### P2-05 列表硬截断为 200 门，前端没有翻页或截断提示

- **位置**：`backend/app/services/courses.py:29`、`backend/app/services/courses.py:289-292`；`backend/app/router_courses.py:36-38`；`frontend/src/pages/CoursesPage.tsx:17-26`、`frontend/src/pages/CoursesPage.tsx:79-80`。
- **问题**：接口固定取最近更新的 200 门，响应仅为数组，不返回总数、游标或 has_more；前端把它作为完整课程集合渲染。
- **复现/证据**：临时库存在 204 门课程时，GET /api/courses 仅返回 200 门。当前界面没有后续加载或按标题查找遗漏课程的入口。
- **影响**：较早的课程及其进度从列表消失，用户可能误以为数据丢失；记录仍在数据库并可凭已知 ID 访问。
- **建议**：保留单页上限以控制资源，但暴露稳定排序游标和 has_more/total，前端提供加载更多或搜索；新增超过 200 门的可达性测试。

### P2-06 tutor 多行输入无条件把 Enter 当作发送，移动软键盘难以输入换行

- **位置**：`frontend/src/components/CourseTutorPanel.tsx:235-255`。
- **问题**：textarea 的任意非组合输入 Enter，在没有 shiftKey 时都会 preventDefault 并立即 ask。界面只提示 Shift+Enter 换行，未提供适合通常没有该组合键的手机软键盘的换行路径。
- **触发/证据**：代码级可确定 key=Enter、shiftKey=false、isComposing=false 时进入发送分支；未在实体手机上验证具体键盘事件行为。
- **影响**：用户输入多行题目、公式或代码时，回车可能提前发出不完整问题并清空草稿；手机上的多行文本输入受限。
- **建议**：保留原生 Enter 换行，以显式“提问”按钮发送，桌面可增加 Ctrl/Cmd+Enter；若保留桌面 Enter 发送，需按输入能力提供可配置行为。用 iOS/Android 软键盘及中文 IME 验证换行和提交，继续保留 isComposing 保护。

## 已核实的保护与审查边界

| 重点 | 结论与证据 |
| --- | --- |
| 越权/隔离 | 路由先 owned(Course)，课时还校验 course_id 与 user_id（`router_courses.py:41-119`；`services/courses.py:208-215`）；练习复用校验 Quiz.user_id，成绩查询校验本人及当前卷（`services/courses.py:356-359`、`:438-441`）。隔离及伪造关联测试通过（`tests/test_courses.py:299-332`、`:634-653`）。未把单用户系统缺少登录列为课程 P0。 |
| 事务/部分失败 | 课程与课时最终统一提交，异常 rollback（`services/courses.py:165-197`）；练习和 lesson.quiz_id 同事务（`:401-433`）；写入前重新验证源文档/片段，SQLite 使用 BEGIN IMMEDIATE。故障注入及并发测试覆盖生成期间删除/修改源、编辑/删除课程、写题失败等。P1-04/05 关注提交后的响应不确定，不误报为半套题已落库。 |
| 状态机/成绩 | needs_review 不因普通 start 清除；已有有效服务端成绩会覆盖客户端成绩；60 分阈值有测试。无成绩分支和已完成后的 start 见 P1-01/02。`/master` 是现有测试明确允许的自评出口，其产品含义需与练习通过区分。 |
| 幂等/并发 | 课程生成按 user_id+request_id 唯一；普通练习生成可复用已有 quiz；并发写使用 stable_version，冲突由全局处理返回 409。缺口是前端刷新后的请求身份以及换卷操作的顺序重试，见 P1-04/05。当前测试明确允许同一课程生成键重放时参数不同，并返回现有课程，本报告不将此已定义行为另算缺陷。 |
| tutor 流式异常 | stage、模型、空回答异常发送 error，不发送 done；通过 closing 和独立 Session 释放资源（`router_courses.py:148-194`）。现有测试验证部分输出后异常、内部错误隐藏、断连/cancel/close 及非流式关闭（`tests/test_courses.py:796-940`）。同步 next 必须退出后才能关闭上游，测试未证明阻塞模型读取可被即时打断。未发现已证实的后端会话泄漏。 |
| 进度计算 | 后端按实际可见课时数计算，只有 completed 计入，空集合除零有保护（`services/courses.py:219-263`）。前端详情按课时计算、列表读取服务端进度并限幅（`utils/courses.ts:238-265`）；整数展示和后端一位小数存在显示精度差异，不单列缺陷。主要正确性风险来自 P1-02/03，而非百分比公式。 |
| 前端恢复 | 上课页从 lesson.quiz_id 读取既有 quiz 和 last_attempt（`LessonPage.tsx:42-49`），已提交练习具备刷新恢复路径；未提交答案和 tutor 消息仅在内存，未验证持久恢复。生成恢复缺口见 P1-05。 |
| 移动端 | 已有单列/断点布局、长标题换行、全局窄屏 16px 输入及 44px 按钮最小高度（`index.css:154-158`），不据局部 h-9 误报全部按钮过小。P2-06 是输入逻辑发现。共享 Modal 的 75vh、52vh tutor 区域在软键盘/横屏下的实际可见性仍需真机验证，本次不把未复现的遮挡列入数量。 |

## 验证记录

1. 现有测试：`.venv/Scripts/python.exe -B -m pytest tests/test_courses.py -q -p no:cacheprovider --basetemp <系统临时目录>`，**54 passed，1 条第三方弃用警告**。关闭 pytest 缓存和字节码写入；测试数据库、补充探针及文档存储均位于临时目录，不连接实际数据库，不调用真实模型。
2. 临时数据库探针确认：有卷无提交完成、complete 后 start 进度回退、两次 regenerate 换成不同 quiz、重复模型序号仍保存、12 学时接受 4 节、出题提示词遗漏本课上下文、列表容量截断。探针通过 stdin 执行，未新增测试文件。
3. 前端：`node node_modules/typescript/bin/tsc --noEmit` **通过**；在内存中用项目 TypeScript 转译当前文件，验证归一化字段丢失及 A/B 请求乱序，未写入 JS 产物。该模拟不能替代 React 真浏览器/实体手机端到端测试。
4. Impeccable 对指定六个 TSX 文件的机械检测返回 `[]`；它不覆盖异步竞态、业务状态及上面的移动输入逻辑，不能据此认定整体无问题。
5. 本次未启动真实模型、未向正在运行的业务服务写数据、未修改源码或测试、未运行 git commit。现有测试缺少的回归点已随各发现列出；本报告不把同一个生产问题和它的测试缺口重复计数。

建议先处理 P1-01/02/03，再补齐两种生成操作的结果恢复与幂等边界，随后处理 P2 并进行手机软键盘/断网恢复验收。

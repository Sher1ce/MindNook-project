# T35 —— 单词例句与发音

状态：待实施任务单；本次仅编写本文，不改代码、不 git commit。
依据：`docs/ROADMAP.md` S1-C C2 单词卡体验及 S0 可靠性要求。
目标：查词、生词本和闪卡统一显示英美音标、双语例句，并支持本地浏览器朗读。

## 一、现状与实施边界

- 已读取 `backend/app/services/wordbook.py`、`backend/app/router_words.py`、`backend/app/schemas.py`。
- 已读取 `frontend/src/components/WordPractice.tsx`、`WordsTab.tsx` 及路线图。
- `wordbook.py` 从 `backend/data/cet_words.json` 查词；`entry_out`/`user_out` 当前仅输出通用 `phonetic`。
- 现有详情为 `GET /words/{word}`；`UserWordOut` 没有例句、英美音标或记录 ID。
- `WordPractice` 包含今日队列与指定单词两条数据路径；后者手工组装词条，新增字段必须透传。
- `WordsTab` 编排查词、今日任务和生词本；后续实施还需调整 WordSearch、WordbookList、API 类型与客户端。
- 本任务实施范围含模型迁移、缓存、服务、schemas、路由、上述前端及测试；不修改复习算法。
- 离线指断开外网而本地应用与后端仍运行；不承诺后端关闭后的 PWA 浏览器离线访问。

## 二、数据模型与字段

“wordbook 加字段”落在现有 `UserWord`（实际表名 `user_words`），不是新建名为 wordbook 的表。

| 字段 | 存储类型 / 默认 | 契约 |
|---|---|---|
| phonetic_uk | String(200) / 空字符串 | 英式音标，无首尾斜杠；缺失为空，不猜测 |
| phonetic_us | String(200) / 空字符串 | 美式音标，无首尾斜杠；缺失为空，不猜测 |
| examples | JSON / 独立空数组 | `Example[]`，最多 2 条；不可使用共享可变默认值 |

`Example` 固定字段：`en: string`（1–300 字符）、`zh: string`（1–300 字符）、
`source: "dictionary" | "llm"`；均必填且去首尾空白，纯文本，不接受 HTML。
LLM 成功结果必须恰好 2 条，英文去空白、忽略大小写后不得重复，中文翻译须与英文对应。
本地有效例句可为 1–2 条，多于 2 条按词库顺序取前 2 条；0 条才触发生成。
本地词库可选字段采用相同 `phonetic_uk`、`phonetic_us`、`examples` 结构，加载时校验并统一来源。
禁止将 `definition` 当作例句，禁止把无法区分口音的旧 `phonetic` 同时填入两个新字段。
旧 `phonetic` 保持原值与兼容输出，前端仅在两个新音标均缺失时标为“通用音标”。

为未加入生词本的查词持久化结果，新增本地 `WordExampleCache`（表 `word_example_cache`）：
`user_id: string`、`word: String(100)`、`examples: JSON`、`updated_at: datetime`，
唯一键 `(user_id, word)`；沿用当前默认用户隔离，不因生成而自动加入生词本。
另存生成认领字段 `state: "pending" | "ready"`、`lease_until: datetime | null`、
`owner_token: string | null`；未就绪数据不作为可用例句返回。
`UserWord.examples` 是生词本快照；查询使用下节统一优先级，加入生词本时复制有效缓存。
生成成功在同一事务写入 ready 缓存及已存在的 UserWord 快照，不改复习计数或到期时间。
删除生词本记录保留例句缓存，重新加入无需生成；不自动过期，也不提供强制刷新参数。
启动迁移幂等补列建表，旧记录回填空值；备份/恢复包含缓存，迁移不得丢失原复习数据。

## 三、例句选择、生成与缓存

1. 规范化词键：去首尾空白、小写，1–100 字符；保留合法词组空格，URL 使用编码后的词键。
2. 例句优先级：有效且许可允许使用的本地原创例句 → ready 缓存 → 生词本有效快照 → 空数组。
3. GET、搜索、列表与今日任务仅读取已有数据，绝不隐式调用 LLM，避免列表批量生成与离线阻塞。
4. 查看单词详情/翻开闪卡时，若例句为空，可由前端调用一次 POST 补齐；同一词请求合并。
5. POST 再查本地与缓存；仍为空时，服务端按唯一键原子认领生成权，再调用已配置 LLM。
6. 提示词只传规范化单词、词性和释义，要求 2 条适合 CET 学习的原创英文句及中文翻译。
7. 明确禁止引用词典、教材、歌词、影视台词或网页原句；不检索网页例句，不携带用户私人材料。
8. 严格解析结构、长度、数量、去重及目标词/合理词形使用；校验失败不写成功缓存。
9. 总调用超时 30 秒，不自动重试；失败释放认领并允许用户手动重试，不缓存空结果为成功。
10. 多请求/多进程同词仅认领者调用 LLM；其他请求返回 409；前端稍后 GET，不自动再次生成。
11. 租约 60 秒；到期可原子接管，提交时核对 owner_token，旧请求不得覆盖新结果。
12. 服务重启后 ready 结果继续命中；崩溃或响应丢失场景不能保证外部 LLM 调用严格恰好一次。

## 四、接口契约

以下为路由相对路径，沿用应用现有 API 前缀。`{id}` **指规范化单词文本**，不指 UserWord UUID；
因此 `GET /words/{id}` 与现有 `GET /words/{word}` 为同一路由契约，不注册冲突的新详情路由。
静态 `/words/search` 必须排在动态详情之前；原有增删和复习接口语义保持兼容。

定义 `WordDetailOut`，成功响应字段全部存在：

| 字段 | JSON 类型 | 说明 |
|---|---|---|
| word | string | 规范化词键，同时作为 id |
| phonetic / phonetic_uk / phonetic_us | string | 旧通用音标 / 英式 / 美式；缺失均为 `""` |
| pos | string | 词性，缺失 `""` |
| translation / definition / levels | string[] | 现有释义、定义、级别；缺失 `[]` |
| in_wordbook | boolean | 当前用户是否已加入 |
| examples | Example[] | 本地或已缓存内容；缺失 `[]` |

- `GET /words/{id}`：无请求体，200 返回 `WordDetailOut`；不生成、不联网。
- 词库或当前用户生词本存在此词即可读；仅有缓存而词库/生词本均不存在不构成有效词条。
- 词库不存在但生词本有记录时，返回保存字段与空的其他词典字段，不丢失旧词。
- 未知单词返回 404，非法长度/空白词键返回 422；保持 FastAPI `{"detail":"中文说明"}` 错误格式。
- `POST /words/{id}/examples`：请求 JSON `{}`，不接受提示词、数量或 force 字段；未知字段返回 422。
- 200 固定响应：`{"word":"ability","examples":[...],"cached":false}`。
- `cached: boolean`：本次未调用 LLM、复用本地/缓存/快照时 true；本次生成并持久化成功时 false。
- POST 未知词 404、非法请求 422、同词生成中 409、未配置 LLM/不可用 503、超时 504、无效模型输出 502。
- 各失败响应仍用 `detail: string`；前端保留原单词数据与手动重试入口，不将错误当作例句。
- 搜索 `local[]`、lookup 的 `local`、today 的 `word` 统一使用 `WordDetailOut`；原外层结构不变。
- `GET /wordbook`、加入生词本响应及 today 的 `user_word` 扩展 `UserWordOut`，增加三个新字段。
- 现有 `UserWordOut` 字段全部保留；`examples=[]`、两音标 `""` 为兼容默认值，禁止输出 null。
- `POST /words/lookup` 本地未命中时沿用原 `local=null, web=[...]`，网页结果不写入例句。
- 发音在客户端执行：接口不返回 audio_url、语音名称或设备可用性，不新增服务端 TTS 接口。

成功例句结构示例（POST 返回 2 条，GET 中复用相同结构）：

```json
{"word":"ability","examples":[
  {"en":"Mina improved her ability to plan by organizing a small garden.","zh":"米娜通过规划一个小花园提高了自己的计划能力。","source":"llm"},
  {"en":"The puzzle gave us a chance to test our ability to work together.","zh":"这道谜题让我们有机会检验合作能力。","source":"llm"}
],"cached":false}
```

## 五、前端展示与发音降级

- 查词卡、生词本展开卡：显示“英 /…/”“美 /…/”及“英音”“美音”按钮，例句英文在前、中文在后。
- 闪卡正面显示单词、音标和发音按钮；背面显示释义与例句，正面不泄露中文例句翻译。
- 选择题答题前隐藏例句，提交后可展示；点击发音不得翻卡、提交复习或改变练习进度。
- 同步扩展 API 类型、两条 WordPractice 数据路径；POST 成功按词键更新卡片与生词本数据。
- POST 完成时核对当前词键与组件存活状态，避免切词后串例句；WordsTab 的 revision 刷新不得重复生成。
- 生成中显示局部状态；失败提示“例句暂不可用”，提供手动重试，保留释义与复习按钮可用。
- 仅用户点击时使用 `speechSynthesis` + `SpeechSynthesisUtterance(word)`，不自动朗读。
- 初始化 `getVoices()` 并监听 `voiceschanged`；组件卸载移除监听，避免首次空列表被永久判为不可用。
- 英音使用 `en-GB`，美音使用 `en-US`；只选择 `localService === true` 的本地语音以支持断网朗读。
- 精确口音无本地 voice 时，允许选其他本地英语 voice，并显示“使用本机英语语音，口音可能不同”。
- 没有本地英语 voice 或不支持 API 时禁用朗读，保留音标，提示安装系统英语语音包/更换浏览器。
- 不回退远程 voice，不因朗读调用网络；音标缺失不妨碍已安装本地 voice 朗读。
- 每次朗读前取消上一条；切词、切页、隐藏练习面板或卸载时取消，避免多个组件抢占朗读。
- 捕获同步异常、onerror 及 5 秒未开始的超时；取消队列并恢复按钮，提示“朗读失败，请重试”。
- 被切词主动取消不报错；按钮有明确英美口音无障碍标签，状态以可读文字告知。
- Web Speech 区分本地与远程语音，离线能力取决于设备安装情况，必须实机断网验证。
  依据：[MDN localService](https://developer.mozilla.org/en-US/docs/Web/API/SpeechSynthesisVoice/localService)、
  [MDN voiceschanged](https://developer.mozilla.org/en-US/docs/Web/API/SpeechSynthesis/voiceschanged_event)。

## 六、实施测试与验收

- [ ] 模型迁移：旧库升级/重复启动安全；新增字段默认正确；复习状态、计数、到期时间保持原值。
- [ ] 接口：上述端点字段类型一致，音标不为 null；详情词键兼容旧客户端，search 不被动态路由吞掉。
- [ ] 本地优先：有合规本地例句时断言 LLM 调用 0 次；无本地例句时成功生成恰好 2 条双语句。
- [ ] 缓存：连续 POST、刷新、切 tab、重启后再查、删除重加均返回相同例句，正常路径总调用 1 次。
- [ ] 并发：多个同词请求仅一次 LLM 调用，其余 409；租约过期可接管，旧 owner 无法覆盖。
- [ ] 异常：超时、无配置、无效 JSON、重复英文、少翻译均不写 ready，不影响原有复习。
- [ ] 离线：断外网保留 localhost，查词/生词本/闪卡仍展示本地或缓存例句；缓存命中 POST 仍为 200。
- [ ] 离线缺例句：GET 立即返回空数组；POST 不可用时显示局部提示，不循环重试，不阻塞翻卡复习。
- [ ] 实机发音：至少 Windows Edge、Chrome 与一台 Safari 或移动设备，记录版本/系统/voice/口音结果。
- [ ] 安装英美本地 voice 后断外网，分别点两按钮可听见对应朗读；网络面板无远程 TTS 请求。
- [ ] 无对应口音、无英语包、不支持 API、voice 延迟加载、onerror/启动超时均按约定降级。
- [ ] 前端验证：指定词练习与今日队列均显示字段；发音不翻卡；切词无串句、无残留声音；键盘可操作。
- [ ] 原创性抽查：检查生成提示词与代表样本，不含来源摘录、歌词/台词，中文翻译与词义正确。
- [ ] 后续实施交付需附后端测试、前端类型检查/构建与上述实机结果；本文阶段不执行功能测试。

## 七、风险与处理

- 原创要求：生成指令与去重无法数学证明原创；本地字段也必须确认原创来源及使用许可。
  无法确认的本地例句视为缺失；疑似照搬或错误例句应清除相关缓存并经人工审核后重新生成。
- TTS 兼容性：浏览器支持不代表已装英美语音，voice 的口音与质量依赖系统；不得宣称所有设备均可离线朗读。
- 模型质量与费用：仅缺失时按需生成，限制 2 条和超时，不自动刷新；LLM 不参与音标猜测。
- 缓存一致性：统一服务解析优先级，避免生词本快照遮蔽更新的本地字段；JSON 更新须显式赋值并提交。

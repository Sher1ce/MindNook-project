# 旧对话归档导入工具 · Beta 1.17

将旧问答导入指定学科的学习事件和知识点。脚本直接复用 `app.db.SessionLocal` 与 ORM，无需后端服务正在运行；首次使用须先启动应用一次，完成数据库初始化。正式运行需 Python 3.11+ 和 `backend/requirements.txt` 中的依赖。

## 准备 ChatGPT / DeepSeek 对话

1. 在 ChatGPT 打开要归档的对话，逐条复制用户问题与助手回答到文本编辑器；给每条消息加上 `## 用户` 或 `## 助手`。保留代码块与公式，保存为 UTF-8 的 `.md` 或 `.txt`。
2. DeepSeek 同样可逐条复制问题和最终回答，加上上述角色标记后保存。不要把思考过程、加载提示、按钮文字当作回答。若使用已有导出功能，选择 Markdown / 纯文本，再按下方格式检查角色边界。
3. 已有全量账户备份时，先从中选取目标对话，整理为下述消息数组或 Markdown。脚本不直接解压 ZIP，不解析 HTML，也不支持 ChatGPT 的 `mapping` 树、DeepSeek 的原生备份包装结构或对话分支。

复制前确保历史消息已加载完整；直接整页粘贴而没有角色标记无法可靠配对。也可由自己的导出程序输出标准 JSON 数组，不要用模型重写原始问答。

## 支持格式与配对规则

Markdown / TXT 示例：

```markdown
## 用户
什么是导数？
## 助手
导数描述函数在某一点的瞬时变化率。

> 提问：导数存在是否意味着连续？
> 回答：在某点可导必在该点连续，反之不成立。
```

也支持 `User:` / `Assistant:`、`问题：` / `回答：`、`问：` / `答：`、`Q:` / `A:`、`**User:**` / `**ChatGPT:**`、`You said:` / `ChatGPT said:`、`## DeepSeek` 等明确标记。英文大小写不敏感。角色标记必须单独占一行，或在冒号后写正文；单字母 Q/A 必须带冒号或 Markdown 装饰，避免把正文变量当作角色。

引用式导出中的正文每行可带一个 `>`；脚本去除这一层导出引用，保留内部嵌套引用。反引号或波浪线围栏内的角色字样、缩进代码不会切成新消息。正文中单独出现受支持的角色标记可能被当成边界，应放入代码围栏或改写该行标记。

JSON 示例（`.json`，也可放在 `.txt` 中）：

```json
[
  {"role": "user", "content": "什么是导数？"},
  {"role": "assistant", "content": "导数描述函数在某一点的瞬时变化率。"}
]
```

JSON 必须是消息数组，`role`、`content` 都必须为字符串；支持中英文角色别名。非法 JSON 或消息结构直接报错，不静默丢弃。`system` / `tool` 消息不导入，作为配对边界；空消息也作为边界。

连续用户消息合并为一个问题，紧随其后的连续助手消息合并为一个回答；中间以空行连接。开头没有问题的回答和结尾没有回答的问题不导入，计入 `ignored_messages`。文件标题和第一个角色标记前的文本忽略。

## 示例命令

在项目根目录运行（PowerShell）：

```powershell
# 预演：示例恰有 4 对问答，只解析，不调用 LLM、不连接或创建数据库
.venv\Scripts\python.exe scripts/import_legacy_chat.py --file docs/guides/examples/legacy-chat-sample.md --subject "Python 基础" --dry-run

# 正式导入前 4 对：创建学科、4 条 note 和 4 个知识点
.venv\Scripts\python.exe scripts/import_legacy_chat.py --file docs/guides/examples/legacy-chat-sample.md --subject "Python 基础" --limit 4

# 只存原始回答，不需要 API Key
.venv\Scripts\python.exe scripts/import_legacy_chat.py --file "D:\旧对话\聊天.txt" --subject "高等数学" --mode note

# 只提炼知识点；原先 note 已成功的问答仍可补充知识点
.venv\Scripts\python.exe scripts/import_legacy_chat.py --file "D:\旧对话\聊天.json" --subject "高等数学" --mode knowledge --limit 5
```

参数：`--file` 与 `--subject` 必填；`--mode note|knowledge|both` 默认 `both`；`--dry-run` 只预演；`--limit N` 为正整数，先取前 N 对完整问答，再去重，并非“导入 N 对新问答”。路径以当前工作目录为准，数据库相对路径由应用配置按项目根目录解析。

`knowledge` / `both` 使用已有 `.env` 中的 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`；会将每对问答发送到配置的模型服务，产生 API 用量。脚本复用现有 `summarize.generate_object` 的 JSON 校验与重试，每对问答只生成一个 `name/essence/pitfall`。没有 API Key 时用 `--mode note` 或 `--dry-run`。

数据库和用户沿用应用的 `DATABASE_URL`（默认 `data/study.db`）、`DEFAULT_USER_ID`（默认 `local`）。同名学科仅在当前用户下复用，不存在时创建。运行期间不要删除目标学科。

## 存储、去重与统计

- note：每对写入一条 `learning_events(kind=note)`，`detail.title` 为问题前 20 字，`text` 为完整回答，`source` 为 `legacy-import`，另存内容 SHA-256。
- knowledge：写入一个 `KnowledgePoint`，`summary` 对应 essence，`detail` 包含本质、易错点、来源与 hash；`understanding_status` 为 `未接触`。知识点模式不会额外生成 note。
- 内容 hash 基于完整问题和回答，统一换行、去除首尾空白，保留正文内部空白和代码缩进。文件名、路径不参与 hash；等价的 JSON/Markdown 可以去重。
- 去重范围为“当前用户 + 学科 + 导入类型 + 内容 hash”。note 使用唯一幂等键，知识点使用由该键生成的确定性 UUID 主键；并发重复写入也由数据库唯一约束阻止。跨学科可以导入相同问答；note 与 knowledge 分开去重，所以可补导模式。
- 每条目标记录单独提交。知识点失败计数并继续，成功的 note 保留；重跑时只重试尚未成功的类型。数据库写入的唯一键冲突会先回滚再检查是否已导入，不留下孤立知识点。删除某条导入记录后，再运行可重新导入该类型。

标准输出为 JSON 统计，进度与失败提示在标准错误输出：

| 字段 | 含义 |
| --- | --- |
| `parsed_pairs` | 文件内全部完整问答对数 |
| `selected_pairs` | 经 `--limit` 截取后的对数 |
| `unique_pairs` / `file_duplicates` | 选中范围内唯一问答数 / 重复数 |
| `ignored_messages` | 空消息、system/tool 及未能配对的消息数 |
| `note` / `knowledge` 下的 `planned` | 文件内去重后的候选数，尚未扣除库内重复 |
| `created` / `skipped` / `failed` | 实际新增 / 库内已有 / 失败数 |

预演时示例应输出 `parsed_pairs=selected_pairs=unique_pairs=4`，`file_duplicates=ignored_messages=0`，两种类型各 `planned=4`，`created=skipped=failed=0`。预演不检查库内重复，不预测模型输出。

正式运行完成后，每种选中类型满足 `planned = created + skipped + failed`。重复运行同一命令，原先成功导入的每种类型应 `created=0, skipped=4`。中途数据库故障会停止运行，显示已提交的部分统计；后续问答未处理，不满足上述等式，可直接重跑。退出码：成功或仅重复跳过为 0，参数错误为 2，解析、数据库或任一知识点失败为 1。

## 常见问题与验收

- **统计为 0 或提示未识别完整 Q/A**：检查角色标记和成对回答；无标记原文、HTML、ZIP、原生账户 JSON 需先整理。含 UTF-8 BOM 的文件可直接读取；GBK 文件请另存 UTF-8。
- **无法导入 JSON**：不要在整个文件外包 Markdown 代码围栏，`content` 不能是对象或数组。
- **模型失败或格式错误**：检查 Key、网络和模型服务；知识点名称须 1–20 字，本质与易错点各 1–50 字且非空。模型格式失败由现有服务重试，仍失败则跳过；长问答超过模型上下文时先拆分。失败提示仅显示序号和异常类型，不打印对话或远程错误正文。
- **找不到 app / sqlalchemy / openai**：使用项目虚拟环境，并安装 `backend/requirements.txt`。dry-run 仅需标准库，正式导入需要应用依赖。
- **数据库未初始化 / 缺少新列**：先启动当前版本应用，让原有初始化流程完成；本工具不运行迁移或创建业务表。SQLite 被锁定时关闭其他批量写入程序后重跑。
- **先 note 后 both 是否重复**：不会重复生成 note，只补充知识点；both 的知识点失败后再跑同一命令也如此。
- **怎么验证**：先对示例执行 dry-run，再正式 `--limit 4` 导入；在目标学科查看新增的学习事件与知识点，重复执行确认新增数为 0。可将环境变量 `DATABASE_URL` 指向已用应用初始化的独立 SQLite 验收库，避免示例进入日常档案。正式导入前可用现有备份流程备份数据库。

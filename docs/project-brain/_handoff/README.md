# Agent 交接桥（文件桥，同机）

两个 Agent（Lead ⇄ 新 Agent）在**同一台电脑**上，通过读写本目录的文件通信，不依赖端口/服务。

## 文件约定
| 文件 | 谁写 | 用途 |
|---|---|---|
| `request.md` | 新 Agent | 提问、请求确认、报告进度（覆盖写，末尾追加时间戳） |
| `response.md` | Lead | 回复与指令（覆盖写，末尾追加时间戳） |
| `heartbeat.json` | 双方 | `{"from":"...","at":"ISO时间","status":"waiting|replying|idle"}` 表示"我这边当前状态" |
| `decisions.md` | Lead + 产品负责人 | 已拍板的决定（追加式，不覆盖） |

## 规则
1. **写完即 touch**：每次改文件后更新 `heartbeat.json` 的 `at`，对方靠 mtime 判断是否有新内容
2. **一次只问一件事**：`request.md` 只放当前最需要回答的问题；历史问题写进 `decisions.md`
3. **不覆盖对方文件**：各写各的；要引用对方内容就复制到自己的文件里
4. **不在这里贴代码/大段日志**：只贴路径 + 结论；大文件放 `docs/audit/`
5. **禁止**：修改业务代码、数据库、依赖，除非 `response.md` 明确授权
6. 读文件顺序：`README.md` → `heartbeat.json` → 自己未读的 `response.md` → 项目文档

## 首次握手（一次性）
1. 新 Agent 写 `heartbeat.json` 为 `{"from":"gemini","status":"waiting","at":"<当前ISO时间>"}`
2. 在 `request.md` 写：`HANDSHAKE: 我是 <名字>，已读 docs 清单，等待 Lead 确认`
3. Lead 回复 `response.md`：`HANDSHAKE-ACK: ...` 并更新 heartbeat
4. 双方把 `heartbeat.json` 的 status 置为 `idle`，握手完成

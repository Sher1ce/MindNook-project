# 红岩 · Go 后端：数据库碎片资料归并提案

> 状态：**只读分析，未执行任何数据库写操作**（本轮只提案）。
> 数据快照：2026-11-13；连接 `file:data/study.db?mode=ro`，并设置 `PRAGMA query_only=ON`。
> 关联交付：`data/材料库/红岩Go/` 已补入 6 份讲义，其中 `lesson-05-computernetwork.md`（43,274 字，73 个标题、130 个代码块）作为本提案的归并基线。
> 范围：学科「红岩 · Go 后端」（`subjects.id = 0f42b423-9cc3-47ef-ad53-5f133c857093`）。

---

## 1. 结论摘要

| 指标 | 数值 |
| --- | --- |
| 该学科 documents | **27** |
| 该学科 chunks | **343** |
| 该学科正文字符 | 170,899 |
| 判定为碎片 | **14**（21 chunks / 8,530 字符） |
| 碎片建议动作 | 合并 13、保留 1、直接删除 0 |
| 归并后 documents | **10**（8 篇课程主线 + 1 篇图解补充 + 1 篇示例代码） |

核心判断：

1. 14 个碎片**全部属于 lesson-05（计算机网络）体系**，没有跨学科误挂。
2. 6 张图片（OSI/NAT/TCP 头部/三次握手/四次挥手/UDP）的文件名与 `lesson-05-computernetwork.md` 中的 6 个图片引用**逐一同名命中**，OCR 文本也与对应章节字段一致。
3. 5 个单文件代码（client/server/display/run/main）是同一份 TCP 聊天示例（`package simple` + `main.go` + cobra 子命令），对应讲义 §6 的 `./example/main.go`。
4. 《红岩·Lesson5 图解（OSI/NAT/TCP/UDP）》不是冗余碎片，而是一篇**带易错点的配图讲解**，建议升格为《lesson-05 计算机网络补充》，并吸收 6 张图的 OCR 文本。
5. 另有 6 个「非碎片」的 lesson-05 分节文档，其 3-gram 包含率均 ≥0.987，说明已被新完整讲义覆盖，建议在新讲义入库后一并收敛（见 §5，连带建议，需另行确认）。

---

## 2. 全量 documents 清单（27 份）

查询语句（只读）：

```sql
SELECT d.id, d.title, d.source_type, d.char_count,
       (SELECT count(*) FROM chunks c WHERE c.document_id = d.id) AS nchunk
FROM documents d
WHERE d.subject_id = '0f42b423-9cc3-47ef-ad53-5f133c857093'
ORDER BY d.created_at;
```

| # | document_id 前缀 | 标题 | 类型 | chunks | 字符 | 分类 |
| --- | --- | --- | --- | ---: | ---: | --- |
| 1 | `59ad99ec` | lesson-00-notice | text | 11 | 5,088 | 完整主线 |
| 2 | `698ae42e` | lesson-01-basics | text | 40 | 20,200 | 完整主线 |
| 3 | `e9543acc` | lesson-02-collections | text | 38 | 18,870 | 完整主线 |
| 4 | `360ac7d1` | lesson-03-goroutines | text | 23 | 10,952 | 完整主线 |
| 5 | `8884b9c9` | lesson-04-sync | text | 51 | 25,890 | 完整主线 |
| 6 | `0caeb12c` | lesson-06-webframe | text | 49 | 24,520 | 完整主线 |
| 7 | `8bd3cfd6` | lesson-07-database | text | 41 | 21,045 | 完整主线 |
| 8 | `e0da36d0` | lesson-05-1. 简介 | text | 2 | 1,125 | lesson-05 分节（微型，碎片） |
| 9 | `1d10a7ef` | lesson-05-2. 网络的分层 | text | 6 | 2,957 | lesson-05 分节（完整） |
| 10 | `28acf7d9` | lesson-05-3. 常见的传输层协议 | text | 7 | 3,895 | lesson-05 分节（完整） |
| 11 | `5f068fc7` | lesson-05-4. 常见的应用层协议（1_2） | text | 17 | 8,382 | lesson-05 分节（完整） |
| 12 | `b1a2e968` | lesson-05-4. 常见的应用层协议（2_2） | text | 4 | 2,458 | lesson-05 分节（完整） |
| 13 | `102e8ee5` | lesson-05-5. Go 标准库 `net` 包（1_2） | text | 19 | 9,739 | lesson-05 分节（完整） |
| 14 | `aac66cdf` | lesson-05-5. Go 标准库 `net` 包（2_2） | text | 16 | 8,373 | lesson-05 分节（完整） |
| 15 | `3db48dcd` | lesson-05-6. 课后作业 | text | 1 | 227 | lesson-05 分节（微型，碎片） |
| 16 | `3e837127` | OSI | image | 1 | 149 | 图片碎片 |
| 17 | `ad0fcfa3` | NAT | image | 1 | 260 | 图片碎片 |
| 18 | `9b33fd97` | TCP三次握手 | image | 1 | 161 | 图片碎片 |
| 19 | `21cc5606` | TCP四次挥手 | image | 1 | 117 | 图片碎片 |
| 20 | `9c80c554` | tcp | image | 1 | 119 | 图片碎片 |
| 21 | `e2d0a9ba` | udp | image | 1 | 110 | 图片碎片 |
| 22 | `284835c4` | client | text | 2 | 1,117 | 示例代码碎片 |
| 23 | `633b186d` | server | text | 2 | 1,191 | 示例代码碎片 |
| 24 | `85b788ac` | display | text | 3 | 1,384 | 示例代码碎片 |
| 25 | `f46204e8` | run | text | 1 | 826 | 示例代码碎片 |
| 26 | `d89db2ef` | main | text | 1 | 376 | 示例代码碎片 |
| 27 | `61e14dc9` | 红岩·Lesson5 图解（OSI/NAT/TCP/UDP） | text | 3 | 1,368 | 图解碎片（建议保留） |

> 说明：8 个 lesson-05 分节文档合计 72 chunks / 37,156 字符，正好覆盖新讲义的 6 个 H2 章节；其 3-gram 包含率见 §5。

---

## 3. 碎片判定标准与结果

判定取以下两条的**并集**（满足任一即计入）：

- **A. 片段过碎**：`chunks ≤ 2`；
- **B. 标题像网络概念**：标题为 NAT / OSI / TCP / 握手 / 挥手 / client / display 等孤立概念或文件名。

| 判定来源 | 文档 | 数量 |
| --- | --- | --- |
| A：chunks ≤ 2 | `e0da36d0`、`3db48dcd`、`3e837127`、`ad0fcfa3`、`9b33fd97`、`21cc5606`、`9c80c554`、`e2d0a9ba`、`284835c4`、`633b186d`、`f46204e8`、`d89db2ef` | 12 |
| B：标题像网络概念 | `85b788ac`（display，3 chunks）、`61e14dc9`（图解，3 chunks，标题含 OSI/NAT/TCP/UDP） | 2 |
| **并集** | 去重后 | **14** |

排除说明：`1d10a7ef`、`28acf7d9`、`5f068fc7`、`b1a2e968`、`102e8ee5`、`aac66cdf` 这 6 份标题是「lesson-05-N. 章节名」，属于**完整分节文档**（4–19 chunks），不计入碎片；但内容已被新完整讲义覆盖，见 §5。

---

## 4. 逐条归并提案（14 条）

动作约定：**合并** = 把正文并入目标文档后删除原文档记录；**保留** = 维持独立文档并升格；**删除** = 不保留内容、直接删。本轮动作分布为「合并 13、保留 1、删除 0」。

| # | document_id 前缀 | 标题 | chunks | 字符 | 归并目标 | 建议动作 | 依据 | 置信度 |
| --- | --- | --- | ---: | ---: | --- | --- | --- | ---: |
| 1 | `3e837127` | OSI | 1 | 149 | 补充 §2 OSI（对应讲义 §2.1） | 合并 | 文件名 `OSI.webp` 与讲义 `![](./OSI.webp)` 同名命中；OCR 的七层名称与职责和 §2.1 表格逐项对应 | 0.95 |
| 2 | `ad0fcfa3` | NAT | 1 | 260 | 补充 §1 NAT（对应讲义 §1.3） | 合并 | 文件名 `NAT.png` 命中 §1.3 图片引用；OCR 含 192.168.1.x/192.168.2.x、私网与公网 IP，与 §1.3 正文同构 | 0.95 |
| 3 | `9c80c554` | tcp | 1 | 119 | 补充 §3 TCP 报文结构（对应 §3.2.2） | 合并 | `tcp.webp` 命中 §3.2.2；OCR 字段（源/目的端口 16 位、序列号 32 位、窗口、校验和）与正文表格同构 | 0.95 |
| 4 | `9b33fd97` | TCP三次握手 | 1 | 161 | 补充 §4 三次握手（对应 §3.2.3） | 合并 | 文件名命中 §3.2.3；OCR 状态 CLOSE/LISTEN/SYN_SENT/SYN_RCVD/ESTABLISHED 与正文流程一致 | 0.96 |
| 5 | `21cc5606` | TCP四次挥手 | 1 | 117 | 补充 §5 四次挥手（对应 §3.2.4） | 合并 | 文件名命中 §3.2.4；OCR 状态 FIN_WAIT_1/FIN_WAIT_2/CLOSE_WAIT/LAST_ACK/TIME_WAIT/2MSL 与正文一致 | 0.96 |
| 6 | `e2d0a9ba` | udp | 1 | 110 | 补充 §6 UDP 报文结构（对应 §3.3.2） | 合并 | `udp.png` 命中 §3.3.2；OCR 的 12 字节伪头部 / 8 字节头部及字段名与正文一致 | 0.95 |
| 7 | `61e14dc9` | 红岩·Lesson5 图解（OSI/NAT/TCP/UDP） | 3 | 1,368 | 《lesson-05 计算机网络补充》基稿 | 保留 | 正文自述「配合 lesson-05 讲义的『网络的分层』『常见的传输层协议』两节阅读」；已覆盖 6 图要点且有易错点；与讲义 3-gram 包含率仅 0.286，属补充而非重复 | 0.90 |
| 8 | `284835c4` | client | 2 | 1,117 | 示例代码 §client.go | 合并 | `package simple`；`Client()` 使用 `net.Dial`+`bufio`；依赖 `newDisplay`，与 server/display 同包 | 0.92 |
| 9 | `633b186d` | server | 2 | 1,191 | 示例代码 §server.go | 合并 | `package simple`；`Server()` 使用 `net.Listen`/`Accept`；读协程与写循环与 client 对称 | 0.92 |
| 10 | `85b788ac` | display | 3 | 1,384 | 示例代码 §display.go | 合并 | `package simple`；被 client/server 的 `newDisplay` 调用，是终端提示符串行化工具，非网络概念 | 0.90 |
| 11 | `f46204e8` | run | 1 | 826 | 示例代码 §run.go | 合并 | 定义 cobra 子命令 `simple server/client`，与 `main.go` 的 `ChatCliRoot()` 配套 | 0.90 |
| 12 | `d89db2ef` | main | 1 | 376 | 示例代码 §main.go | 合并 | `package main`；import `example/simple`；对应讲义 §6「参考：[简单的TCP聊天](./example/main.go)」 | 0.88 |
| 13 | `e0da36d0` | lesson-05-1. 简介 | 2 | 1,125 | 完整讲义 §1 | 合并 | 与 `lesson-05-computernetwork.md` §1 的 3-gram 包含率 0.992，正文逐句一致 | 0.98 |
| 14 | `3db48dcd` | lesson-05-6. 课后作业 | 1 | 227 | 完整讲义 §6 | 合并 | 与完整讲义 §6 的 3-gram 包含率 0.966，两道作业题完全一致 | 0.95 |

### 4.1 图片组（6 个）→ 《lesson-05 计算机网络补充》

补充文档建议结构（按讲义章节顺序 NAT→OSI→TCP→握手→挥手→UDP，逐图补 OCR 要点）：

1. **NAT**：私网 A/B 经 NAT 路由器（私网 192.168.1.1 / 192.168.2.1，公网 203.0.113.10 / 203.0.113.20）访问公网服务器 198.51.100.100；强调「NAT 不只改 IP，还要靠端口区分会话」。
2. **OSI**：七层名称 + 每层职责；强调「端到端归传输层、相邻节点归数据链路层」。
3. **TCP 报文结构**：源/目的端口 16 位、序列号/确认号 32 位、首部长度 4 位、六个标志位、窗口 16 位、校验和 16 位；强调「SYN/FIN 各占一个序列号，固定首部最少 20 字节」。
4. **三次握手**：CLOSE→SYN_SENT / LISTEN→SYN_RCVD / ESTABLISHED；强调「第三次 ACK 后客户端可发数据，服务端此刻才进入 ESTABLISHED」。
5. **四次挥手**：FIN_WAIT_1/2、CLOSE_WAIT、LAST_ACK、TIME_WAIT、2MSL；强调「半关闭导致 ACK 与 FIN 不能合并」。
6. **UDP 报文结构**：12 字节 IP 伪头部 + 8 字节头部 + 数据；强调「伪头部只参与校验、不传输；长度字段含头部」。

图片文件本身建议保留在 `data/uploads/`（删除 document 记录前先确认附件不随删），补充文档中以文字图注引用文件名。

### 4.2 示例代码组（5 个）→ 《lesson-05 示例代码：TCP 聊天》

合并后按文件分节：`main.go`（程序入口/cobra 根命令）→ `run.go`（子命令注册）→ `server.go` → `client.go` → `display.go`（终端显示工具），每个代码块保留 `package` 与 import，文件头标注来源。该文档挂在 lesson-05 下，作为 §6 课后作业的配套代码；讲义正文没有这段代码（`func Client`/`func Server` 在 md 中出现 0 次），因此**不能直接删而不合并**。

### 4.3 图解（1 个）→ 升格保留

`61e14dc9` 与讲义的重叠率低（3-gram 包含率 0.286），但正好补上「图里到底画了什么、易错点在哪」，这是纯文字讲义没有的。建议：

- 改名为《lesson-05 计算机网络补充》；
- 吸收 §4.1 的 6 张图 OCR 要点（作为各节「图中信息」小节）；
- 保留其「易错点」写法，chunk 重切后预计 8–10 段。

### 4.4 微型分节（2 个）→ 完整讲义

`e0da36d0`、`3db48dcd` 分别只有 2 / 1 个 chunk，且与新完整讲义 §1、§6 的包含率 0.992 / 0.966，属于「拆讲义时切出来的边角」。新讲义入库后直接合并、删除原记录即可；其中 §6 的 `./example/main.go` 引用与 §4.2 的代码文档互相对应。

---

## 5. 连带建议：6 个「非碎片」分节文档也建议收敛

这 6 份不在碎片清单内（chunks 4–19，各自内容完整），但它们是同一篇 lesson-05 按 H2 切开的产物。以新完整讲义为参照，计算字符 3-gram 包含率（`|A∩B|/|A|`，含代码块）：

| document_id 前缀 | 标题 | chunks | 包含率 | 建议 |
| --- | --- | ---: | ---: | --- |
| `1d10a7ef` | lesson-05-2. 网络的分层 | 6 | 0.994 | 新讲义入库校验后归档/删除 |
| `28acf7d9` | lesson-05-3. 常见的传输层协议 | 7 | 0.995 | 同上 |
| `5f068fc7` | lesson-05-4. 常见的应用层协议（1_2） | 17 | 0.990 | 同上 |
| `b1a2e968` | lesson-05-4. 常见的应用层协议（2_2） | 4 | 0.987 | 同上 |
| `102e8ee5` | lesson-05-5. Go 标准库 `net` 包（1_2） | 19 | 0.991 | 同上 |
| `aac66cdf` | lesson-05-5. Go 标准库 `net` 包（2_2） | 16 | 0.990 | 同上 |

加上 §4 的 2 个微型分节，8 份分节文档合计 72 chunks / 37,156 字符，包含率全部 ≥0.966，**新完整讲义可无损替代**。建议顺序：先入库新讲义并校验 → 再归档 8 份分节 → 最后处理 14 个碎片，避免中间态缺内容。

---

## 6. 归并后的目标结构

| # | 目标文档 | 来源 | 说明 |
| --- | --- | --- | --- |
| 1 | lesson-00-notice | 现有 | 保持 |
| 2 | lesson-01-basics | 现有 | 保持 |
| 3 | lesson-02-collections | 现有 | 保持 |
| 4 | lesson-03-goroutines | 现有 | 保持 |
| 5 | lesson-04-sync | 现有 | 保持 |
| 6 | **lesson-05-computernetwork** | 材料库新增 md（43,274 字） | 待入库；替代 8 份分节 |
| 7 | lesson-06-webframe | 现有 | 保持 |
| 8 | lesson-07-database | 现有 | 保持 |
| 9 | **lesson-05 计算机网络补充** | `61e14dc9` + 6 张图 OCR | 图解升格 |
| 10 | **lesson-05 示例代码：TCP 聊天** | `284835c4`/`633b186d`/`85b788ac`/`f46204e8`/`d89db2ef` | 5 份代码合并 |

27 份 → 10 份；碎片 14 份全部消化，无内容丢失（讲义覆盖的删除，讲义没有的合并保留）。

---

## 7. 执行顺序与风险（供落地时参考，本轮不执行）

1. 先备份 `data/study.db`（含 `-wal`/`-shm`），确认 `data/uploads/` 中 6 张图片可访问。
2. 入库 `lesson-05-computernetwork.md`，重切 chunk，核对 6 个章节标题与 130 个代码块完整。
3. 由 `61e14dc9` 生成《lesson-05 计算机网络补充》，追加 6 图 OCR 要点；核对图片文件名与 md 引用一致。
4. 合并 5 份代码为《lesson-05 示例代码：TCP 聊天》，逐文件保留代码块与 import。
5. 删除 §4 的 14 条碎片记录、归档 §5 的 8 份分节记录；删除前确认附件不随文档删除。
6. 重建 `chunks`/`chunk_fts`/embedding，跑一次检索抽样（NAT、三次握手、net.Dial 各 3 条）。

风险与回滚：

- **附件连带删除**：6 张图的 `file_path` 在 `data/uploads/`，若删除 document 会级联删文件，先复制到材料库或改挂到补充文档。
- **chunk 重切**：新文档会重建 chunk 与 FTS，历史引用（knowledge_evidence、teaching session）若指向旧 chunk 需先查引用。
- **快照时效**：本提案基于 2026-11-13 的只读快照；若 DB 在此期间被写入，需重跑 §2 查询核对数量。
- **回滚**：保留 DB 备份 + 原 27 份文档 ID 清单（§2），可逐条恢复。

---

## 8. 建议保留的完整资料清单

**最终保留（10 篇）**

1. `59ad99ec` lesson-00-notice
2. `698ae42e` lesson-01-basics
3. `e9543acc` lesson-02-collections
4. `360ac7d1` lesson-03-goroutines
5. `8884b9c9` lesson-04-sync
6. **lesson-05-computernetwork**（材料库新增完整讲义，待入库）
7. `0caeb12c` lesson-06-webframe
8. `8bd3cfd6` lesson-07-database
9. **lesson-05 计算机网络补充**（由 `61e14dc9` 升格，吸收 6 张图 OCR）
10. **lesson-05 示例代码：TCP 聊天**（合并 `284835c4`、`633b186d`、`85b788ac`、`f46204e8`、`d89db2ef`）

**过渡期保留（不属最终清单，待第 6 项入库校验后再归档）**

- `1d10a7ef` lesson-05-2. 网络的分层
- `28acf7d9` lesson-05-3. 常见的传输层协议
- `5f068fc7` lesson-05-4. 常见的应用层协议（1_2）
- `b1a2e968` lesson-05-4. 常见的应用层协议（2_2）
- `102e8ee5` lesson-05-5. Go 标准库 `net` 包（1_2）
- `aac66cdf` lesson-05-5. Go 标准库 `net` 包（2_2）
- `e0da36d0` lesson-05-1. 简介
- `3db48dcd` lesson-05-6. 课后作业

> 注：以上「过渡期保留」8 份均已确认被新完整讲义覆盖（包含率 ≥0.966），归档不丢内容；14 个碎片中的 2 个微型分节即在此列，另 12 个碎片（6 图 + 5 代码 + 1 图解）按 §4 合并/保留。

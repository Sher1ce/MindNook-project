# 用户数据导出 / 导入（后端）

本批实现 RELEASE-CRITERIA §D2 的后端能力：把开发目录中的真实学习数据打成
一个自包含 ZIP，装好正式版后导入；同一套接口也用于日常备份、换机恢复。
只改 `backend/`、`tests/`、`docs/`，不涉及前端，不重启 8000。

实现按域拆分（均低于门禁 600 行上限）：`services/data_common.py` 共享基座、
`data_guard.py` 包校验、`data_export.py` 导出、`data_import.py` 导入/恢复；
`services/data_portability.py` 只做稳定门面，router、测试和 monkeypatch 入口
保持原路径不变。旧测试通过门面读取 `MAX_*` 与 `_run_migrations`，拆分后仍
在调用时取门面当前值，避免容量上限/注入点被固化在导入时。

## 接口

所有接口挂在 `/api/data`，用户身份始终取服务端 `default_user_id`；客户端不能
指定用户。接口返回本地数据目录下的文件路径，仅适合本机桌面应用，不应暴露到公网。

| 方法与路径 | 参数 | 行为 |
|---|---|---|
| `GET /api/data/export/info` | 无 | 返回 `db_size`、`uploads_size`、`document_count`、`subject_count`、`app_version`、`schema_version`、`can_export`、`busy`、`backup_dir`、`upload_file_count`、`chunk_count` |
| `POST /api/data/export` | 无 | 生成一致性 ZIP，保存到 `data/backups/export-<时间>.zip`，以 `application/zip` 下载 |
| `POST /api/data/import` | multipart `file`；`confirm=true` 才执行 | 上传并校验数据包；`confirm=false` 只做完整预检（dry-run） |
| `GET /api/data/backups` | 无 | 列出 `data/backups/` 下的导出包与导入前备份 |
| `POST /api/data/backups/{name}/restore` | `?confirm=true` | 按备份名恢复；`confirm=false` 只预检 |

`export/info` 的计数按 `default_user_id` 过滤；ZIP 内 `study.db` 仍是全量数据库
快照（本地单用户场景下二者等价；若库中有其他用户的行，包会完整备份，但接口
统计与展示不混入其他用户数据）。

常见状态码：参数/包内容错误 400，需要 `confirm` 的请求未确认时仍返回 200
dry-run；包大小或解压总量超限 413；导入/导出正在进行 409；备份不存在 404；
导入失败且已回滚 500（错误正文包含备份目录名）。

### 确认语义

- `confirm=false`（缺省）：解析 manifest、检查版本、路径、文件清单、大小、
  `config.json` 敏感字段，并返回 `{dry_run:true, valid:true, counts, ...}`，
  不创建备份、不写数据库、不替换 uploads。
- `confirm=true`：完整执行导入；导入前先备份当前数据。
- 恢复接口的 `confirm` 同时接受 query 参数；导入接口优先读 multipart form 的
  `confirm`，也兼容 `?confirm=true`。

## ZIP 结构

```
manifest.json
study.db          # sqlite3 backup API 生成的一致性快照
uploads/...       # 原始资料（保留子目录；空目录也写入目录条目）
config.json       # 非敏感配置白名单
```

`manifest.json` 示例：

```json
{
  "manifest_version": 1,
  "app_version": "Beta 1.21",
  "schema_version": 1,
  "exported_at": "2026-11-13T19:23:40+08:00",
  "counts": {
    "subjects": 7, "documents": 39, "chunks": 907,
    "uploads_files": 59, "uploads_bytes": 5798708, "database_bytes": 12521472
  },
  "database": {"path": "study.db", "size": 12521472, "sha256": "..."},
  "file_count": 61,
  "database_file_count": 1,
  "uploads_file_count": 59,
  "total_bytes": 18320180,
  "entries": [
    {"path": "study.db", "size": 12521472, "sha256": "..."},
    {"path": "config.json", "size": 430, "sha256": "..."},
    {"path": "uploads/xxx.pdf", "size": 1024, "sha256": "..."}
  ]
}
```

`config.json` 只从白名单读取：`theme`（后端无持久化字段，暂为 `null`，主题实际
保存在前端 localStorage）、`profile`（目标/水平/偏好/每日分钟）、
`review_daily_quota`、`quote_preferences`。**API Key、token、secret、环境变量、
`.env` 永远不进入导出包**；导出前会递归检查字段名，命中敏感正则直接失败。
导入时也会检查 `config.json`/`manifest.json`，防止把敏感字段带进备份体系。
数据库里的业务正文属于用户数据，按原样备份，不做内容级密钥扫描。

## 导出流程

1. 从运行中的 SQLAlchemy engine 解析 SQLite 文件路径；要求是本地文件库。
2. 加导出/导入互斥锁（拿不到锁返回 409）。
3. 用 `sqlite3` backup API 把 `study.db` 快照到临时目录（含 WAL 中已提交数据），
   并对快照执行 `PRAGMA integrity_check`。
4. 扫描 `uploads/`，记录每个文件的大小与 SHA-256；只读不移动。
5. 从快照读取非敏感配置，写入 `config.json`。
6. 写 ZIP：manifest → config → study.db → uploads 目录/文件；语言无关顺序，
   但 manifest 先写便于人工检查。
7. 回读 ZIP 做 CRC/文件数校验，检查压缩包大小不超过 2GB，原子改名为
   `data/backups/export-<YYYYmmdd-HHMMSS>.zip`。
8. 由 `FileResponse` 返回下载；导出包同时保留在本地备份目录，可直接在
   `GET /api/data/backups` 看到并用 restore 恢复。

导出失败会删除临时 ZIP 和临时目录，不留下半成品；已有导出包不受影响。

## 导入流程

```
上传 → 大小限制 → ZIP 结构/路径/manifest 校验 → 版本兼容
     → [confirm=false 到此返回 dry-run]
     → 逐条校验解压到临时目录（重算 SHA-256）、校验 DB/config
     → 备份当前 DB + uploads 到 data/backups/import-<时间>/
     → sqlite backup 恢复 study.db → 替换 uploads
     → db.init_db() 自动迁移 → 完整性/核心表校验 → 计数比对
     → 成功；任一步失败 → 从导入前备份回滚
```

要点：

- **版本**：`manifest_version` 必须为 1；`schema_version` 大于当前 1 直接拒绝；
  `app_version` 可解析时，高于当前 `Beta 1.21` 也拒绝。低版本（如 Beta 1.0）
  允许导入，随后统一跑 `db.init_db()` 做幂等迁移，所以旧库缺列会被补上。
- **文件校验**：manifest 的 `entries` 必须与实际文件集合完全一致；逐条比较
  `file_size`，解压时重算 SHA-256，任何不一致拒绝。
- **恢复方式**：数据库不用 `os.replace` 覆盖文件，而是用 `sqlite3` backup API
  写回同一路径，避免 Windows 上文件句柄占用导致服务无法继续运行；写入后
  `wal_checkpoint(TRUNCATE)` 并做完整性检查。恢复前 `db.engine.dispose()`，
  迁移后再由 ORM 建新连接。
- **uploads**：先完整解压校验，再整体替换。成功后旧数据保留在
  `data/backups/import-<时间>/uploads/`；失败时把该目录复制回原位。
- **导入前备份**：目录固定为 `data/backups/import-<时间>/`，包含 `study.db`、
  `uploads/`、`meta.json` 和成功后的 `source.zip`。meta 记录时间、来源、
  app/schema 版本、计数与大小，供列表和回滚使用。
- **迁移**：迁移函数是 `db.init_db()` 的薄包装，便于测试注入失败以验证回滚。
- **计数**：导入后用 `default_user_id` 重新统计 documents/subjects/chunks，
  与 manifest 的 counts 比对；不一致只标记 `counts_match=false`（例如包来自
  不同用户配置），不因统计差异回滚，完整性以 SQLite 校验和核心表为准。

## 备份与恢复

`GET /api/data/backups` 返回：

```json
{
  "backups": [
    {
      "name": "export-20261113-192340.zip",
      "kind": "export",
      "restorable": true,
      "created_at": "...", "app_version": "Beta 1.21",
      "schema_version": 1, "size": 11048890,
      "database_size": 12521472, "file_count": 61,
      "counts": {"documents": 39, "subjects": 7, "chunks": 907}
    }
  ],
  "count": 1,
  "backup_dir": "D:/Projects/study-agent/data/backups"
}
```

- `kind=export`：本应用导出的 ZIP，可 `restore`。
- `kind=import-backup`：每次导入/恢复前自动生成的目录，可 `restore`。
- `kind=legacy`：`scripts/backup_restore.py` 生成的旧格式（`db/study.db`），
  仍可用命令行恢复，但本接口标记 `restorable=false`，避免误判。

恢复走与导入相同的备份/回滚路径：恢复目录时从备份复制 uploads（不移动），
恢复 ZIP 时复用导入校验。`POST .../restore` 的 `confirm=true` 才会执行。

## 安全边界

- **密钥排除**：配置字段白名单 + 敏感字段名正则递归检查；导出包不含 `.env`、
  settings、token。测试会设置假 API Key，断言 zip 所有条目及整个压缩包字节中
  都不出现该值。
- **路径穿越**：手工解析 ZIP，拒绝绝对路径、`../`、反斜杠、控制字符、
  Windows 盘符、NTFS 备用数据流（冒号）、结尾点/空格、符号链接、未知顶层
  条目和重复条目；不使用 `extractall`，逐条写出并校验。
- **大小限制**：ZIP 文件上限 `MAX_ZIP_BYTES = 2GB`，解压总量上限
  `MAX_UNCOMPRESSED_BYTES = 4GB`，条目数上限 50000，`manifest.json` 8MB、
  `config.json` 1MB；超限 413。导出包超过 2GB 也拒绝，保证“导出的包能再导回来”。
- **并发**：导出、导入、恢复共用一个进程内非阻塞锁；导入期间第二次导入或
  导出返回 409，`export/info` 返回 `can_export=false, busy=true`。锁只覆盖本
  模块接口；导入替换数据库期间建议前端不要同时触发长任务/上传，避免业务
  写入与迁移交错。桌面本地单用户场景下由界面引导即可。
- **用户隔离**：info 计数与导入后的计数按 `default_user_id`；备份/恢复操作
  属于本机数据管理，不做跨用户合并或改写。

## 回滚与失败语义

- 版本/路径/大小/清单/SHA-256 校验失败发生在写入前：不创建备份，数据不变。
- 已开始覆盖后失败（恢复数据库、替换 uploads、迁移、完整性校验任一步）：
  1. dispose engine；
  2. 用 `import-<时间>/study.db` 写回数据库；
  3. 删除现场 uploads，用 `import-<时间>/uploads/` 复制回原位；
  4. 再次 dispose engine；
  5. 返回 500，正文包含 `已回滚到导入前状态` 与导入前备份目录名。
  若回滚本身失败，返回 `导入失败且回滚不完整` 并列出每个错误，备份目录保留，
  供人工用 `scripts/backup_restore.py` 或再次 restore 处理。
- 备份目录不自动清理；用户可手动删除 `data/backups/` 下不需要的包。删除前
  请确认至少保留一份可恢复备份。

## 与现有工具的关系

`scripts/backup_restore.py` 已提供 sqlite backup 快照、SHA-256 校验、导入前备份
和 CLI 恢复；本模块复用其核心思路（backup API、逐条校验、恢复前备份），但
ZIP 布局按 §D2 定为根级 `study.db` / `config.json`，并增加 HTTP 接口、
`confirm` dry-run、进程内锁和自动迁移。旧 CLI 包继续由原脚本恢复，彼此不破坏。

## 已知限制 / 后续

- 未实现导出包密码加密（§D2 的“可选”项）；如需可在 ZIP 层增加 AES，不改本接口。
- 主题保存在前端 localStorage，后端导出只能保留 `theme: null` 占位；换机后
  主题需在前端重新选择（或后续把主题写入后端设置表）。
- 进程内锁不能约束其他进程或后台任务对数据库的写入；正式版单进程桌面应用
  下足够，多进程部署需要换成数据库级维护锁。
- 备份列表含绝对路径，适合本地桌面 UI；若未来开放远程访问，需要隐藏路径。
- 未支持旧 CLI 包的 HTTP 恢复（见上）。

## 验收记录（本批）

- `tests/test_data_export_import.py`：17 passed，覆盖结构、manifest、密钥扫描、
  用户隔离、导入一致性、dry-run、版本过高/过低迁移、路径穿越、大小/解压炸弹、
  敏感 config、并发锁、失败回滚、备份列表与按名恢复、跨用户行保留。
- 真实闭环（临时端口 8013 + 现网 `data/study.db` 只读快照 + 59 个 uploads）：
  info 计数 7 学科 / 39 文档 / 907 chunks；导出约 11.05MB（11,047,353 字节；现网库持续写入时每次导出略有差异）；新增临时学科
  后导入成功（counts_match=true，迁移执行）；自动备份包含 study.db、uploads、
  source.zip、meta.json；再按导出包恢复成功；故意把 schema_version 改成 99
  的包被 400 拒绝且数据不变。现网 8000 未重启、未写入。
- 全量 pytest（`-n auto`，与 `scripts/quality_gate.py` 一致）：**2471 passed**，
  0 failed，0 skipped（含本批 17 个新测试；基线为 2433 passed / 2 skipped，之后
  其他批次新增了测试）。行数门禁：拆分后四个实现模块均低于 600 行。

# AI-learner Beta 1.21 开发日志（分类树 + 资料治理）

> 上一版：[AI-learner Beta 1.20.1 开发日志](AI-learner-Beta1.20.1-开发日志.md)

## 0. 版本信息

| 项 | 内容 |
|---|---|
| 版本 | **Beta 1.21** |
| 日期 | 2026-11-12 |
| 主题 | **自定义分类树（任意层级）+ 导入后自动整理（资料治理）** |

## 1. 自定义分类树

### 1.1 数据模型
- 新表 `categories`：邻接表（`parent_id`），任意层级；保留 `subjects.category_id` 关联
- 课程挂学科、资料/知识点/章节随学科继承；**旧结构永久只读**（可回滚）
- 迁移表 `category_migrations`：每次 apply 记录，支持回滚

### 1.2 后端能力
- CRUD：新建/重命名/排序/移动/删除（有子项或有学科时拒绝，可 force 上移）
- 校验：防环（不能移到子孙）、深度上限（默认 12）、同级重名、跨用户隔离
- 树查询：`GET /api/categories/tree?include_counts=true` 返回学科/资料/课程计数
- 迁移：`preview`（只读推断）/`apply`（幂等）/`rollback`（快照恢复）

### 1.3 真实迁移结果（已应用）
- 14 个分类节点：数学（高数/线代/概率论）、计算机（蓝山/红岩/结构化/网络/数据结构）、英语（四级）、软件工程（导论）
- 7 个学科全部挂载；**数据零丢失**：49 资料 / 813 片段 / 294 知识点 / 15 章节 / 8 课程
- 迁移前快照：`data/backups/backup-20261112-201429.zip`

### 1.4 前端
- 资料库左侧分类树（240px，可折叠；<1280 抽屉；移动端底部抽屉）
- 点击节点筛选主区学科/课程卡片，与学科筛选互斥
- 节点「⋯」：新建子分类、重命名、移动（禁选自己/子孙）、删除（提示先移空）
- 未分类学科区：可归类/移出
- 验收：73 项真实联调断言全过；五皮肤 1440/390 无溢出；console 0 错误

## 2. 资料治理：导入后自动整理

### 2.1 流程
```
导入完成（ready）
  → 自动创建 curation job（后台队列，带租约/恢复）
  → 规则识别：标题规范化 / OCR 错字（如 TOP→TCP）/ 重复检测 / 放错分类
  → LLM 辅助：知识点归属建议（限 token、失败降级规则）
  → 风险分级：低风险自动应用；高风险进待确认队列
  → 报告：自动 N 条 / 待确认 M 条 / 跳过 K 条
```

### 2.2 数据与安全
- `curation_jobs` / `curation_items` / `document_versions`
- 原文与来源永久保留；每条改动可追溯（doc/页/片段）
- 整理前可恢复快照（软删除 + 版本表，解决旧逻辑删 chunk 导致无法回滚的问题）
- 重复资料**仅关联标记**，不实际合并；不确定项标「待核」
- 回滚：`POST /api/curation/jobs/{id}/rollback`

### 2.3 接口
- `GET /api/curation/jobs`、`GET /api/curation/items?status=pending`
- `POST /api/curation/items/{id}/accept`、`/reject`
- `POST /api/curation/scan/{document_id}`（手动重扫）
- `POST /api/curation/jobs/{id}/rollback`

## 3. 验收

| 项 | 结果 |
|---|---|
| 全量 pytest | 见发布提交（目标 ≥2335 passed） |
| quality_gate | 目标 PASS |
| 分类树真实迁移 | 14 节点 / 7 学科 / 数据零丢失 |
| 分类树前端 | 73 项联调断言通过 |
| 资料治理 E2E | 导入→job→items→accept→rollback（子代理验证） |

## 4. 已知问题

1. ESLint 未配置（前端 lint 仅 tsc）
2. 行长技术债：`daily_plan` 750 / `mistake_states` 848 等已登记豁免
3. 5 条复习记录无知识点映射（计划为空）
4. 资料治理的 LLM 归属建议有 token/超时上限，扫描大批量文档需分批
5. 手机真机未验证

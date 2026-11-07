# T25 —— 内置公共知识包 + 写作历史列表扩展（Codex 执行）

前置：只改 `backend/`、`tests/`、`scripts/`，**禁止 git commit**。内容必须原创（不得抄录教材/真题原文）。

## 一、公共知识包（新功能）

解决冷启动：用户资料少时，也能一键装入高质量公共学习材料，并且**只有用户主动安装才占用资料库**。

### 1. 数据格式

目录 `backend/data/packs/`，每个包一个 JSON：

```json
{"id":"cet4-writing","name":"四六级写作素材包","description":"高频话题、万能句式与原创范文",
 "subject_hint":"英语四级","tags":["公共知识包","写作"],
 "documents":[{"title":"写作高频话题与句式","content":"Markdown 正文…"},
              {"title":"原创范文 10 篇","content":"…"}]}
```
首批四个包（每个 2–4 篇文档、正文合计 ≥ 3000 字，**全部原创**）：
1. `cet4-writing`（英语四级）：写作高频话题、万能句式、原创范文
2. `cet4-translation`（英语四级）：翻译高频话题、文化/科技/社会类中英对照表达
3. `gaoshu-formula`（高等数学）：公式速记表、求导/积分常用公式、极限常用等价无穷小
4. `se-intro`（软件工程导论）：核心概念速记、UML 图要点、需求分析清单

### 2. 服务 `services/packs.py`

- `list_packs() -> [{id,name,description,subject_hint,doc_count,installed:bool}]`
- `get_pack(pack_id) -> pack`（不存在 404）
- `install_pack(db, user_id, pack_id, subject_id=None) -> {"created": n, "skipped": n, "documents": [...]}`
  - 目标学科：`subject_id` 优先；否则按 `subject_hint` 找同名学科；再否则归入未分类
  - 以 `title + source_type=="pack"` 幂等去重（重复安装不重复入库）
  - 每篇文档走现有文本入库逻辑（分块 + FTS + 向量），`source_type="pack"`，`tags` 合并包标签
- 包 JSON 缺失/损坏时跳过该包并记录告警，不影响其他包

### 3. 接口（`router_packs.py`，`main.py` 注册）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/packs` | 列表（含 installed） |
| GET | `/api/packs/{id}` | 详情（含文档标题与字数，不返回全文） |
| POST | `/api/packs/{id}/install` | body `{"subject_id": "可选"}` → 安装结果 |
| GET | `/api/packs/{id}/preview` | 返回首篇文档前 800 字，供前端预览 |

### 4. 写作历史列表扩展（小需求）

`GET /api/writing/submissions` 列表项增加 `task_id`、`task_prompt`（前 60 字）、`score` 已有；支持 `?task_id=` 过滤（前端做同题目多次重写对比用）。

## 二、测试（新增 `tests/test_packs.py`）

1. `/api/packs` 返回 4 个包、`installed=false`
2. 安装第一个包：文档入库数量正确、`source_type="pack"`、进入指定学科
3. 重复安装：`skipped` = 文档数、资料总数不变
4. 损坏 JSON：跳过并保留其他包
5. `/preview` 截断 800 字
6. 写作列表：`task_id`/`task_prompt` 存在，`?task_id=` 过滤生效
7. 现有 539 项测试保持全绿

## 三、验收

```bat
cd D:\Projects\study-agent\backend
..\.venv\Scripts\python -m pytest -q
```
汇报：包内容概况（字数/篇数）、接口、幂等实现、测试结果。

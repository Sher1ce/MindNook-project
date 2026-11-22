# AI-learner 检查点：Q1–Q2 与 S1「智慧库」全量收口（2026-11-22）

## 1. 里程碑提交链（`master`）

- `df06f75`：`v1.0` 桌面端双版本与 Q1–Q8 全站改造基线；
- `9ad7044`：完成后续清单 `Q1–Q2`（左侧栏折叠主分类强化去 click 绿框 + 首页引导项下移至输入框正上方）并归档 Neon×Sol×Astra《S1 智慧库核心算法与后端工程规格书》；
- `82e30c8`：交付 **S1-A** 全栈闭环（数据底座、纯算法引擎、首页微检验与限域检索、一体化「智慧库」前端），通过 Codex (`gpt-6.2-sol`) 对抗性审查并清零全部 6 P0 + 9 P1；
- `02d4f44`：交付 **S1-B**（跨章节 `shared_weakness` 方向对照与 1-hop 有界记忆链、`version` CAS 5 态诊断机与断点恢复、教法后测排序、可撤销完全连接聚类、Antigravity 关联记忆链与 5 步诊断轨），完成 Leader 逐行对抗审计与 5 项缺陷清零。

## 2. 核心设计、代码与测试快速索引

- **规划与规格**：
  - 路线规划：`docs/V1-FOLLOWUP-PLAN.md`
  - 核心算法与表契约：`docs/design/s1-wisdom-hub-algorithm.md`
  - 模块地图与当前状态：`docs/ARCHITECTURE.md`（164/164）、`docs/STATUS.md`
- **后端核心模块**：
  - 模型与迁移：`backend/app/wisdom_models.py`、`backend/app/wisdom_schemas.py`、`backend/app/db.py`、`backend/app/memory_models.py`
  - 算法纯函数层：`backend/app/services/wisdom_scoring.py`、`wisdom_subskills_logic.py`、`wisdom_grader.py`、`wisdom_policy.py`、`wisdom_graph_algo.py`
  - 服务与路由集成：`backend/app/router_wisdom.py`、`document_profiles.py`、`wisdom_spine.py`、`wisdom_observations.py`、`wisdom_micro_checks.py`、`wisdom_router.py`、`wisdom_links.py`、`wisdom_diagnosis.py`、`wisdom_clustering.py`
- **前端核心模块**：
  - 智慧库视图：`frontend/src/pages/MemoriesPage.tsx`、`frontend/src/components/wisdom/{WisdomSpinePanel,WisdomNodeDetail,WisdomMemoryChain,AllMemoriesPanel,wisdomLabels}.tsx`
  - 首页对话与微检验：`frontend/src/components/chat/{AgentWorkspace,AgentComposer,MicroCheckCard,DiagnosisProgressRail,ScopeDocumentPicker,useAgentChat}.tsx`
  - 资料用途备注：`frontend/src/components/library/DocumentProfileEditor.tsx`
- **测试文件（最近实测 11 组 `244 passed`）**：
  - `tests/test_s1_foundation.py`、`tests/test_s1_algorithms.py`、`tests/test_s1_end_to_end.py`
  - `tests/test_s1b_foundation.py`、`tests/test_s1b_algorithms.py`、`tests/test_s1b_integration.py`

## 3. 桌面端分发目录与纯净约束

- **纯净正式版**：`D:\Projects\study-agent\dist\AI-learner-正式版` —— **严禁包含** `data/`、`.env`、`logs/`（仅 `_internal`、`AI-learner.exe`、`portable.flag`）；
- **本地测试版**：`D:\Projects\study-agent\dist\AI-learner-本地测试版` —— 已同步至 `02d4f44` 构建并完整保留用户原有 `data/`、`logs/`、`.env`；`--smoke-test` 退出码 `0`。
- **仓库清洁说明**：工作区根目录的两个未跟踪 `.zip` 压缩包为历史备份资产，**禁止加入 Git 暂存**。

## 4. 下次开工快速恢复指引

1. **阶段一 · 真机实测打磨（建议最先进行）**：启动 `dist\AI-learner-本地测试版\AI-learner.exe`，依次实测：① 资料库「一键智能整理」+ 预览抽屉「半期习题」用途备注；② 智慧库「同步脉络 → 更新记忆链 → 节点间记忆链跳转 → 当场微检验」；③ 首页问「高数半期复习」限域引用 + 表达一知半解触发 5 步诊断轨 + 提示/跳过/刷新断点续答。
2. **阶段二 · 全仓门禁与技术债清理**：安排独占窗口运行完整 `.venv\Scripts\python.exe scripts\quality_gate.py`（不带 `--fast`），排查并收口遗留历史 R7 用例及全仓状态。
3. **阶段三 · M2 桌面安装与数据备份升级**：依据 `docs/V1-FOLLOWUP-PLAN.md` 落地应用内一键 `data/` 备份恢复、首次启动配置向导及标准安装包。

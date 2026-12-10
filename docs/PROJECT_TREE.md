# MindNook 项目结构树与模块分类索引

> 目标：面向研发协作与 **华为 ICT 大赛** 技术评审，按「分层架构 + 业务域」对仓库文件进行树状归类。  
> 红线约束：`backend/` 与 `frontend/src/` 所有源码文件严格遵守单文件 `<= 600` 行，跨模块依赖受 [ARCHITECTURE.md](ARCHITECTURE.md) 与 [check_architecture.py](../scripts/check_architecture.py) 自动守护。

---

## 一、顶层目录总览

```text
study-agent/
├── backend/                 # FastAPI + SQLite + LangGraph 后端服务
├── frontend/                # React 18 + TypeScript + Vite 前端应用
├── tests/                   # Pytest 后端测试与浏览器端到端回归脚本
├── scripts/                 # 质量门禁、架构检查、打包与云端发布脚本
├── docs/                    # 架构清单、API 契约、检查点、开发日志与规划文档
├── Dockerfile               # 多阶段生产镜像构建（Node 前端构建 + Python 运行时）
├── docker-compose.yml       # 2C2G 生产容器编排（App + Caddy HTTPS）
├── Caddyfile                # 反向代理与 TLS 配置
├── requirements-cloud.txt   # 云端运行精简依赖清单
├── desktop_main.py          # 桌面端主入口
├── desktop_client.py        # 桌面端客户端入口
├── DESIGN.md                # 全局视觉与主题设计系统规范（paper / night / mist）
└── README.md                # 项目简介与快速启动说明
```

---

## 二、后端目录结构树（`backend/app/`）

按 **路由入口 → 契约 Schema → 业务服务 → 数据模型** 四层划分，服务与路由按七大业务域聚合：

```text
backend/app/
├── routers/                 # HTTP / SSE API 路由层（按业务域拆分子目录）
│   ├── agent/               # AI 问答流、助手 ask/hints、工具调用与配置
│   ├── knowledge/           # 知识点图谱、记忆库、学习状态证据与重算
│   ├── materials/           # 资料上传、拆卷、OCR 识图、文档管理与搜索
│   ├── review/              # 首页 3 分钟快测、SRS 复习队列、错题三态、单词计划
│   ├── system/              # 健康检查、认证会话、系统设置与密钥管理
│   ├── teaching/            # 零资料/有资料课程生成、课时精修、测验考试、每日计划、斜率迁移试点
│   └── wisdom/              # 智慧诊断、单步微检验与局部判分
├── schemas/                 # Pydantic 请求/响应白名单契约（严格隔离答案/解析与内部字段）
│   ├── quick_review.py      # 首页快测契约（含知识定位与独立做对计数）
│   ├── review.py            # 复习队列、作答回执、错题三态与计划契约
│   ├── slope_transfer.py    # 交互画板微积分斜率迁移试点契约
│   └── ...                  # 课程、资料、问答、考试模式等域契约
├── services/                # 核心业务逻辑层（禁止路由层直接写复杂业务）
│   ├── agent/               # LangGraph 智能体编排、流式透传(agent_stream)、画板模板与沙盒执行
│   ├── knowledge/           # 六档理解度证据(knowledge_evidence)、记忆衰减与自管理
│   ├── materials/           # PDF/DOCX/OCR 解析、去重入库、混合检索(BM25+向量+重排)与联网搜索
│   ├── platform/            # 鉴权上下文、幂等键(idempotency)、2C2G 并发护栏(heavy_work)与密钥缓存
│   ├── review/              # 快测候选(quick_review)、复习轮次(review_obligation)、作答记账(review_attempt)、延迟复测
│   ├── teaching/            # 课程生成、证据校验(course_evidence)、每日计划与斜率迁移判分(slope_transfer)
│   └── wisdom/              # 微检验生成、本地判分与诊断状态机
├── models/                  # SQLAlchemy ORM 实体与幂等迁移门面
├── data/                    # SQLite 会话管理与启动期表结构校验
└── assets/teaching/         # 教学交互试点静态模板与配置资源
```

---

## 三、前端目录结构树（`frontend/src/`）

按 **API 契约 → 页面路由 → 领域组件 → 样式/动效/工具** 四层组织，保证单组件高内聚、可复用：

```text
frontend/src/
├── api/
│   ├── client/              # 分域 API 请求封装（review / courses / learning / documents ...）
│   └── types/               # 分域 TypeScript 类型定义（通过 api/types.ts 统一导出）
├── pages/                   # 一级与二级路由页面
│   ├── HomePage.tsx         # 全屏 AI 对话工作台 + 右侧学习总览/快测闭环
│   ├── TodayPage.tsx        # 「今日任务」统一执行流（复习 / 单词 / 知识点）
│   ├── LibraryPage.tsx      # 资料库管理（上传、拆卷、弱页补识、去重与分类）
│   ├── LessonPage.tsx       # 课时讲义阅读（目录/进度条/微检验/随堂测验）
│   ├── learning/            # 沉浸学习会话与报告子页
│   └── subject/             # 学科详情、热力图与错题本子页
├── components/              # UI 与业务领域组件（按功能分包）
│   ├── home/                # 首页卡片：CheckinCard、QuickReviewCard、ContinueLearningStrip
│   │   └── loop/            # v3.8 复习闭环组件组（LoopCard / AnswerPanel / FeedbackPanel / FocusDrawer）
│   ├── chat/                # AI 工作台拆分模块：AgentWorkspace、Header、EmptyWelcome、RightPane、SourcePane、MicroCheckCard
│   ├── viz/                 # 交互可视化引擎与教学试点
│   │   ├── runtime/         # 隔离 iframe 运行时：theme.ts / style.ts / sdk.ts / protocol.ts
│   │   └── pilot/           # 教学试点画板：calculusBoard.ts / SlopeTransferPilotCard.tsx
│   ├── library/             # 资料列表(DocumentGroupList)、预览抽屉、上传区、大文件拆卷弹窗
│   ├── learning/ & teaching/# 讲义卡片、题目卡片、每日计划(DailyPlanPanel / PlanTaskRunner)
│   ├── review/ & quiz/      # 错题变式练习、反馈面板、考试计时与交卷组件
│   ├── wisdom/ & assistant/ # 微检验标签、学习助手浮窗与提示
│   └── ...                  # 通用基础组件（Button / Card / Modal / Skeleton / MarkdownAnswer / InteractiveCanvasCard）
├── styles/                  # 主题与交互样式（index.css 仅做入口汇总）
│   ├── motion.css           # 60fps 合成器动效体系（mn-press / mn-reveal / mn-check-pop / mn-skeleton）
│   ├── lesson.css           # 讲义阅读排版、night 模式代码块优化与纯 CSS 阅读进度条
│   └── editorial.css / s4.css / s5.css / landing.css
├── hooks/                   # 共享状态 Hooks（含 useDailyPlan 计划与完成回执刷新）
├── contexts/                # 全局上下文（认证、主题、QuickAsk）
└── utils/                   # 纯函数工具（viewTransition、dailyPlan、streak、colors 等）
```

---

## 四、测试、门禁、运维脚本与文档体系

### 1. 测试与自动化验收（`tests/`）
- **核心与 v3.8 专项测试**：
  - `tests/test_v38_review_obligations.py`（跨入口复习义务、Token 防重放与回执去重）
  - `tests/test_v38_slope_transfer.py`（交互画板切线斜率迁移验算服务端判分与证据写入）
  - `tests/test_v38_rag_claim_support.py`（离线讲义论断跨页条件、反例与定位回归）
  - `tests/test_wave4_quick_review.py`、`tests/test_r7_plan_execution.py`、`tests/test_rag_eval.py`
- **浏览器隔离端到端检查**：
  - `tests/frontend_v38_phase23_browser.cjs`（14 项桌面与 390×844 移动端自动化断言）

### 2. 质量门禁与运维发布脚本（`scripts/`）
- **研发门禁**：`post_codex_gate.py`（一键串联行数检查 `<= 600`、架构依赖、Ruff、Pytest、TSC、ESLint、Vite Build）、`quality_gate.py`、`check_architecture.py`
- **离线评测**：`eval_golden_20.py`
- **构建与云端发布**：`pack_cloud_release.py` → `deploy_cloud.py` → `update_cloud.sh`、`smoke_live.py`、`backup_sqlite_daily.py`、`backup_cloud.sh`、`build_desktop.py`

### 3. 文档与留档目录（`docs/`）
- **架构与设计总纲**：[ARCHITECTURE.md](ARCHITECTURE.md)、[PROJECT_TREE.md](PROJECT_TREE.md)（本文）、[API.md](API.md)、[PROJECT-CHARTER.md](PROJECT-CHARTER.md)、[ROADMAP.md](ROADMAP.md)、[CLOUD-DEPLOY.md](CLOUD-DEPLOY.md)
- **阶段检查点与契约**：`docs/checkpoints/`（如 `v3.8-phase23-api.md`）
- **版本开发日志**：[MindNook-v3.7-v3.8-开发日志.md](MindNook-v3.7-v3.8-开发日志.md) 及历史 `AI-learner-Beta1.x-开发日志.md`

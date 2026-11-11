# AI-learner 当前状态看板

> 更新规则：**每批完成 / 每次暂停 / 每次发版**必须更新本文件。压缩上下文后先读 `PROJECT-CHARTER.md` 再读这里。
> 最后更新：2026-11-11 18:00

## 一、版本与提交

| 项 | 值 |
|---|---|
| 线上版本 | **Beta 1.19**（`11a75e0`） |
| 服务 | `http://127.0.0.1:8000`（uvicorn，手动启动；2026-11-11 已启动） |
| 最新提交 | `b53bf84`（Lead 工作原则）、`cd173b8`（Beta 1.20 检查点） |
| 未发布 | **Beta 1.20**（`cd173b8` 已提交，未升版本号/未写日志/未重启加载） |

## 二、Beta 1.20 未发布内容（已提交，待验收发布）

- 教学会话状态机（诊断→讲解→检查→练习→纠错→变式→归纳→复测，rubric 冻结/三锚点/提示三级/揭示门禁/中断恢复）
- 教学会话页（阶段进度/verdict 反馈/时间轴/刷新恢复）
- 教学感评测脚本 `scripts/teaching_eval.py`（五条指标）
- 讲解 mermaid 图示
- 知识点掌握热力图（页面 + 路由已接）
- 搜索增强（历史/类型筛选/键盘帮助）
- 内容充实（类比 20 条、章节挂载、英语课程）
- 教学内容抽样审校报告 `docs/audit/teaching-sample-review.md`

## 三、测试与验收基线

| 项 | 结果 |
|---|---|
| 全量 pytest（Beta 1.19 发布时） | 2028 passed |
| Beta 1.20 检查点时 | 2076 passed / 1 failed（单跑通过，并行写盘干扰） |
| acceptance_e2e（Beta 1.19 实测） | 11 项：9 通过 / 2 跳过（论文空）/ 0 失败 |
| 前端 build | 通过（Beta 1.20 检查点） |
| 发布前必做 | **安静环境重跑全量**（预计 2077+ 全绿）→ 发 1.20 |

## 四、真实数据

| 项 | 数量 |
|---|---|
| 学科 | 7（高数/软工导论/C++/红岩Go/蓝山Python/计算机网络/英语四级） |
| 资料 | 47 份（787 片段，全部 ready） |
| 知识点 | 146（六档改造尚未做） |
| 课程 | 7 门 × 4 课时 |
| 自测 | 7 套 |
| 复习 | 4 条到期 |
| 生词 | 20（待从四级词汇 690 扩充） |
| 类比 | 20 条 |

## 五、已知问题（按严重度）

1. **讲解事实错误**：软工补码 deep 档把 0 算进正数半边（审校发现，未修）
2. **checkpoint 错位**：26/35 概率插在代码块段号（未修）
3. 知识点粒度不齐（学情档案抽取 vs 课程摘要，混合）
4. 手机端/PWA 未真机验证
5. 服务手动启动（无开机自启/一键脚本）；备份靠手动脚本
6. 1.20 新功能未发布，当前线上跑的是 1.19

## 六、进行中/待发令任务

| # | 任务 | 执行方 | 状态 | 依赖 |
|---|---|---|---|---|
| 1 | 材料打包分类（学习材料→文件夹+zip） | DSH 子代理 | 待发令 | — |
| 2 | 两插件（study-coach + course-assistant）带 Codex 讨论 | Codex（Lead 主持） | 待发令 | `docs/audit/learning-model-borrow.md` |
| 3 | 发布 Beta 1.20 | Lead 验收 + Codex 修 | 待发令 | 修审校 2 问题 |
| 4 | 六档掌握度 + 证据门禁（M1） | Codex | 待讨论结论 | 任务 2 |
| 5 | 错题三态 + 任务理由链（M2/M3） | Codex | 待讨论结论 | 任务 4 |
| 6 | 页级索引 + 五步骨架（M4/P1） | Codex | 待讨论结论 | 任务 4 |
| 7 | 四级词汇 690 + 高频短语导入 | DSH 子代理 | 待发令 | 文件已收到 |

## 七、环境事实（恢复时用）

- 项目：`D:\Projects\study-agent`（Windows，Python 3.12 venv `.venv`，前端 Vite+React）
- 启动：`.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`
- DB：`data/study.db`（SQLite）；备份：`scripts/backup_restore.py backup`
- Codex：`C:\Users\aa159\AppData\Local\OpenAI\Codex\bin\<hash>\codex.exe`（自动更新会换 hash，协商桥接用 `scripts/fix_collab_codex_path.py` 修）
- 协商桥接：`C:\Users\aa159\.agents\skills\agent-collaboration\scripts\collaborate.mjs`（node）
- 验收脚本：`scripts/acceptance_e2e.py`；教学感评测：`scripts/teaching_eval.py`；三档复测：`scripts/retest_teaching_depths.py`

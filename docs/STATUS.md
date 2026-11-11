# AI-learner 当前状态看板

> 更新规则：**每批完成 / 每次暂停 / 每次发版**必须更新本文件。压缩上下文后先读 `PROJECT-CHARTER.md` 再读这里。
> 最后更新：2026-11-12 00:05（用户要求全线暂停，明天开工）

## 一、版本与提交

| 项 | 值 |
|---|---|
| 线上版本 | **Beta 1.19**（`11a75e0`），服务已停止（用户关机） |
| 未发布 | **Beta 1.20**：代码完成、两个审校问题已修、**全量 2110 passed**，只差发版动作（版本号/日志/重启/提交） |
| 最近提交 | 本次暂停提交见 `git log`（含 1.20 修复、材料库整理、插件协商结论） |

## 二、Beta 1.20 待发布内容（已验证）

- 教学会话状态机（诊断→讲解→检查→练习→纠错→变式→归纳→复测；rubric 冻结/三锚点/提示三级/揭示门禁/中断恢复）
- 教学会话页（阶段进度/verdict/时间轴/刷新恢复）
- 教学感评测脚本 `scripts/teaching_eval.py`（五条指标）
- 讲解 mermaid 图示、知识点掌握热力图、搜索增强、内容充实（类比 20 条等）
- **发布前修复**：
  1. 补码事实错误 → 教学提示词加入「计算机数值表示事实核对清单」，并重生成旧缓存错文
  2. checkpoint 插在代码块 → normalize 跳过 fenced code block 段落并顺延
  3. 新增 33 项回归测试

## 三、测试与验收基线

| 项 | 结果 |
|---|---|
| 全量 pytest（安静环境，2026-11-12 00:00） | **2110 passed**，0 失败 |
| 前端构建 | 通过（1.20 检查点验证） |
| acceptance_e2e | 上次实测 9 通过 / 2 跳过 / 0 失败 |
| 发版前必做 | 只需执行发版流程（见检查点），无需再改代码 |

## 四、真实数据

| 项 | 数量 |
|---|---|
| 学科 | 7 |
| 资料 | 47 份 / 787 片段（全部 ready） |
| 知识点 | 146（六档改造未做） |
| 课程 | 7 门 × 4 课时 |
| 自测 | 7 套（34 题） |
| 复习 | 4 条到期 |
| 生词 | 20 |
| 类比 | 20 条 |
| knowledge_evidence | 0（六档迁移从现有题/作答/复习回溯） |
| 材料库 | **已完成**：126 个学习文件 / 1.03GB（`data/材料库/` + zip，已 gitignore） |

## 五、今日（2026-11-11 晚）完成

1. **材料打包分类** ✅：126 个学习文件（高数 7 / 英语四级 111 / 其他 8），排除团务 45、私人 2、临时 1、重复 1；输出文件夹 + 清单 CSV + 1.03GB zip；公文教程按用户要求剔除
2. **两插件内核协商** ✅：3 轮协商，Codex 回 `agree`；结论落档 `docs/audit/plugin-adoption-plan.md`（搬 4 机制 + 3 流程，弃管理外壳/强制看课/B站后置）
3. **Beta 1.20 修复与验证** ✅：两个审校问题修复 + 33 项回归，全量 2110 passed；**未发版**（用户要求暂停）
4. 发现并修复协商桥接超时问题（180s → 600s），协商成功率恢复

## 六、已知问题

1. **teaching.py 缓存命中分支未校验 checkpoints**（Codex 发现）→ 纳入 B1 修复
2. 知识点粒度不齐
3. 手机端/PWA 未真机验证
4. 服务手动启动、备份手动脚本
5. 材料库 1GB 不打进 git（已 gitignore）

## 七、明天开工顺序（待发令）

| # | 任务 | 执行方 | 说明 |
|---|---|---|---|
| 1 | **发布 Beta 1.20** | Lead | 版本号/日志/STATUS/重启/校验/提交，约 20 分钟 |
| 2 | **B1 六档掌握度 + 证据统一/门禁/缓存校验** | Codex 后端 + 子代理前端 | 方案见 `docs/audit/plugin-adoption-plan.md` |
| 3 | B2 错题三态 + 任务理由链 | Codex | 依赖 B1 |
| 4 | B3 页级索引 + 五步骨架 | Codex + 子代理标注 | 依赖 B1 |
| 5 | B4 课程报告（引文语义校验）+ 复盘图 | Codex | 依赖 B2/B3 |
| 6 | 四级词汇 690 导入 | 子代理 | 材料已收到 |

## 八、环境事实（恢复时用）

- 项目：`D:\Projects\study-agent`（Windows，Python 3.12 venv `.venv`，前端 Vite+React）
- 启动：`.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`
- DB：`data/study.db`（SQLite）；备份：`scripts/backup_restore.py backup`
- Codex：`C:\Users\aa159\AppData\Local\OpenAI\Codex\bin\<hash>\codex.exe`（自动更新换 hash；桥接用 `scripts/fix_collab_codex_path.py` 修）
- 协商桥接：`C:\Users\aa159\.agents\skills\agent-collaboration\scripts\collaborate.mjs`；**超时已调 600s**（配置 config.json）
- 验收脚本：`scripts/acceptance_e2e.py`；教学感评测：`scripts/teaching_eval.py`
- 插件源码留档：`docs/reference/plugins/`（study-coach / course-assistant）
- 协商结论：`docs/audit/plugin-adoption-plan.md`；机制提炼：`docs/audit/learning-model-borrow.md`

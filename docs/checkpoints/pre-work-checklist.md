# 开工前检查清单（每次开工必跑）

> 用户要求（2026-11-12）：每次开工前先检查，再动手。本文件是可执行清单；跑完把结果一句话汇报给用户。

## A. 环境与工具（30 秒）
- [ ] shell 可用：`bash -c "echo ok"` 不报 `spawn bash ENOENT`
- [ ] git 可用：`git --version`
- [ ] 网络：`curl -s -o /dev/null -w '%{http_code}' https://api.deepseek.com`（Codex 另测 chatgpt.com）
- [ ] Codex 可执行文件存在：`ls ~/AppData/Local/OpenAI/Codex/bin/*/codex.exe | tail -1`
- [ ] 协商桥接超时仍是 600s（`~/Documents/Codex/agent-collaboration/config.json`）

## B. 代码现场（1 分钟）
- [ ] `git log --oneline -3`：确认最新提交与预期一致
- [ ] `git status --short`：未提交改动是否为本批预期（意外改动先问）
- [ ] 分支正确（master / feature）
- [ ] 没有残留的 codex.exe / pytest / uvicorn 进程互相干扰
- [ ] `docs/STATUS.md` 与最新检查点是否同步（不一致先更新）

## C. 运行状态（1 分钟）
- [ ] 服务健康：`curl /api/health` → status=ok，version 与预期一致
- [ ] 若上一次是 WIP 提交：确认这次开工第一件事是"验证 WIP"而不是继续叠加功能
- [ ] 全量测试基线：最近一次结果与时间（`data/pipeline/*.log` 或 /d/tmp/*.log）

## D. 任务与冲突（2 分钟）
- [ ] 明确本批目标（一句话）与验收标准
- [ ] 列出本批要改的文件/目录；检查与并行任务是否重叠
- [ ] 共享文件（models.py / schemas.py / types.ts / client.ts / AGENTS.md）只允许一个执行者
- [ ] 执行方确认：Codex（大实现/评审）vs 子代理（并行/前端/数据）vs Lead（验收/提交/发版）
- [ ] 数据安全：真实资料只在本机处理；`data/材料库/` 已 gitignore

## E. 开工声明（汇报给用户，一句话）
> "检查完毕：shell√ 网络√ 代码干净（HEAD=xxx）服务√；本批目标 X，执行方 Y，验收 Z，预计 N 分钟。"

## F. 已知坑（踩过要记）
- 派 Codex 的提示词**不要含反引号**（bash 命令替换会吃掉）；一律写文件 + `$(cat file)` 传入
- Windows 下 `win_bash`/`bash` 工具可能因 PATH 缺 `C:\Program Files\Git\bin` 而 `spawn bash ENOENT`
- 协商桥接 180s 会 SIGTERM 长任务 → 已调 600s
- 全量 pytest 约 7–8 分钟，不要在并行改代码时跑（会 flake）
- 提交前必须跑全量测试 + 前端 build；WIP 提交要标注"未验证"

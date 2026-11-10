# AI-learner Beta 1.16 开发日志

> 发布日期：2026-11-10
> 主题：讲解 v2——分层、停顿、错因；把"讲"升级成"带着你走"

## 一、讲解 v2（主讲教练升级）
### 1. 分层讲解
- teach 接口新增 `depth`：`concise / standard / deep / auto`
- auto 按五级状态选择：未接触/初步理解 → deep；掌握中 → standard；基本/熟练掌握 → concise
- 速览：只讲关键思路 + 1 例；标准：直觉→定义→例题；深入：逐步拆解 + 多例 + 常见误区对比

### 2. 苏格拉底 checkpoint
- teach 返回 2–3 个 `checkpoints`（问题/参考要点/提示）
- 学习页在讲义对应位置插入「先停一下」卡片：回答后判分给提示，不直接给答案
- `POST /api/learning/blocks/{id}/checkpoint/answer`，幂等写入 `learning_events(kind=check)`

### 3. 错因分类与换讲法
- submit 返回 `remedy: {type, advice, next_action}`
- 错因类型：概念混淆 / 步骤遗漏 / 条件漏读 / 方法选错 / 计算失误；前端分色展示

## 二、类比教学资产库
- 新表 `analogies`（概念/类比/来源/学科/知识点），支持手动与自动抽取
- `GET/POST/DELETE /api/analogies`、`POST /api/analogies/extract`、`GET /api/analogies/relevant`
- 后续注入讲解提示词，让"水表/钟表/发苹果/本尊替身"这类类比可复用

## 三、理解检查与延迟复测
- `POST /api/retention/check` 排期（默认 3 天）、`GET /api/retention/due` 到期列表、`POST /api/retention/{id}/answer` 判分
- 答错建议回看讲义块，答对标记巩固

## 四、学习报告 PDF 导出
- `GET /api/learning/report.pdf`：本机 Edge `--print-to-pdf` 生成 A4 PDF（回退 HTML 并标注）
- 记录页「导出学习报告」支持下载 PDF（实测 232KB）

## 五、学习页 v2 前端
- 档位切换（速览/标准/深入/自动，持久化）
- checkpoint 问答卡、错因面板、讲解渲染组件拆分

## 六、质量
- 全量测试 **1879 passed**（新增 102 项）
- 真实链路：teach deep → 2 checkpoint → 判分反馈；retention 排期/到期；PDF 232KB 正常
- 修复跨天导致的时间相关测试失败（改为时间无关）

## 七、下一步（Beta 1.17 候选）
1. 类比库注入讲解（relevant 类比自动进提示词）
2. 归纳师自动触发 + 草稿批量确认
3. 旧对话归档工具（把历史学习记录迁入学习档案）
4. 移动端真机/Playwright 走查 + 无障碍检查
5. 首屏 onboarding 引导（选学科→导资料→开始学习）

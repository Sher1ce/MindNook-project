# AI-learner Beta 1.19 开发日志

> 发布日期：2026-11-10
> 主题：教学开始"因材施教"——换讲法、错题复测、档案可查

## 一、换一种讲法（多表征教学）
- teach 新增 `style`：默认 / 类比优先 / 例子优先 / 形式优先，与三档 depth 正交
- 缓存按 (depth, style) 独立保存，互不覆盖；切换时保留已答 checkpoint 状态
- 前端讲义区「没听懂？换个讲法」下拉，选择后重新生成
- 测试：四种风格提示词、缓存隔离、降级路径

## 二、错题 → 复测 → 学情闭环
- 判分返回答错时，自动排 3 天后复测（来源键：用户+学科+块+题+知识点，幂等）
- `POST /api/retention/from-wrong`、`GET /api/retention/summary`（due_today/scheduled_total/passed_rate_7d/failed_recent）
- 练习页「待复测 X 题」卡片 → 弹窗逐题作答 → 对错+反馈+建议
- 复测结果写入 kind=retention，学习报告自动统计

## 三、对话存档管理页
- `GET /api/notes/archive`：笔记（learning_events kind=note）+ 已确认知识点，支持学科/关键词/类型过滤
- 删除笔记、空态引导；侧栏「工具 → 学习档案」

## 四、PWA 安装与离线
- manifest + service worker（预缓存静态资源、离线应用壳、新版本提示）
- 「安装到桌面」引导（beforeinstallprompt）
- dev 模式不注册 SW

## 五、性能与稳定性
- 新增 5 个复合索引（chunks(document_id,ordinal)、knowledge_points(subject_id,understanding_status)、questions(source_document_id)、learning_events(subject_id,created_at)、learning_events(kind,created_at)），旧库 PRAGMA 检查幂等补齐
- 列表接口确认无 N+1：documents 4 条 SQL / knowledge-points 4 / courses 3，且不随数据量增长
- 片段查询 630µs → 447µs（-29%）；EXPLAIN 确认走索引
- 讲解鲁棒性补强：checkpoint 结构非法也走修复重试 → 降级，彻底移除 502 分支

## 六、Codex 主导的教学设计
- `docs/audit/teaching-design.md`：核心循环、反剧透工程机制、教学状态字段、提示词架构、5 条自动化教学感指标、3 批迭代
- 关键结论：最大缺陷是「作答证据尚未驱动教学闭环」；建议先做「作答→判定→最小提示→再作答」会话状态机

## 七、质量
- 全量测试 **2028 passed**
- 教学相关 117 项、保留/性能/存档新测试 65 项

## 八、下一步（Beta 1.20 候选，源自设计文档第一批）
1. 会话状态机：作答→判定→最小提示→再作答（中断/揭示分支）
2. 冻结评分规则与三锚点（正确推理/仅结论/典型误解）
3. 提示三级 + 显式揭示门禁
4. 五条教学感指标自动化脚本

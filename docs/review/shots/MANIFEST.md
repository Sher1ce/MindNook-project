# AI-learner 功能截图索引（Beta 1.20）

- 服务地址：`http://127.0.0.1:8000`（`/api/health` 返回 `ok`，版本 Beta 1.20，LLM deepseek-chat，embeddings hybrid）
- 采集时间：2026-11-12 13:04–13:10（Asia/Shanghai）
- 浏览器：Microsoft Edge headless（`--headless=new --disable-gpu --hide-scrollbars --virtual-time-budget=9000`）
- 桌面尺寸：1440×900；移动尺寸：390×844
- 采集方式：只读访问，未执行任何写入/删除类前端操作

## 截图清单

### 桌面端 1440×900

| # | 文件 | 页面 | URL | 说明 | 结果 |
|---|------|------|-----|------|------|
| 01 | `01_library.png` | 资料库首页 | `/library` | 顶部每日成语卡、今日任务（XP 0/50、剩余 170）、「今天先学这个」继续入口、本周统计、学习装备学科卡网格 | ✅ |
| 02 | `02_learning.png` | 学习页（讲义） | `/learning/210d60c7-7c38-4d89-be97-f78fdc6b8a76` | 软件工程导论·「数制转换与位权」：今日学情、第 1/共 5 块进度、讲解深度（速览/标准/深入/自动）、正文与学科助教侧栏 | ✅ |
| 03 | `03_knowledge.png` | 知识点 | `/knowledge?subject=a895b61b-b0d5-43a6-96cb-44e9ca2ffa7e` | 结构化程序设计 19 个知识点，卡片显示六档徽章（本图为「熟练稳定」「能独立做」）与掌握度、本质/易错摘要 | ✅ |
| 04 | `04_review.png` | 错题本 | `/practice?tab=review` | 错题本 Tab：今日 4 题/预计 12 分钟、错题总数 4、已掌握 0、学科筛选、作答卡（正确/错误）与「全部错题与历史」 | ✅ |
| 05 | `05_words.png` | 单词闪卡 | `/english?tab=words` | 单词本 · 今日任务 · 闪卡；第 1/30 张 abandon，音标、英/美音、CET4/CET6 标签、「翻面看释义」 | ✅ |
| 06 | `06_courses.png` | 课程 | `/courses` | 课程卡片（英语四级写作 草稿 4 课时、红岩·Go 后端 进行中 4 课时）、右上「生成课程」 | ✅ |
| 07 | `07_chat.png` | 对话 | `/chat` | 会话列表 + 会话设置、回答模式（自动/资料答疑/解题辅导）、联网模式（资料答疑/联网补充/自动）、输入框 | ✅ |
| 08 | `08_ocr.png` | 识图 | `/ocr` | 选图区（点击/拖拽/Ctrl+V，PNG/JPEG/WebP/BMP ≤10MB）、识别结果空态、保存到资料库/直接提问 | ✅ |
| 09 | `09_papers.png` | 论文分析 | `/papers` | 空态：选择一篇论文开始分析；右上「对比」「返回资料库」 | ✅（页面存在，当前未入库论文） |
| 10 | `10_settings.png` | 设置 | `/settings` | 学习者档案（学习目标/当前水平/讲解偏好/每日可用分钟）+ 外观·皮肤五套（纸墨 使用中、晴日、夜幕、薄雾、卡通） | ✅ |
| 11 | `11_teaching.png` | 教学会话 | `/teaching/d6997e7a-2c85-4d86-b4ee-566d0ab181b1` | 可用会话（running / 阶段 checkpoint）：八阶段进度、会话时间线 9 条、检查任务卡、作答框、已用提示 0/3 级 | ✅ |
| 11b | `11b_teaching_error.png` | 教学会话（缺失态） | `/teaching/00000000-0000-0000-0000-000000000000` | 会话不存在时的降级 UI：「未找到教学会话」+重新同步，时间线空态，无白屏/崩溃 | ✅（用于记录异常态） |

### 移动端 390×844

| # | 文件 | 页面 | URL | 说明 | 结果 |
|---|------|------|-----|------|------|
| 12 | `12_m_library.png` | 资料库首页 | `/library` | 汉堡菜单 + 顶栏，单列卡片流 | ⚠️ 渲染成功但横向溢出（见下） |
| 13 | `13_m_knowledge.png` | 知识点 | `/knowledge` | 学科选择列表（7 个学科及知识点数） | ⚠️ 同上 |
| 14 | `14_m_chat.png` | 对话 | `/chat` | 会话选择、设置折叠、空态与输入框 | ⚠️ 同上 |

## 教学会话（/api/teaching/sessions）现象记录

按流程先查可用会话，再最多尝试创建 2 次：

1. `GET /api/teaching/sessions` → **404** `{"detail":"未找到指定资源"}`。
   - 原因：Beta 1.20 的后端只有 `POST /api/teaching/sessions` 与 `GET /api/teaching/sessions/{session_id}`（见 `backend/app/router_teaching_session.py`），**没有列表接口**。所以「先看有没有可用会话」这条路径本身不可用，只能按 session_id 直取。
2. 直接读库确认存在 3 条历史会话，其中 `d6997e7a-2c85-4d86-b4ee-566d0ab181b1`（subject 软件工程导论 / phase=checkpoint / status=running）可用，页面渲染正常 → `11_teaching.png`。
3. `POST /api/teaching/sessions`（body: `{"subject_id":"210d60c7-…6a8b76","block_id":"98ae0866-…7c61b"}`）
   - 第 1 次 → **502** `{"detail":"题目或评分规则未通过验证，请重试"}`
   - 第 2 次 → **502** 同上（可复现，已停止重试，未超过 3 次上限）
   - 判定：**创建教学会话仍不可用**，与「已知 P0 修复中」一致；已有会话的读取/展示路径不受影响。
4. `11b_teaching_error.png` 记录了创建失败后最可能落入的页面态：前端不崩、给出「未找到教学会话 + 重新同步」的重试入口。

## 采集过程中的发现（供评审）

1. **P0-相关**：教学会话创建接口 502（题目/评分规则校验不通过），列表接口 404。已有会话页面正常。
2. **移动端横向溢出**：390×844 下所有页面内容宽度大于视口，右侧文字/卡片被裁切（如 `12_m_library.png` 的「冲一冲今天的 XP…」、「继续上次的《数制转换与位权…」均被截断；`_probe_settings` 抽查 `/settings`、`/subjects`、`/practice` 同样如此）。汉堡导航已正确切换，属布局宽度问题而非未适配。建议作为移动端 bug 单独立项。
3. **路由别名**：`/review` 实为 `Navigate → /practice?tab=review`；`/learning` 需要 `subjectId`（`/learning` 裸路径会落到 404 空态页），因此学习页截图使用 `/learning/<subjectId>`；侧栏「学习」指向 `/subjects`（学科列表），「识图」指向 `/tools`。
4. **数据前提**：`/papers` 已实现但库内暂无论文（`GET /api/papers` → `items: []`），故为空态截图；高等数学学科暂无讲义块（`/learning/0a43099a-…` 显示「课程还没有讲义」），故学习页改用软件工程导论。

## 复现命令

```bash
"/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" \
  --headless=new --disable-gpu --hide-scrollbars \
  --window-size=1440,900 --virtual-time-budget=9000 \
  --screenshot="D:\Projects\study-agent\docs\review\shots\<name>.png" \
  "http://127.0.0.1:8000<path>"
```

移动端把 `--window-size` 换成 `390,844`。

**进程清理**：每张截图使用独立 `--user-data-dir`，截完即删临时目录；本次 headless 实例均自行退出，采集后 `wmic` 检查 `headless` 进程数为 0。
未执行全局 `taskkill //F //IM msedge.exe`：采集期间机上已有 7 个非 headless 的 `msedge.exe`（用户在用的浏览器，PID 12792 / 26700 / 23004 / 25888 / 31068 / 29744 / 4620），全局强杀会连带关闭用户窗口；如仍需统一清理，请自行执行该命令。

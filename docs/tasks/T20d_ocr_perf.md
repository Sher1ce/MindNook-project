# T20d —— OCR 收尾：性能优化 + 基准脚本（Codex 执行）

前置：只改 `backend/` 与 `tests/`，**禁止 git commit**。当前状态：OCR 版面重建与校准已可用（419 项测试通过），
真实截图 `D:\tmp\exam_shot.png` 实测：35 行、4 个 blocks、校准成功、全角括号与错位引号已修正，但**总耗时 11.3 秒**（识别约 2–3 秒 + 校准约 8–9 秒）。

## 1. 校准性能（必须做）

1. **快速路径**：先判断文本是否需要校准——只有出现以下任一「可疑特征」才调 LLM，否则立即跳过并返回 `skip_reason="nothing_to_fix"`（额外耗时 ≤0.01 秒）：
   - ASCII 开括号配全角闭括号（`(…）`、`[…］`）
   - 弯引号与直引号混用（`"…”`）
   - 全角空格、连续 3 个以上空格
   - 中文与 ASCII 之间缺少空格且属于 OCR 漏空格特征（如 `doubled=12.3` 之外的 `字母数字紧贴中文`）——此项保守，仅用于判断是否值得校准，不直接改文本
2. **压缩请求**：system+user 合并为单条 user 消息（省去 system 缓存开销）；`max_tokens` 上限 = 原文长度 ×1.3（不少于 256）；不使用重试。
3. **记录耗时**：`/api/ocr/preview` 响应增加 `calibration_ms`（整数，跳过时为 0）与 `calibration_skipped` 原因保持一致。
4. 实测目标：干净文本（无可疑特征）跳过校准 → 总耗时只比纯识别多 ≤0.05 秒；有可疑特征时校准仍可能 4–9 秒（DeepSeek 往返），属可接受范围，但须在响应里如实反映。

## 2. 基准脚本 `scripts/ocr_benchmark.py`（新增，可复用）

- 输入：图片路径 + 人工基准文本路径（如 `D:\tmp\exam_shot.png` 与 `D:\tmp\exam_shot_gt.txt`）
- 直接调用 `ocr.extract_items` + `layout.build_layout`（**不经过 LLM 校准**，保证可重复）
- 输出指标（JSON + 人读摘要）：
  - `line_recall`：基准行被识别到的比例（按编辑距离 ≤ 20% 行长匹配）
  - `char_accuracy`：匹配行字符级准确率
  - `code_block_lines`：识别出的代码块行数
  - `side_lines`：被判定为侧栏的行数
  - `missing_lines` / `extra_lines`：未匹配的基准行 / 多出来的识别行（各列前 10 条）
- 支持 `--calibrate` 开关（调用校准后再统计，用于对比）
- 输出默认写到 `D:\tmp\ocr_benchmark_result.json`，控制台打印摘要

## 3. 文档

- 在 `docs/DEVNOTES.md` 追加：版面重建规则、校准安全策略（受保护 token + NFKC 等价 + 仅文本块）、跳过原因取值、性能数据（干净/可疑两种）。
- 在 `backend/requirements.txt` 无需新增依赖（`rapidocr` 3.x 未使用，不要加）。

## 4. 测试

- 新增：可疑特征判定（值得校准 / 不值得校准两类用例）；`skip_reason="nothing_to_fix"`；`calibration_ms` 字段存在；基准脚本核心函数（行匹配、字符准确率）单元测试
- 现有 419 项必须保持全绿

## 5. 验收

```bat
cd D:\Projects\study-agent\backend
..\.venv\Scripts\python -m pytest -q
cd .. && .venv\Scripts\python scripts\ocr_benchmark.py --image "D:\tmp\exam_shot.png" --truth "D:\tmp\exam_shot_gt.txt"
```
汇报：性能实测（干净文本 / 可疑文本两组）、基准指标、测试结果。

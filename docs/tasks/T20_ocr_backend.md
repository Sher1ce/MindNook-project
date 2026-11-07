# T20 —— OCR 版面重建 + 受限校准（Codex 执行）

前置：只改 `backend/` 与 `tests/`，**禁止 git commit**。方案已经过跨智能体评审，约束必须逐条落实。

## 0. 关键结论（已评审确定）

- **不升级 OCR 引擎**：实测 `rapidocr 3.10`（mobile 74 行碎片、PP-OCRv5 server 87 行碎片）在本项目的代码截图上比现有 `rapidocr_onnxruntime 1.4.4`（53 行）更差。保持旧引擎。
- 真正要做的是 **版面重建 + 受限 LLM 校准**。

## 1. `services/ocr.py` 扩展

- `extract_items(path) -> list[dict]`：返回 `[{"box": [[x,y]...], "text": str, "score": float}]`（过滤 score<0.5、空白文本）。
- `extract_lines(path)` 保留（向后兼容），内部改为调用 `ocr_layout.build_layout(extract_items(...))` 后取行文本。
- 引擎懒加载单例保持；异常抛 `OcrError`。

## 2. 新增 `services/ocr_layout.py`

`build_layout(items, page_width, page_height) -> {"lines": [str], "blocks": [{"type":"text|code","text":str}]}`

判定规则（**必须按此实现，不得放宽**）：

1. **行合并**：两个框合并为同一行，需同时满足
   - 垂直重叠 / 较小框高 ≥ 0.5
   - 垂直中心距 ≤ 0.5 × 局部中位行高
   - 水平间隙 ≤ 1.5 × 中位字符宽（按文本长度估算）
   否则分行。合并后按 x 升序拼接，中英文之间补空格。
2. **侧栏判定（保守）**：仅当以下三条同时成立才把该栏判为侧栏并**把其行追加到 blocks 末尾**：
   - 存在稳定栏间空白带（连续 ≥3 行在同一 x 区间无框）
   - 该栏宽度 < 15% 页宽
   - 该栏行文本长度中位数 < 12 字
   **排除条件**（任一成立则**不后置、保持原顺序**）：该栏出现选项标签（`A.`/`B.`/`C.`/`D.`/`1)`–`10)`）、或左右两栏行数相差 ≤2 且中位行长接近、或存在横跨两栏的题干行。
3. **代码块**：行命中代码信号 ≥2 个（`#include` `{` `}` `;` `<<` `>>` `//` `->` `() =` 以及相对页面缩进 > 1 字符宽）时视为代码行；连续代码行（允许中间夹空行）合并为 `code` block；块内按**局部左边界**与中位字符宽恢复缩进，每级 4 空格，最多 8 级。
4. 其余行归入 `text` block；相邻 text 行以 `\n` 连接。
5. **不丢内容**：所有识别行必须出现在 lines/blocks 中（侧栏也是）。

## 3. 新增 `services/ocr_calibrate.py`

`calibrate(blocks, settings) -> {"blocks": [...], "calibrated": bool, "skip_reason": str|None}`

- **只校准 `text` 块；`code` 块一律不动**。
- 跳过条件：`OCR_LLM_FIX=off`、无 `DEEPSEEK_API_KEY`（**≤0.05s 内返回**）、请求超时（默认 4.5s，可配 1–10s，含内部重试）、校验失败。
- 提示词：只修明显 OCR 错误（全角/半角标点、引号错位、多余空格），不得改写句子、不得增删内容、不得改数字与英文标识符、不得改行序；只返回 JSON `{"corrected":"..."}`。
- **校验（任一失败即丢弃校准、保留原文本，skip_reason=validation_failed）**：
  1. 行数必须一致；
  2. 提取受保护 token（ASCII 字母数字连续串、`<>=+-*/^%`、`[](){}`、行序）集合与顺序必须完全一致；
  3. 逐行 diff：允许修改的字符只能是 CJK 标点、全角/半角、引号、空格；出现其它字符变化即拒绝；
  4. 总长度偏差 > 25% 拒绝（兜底）。
- 超时实现：整个调用（连接+请求+重试）包在期限里；超时返回原结果并 `skip_reason="timeout"`。

## 4. 配置（`config.py`）

- `ocr_llm_fix: bool = True`
- `ocr_llm_fix_timeout: float = 4.5`

## 5. 接口（`router_ocr.py`）

`POST /api/ocr/preview` 响应扩展（保持旧字段）：
```json
{"text":"...","line_count":53,"elapsed_ms":3200,"width":2254,"height":1206,
 "blocks":[{"type":"text","text":"..."},{"type":"code","text":"..."}],
 "calibrated":true,"skip_reason":null}
```
`image_size` 读不到时给 0。

## 6. 图片入库（`services/parsing.py`）

`source_type=="image"` → 用 `build_layout` 的 blocks 生成 pages：
- 每个 code block 一个 `ParsedPage(text=<保留缩进的代码>, locator="截图代码N")`
- text blocks 合并为一个 page（`locator="截图正文"`）
- 无法识别到任何文本 → `ParseError("图片中未识别到文字")`

## 7. 测试 `tests/test_ocr_layout.py`（不得真实调用模型）

用**构造的框数据**覆盖：
1. 同一行两个框合并（题号 `5)` + 代码）；上下两行不合并
2. 侧栏三条件满足 → 后置；左栏有 `A.` 标签 → 不后置
3. 代码行分组与缩进恢复（4 空格/级，最多 8 级）
4. 校准：monkeypatch LLM 返回正确修正 → 采用；返回改动数字/标识符/行数 → 拒绝且保留原文
5. 校准超时（monkeypatch 抛 Timeout）→ 原结果 + skip_reason=timeout
6. 无 key → 立即跳过（skip_reason=no_key）
7. `/api/ocr/preview` 返回 blocks/calibrated/skip_reason（用 monkeypatch 替代真实 OCR）
8. 图片入库走 blocks（mock 布局结果）→ 代码页保留缩进

## 8. 验收

```bat
cd D:\Projects\study-agent\backend
..\.venv\Scripts\python -m pytest -q
```
现有 326 项 + 新增全绿。追记 `docs/DEVNOTES.md`。汇报：实现要点、测试结果、样例截图实测（`D:\tmp\exam_shot.png`）行数与结构对比。

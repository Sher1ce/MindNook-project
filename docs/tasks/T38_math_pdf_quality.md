# T38 —— 数学 PDF 入库质量修复（版面重抽取 + OCR 兜底 + 节号路由 + 质量门禁）

前置：真实资料审计 `docs/audit/textbook-ingest-quality.md`。只改 backend/、frontend/src/、tests/。禁止 git commit。

## 问题（审计实测）

1. **根号 100% 丢失**：文本层无 `√` 字形（MathType 图形），`√(x²+x)−√(x²−x)` 被抽成 `0`，数学含义被改变
2. **逐字竖排**：第二章 6/8 片段、答案文档 44–59% 行为 1–2 字；`arcsin`/`lim`/`dy/dx` 被拆散
3. **分式上下行错位**：1.5 节 5/8 小问答案值变空白
4. **PUA 静默吞噬**：22 个 MathType 定界符被替换为空格，warnings 为空
5. **节号不可检索**：`1.3` 被 FTS 拆成 1+3；`习题1.3` 不识别为标题
6. 结论：普通文本抽取不适用于数学排版，必须版面感知 + 符号完整性检测 + OCR 兜底

## 一、版面感知重抽取（`services/pdf_layout.py` 新增）

输入 pdfplumber page.chars，输出逻辑行：

1. **行聚类**：按 char 的 `top/bottom` 聚类，容差 = 中位字高 × 0.35；同一行内按 `x0` 排序
2. **竖排合并**：若相邻两"行"的水平区间重叠 ≥60%，行距 ≤ 中位字高 × 1.4，且任一行平均字数 ≤3 → 合并为一行（用空格连接），解决 1–2 字竖排
3. **上下标识别**：char 高度 < 主行中位高度 × 0.75 且与主行基线偏移 → 用 `^{}`/`_{}` 包裹（如 `x^{2}`、`a_{n}`）
4. **分式/上下叠结构**：上下两行水平中心对齐、行距 ≤ 中位字高 × 1.2 → 合成 `(上)/(下)` 形式并置 `layout=stacked` 标记（不丢值）
5. **符号占位**：无法还原的图形符号（PUA）替换为 `⟦PUA:F0D6⟧` 可见占位并计入 warnings（禁止静默替换为空格）
6. 输出：`[{text, top, bottom, bbox, columns, flags}]`

## 二、符号完整性检测 + OCR 兜底（`services/pdf_quality.py` 新增）

- `inspect_page(chars, lines) -> {missing_symbols, pua_count, single_char_line_ratio, warnings}`
  - 检测常见数学符号是否存在：√ ∫ ∑ ∏ ± × ÷ ≤ ≥ ≠ ∞ → ∂ π；文本含"根号/积分/求和"等词但符号缺失 → 报警
  - 单字行占比 >30%、PUA 数 >0、私有区残留 → 报警
- OCR 兜底：若 `missing_symbols` 非空或 PUA 超阈值：
  - `page.to_image(resolution=200)` → 现有 OCR 服务识别整页 → 用 OCR 行替换/补齐缺失区域（按 bbox 重叠匹配）
  - 标记 chunk `source="ocr_fallback"`，文档 warnings 追加
  - 配置 `PDF_OCR_FALLBACK=true`（默认开，数学类文档）
- 质量门禁：文档入库后出现 P0 级问题（√缺失/单字行超高/PUA>0）→ `documents.warnings` 可见，前端资料卡片展示「解析质量警告」

## 三、节号结构化路由

- 标题归一化：`习题1.3` / `§1.3` / `1.3节` / `第一章 1.3` → `section_id="1.3"`
- 新增 `chunks.section_id`（迁移），入库时把当前节号写入其下所有 chunk
- 检索增强：`retrieve` 支持 `section_filter`；答案键查找（`answer_key.find_answer_key`）优先同 section
- `HEADING` 正则更新：`^习题\s*\d+\.\d+`、`^总习题`、`^\d+\.\d+节?`

## 四、重新解析与验收

- `POST /api/documents/{id}/reparse`：用新管线重新抽取并替换 chunks（保留文档与来源，失败回滚旧 chunks）
- 重新解析现有 8 份高数资料，验收：
  - 根号文档：`√` 计数 >0 或被 OCR 兜底标记（不再静默丢字）
  - 单字行占比 <15%
  - 1.5 节答案值不再空白
  - `1.3` 节号可被材料模式问题命中（此前假阴性）
- 全量 pytest 通过（当前 1322 项）

## 五、测试

单元：行聚类/竖排合并/上下标/上下叠/符号检测/节号归一化/OCR 合并（mock）；接口：reparse 成功与失败回滚、warnings 展示；回归：现有解析结果对普通文档无退化。

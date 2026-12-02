"""生成《习题图片_纠错版_报告.md》。"""
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / "data" / "cache" / "ocr_math_57_v2" / "corrected_state.json"
IMPORT = ROOT / "data" / "cache" / "ocr_math_57_v2" / "import_corrected.json"
OLD_CSV = ROOT / "data" / "材料库" / "高等数学" / "习题图片_OCR质量清单.csv"
OUT = ROOT / "data" / "材料库" / "高等数学" / "习题图片_纠错版_报告.md"

OLD_REVIEW_ASSESS = {
    8: "未改善：四个选项仍未识别",
    11: "明显改善：等价无穷小公式行恢复",
    14: "部分改善：左右极限行仍错位",
    15: "未改善：递推式与下标仍缺失",
    21: "未改善：方程整行仍反向",
    25: "未改善：极限主体仍为残片",
    26: "未改善：分段函数仍错位",
    33: "未改善：三个分式仍缺失",
    34: "未改善：主分式仍缺失",
    36: "无法改善：题目依赖函数图像",
    38: "未改善：指数极限公式仍为残片",
    42: "明显改善：题干与选项恢复可读",
    49: "部分改善：左右极限表达式仍缺",
    51: "部分改善：第二段仅恢复部分",
    53: "未改善：cos 分式仍缺失",
}

HUMAN_REVIEW = {
    6: "选项 A 缺失，分式结构错位",
    8: "四个选项基本未识别",
    14: "单侧极限下标/分式仍错位",
    15: "递推式与下标缺失",
    21: "方程整行反向/乱码",
    23: "选项 B/C/D 公式碎片化",
    25: "极限主体仅剩残片",
    26: "分段函数定义域/表达式错位",
    30: "分式与极限行错位",
    31: "分段函数范围符号可疑",
    33: "三个分式叠加缺失",
    34: "主分式丢失",
    36: "依赖函数图像，OCR 无法转写",
    38: "指数极限公式仅剩残片",
    43: "立方差/根式结构错位",
    44: "指数极限公式碎片化",
    49: "左右极限表达式缺失",
    51: "分段函数第二段缺失",
    52: "复杂分式/根式结构不稳",
    53: "cos(2/x²) 分式丢失",
    56: "选项 A/B 缺失，C/D 未区分",
}


def main() -> int:
    state = json.loads(STATE.read_text(encoding="utf-8"))
    imported = json.loads(IMPORT.read_text(encoding="utf-8"))
    old_rows: dict[int, dict] = {}
    with OLD_CSV.open(encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            old_rows[int(row["序号"])] = row

    pages = state["pages"]
    totals = state["totals"]
    types = Counter(row["类型"] for row in state["changes"])
    variant_counts = Counter(page["best"] for page in pages)
    manual_unc = [row for row in state["uncertain_rows"] if row["类别"] == "符号/结构"]
    arrow_unc = [row for row in state["uncertain_rows"] if row["类别"] == "箭头倒置"]
    pages_with_corr = [page for page in pages if page["corrections"]]
    pages_with_marker = [page for page in pages if page["uncertain"]]
    old_review = sorted(i for i, row in old_rows.items() if row["状态"] == "需人工核对")
    delta = totals["chars"] - totals["old_chars"]
    pct = delta / totals["old_chars"] * 100 if totals["old_chars"] else 0

    # 反向箭头按图聚合
    arrow_by_page: dict[int, list[int]] = {}
    for row in arrow_unc:
        index = int(row["图片"].replace("图 ", ""))
        arrow_by_page.setdefault(index, []).append(int(row["行号"]))
    arrow_desc = "；".join(f"图 {index} 行 {'、'.join(str(n) for n in sorted(lines))}"
                          for index, lines in sorted(arrow_by_page.items()))

    lines: list[str] = []
    lines += [
        "# 习题图片 OCR 纠错版报告",
        "",
        f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "- 输入：`D:\\下载\\QQ下载\\数学\\`（57 张：56 PNG + 1 JPEG）",
        "- 旧版：`习题图片_逐图.md` / `_合并.md` / `_OCR质量清单.csv` / `_OCR质量报告.md`（未改动）",
        "",
        "## 一、结论",
        "",
        f"- **处理张数：57 张，全部重识别成功**（0 失败）。每张跑 5 种预处理变体，逐张择优；"
        f"OCR 总耗时 {state['ocr_elapsed_ms'] / 1000:.0f} 秒。",
        f"- **字符级纠错：{totals['corrections']} 处**，涉及 {len(pages_with_corr)} 张图；"
        "只改上下文明确的误识（ln/lim、→→、∞ 尾缀、下标 0 等），不改题目内容、不补全漏题。",
        f"- **不确定标记：{totals['uncertain']} 处**，涉及 {len(pages_with_marker)} 张图"
        f"（箭头/下标倒置 {totals['uncertain_arrow']} 处，符号/结构存疑 {totals['uncertain_manual']} 处）。",
        f"- **与旧版相比：总字符 {totals['chars']}（旧 {totals['old_chars']}，"
        f"{'+' if delta >= 0 else ''}{delta}，{pct:+.1f}%）**；"
        f"{totals['increased']} 张增加、{totals['equal']} 张持平、{totals['decreased']} 张减少。",
        "- **旧版 15 张“需人工核对”中：2 张明显恢复（图 11、42）、3 张部分改善（图 14、49、51）、"
        "9 张仍不足、1 张依赖图像无法改善。**",
        f"- **入库：新建文档 `{imported['title']}`**，id `{imported['document_id']}`，"
        f"status={imported['status']}，chunk_count={imported['chunk_count']}，"
        f"char_count={imported['char_count']}；旧文档 `5981cf35-6ac9-4f9f-b009-51161595067f`"
        "（22 片段，11183 字符）未动。",
        "",
        "## 二、与旧版对比",
        "",
        "| 图 | 旧字符 | 新字符 | 增减 | 新版不确定 | 旧版判定 | 结论 |",
        "|---|---:|---:|---:|---:|---|---|",
    ]
    for index in old_review:
        page = pages[index - 1]
        change = page["best_chars"] - page["old_chars"]
        lines.append(
            f"| {index} | {page['old_chars']} | {page['best_chars']} | "
            f"{'+' if change >= 0 else ''}{change} | {len(page['uncertain'])} | 需人工核对 | "
            f"{OLD_REVIEW_ASSESS.get(index, '')} |")
    lines += [
        "",
        f"- 57 张总字符：旧 {totals['old_chars']} → 新 {totals['chars']}"
        f"（{'+' if delta >= 0 else ''}{delta}，{pct:+.1f}%）。",
        f"- 直接字符级修复 {totals['corrections']} 处；另有 2 张的整段公式/题干由重识别恢复可读。",
        "- 字符数不是唯一指标：图 6 新版少 3 字符（结构更碎），已列入人工核对。",
        "",
        "## 三、处理方法与边界",
        "",
        "1. 预处理变体：原图、1.5×、2×、灰度 2×、Otsu 二值化 2×；逐张串行，单张处理完即删除临时图。",
        "2. 择优规则：先取字符数 ≥ 该图最大值 95% 的变体，再取异常最少（低置信条目、乱码替换符、空结果），"
        "最后按字符数与平均置信度排序。",
        "3. 纠错范围：只做字符级、上下文明确的修正；数学符号或公式结构不确定时插入 `⟦?⟧`，"
        "不重写公式、不补题、不合并缺失的分式。",
        "4. 未做 LLM/AI 校准；未修改、移动或删除源图片；旧 Markdown 与旧文档均未改动。",
        "5. 局限：RapidOCR 是行级文字识别，分式上下层、根号、上下标会被拆行或压行；"
        "本次只能修正字符，不能恢复公式排版。",
        "",
        "## 四、纠错类型分布",
        "",
        "| 类型 | 处数 |",
        "|---|---:|",
    ]
    for name, count in types.most_common():
        lines.append(f"| {name} | {count} |")
    lines += [
        f"| **合计** | **{sum(types.values())}** |",
        "",
        "变体分布：" + "、".join(f"{name} {count} 张" for name, count in variant_counts.most_common()) + "。",
        "",
        "## 五、不确定标记",
        "",
        f"共 {totals['uncertain']} 处，全部以 `⟦?⟧` 就地标记"
        "（文档头部另有 1 处记号说明，不计入）。",
        "",
        f"### 5.1 箭头/下标倒置（{totals['uncertain_arrow']} 处）",
        "",
        "OCR 把极限下标读成反向（如 `0←x`），无法在不改写公式的前提下恢复，逐行标记：",
        "",
        arrow_desc + "。",
        "",
        f"### 5.2 符号/结构存疑（{totals['uncertain_manual']} 处）",
        "",
        "| 图 | 行 | 标记 | 原因 |",
        "|---|---:|---|---|",
    ]
    for row in manual_unc:
        lines.append(f"| {row['图片'].replace('图 ', '')} | {row['行号']} | "
                     f"`{row['标记']}` | {row['原因']} |")
    lines += [
        "",
        "## 六、建议人工核对",
        "",
        "按公式/选项结构完整性排序；这 21 张优先核对（其中 13 张与旧版清单重合，8 张为本次追加）。",
        "",
        "| 图 | 新字符（旧） | 不确定 | 主要问题 |",
        "|---|---:|---:|---|",
    ]
    for index in sorted(HUMAN_REVIEW):
        page = pages[index - 1]
        lines.append(f"| {index} | {page['best_chars']}（{page['old_chars']}） | "
                     f"{len(page['uncertain'])} | {HUMAN_REVIEW[index]} |")
    lines += [
        "",
        "## 七、产物与复现",
        "",
        "| 产物 | 路径 |",
        "|---|---|",
        "| 逐图纠错版 | `data/材料库/高等数学/习题图片_纠错版_逐图.md` |",
        "| 合并纠错版 | `data/材料库/高等数学/习题图片_纠错版_合并.md` |",
        "| 变更清单 | `data/材料库/高等数学/习题图片_纠错版_变更清单.csv`（95 行） |",
        "| 质量报告 | `data/材料库/高等数学/习题图片_纠错版_报告.md` |",
        "| 入库文档 | `7c4df26d-1ef2-449e-b4ce-8adef023c75f`（24 片段） |",
        "",
        "复现脚本：",
        "",
        "```bat",
        ".venv\\Scripts\\python.exe scripts\\tools\\ocr_math_57_v2.py --images \"D:/下载/QQ下载/数学\" "
        "--out data/cache/ocr_math_57_v2/ocr_variants.json",
        ".venv\\Scripts\\python.exe scripts\\tools\\build_math_ocr_corrected.py",
        ".venv\\Scripts\\python.exe scripts\\tools\\import_math_ocr_corrected.py",
        "```",
        "",
        "## 附录 A：逐图处理统计",
        "",
        "| 图 | 最佳变体 | 新字符 | 旧字符 | 耗时(s) | 纠错 | 不确定 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for page in pages:
        lines.append(f"| {page['index']} | {page['best']} | {page['best_chars']} | "
                     f"{page['old_chars']} | {page['total_ms'] / 1000:.1f} | "
                     f"{len(page['corrections'])} | {len(page['uncertain'])} |")
    lines.append("")
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"written {OUT} ({OUT.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

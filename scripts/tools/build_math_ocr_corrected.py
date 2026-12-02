"""对 57 张数学题图片的二次 OCR 结果做保守纠错，生成纠错版 Markdown 与变更清单。

只做字符级、上下文明确的修正；不确定的数学符号用 ⟦?⟧ 标记，不重写公式、不补题。
旧版文件与旧文档不动。
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OCR_JSON = ROOT / "data" / "cache" / "ocr_math_57_v2" / "ocr_variants.json"
OLD_CSV = ROOT / "data" / "材料库" / "高等数学" / "习题图片_OCR质量清单.csv"
OUT_DIR = ROOT / "data" / "材料库" / "高等数学"
STATE = ROOT / "data" / "cache" / "ocr_math_57_v2" / "corrected_state.json"

MARK = "⟦?⟧"

# 全局规则按顺序应用；每条只做“字符级”替换。
GLOBAL_RULES = [
    dict(name="ln_in", rx=r"(?<![A-Za-z])In(?=[\(\|\[\（x\s]|$)", rep="ln",
         type="函数名误识", note="In 误识为 ln"),
    dict(name="ln_1n", rx=r"(?<![A-Za-z0-9])1n(?=[\(\|\[\（\s])", rep="ln",
         type="函数名误识", note="1n 误识为 ln"),
    dict(name="lim_1im", rx=r"(?<![A-Za-z])[1I]im\b", rep="lim",
         type="函数名误识", note="1im/Iim 误识为 lim"),
    dict(name="arrow_double", rx=r"→\s*→", rep="→",
         type="符号重复", note="箭头 → 重复识别"),
    dict(name="arrow_00", rx=r"→\s*00", rep="→∞",
         type="符号误识", note="→∞ 被识别为 →00"),
    dict(name="inf_suffix", rx=r"∞\s*[oO0]", rep="∞",
         type="符号误识", note="∞ 后多出 o/0"),
    dict(name="inf_double", rx=r"∞∞", rep="∞",
         type="符号重复", note="∞ 重复识别"),
    dict(name="jie_ri", rx=r"解日", rep="解",
         type="汉字误识", note="“解日”应为“解”"),
    dict(name="zheng_wang", rx=r"证王", rep="证",
         type="汉字误识", note="“证王”应为“证”"),
    dict(name="suoL", rx=r"所L以", rep="所以",
         type="汉字误识", note="“所L以”应为“所以”"),
    dict(name="ds", rx=r"等死", rep="等式",
         type="汉字误识", note="“等死”应为“等式”"),
    dict(name="cos_case", rx=r"cOs", rep="cos",
         type="大小写误识", note="cOs 应为 cos"),
    dict(name="Jlim", rx=r"Jlim", rep="lim",
         type="字母误识", note="Jlim 应为 lim"),
    dict(name="x_period", rx=r"x。", rep="x₀",
         type="下标误识", note="下标 0 被识别为中文句号"),
    dict(name="xo", rx=r"(?<![A-Za-z])xo(?![A-Za-z])", rep="x₀",
         type="下标误识", note="下标 0 被识别为字母 o"),
    dict(name="x0", rx=r"(?<![A-Za-z])x0(?![0-9A-Za-z])", rep="x₀",
         type="下标误识", note="下标 0 被识别为普通数字"),
]

# 逐图人工确认的字符级修正（均对照过原图或上下文唯一）。
PAGE_FIXES = {
    3: [
        ("在点x,处也连续", "在点x₀处也连续", "下标误识", "x₀ 被识别为 x,"),
    ],
    7: [
        ("(－，+∞)", "(－∞，+∞)", "漏字符", "缺 ∞；原图为 (-∞, +∞)"),
        ("x→-B", "x→-∞", "字母误识", "B 为 ∞ 的误识；原图确认"),
    ],
    8: [
        ('Ax"', "Axⁿ", "上标误识", "上标 n 被识别为引号；原图确认"),
    ],
    16: [
        ("sinTx", "sinπx", "字母误识", "T 为 π 的误识"),
    ],
    14: [
        ("f(0 +0)= = lim", "f(0 +0)= lim", "符号重复", "等号重复"),
    ],
    20: [
        ("D.点x,可能", "D.点x₀可能", "下标误识", "x₀ 被识别为 x,"),
    ],
    22: [
        ("在点x,处连续", "在点x₀处连续", "下标误识", "x₀ 被识别为 x,"),
    ],
    28: [
        ("ln[x]", "ln|x|", "符号误识", "绝对值符号被识别为方括号"),
        ("lim[x+1|]", "lim|x+1|", "符号误识", "绝对值符号被识别为方括号"),
    ],
    30: [
        ("T.X", "πx", "字母误识", "T 为 π 的误识"),
    ],
    39: [
        ("在点x,处都不连续", "在点x₀处都不连续", "下标误识", "x₀ 被识别为 x,"),
    ],
    44: [
        ("-Ina", "-ln a", "函数名误识", "In 误识为 ln"),
        ("Inb", "ln b", "函数名误识", "In 误识为 ln"),
        ("-Inb", "-ln b", "函数名误识", "In 误识为 ln"),
    ],
    54: [
        ("x²+4x²", "x³+4x²", "上标误识", "首项 x³ 被识别为 x²；原图确认"),
    ],
}

# 人工标记：图号 -> [(行号, 锚点, 原因)]，锚点后插入 ⟦?⟧。
UNCERTAIN_MANUAL = {
    1: [(3, "lim g(x)=", "极限右端值缺失，无法确认")],
    10: [(1, "cot'x", "cot 右上角的撇号来源不明"),
         (4, "x=—", "定义点被识别为破折号，无法确认")],
    12: [(7, "1 + el/x", "指数结构不确定（疑为 e^{1/x}）")],
    21: [(2, "=(x)d", "方程整行反向/乱码，无法逐字确认")],
    23: [(1, "x→", "极限趋向目标缺失"),
         (26, "x→8", "趋向值 8 疑为 ∞")],
    25: [(1, "/1-x-3", "根号/分子结构不确定")],
    30: [(25, "=lim= =", "等式结构乱码，无法确认")],
    31: [(11, "ln3,ε≥x>0", "分段范围符号可疑（ε 疑为 3）")],
    34: [(3, "1-ex+1", "指数结构不确定（疑为 e^{x+1}）")],
    43: [(4, "4√x²-24√x+2t2-2t+2", "根式/立方根结构不确定")],
    49: [(9, "1-ex+1", "指数结构不确定")],
    51: [(10, "e-l", "指数 -1 的写法不确定"),
         (11, "e-!", "指数 -1 的写法不确定")],
    52: [(4, "/1-x-3", "根式结构不确定")],
    53: [(7, "√2", "选项值可疑（旧版识别为 √5）")],
    55: [(5, "2sin d-∞d+n", "和差化积项乱码，无法确认"),
         (19, "x→>8", "箭头后多出 >，且 8 疑为 ∞")],
    56: [(9, "= 00", "选项极限值 00 疑为 ∞/0"),
         (11, "= 00", "选项极限值 00 疑为 ∞/0")],
    48: [(4, "x→>0", "箭头后多出 >")],
    19: [(7, "x→>-0", "箭头后多出 >，且 -0 可疑")],
    11: [(14, "x→>-1", "箭头后多出 >")],
    15: [(7, "n1→∞", "n1 下标可疑")],
    46: [(19, "n1→∞", "n1 下标可疑")],
}

ARROW_MARK_REASON = "极限下标方向/顺序倒置（OCR 反向），无法确认"

for _rule in GLOBAL_RULES:
    _rule["rx"] = re.compile(_rule["rx"])


def apply_global(line: str, rule: dict) -> tuple[str, list[tuple[str, str]]]:
    hits: list[tuple[str, str]] = []
    out: list[str] = []
    pos = 0
    for match in rule["rx"].finditer(line):
        out.append(line[pos:match.start()])
        out.append(rule["rep"])
        pos = match.end()
        hits.append((match.group(0), rule["rep"]))
    if not hits:
        return line, []
    out.append(line[pos:])
    return "".join(out), hits


def apply_page_fix(line: str, old: str, new: str) -> tuple[str, int]:
    count = line.count(old)
    if count == 0:
        return line, 0
    return line.replace(old, new), count


def main() -> int:
    data = json.loads(OCR_JSON.read_text(encoding="utf-8"))
    old_chars: dict[int, int] = {}
    with OLD_CSV.open(encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            old_chars[int(row["序号"])] = int(row["字符数"])

    pages_out = []
    change_rows = []
    uncertain_rows = []
    total_corrections = 0
    total_uncertain = 0

    for page in data["pages"]:
        index = page["index"]
        raw_lines = page["best_text"].splitlines()
        lines = list(raw_lines)
        page_corrections = []
        page_uncertain = []

        # 1) 全局字符级规则
        for rule in GLOBAL_RULES:
            for line_no, line in enumerate(lines, 1):
                new_line, hits = apply_global(line, rule)
                if not hits:
                    continue
                for orig, new in hits:
                    page_corrections.append({
                        "line": line_no, "orig": orig, "new": new,
                        "type": rule["type"], "note": rule["note"],
                    })
                lines[line_no - 1] = new_line

        # 2) 逐图确认的修正
        for old, new, kind, note in PAGE_FIXES.get(index, []):
            for line_no, line in enumerate(lines, 1):
                new_line, count = apply_page_fix(line, old, new)
                if not count:
                    continue
                for _ in range(count):
                    page_corrections.append({
                        "line": line_no, "orig": old, "new": new,
                        "type": kind, "note": note,
                    })
                lines[line_no - 1] = new_line

        # 3) 人工标记
        for line_no, anchor, reason in UNCERTAIN_MANUAL.get(index, []):
            line = lines[line_no - 1]
            if anchor not in line:
                raise SystemExit(f"图 {index} 行 {line_no} 找不到标记锚点：{anchor!r} / {line!r}")
            lines[line_no - 1] = line.replace(anchor, anchor + MARK, 1)
            page_uncertain.append({"line": line_no, "anchor": anchor,
                                   "reason": reason, "kind": "manual"})

        # 4) 反向箭头行自动标记（每行一个）
        for line_no, line in enumerate(lines, 1):
            if "←" not in line:
                continue
            match = re.search(r"←[^\s，。；、）)】]*", line)
            frag = match.group(0) if match else "←"
            lines[line_no - 1] = line.replace(frag, frag + MARK, 1)
            page_uncertain.append({"line": line_no, "anchor": frag,
                                   "reason": ARROW_MARK_REASON, "kind": "arrow"})

        corrected = "\n".join(lines)
        total_corrections += len(page_corrections)
        total_uncertain += len(page_uncertain)
        pages_out.append({
            "index": index,
            "file": page["file"],
            "best": page["best"],
            "best_chars": page["best_chars"],
            "old_chars": old_chars.get(index, 0),
            "total_ms": page["total_ms"],
            "variants": page["variants"],
            "raw_text": page["best_text"],
            "corrected_text": corrected,
            "corrections": page_corrections,
            "uncertain": page_uncertain,
        })

        for item in page_corrections:
            change_rows.append({
                "图片": f"图 {index}",
                "原文件名": page["file"],
                "行号": item["line"],
                "原文": item["orig"],
                "改后": item["new"],
                "类型": item["type"],
                "说明": item["note"],
            })
        for item in page_uncertain:
            uncertain_rows.append({
                "图片": f"图 {index}",
                "原文件名": page["file"],
                "行号": item["line"],
                "标记": item["anchor"] + MARK,
                "原因": item["reason"],
                "类别": "箭头倒置" if item["kind"] == "arrow" else "符号/结构",
            })

    total_chars = sum(page["best_chars"] for page in pages_out)
    change_rows.sort(key=lambda row: (int(row["图片"].split()[1]), int(row["行号"])))
    increased = sum(1 for page in pages_out if page["best_chars"] > page["old_chars"])
    decreased = sum(1 for page in pages_out if page["best_chars"] < page["old_chars"])
    equal = len(pages_out) - increased - decreased

    header = f"""# 高等数学 · 一单元习题图片 OCR 转写（纠错版）

- 源目录：`D:\\下载\\QQ下载\\数学\\`（57 张：56 PNG + 1 JPEG）
- OCR：RapidOCR 本地识别；每张尝试 5 种预处理（原图 / 1.5× / 2× / 灰度 2× / Otsu 二值化 2×），逐张择优
- 择优：字符数 ≥ 该图最大值 95% 的变体中取异常最少，再按字符数、平均置信度排序
- 纠错：只改上下文明确的字符级误识（In/1n→ln、1im→lim、→→、∞ 尾缀、下标 0 等）；不改题目内容、不补全漏题
- 记号：`{MARK}` 表示 OCR 无法确认的符号或结构；行内出现 `←` 的多为极限下标被反向识别，已加标记
- 统计：57 张，合计 {total_chars} 个非空白字符（旧版 6579，+{total_chars - 6579}）；字符级纠错 {total_corrections} 处；不确定标记 {total_uncertain} 处
- 顺序：按原文件名升序；微信导出文件名不含原始题序，无法还原拍摄顺序
"""

    per_image = [header]
    merged = [header + "\n本文件按图片顺序合并，适合入库；逐图质检与变更明细见《习题图片_纠错版_报告.md》《习题图片_纠错版_变更清单.csv》。\n"]
    for page in pages_out:
        delta = page["best_chars"] - page["old_chars"]
        sign = "+" if delta >= 0 else ""
        note = (f"> OCR 变体：{page['best']} ｜ 字符数：{page['best_chars']}"
                f"（旧版 {page['old_chars']}，{sign}{delta}）｜ 耗时：{page['total_ms'] / 1000:.1f}s"
                f" ｜ 纠错：{len(page['corrections'])} 处 ｜ 不确定：{len(page['uncertain'])} 处")
        title = f"## 图 {page['index']}（{page['file']}）"
        per_image.append("\n".join([title, "", note, "", page["corrected_text"], ""]))
        merged.append("\n".join([title, "", page["corrected_text"], ""]))

    (OUT_DIR / "习题图片_纠错版_逐图.md").write_text("\n".join(per_image), encoding="utf-8")
    (OUT_DIR / "习题图片_纠错版_合并.md").write_text("\n".join(merged), encoding="utf-8")

    csv_path = OUT_DIR / "习题图片_纠错版_变更清单.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["图片", "原文件名", "行号", "原文", "改后", "类型", "说明"])
        writer.writeheader()
        writer.writerows(change_rows)

    state = {
        "generated_at": data["generated_at"],
        "ocr_elapsed_ms": data["elapsed_ms"],
        "pages": pages_out,
        "totals": {
            "pages": len(pages_out),
            "chars": total_chars,
            "old_chars": sum(old_chars.values()),
            "corrections": total_corrections,
            "uncertain": total_uncertain,
            "uncertain_arrow": sum(1 for row in uncertain_rows if row["类别"] == "箭头倒置"),
            "uncertain_manual": sum(1 for row in uncertain_rows if row["类别"] == "符号/结构"),
            "increased": increased,
            "decreased": decreased,
            "equal": equal,
        },
        "changes": change_rows,
        "uncertain_rows": uncertain_rows,
    }
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"pages={len(pages_out)} chars={total_chars} corrections={total_corrections} "
          f"uncertain={total_uncertain} (arrow={state['totals']['uncertain_arrow']}, "
          f"manual={state['totals']['uncertain_manual']})")
    print(f"chars: increased={increased} equal={equal} decreased={decreased}")
    for name in ("习题图片_纠错版_逐图.md", "习题图片_纠错版_合并.md", "习题图片_纠错版_变更清单.csv"):
        path = OUT_DIR / name
        print(f"written {path} ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""把 ocr_math_57.py 产出的 JSON 生成逐图/合并 Markdown 与质量清单。

不做 AI 校准，只做确定性的排版整理；可疑图片靠人工规则标注。
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OCR_JSON = ROOT / "data" / "cache" / "ocr_math_57" / "ocr.json"
OUT_DIR = ROOT / "data" / "材料库" / "高等数学"

# 逐图人工复核结论：状态 + 简短原因（不粘贴题目正文）
REVIEW: dict[int, tuple[str, str]] = {
    1: ("轻微", "分式/极限行错位，lim g(x)= 右侧符号缺失"),
    2: ("轻微", "指数极限公式碎片化，数字与变量错位"),
    3: ("正常", ""),
    4: ("正常", ""),
    5: ("轻微", "等价无穷小推导公式错位，A=n=2 不完整"),
    6: ("轻微", "极限表达式与选项 A/B 标签错位"),
    7: ("轻微", "少量符号误识（→一、∞o）"),
    8: ("需人工核对", "四个选项全部漏识，仅剩分母残片"),
    9: ("轻微", "选项 D 数值缺失，sin1 识别为 sinl"),
    10: ("轻微", "cot'x、im 等符号误识，主体可读"),
    11: ("需人工核对", "等价无穷小公式整行逆序/乱码"),
    12: ("轻微", "分段函数结构散行，定义域与表达式错位"),
    13: ("轻微", "指数/对数极限公式多处断裂"),
    14: ("需人工核对", "单侧极限表达式缺失，lim 后无对象"),
    15: ("需人工核对", "递推式与下标全部错位"),
    16: ("轻微", "分式指数丢失"),
    17: ("轻微", "极限表达式分散，主体可读"),
    18: ("轻微", "e^x 被识别为 ex，公式尚可"),
    19: ("轻微", "左极限分式缺失，多个孤立 lim"),
    20: ("正常", ""),
    21: ("需人工核对", "F(x) 表达式逆序乱码"),
    22: ("轻微", "选项 D 绝对值右竖线缺失"),
    23: ("轻微", "多处公式乱码/下标错位"),
    24: ("正常", ""),
    25: ("需人工核对", "极限主体仅剩残片，lim 丢失"),
    26: ("需人工核对", "分段函数定义域/表达式错位"),
    27: ("轻微", "ln 括号缺失，f(x) 误识"),
    28: ("轻微", "分式结构断裂，主体可读"),
    29: ("正常", ""),
    30: ("轻微", "分式与 lim 行错位"),
    31: ("轻微", "分段函数与对数式误识"),
    32: ("轻微", "递推式下标全部丢失"),
    33: ("需人工核对", "三个分式叠加被压成一行，分母丢失"),
    34: ("需人工核对", "主分式整体丢失"),
    35: ("正常", ""),
    36: ("需人工核对", "题目依赖函数图像，OCR 无法转写图像内容"),
    37: ("轻微", "分式结构丢失"),
    38: ("需人工核对", "指数极限公式仅剩残片"),
    39: ("轻微", "选项 D 缺失（原图可能已截断）"),
    40: ("轻微", "ln|x 竖线缺失"),
    41: ("轻微", "指数式 e^(x-1) 误识，=8 疑为 ∞"),
    42: ("需人工核对", "极限/递推式完全乱码"),
    43: ("轻微", "立方差公式多处断裂"),
    44: ("轻微", "指数极限公式严重碎片化"),
    45: ("轻微", "三角恒等变形公式碎片化"),
    46: ("轻微", "递推不等式与下标错位"),
    47: ("正常", ""),
    48: ("正常", ""),
    49: ("需人工核对", "左右极限表达式整段缺失"),
    50: ("正常", ""),
    51: ("需人工核对", "分段函数第二段（x>0）缺失"),
    52: ("轻微", "复杂分式基本可读，根号符号不稳"),
    53: ("需人工核对", "cos(2/x²) 分式丢失，仅剩 x-cos-"),
    54: ("轻微", "x³ 疑被识别为 x²"),
    55: ("轻微", "和差化积公式碎片化"),
    56: ("轻微", "lim g(x)= 右侧 ∞ 丢失，选项极限缺失"),
    57: ("轻微", "根式/分式结构错位"),
}

SUSPECT_MISSING: dict[int, str] = {
    8: "是（选项全漏）",
    9: "是（D 值缺）",
    39: "是（D 缺，原图疑截断）",
    40: "是（C 标签缺）",
}

HEADER = """# 高等数学 · 一单元习题图片 OCR 转写

- 源目录：`D:\\下载\\QQ下载\\数学\\`（57 张：56 PNG + 1 JPEG）
- OCR：RapidOCR 本地识别（`rapidocr_onnxruntime`），**未做 AI 校准，也未逐字人工校对**
- 顺序：按原文件名升序；微信导出文件名不含原始题序，无法还原拍摄顺序
- 记号：`⟦?⟧` 表示 OCR 无法确认的符号；分式、根号、上下标可能错位或缺失
- 统计：{pages} 张全部有识别结果，合计 {chars} 个非空白字符
"""


def md_clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # 只清理确定性的空白，不补写或改写任何识别内容
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def main() -> int:
    data = json.loads(OCR_JSON.read_text(encoding="utf-8"))
    pages = data["pages"]
    total_chars = sum(page["char_count"] for page in pages)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    per_image: list[str] = [HEADER.format(pages=len(pages), chars=total_chars)]
    merged: list[str] = [HEADER.format(pages=len(pages), chars=total_chars)
                         + "\n本文件按图片顺序合并，适合入库；逐图质检信息见《习题图片_OCR质量报告.md》。\n"]

    csv_rows = []
    for page in pages:
        index = page["index"]
        status, reason = REVIEW.get(index, ("正常", ""))
        body = md_clean(page["text"]) or "（OCR 未识别出文字）"
        title = f"## 图 {index}（{page['file']}）"

        block = [title, ""]
        if status == "需人工核对":
            block += [f"> ⚠ 需人工核对：{reason}", ""]
        elif status == "轻微":
            block += [f"> 注：{reason}", ""]
        block += [body, ""]
        per_image.append("\n".join(block))

        merged.append("\n".join([title, "", body, ""]))

        lines = [line for line in body.splitlines() if line.strip()]
        fragment = sum(1 for line in lines
                       if re.fullmatch(r"[\s0-9xX∞nN→←+\-—.。，、()（）]*", line.strip())
                       and len(line.strip()) <= 6)
        options = len(re.findall(r"^[A-D][.．、]", body, re.M))
        csv_rows.append({
            "序号": index,
            "原文件名": page["file"],
            "字符数": page["char_count"],
            "行数": page["line_count"],
            "识别条目": page["item_count"],
            "平均置信度": f"{page['mean_score']:.3f}",
            "最低置信度": f"{page['min_score']:.3f}",
            "低置信条目": page["low_score_count"],
            "公式碎片行": fragment,
            "选项数": options,
            "疑似漏题": SUSPECT_MISSING.get(index, ""),
            "空行数": page["blank_lines"],
            "状态": status,
            "异常说明": reason,
        })

    (OUT_DIR / "习题图片_逐图.md").write_text("\n".join(per_image), encoding="utf-8")
    (OUT_DIR / "习题图片_合并.md").write_text("\n".join(merged), encoding="utf-8")

    csv_path = OUT_DIR / "习题图片_OCR质量清单.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(csv_rows[0]))
        writer.writeheader()
        writer.writerows(csv_rows)

    needs = [row for row in csv_rows if row["状态"] == "需人工核对"]
    minor = [row for row in csv_rows if row["状态"] == "轻微"]
    normal = [row for row in csv_rows if row["状态"] == "正常"]
    report = [
        "# 习题图片 OCR 质量报告（未校准）",
        "",
        f"- 图片总数：{len(pages)}（成功 {len(pages) - sum(1 for p in pages if p['error'])}，"
        f"失败 {sum(1 for p in pages if p['error'])}）",
        f"- 非空白字符总数：{total_chars}",
        f"- 需人工核对：{len(needs)} 张；轻微异常：{len(minor)} 张；未见明显异常：{len(normal)} 张",
        "- OCR 方式：RapidOCR 本地识别，layout 保留文本/公式块；**未做 AI 校准**",
        "- 说明：本报告只列统计与可疑位置，不复述题目正文；源图片未移动、未删除、未上传第三方。",
        "",
        "## 需人工核对（按图片文件名顺序）",
        "",
        "| 图 | 原文件名 | 字符数 | 平均置信度 | 问题 |",
        "|---|---|---:|---:|---|",
    ]
    for row in needs:
        report.append(f"| {row['序号']} | `{row['原文件名']}` | {row['字符数']} | "
                      f"{row['平均置信度']} | {row['异常说明']} |")
    report += [
        "",
        "## 其余图片的轻微异常",
        "",
        "| 图 | 字符数 | 说明 |",
        "|---|---:|---|",
    ]
    for row in minor:
        report.append(f"| {row['序号']} | {row['字符数']} | {row['异常说明']} |")
    report += [
        "",
        "## 未见明显异常的图片",
        "",
        "、".join(str(row["序号"]) for row in normal) or "无",
        "",
        "## 质量结论",
        "",
        "- 57 张均有 OCR 文本，无空结果、无识别异常中断。",
        "- 主要问题是数学公式的分式/根号/上下标结构：RapidOCR 只做行级文字识别，"
        "分式上下层会被拆成多行或压成一行，个别符号（∞、ln、指数）会误识。",
        "- 建议优先核对上表 15 张，再决定是否把合并稿用于出题或复习。",
        "",
    ]
    (OUT_DIR / "习题图片_OCR质量报告.md").write_text("\n".join(report), encoding="utf-8")

    print("written:")
    for name in ("习题图片_逐图.md", "习题图片_合并.md", "习题图片_OCR质量清单.csv", "习题图片_OCR质量报告.md"):
        path = OUT_DIR / name
        print(f"  {path} ({path.stat().st_size} bytes)")
    print(f"chars={total_chars} needs={len(needs)} minor={len(minor)} normal={len(normal)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

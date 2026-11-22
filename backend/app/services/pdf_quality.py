"""Observable PDF quality checks and local OCR recovery (no new OCR engine)."""

import re
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from ..config import get_settings
from . import ocr

MATH_SYMBOLS = '√∫∑∏±×÷≤≥≠∞→∂π'
PUA = re.compile(r'[\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd]')


def inspect_page(chars, lines):
    text = '\n'.join(line['text'] for line in lines)
    missing = [symbol for words, symbol in [('根号|平方根|开方', '√'), ('积分', '∫'), ('求和', '∑'), ('连乘', '∏')]
               if re.search(words, text) and symbol not in text]
    # MathType radicals can be vector paths with no text-layer evidence at all.
    # Flag formula-dense pages conservatively instead of claiming zero radicals.
    math_count = sum(text.count(s) for s in '=−+∞→') + len(re.findall(r'lim|sin|cos|ln', text))
    if math_count >= 8 and '√' not in text and '√' not in missing:
        missing.append('√')
    from .parsing import decode_symbol_pua
    pua_count = sum('⟦PUA:' in decode_symbol_pua(c.get('text', '')) for c in chars)
    pua_count = max(pua_count, len(PUA.findall(text)) + text.count('⟦PUA:'))
    nonempty = [line['text'].strip() for line in lines if line['text'].strip()]
    ratio = sum(len(line) <= 2 for line in nonempty) / max(1, len(nonempty))
    warnings = []
    if missing:
        warnings.append('解析质量警告：可能缺失数学符号 ' + ' '.join(missing) + '，需图像核对')
    if pua_count:
        warnings.append(f'解析质量警告：{pua_count} 个未知 PUA 符号已保留可见占位')
    if ratio > 0.3:
        warnings.append(f'解析质量警告：单/双字行占比 {ratio:.1%}，版面可能破碎')
    speculative_radical_only = (
        missing == ['√']
        and not re.search('根号|平方根|开方', text)
        and pua_count == 0
        and bool(nonempty)
    )
    return dict(
        missing_symbols=missing,
        pua_count=pua_count,
        single_char_line_ratio=ratio,
        warnings=warnings,
        speculative_radical_only=speculative_radical_only,
    )


def merge_ocr_lines(lines, items, scale_x=1, scale_y=1):
    """Patch only overlapping glyph regions; keep unrelated text and fractions."""
    result = deepcopy(lines)
    recovered = 0
    from .pdf_layout import _render
    for item in items:
        box = item['box']
        left, right = min(p[0] for p in box)*scale_x, max(p[0] for p in box)*scale_x
        top, bottom = min(p[1] for p in box)*scale_y, max(p[1] for p in box)*scale_y
        text = item['text'].strip()
        if not text:
            continue
        matches = [line for line in result if min(line['bottom'], bottom) > max(line['top'], top)
                   and min(line['bbox'][2], right) > max(line['bbox'][0], left)]
        if not matches:
            if lines and '√' not in text:
                continue
            result.append(dict(text=text, top=top, bottom=bottom, bbox=[left, top, right, bottom], columns=[[left, right]], flags=['ocr_fallback']))
            recovered += 1
            continue
        line = max(matches, key=lambda line: min(line['bottom'], bottom)-max(line['top'], top))
        # OCR detectors sometimes merge two text lines into one tall box. Its text
        # then describes neither line faithfully; patching by box would overwrite a
        # correct neighbouring token (observed: prose "x−1处" became "x−√x").
        coverage = (min(line['bottom'], bottom) - max(line['top'], top)) / max(0.1, bottom - top)
        if coverage < 0.6:
            continue
        # Local OCR is less reliable for fractions: use it for missing glyphs,
        # unknown placeholders and severely broken rows, not every formula.
        if not ('√' in text or '⟦PUA:' in line['text'] or len(line['text']) <= 2):
            continue
        tokens = line.get('_tokens', [])
        if tokens:
            # A radical inside a numerator must not overwrite its denominator.
            fraction = next((c for c in tokens if 'numerator' in c
                             and c['original_bbox'][0] <= (left+right)/2 <= c['original_bbox'][2]), None)
            if fraction:
                groups = [fraction['numerator'], fraction['denominator']]
                selected_group = max(groups, key=lambda group: sum(
                    left <= (c['x0']+c['x1'])/2 <= right and top <= (c['top']+c['bottom'])/2 <= bottom for c in group))
                selected = [c for c in selected_group if left <= (c['x0']+c['x1'])/2 <= right
                            and top <= (c['top']+c['bottom'])/2 <= bottom]
                if selected:
                    selected_group[:] = [c for c in selected_group if c not in selected] + [dict(text=text, x0=left, x1=right, top=top, bottom=bottom)]
                    fraction['text'] = f"({_render(groups[0])})/({_render(groups[1])})"
                    line['text'] = _render(tokens)
                    line['flags'] = sorted(set(line['flags'] + ['ocr_fallback']))
                    recovered += 1
                    continue
            selected = [c for c in tokens if left <= (c['x0']+c['x1'])/2 <= right
                        and top <= (c['top']+c['bottom'])/2 <= bottom]
            if not selected:
                continue
            remaining = [c for c in tokens if c not in selected]
            remaining.append(dict(text=text, x0=left, x1=right, top=top, bottom=bottom))
            line['_tokens'] = remaining
            line['text'] = _render(remaining)
        else:
            line['text'] = text
        line['flags'] = sorted(set(line['flags'] + ['ocr_fallback']))
        recovered += 1
    return sorted(result, key=lambda line: (line['top'], line['bbox'][0])), recovered


def recover_page(page, lines, quality):
    warnings = list(quality['warnings'])
    needed = bool(quality['missing_symbols'] or quality['pua_count'] or not lines)
    if not needed:
        return lines, warnings, 'pdf_layout'
    if not get_settings().pdf_ocr_fallback:
        return lines, warnings + ['解析质量警告：OCR 兜底已禁用，符号尚未核对'], 'pdf_layout'
    try:
        with TemporaryDirectory(prefix='study-pdf-') as directory:
            rendered = page.to_image(resolution=200).original
            path = Path(directory) / 'page.png'
            rendered.save(path)
            items = ocr.extract_items(path)
            merged, count = merge_ocr_lines(lines, items, page.width/rendered.width, page.height/rendered.height)
        if not items or not count:
            return lines, warnings + ['解析质量警告：OCR 兜底已执行，未恢复可确认的符号；请核对原 PDF'], 'pdf_layout'
        warnings.append(f'OCR 兜底：补齐 {count} 个区域；数学公式仍需核对原 PDF')
        final = inspect_page([], merged)
        warnings = list(dict.fromkeys(warnings + final['warnings']))
        return merged, warnings, 'ocr_fallback'
    except Exception:
        return lines, warnings + ['解析质量警告：OCR 兜底失败，已保留版面文本与符号占位，请核对原 PDF'], 'pdf_layout'

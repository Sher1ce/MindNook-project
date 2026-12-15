"""Observable PDF quality checks and local OCR recovery (no new OCR engine)."""

import re
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock

from ...config import get_settings
from . import ocr, ocr_transcription

RENDER_LOCK = RLock()

MATH_SYMBOLS = '√∫∑∏±×÷≤≥≠∞→∂π'
PUA = re.compile(r'[\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd]')
_PAGE_PREFIX = re.compile(r'^p\.\d+[:：]\s*')
_LEGACY_RADICAL = '解析质量警告：可能缺失数学符号 √，需图像核对'
OCR_BUDGET_WARNING = 'OCR 已达单次预算上限，该页待补识，已保留可用文字'


def inspect_page(chars, lines, image_count: int = 0):
    text = '\n'.join(line['text'] for line in lines)
    missing = [symbol for words, symbol in [('根号|平方根|开方', '√'), ('积分', '∫'), ('求和', '∑'), ('连乘', '∏')]
               if re.search(words, text) and symbol not in text]
    from .parsing import decode_symbol_pua
    pua_count = sum('⟦PUA:' in decode_symbol_pua(c.get('text', '')) for c in chars)
    pua_count = max(pua_count, len(PUA.findall(text)) + text.count('⟦PUA:'))
    nonempty = [line['text'].strip() for line in lines if line['text'].strip()]
    ratio = sum(len(line) <= 2 for line in nonempty) / max(1, len(nonempty))
    # Vector-only radicals are possible on formula pages. Formula density alone
    # is sufficient for an internal diagnostic, with no user-facing warning.
    math_count = sum(text.count(s) for s in '=−+∞→') + len(re.findall(r'lim|sin|cos|ln', text))
    speculative_radical_only = bool(nonempty and not missing and not pua_count
                                   and math_count >= 8 and '√' not in text)
    if speculative_radical_only:
        missing.append('√')
    visible_text = re.sub(r'⟦PUA:[0-9A-F]+⟧', '', PUA.sub('', text))
    valid_chars = sum(char.isprintable() and not char.isspace() and char != '�' for char in visible_text)
    low_text_image_page = image_count >= 1 and valid_chars < 45
    needs_ocr = low_text_image_page or (not speculative_radical_only and bool(missing or pua_count or not lines))
    warnings = []
    if missing and not speculative_radical_only:
        warnings.append('解析质量警告：正文提及但未提取到数学符号 ' + ' '.join(missing) + '，需图像核对')
    if pua_count:
        warnings.append(f'解析质量警告：{pua_count} 个未知 PUA 符号已保留可见占位')
    if len(nonempty) >= 12 and ratio > 0.55 and sum(map(len, nonempty)) / len(nonempty) < 6.0:
        warnings.append(f'解析质量警告：版面严重破碎（单/双字行占比 {ratio:.1%}）')
    return dict(
        missing_symbols=missing,
        pua_count=pua_count,
        single_char_line_ratio=ratio,
        warnings=warnings,
        speculative_radical_only=speculative_radical_only,
        low_text_image_page=low_text_image_page,
        needs_ocr=needs_ocr,
    )


def filter_actionable_warnings(warnings: list[str]) -> list[str]:
    """Drop known legacy noise and preserve meaningful warnings in source order."""
    actionable = []
    for warning in warnings:
        message = _PAGE_PREFIX.sub('', warning).strip()
        if not message or message == _LEGACY_RADICAL or message.startswith((
            '解析质量警告：单/双字行占比',
            'OCR 兜底：补齐',
            '解析质量警告：OCR 兜底已禁用',
            '解析质量警告：OCR 兜底已执行，未恢复',
        )):
            continue
        actionable.append(warning)
    return list(dict.fromkeys(actionable))


def summarize_document_warnings(pages: list) -> list[str]:
    """Summarize unresolved issues by affected page, keeping document-wide states."""
    affected = 0
    intact = 0
    reasons = set()
    states = []
    other = []
    for page in pages:
        page_reasons = {'OCR 未完成'} if page.source == 'ocr_pending' else set()
        for warning in filter_actionable_warnings(page.warnings):
            message = _PAGE_PREFIX.sub('', warning).strip()
            if message.startswith('stale：'):
                states.append(message)
            elif message == OCR_BUDGET_WARNING:
                page_reasons.add('OCR 未完成')
            elif '本地 OCR 兜底已达单次预算上限' in message:
                states.append('本地 OCR 已达单次预算上限，可按章节拆分后补识')
                page_reasons.add('OCR 未完成')
            elif 'PUA' in message or '数学符号' in message:
                page_reasons.add('符号缺失或异常')
            elif '版面严重破碎' in message:
                page_reasons.add('版面破碎')
            elif 'OCR 兜底失败' in message or '未提取到文字' in message:
                page_reasons.add('OCR 失败或缺字')
            else:
                other.append(warning)
        affected += bool(page_reasons)
        intact += bool(page.text.strip()) and not page_reasons
        reasons.update(page_reasons)

    total = len(pages)
    warnings = []
    if affected and (total < 5 or affected * 100 > total * 15 or intact * 100 < total * 85):
        warnings.append(f'共 {affected}/{total} 页存在解析异常（{"、".join(sorted(reasons))}），可核对原 PDF 或补识')
    elif not affected and other:
        warnings.append(other[0])
    if states:
        warnings.append('；'.join(dict.fromkeys(states)))
    counts = Counter(page.source for page in pages)
    if counts['ocr_pending']:
        labels = {'ocr_pending': '待 OCR', 'pdf_markdown': '原生 Markdown', 'pdf_layout': '版面提取',
                  'ocr_fallback': '本地 OCR', 'vision_ocr': 'AI 加强'}
        breakdown = '，'.join(f'{label} {counts[source]} 页' for source, label in labels.items() if counts[source])
        warnings.append(f'OCR 已达单次预算上限，可按章节拆分后补识（{breakdown}）')
    vision_warning = next((warning for warning in other if 'AI 加强' in warning), None)
    if vision_warning and vision_warning not in warnings:
        warnings.append(vision_warning)
    return warnings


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


def recover_page(page, lines, quality, ai_enhance: bool = False):
    warnings = list(quality['warnings'])
    needed = quality.get('needs_ocr', not quality.get('speculative_radical_only') and bool(
        quality['missing_symbols'] or quality['pua_count'] or not lines))
    if not needed:
        return lines, warnings, 'pdf_layout'
    local_enabled = get_settings().pdf_ocr_fallback
    if not local_enabled and not ai_enhance:
        return lines, warnings + ['解析质量警告：OCR 兜底已禁用，符号尚未核对'], 'pdf_layout'
    try:
        with TemporaryDirectory(prefix='study-pdf-') as directory:
            with RENDER_LOCK:
                longest = max(getattr(page, "width", 0), getattr(page, "height", 0), 1)
                dpi = min(200, 72 * 2400 / longest)
                rendered = page.to_image(resolution=dpi).original
                try:
                    path = Path(directory) / 'page.png'
                    rendered.save(path)
                    page_w, page_h = rendered.width, rendered.height
                finally:
                    if callable(getattr(rendered, 'close', None)):
                        rendered.close()
            if ai_enhance:
                markdown, warning = ocr_transcription.transcribe_page(path, local_fallback=False)
                if markdown:
                    return [{'text': markdown}], warnings, 'vision_ocr'
                warnings.append(warning)
            if not local_enabled:
                return lines, warnings + ['解析质量警告：OCR 兜底已禁用，符号尚未核对'], 'pdf_layout'
            items = ocr.extract_items(path)
            base_lines = [] if quality.get('low_text_image_page') else lines
            merged, count = merge_ocr_lines(base_lines, items, page.width/page_w, page.height/page_h)
        if not items or not count:
            return lines, warnings + ['解析质量警告：OCR 兜底已执行，未恢复可确认的符号；请核对原 PDF'], 'pdf_layout'
        warnings.append(f'OCR 兜底：补齐 {count} 个区域；数学公式仍需核对原 PDF')
        final = inspect_page([], merged)
        warnings = [warning for warning in warnings if not warning.startswith('解析质量警告：')]
        warnings.extend(final['warnings'])
        return merged, warnings, 'ocr_fallback'
    except (MemoryError, TimeoutError):
        raise
    except Exception:
        return lines, warnings + ['解析质量警告：OCR 兜底失败，已保留版面文本与符号占位，请核对原 PDF'], 'pdf_layout'

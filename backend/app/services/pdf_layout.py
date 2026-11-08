"""Reconstruct PDF reading order from glyph geometry, retaining uncertain symbols."""

import re
from statistics import median


def _box(items):
    boxes = [c.get('original_bbox', [c['x0'], c['top'], c['x1'], c['bottom']]) for c in items]
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _height(c):
    return max(0.1, c['bottom'] - c['top'])


def _render(items):
    output = ''
    previous = None
    for c in sorted(items, key=lambda c: (c['x0'], c['top'])):
        if previous and 'script' not in c.get('flags', []) and c['x0'] - previous['x1'] > min(_height(c), _height(previous)) * 0.35:
            output += ' '
        output += c['text']
        previous = c
    output = re.sub(r'\}\^\{', '', output)
    output = re.sub(r'\}_\{', '', output)
    output = re.sub(r' +([，；。！？])', r'\1', output)
    return output.strip()


def rebuild_lines(chars, rules=None):
    """Return logical lines in PDF points. Optional horizontal rules ground fractions.

    Never infer a radical from its radicand. Missing vector-only glyphs belong to
    the quality/OCR pass. ``_tokens`` retain geometry for partial OCR replacement.
    """
    from .parsing import decode_symbol_pua
    items = [dict(c, text=decode_symbol_pua(c.get('text', '')))
             for c in chars if c.get('text', '').strip()]
    if not items:
        return []
    h = median(_height(c) for c in items)
    main_height = median(_height(c) for c in items if _height(c) >= h)
    # Replace numerator and denominator together, before baseline clustering.
    for rule in sorted(rules or [], key=lambda r: r['x1'] - r['x0']):
        if abs(rule.get('bottom', rule['top']) - rule['top']) > 0.6:
            continue
        left, right, y = rule['x0'], rule['x1'], rule['top']
        if not 2 <= right - left <= 200:
            continue
        local = [c for c in items if c['x0'] >= left - 0.15*h and c['x1'] <= right + 0.15*h]
        upper = [c for c in local if y - 1.5*h <= (c['top'] + c['bottom'])/2 < y - 0.2*h]
        lower = [c for c in local if y + 0.2*h < (c['top'] + c['bottom'])/2 <= y + 1.5*h]
        if not upper or not lower or any(re.search(r'[\u3400-\u9fff，；。]', c['text']) for c in upper + lower):
            continue
        box = _box(upper + lower)
        token = dict(x0=box[0], x1=box[2], top=y-h/2, bottom=y+h/2,
                     text=f'({_render(upper)})/({_render(lower)})', flags=['stacked'], original_bbox=box,
                     numerator=upper, denominator=lower)
        used = {id(c) for c in upper + lower}
        items = [c for c in items if id(c) not in used] + [token]
    rows = []
    # Small glyphs are assigned after body rows, so an exponent cannot set the baseline.
    small = [c for c in items if _height(c) < main_height * 0.75 and 'stacked' not in c.get('flags', [])]
    body = [c for c in items if c not in small]
    for c in sorted(body, key=lambda c: (c['top'], c['x0'])):
        row = next((r for r in reversed(rows) if abs(median(x['top'] for x in r) - c['top']) <= h*0.35), None)
        if row is None:
            rows.append([c])
        else:
            row.append(c)
    script_groups = []
    for c in sorted(small, key=lambda c: (c['top'], c['x0'])):
        group = next((g for g in reversed(script_groups)
                      if abs(g[0]['top'] - c['top']) <= h*0.25
                      and 0 <= c['x0'] - g[-1]['x1'] <= h*0.4), None)
        if group is None:
            script_groups.append([c])
        else:
            group.append(c)
    for group in script_groups:
        box = _box(group)
        c = dict(x0=box[0], x1=box[2], top=box[1], bottom=box[3], text=_render(group))
        candidates = [(abs(c['bottom'] - median(x['bottom'] for x in r)), r) for r in rows
                      if min(x['x0'] for x in r) - h <= c['x0'] <= max(x['x1'] for x in r) + h]
        distance, row = min(candidates, key=lambda pair: pair[0]) if candidates else (999, None)
        if row is not None and distance <= main_height * 0.95:
            baseline = median(x['bottom'] for x in row)
            if abs(c['bottom'] - baseline) > h*0.15:
                c = dict(c, text=('^{' if c['bottom'] < baseline else '_{') + c['text'] + '}', flags=['script'])
                # A limit condition is centered under the entire "lim" run.
                # Anchor the grouped script after the run, not between l/i/m.
                ordered = sorted(row, key=lambda x: x['x0'])
                for index in range(len(ordered)-2):
                    run = ordered[index:index+3]
                    if ''.join(x['text'] for x in run) in {'lim', 'log', 'sin', 'cos'}:
                        center = (c['x0']+c['x1'])/2
                        if run[0]['x0'] - h*.3 <= center <= run[-1]['x1'] + h*.3:
                            c = dict(c, x0=run[-1]['x1']+0.01, x1=run[-1]['x1']+0.01)
                            break
            row.append(c)
        else:
            rows.append([c])
    rows.sort(key=lambda r: min(c['top'] for c in r))
    lines = []
    for row in rows:
        box = _box(row)
        flags = sorted({flag for c in row for flag in c.get('flags', [])})
        lines.append(dict(text=_render(row), top=box[1], bottom=box[3], bbox=box,
                          columns=[[box[0], box[2]]], flags=flags, _tokens=row))
    # Char-only callers have no drawn fraction bars. Limit inference to narrow,
    # centered mathematical rows; ordinary prose is never treated as a fraction.
    result = []
    for line in lines:
        previous = result[-1] if result else None
        if previous:
            a, b = previous['bbox'], line['bbox']
            overlap = max(0, min(a[2], b[2]) - max(a[0], b[0])) / max(0.1, min(a[2]-a[0], b[2]-b[0]))
            gap = b[1] - a[3]
            short = min(len(previous['text']), len(line['text'])) <= 3
            centered = abs((a[0]+a[2]-b[0]-b[2])/2) <= h*0.35
            math_only = not re.search(r'[\u3400-\u9fff，；。:：]', previous['text'] + line['text'])
            if 0 <= gap <= h*1.4 and overlap >= 0.6 and short:
                stacked = rules is None and centered and math_only and gap <= h*1.2
                previous['text'] = (f"({previous['text']})/({line['text']})" if stacked
                                    else previous['text'] + ' ' + line['text'])
                previous['flags'] = sorted(set(previous['flags'] + line['flags'] + ['stacked' if stacked else 'vertical_merged']))
                previous['bottom'] = b[3]
                previous['bbox'] = [min(a[0], b[0]), a[1], max(a[2], b[2]), b[3]]
                previous['_tokens'] += line['_tokens']
                continue
        result.append(line)
    return result

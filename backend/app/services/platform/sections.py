"""Section identifiers are metadata, never numeric search tokens."""

import re
import unicodedata

SECTION = re.compile(r'(?<![\d.])([1-9]\d*)\s*[.．]\s*(\d+)(?![\d.])')


def normalize_section(text):
    text = unicodedata.normalize('NFKC', text or '')
    # Prefer explicit labels; a decimal in an equation is not a section query.
    labeled = re.search(r'(?:习题|练习|§|第[一二三四五六七八九十\d]+章)\s*(\d+\s*\.\s*\d+)|(?<![\d.])(\d+\s*\.\s*\d+)\s*节', text)
    candidate = next((g for g in labeled.groups() if g), '') if labeled else text.strip()
    if not labeled and not re.fullmatch(r'\d+\s*\.\s*\d+', candidate):
        return None
    match = SECTION.search(candidate)
    return f'{int(match[1])}.{int(match[2])}' if match else None

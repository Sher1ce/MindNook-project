import re


CHINESE_STOP_WORDS = "的了是在和与及或等这那"
ENGLISH_STOP_WORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "for",
    "from", "in", "is", "it", "of", "on", "or", "that", "the", "this", "to",
    "was", "were", "with",
})


def query_terms(text: str) -> set[str]:
    """提取中文 2-gram、单字和小写英文/数字词项，过滤停用词与标点。"""
    terms = {word.lower() for word in re.findall(r"[A-Za-z0-9_]+", text)} - ENGLISH_STOP_WORDS
    for run in re.findall(r"[\u3400-\u9fff]+", text):
        # 停用字作为边界，避免跨停用字拼出原文中不存在的词项。
        for part in re.split(f"[{CHINESE_STOP_WORDS}]+", run):
            if len(part) == 1:
                terms.add(part)
            else:
                terms.update(part[index:index + 2] for index in range(len(part) - 1))
    return terms


def coverage(query: str, texts: list[str]) -> float:
    """返回候选片段中最大的 query 词项覆盖率，空查询词项或空候选返回 0。"""
    terms = query_terms(query)
    if not terms:
        return 0.0
    return max(
        (len(terms & query_terms(text)) / len(terms) for text in texts),
        default=0.0,
    )

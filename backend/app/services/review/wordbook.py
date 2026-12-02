"""Offline ECDICT lookup and deterministic word spaced repetition."""
import json
from datetime import timedelta
from difflib import get_close_matches
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import select, or_
from sqlalchemy.exc import IntegrityError

from ... import config
from ...llm import LLMError, LLMNotConfigured, get_llm
from ...models import UserWord, WordExampleCache, WordReview, now
from ...schemas import UserWordOut
from ..platform import prompts
from ..platform.concurrency import atomic_update

WORDLIST_PATH = config.BUNDLE_DIR / "backend" / "data" / "cet_words.json"
_words = None
_loaded_path = None


def load_words():
    global _words, _loaded_path
    path = Path(WORDLIST_PATH)
    if _words is None or _loaded_path != path:
        try:
            entries = json.loads(path.read_text(encoding="utf-8"))
            _words = {entry["word"].strip().lower(): {**entry, "word": entry["word"].strip().lower()}
                      for entry in entries}
        except (OSError, ValueError, KeyError, TypeError):
            _words = {}
        _loaded_path = path
    return _words


def wordlist_available():
    return bool(load_words())


def frequency(entry):
    return (entry.get("frq", 0) or float("inf"), entry["word"])


def search(q, limit=20):
    q = q.strip().lower()
    if not q:
        return []
    words = load_words()
    chinese = any("\u4e00" <= c <= "\u9fff" for c in q)
    if chinese:
        return sorted((e for e in words.values() if any(q in t for t in e["translation"])), key=frequency)[:limit]
    prefix = sorted((e for w, e in words.items() if w.startswith(q)), key=frequency)
    contains = sorted((e for w, e in words.items() if q in w and not w.startswith(q)), key=frequency)
    matches = prefix + contains
    if len(matches) < limit:
        seen = {e["word"] for e in matches}
        fuzzy = get_close_matches(q, words, n=limit, cutoff=0.7)
        matches += sorted((words[w] for w in fuzzy if w not in seen), key=frequency)
    return matches[:limit]


def lookup(word):
    return load_words().get(word.strip().lower())


def get(db, user_id, word):
    return db.scalar(select(UserWord).where(UserWord.user_id == user_id, UserWord.word == word.strip().lower()))


def normalize_word(word):
    """规范化词键；空白或超长词键返回 422。"""
    value = (word or "").strip().lower()
    if not value:
        raise HTTPException(422, "单词不能为空")
    if len(value) > 100:
        raise HTTPException(422, "单词长度不能超过 100 个字符")
    return value


def _entry_defaults(word):
    return dict(word=word, phonetic="", phonetic_uk="", phonetic_us="", pos="",
                translation=[], definition=[], levels=[], examples=[])


def _normalize_examples(items):
    """校验并规范例句：去首尾空白、限长、按英文去重，最多 2 条。"""
    if not isinstance(items, list):
        return []
    result, seen = [], set()
    for item in items:
        if not isinstance(item, dict):
            continue
        en = str(item.get("en", "") or "").strip()
        zh = str(item.get("zh", "") or "").strip()
        if not en or not zh:
            continue
        key = "".join(en.casefold().split())
        if key in seen:
            continue
        seen.add(key)
        result.append({"en": en[:300], "zh": zh[:300]})
        if len(result) == 2:
            break
    return result


def entry_out(word, in_wordbook=False, examples=None):
    entry = lookup(word)
    base = {**_entry_defaults(word), **(entry or {})}
    base["examples"] = examples if examples is not None else (
        _normalize_examples(entry.get("examples", [])) if entry else [])
    base["in_wordbook"] = in_wordbook
    return base


def resolve_examples(db, user_id, word):
    """例句优先级：本地原创例句 → 缓存 → 生词本快照 → 空数组。"""
    entry = lookup(word)
    local = _normalize_examples(entry.get("examples", [])) if entry else []
    if local:
        return local
    row = db.scalar(select(WordExampleCache).where(
        WordExampleCache.user_id == user_id, WordExampleCache.word == word))
    cached = _normalize_examples(row.examples) if row is not None else []
    if cached:
        return cached
    item = get(db, user_id, word)
    return _normalize_examples(item.examples) if item is not None else []


def resolve_examples_batch(db, user_id, words):
    """批量解析例句，避免搜索/列表逐词查库。"""
    words = list(words)
    if not words:
        return {}
    result = {}
    for word in words:
        entry = lookup(word)
        local = _normalize_examples(entry.get("examples", [])) if entry else []
        if local:
            result[word] = local
    remaining = [word for word in words if word not in result]
    if remaining:
        cache_rows = db.scalars(select(WordExampleCache).where(
            WordExampleCache.user_id == user_id, WordExampleCache.word.in_(remaining))).all()
        cache_map = {row.word: _normalize_examples(row.examples) for row in cache_rows}
        items = db.scalars(select(UserWord).where(
            UserWord.user_id == user_id, UserWord.word.in_(remaining))).all()
        item_map = {item.word: _normalize_examples(item.examples) for item in items}
        for word in remaining:
            result[word] = cache_map.get(word) or item_map.get(word) or []
    return result


def detail_out(db, user_id, word):
    word = normalize_word(word)
    entry = lookup(word)
    item = get(db, user_id, word)
    if entry is None and item is None:
        raise HTTPException(404, "本地词库没有该词" if wordlist_available() else "本地词库暂不可用，请检查词库文件")
    return entry_out(word, item is not None, resolve_examples(db, user_id, word))


def user_out(item):
    entry = entry_out(item.word, True)
    return UserWordOut(**{k: getattr(item, k) for k in (
        "word", "status", "interval_days", "ease", "due_at", "review_count",
        "correct_count", "wrong_count", "mastery")}, phonetic=entry["phonetic"],
        phonetic_uk=item.phonetic_uk or "", phonetic_us=item.phonetic_us or "",
        examples=_normalize_examples(item.examples), translation=entry["translation"],
        added_at=item.created_at)


def phonetics_for(word):
    """词条创建时尽量填充英美音标：本地词库优先，LLM 兜底，缺失留空且不阻断。"""
    entry = lookup(word)
    if entry:
        uk = str(entry.get("phonetic_uk", "") or "").strip()
        us = str(entry.get("phonetic_us", "") or "").strip()
        if uk or us:
            return dict(phonetic_uk=uk[:200], phonetic_us=us[:200])
    try:
        payload = dict(word=word, pos=(entry or {}).get("pos", ""),
                       translation=(entry or {}).get("translation", []))
        raw = json.loads(get_llm().chat([
            {"role": "system", "content": prompts.WORD_PHONETICS},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ], json_mode=True, max_tokens=200))
        return dict(phonetic_uk=str(raw.get("phonetic_uk", "") or "").strip()[:200],
                    phonetic_us=str(raw.get("phonetic_us", "") or "").strip()[:200])
    except (LLMNotConfigured, LLMError, ValueError, TypeError, KeyError):
        return dict(phonetic_uk="", phonetic_us="")


def _copy_cached_examples(db, user_id, word, item):
    row = db.scalar(select(WordExampleCache).where(
        WordExampleCache.user_id == user_id, WordExampleCache.word == word))
    if row is not None:
        item.examples = _normalize_examples(row.examples)


def add(db, user_id, word):
    word = word.strip().lower()
    item = get(db, user_id, word)
    if item is None:
        item = UserWord(user_id=user_id, word=word, due_at=now(), **phonetics_for(word))
        _copy_cached_examples(db, user_id, word, item)
        db.add(item)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            item = get(db, user_id, word)
            if item is None:
                raise
    return item


def save_examples(db, user_id, word, examples):
    """写入例句缓存并同步生词本快照，不改变复习状态。"""
    examples = _normalize_examples(examples)
    row = db.scalar(select(WordExampleCache).where(
        WordExampleCache.user_id == user_id, WordExampleCache.word == word))
    if row is None:
        db.add(WordExampleCache(user_id=user_id, word=word, examples=examples, updated_at=now()))
    else:
        row.examples = examples
        row.updated_at = now()
    item = get(db, user_id, word)
    if item is not None:
        item.examples = examples
    db.commit()


def _parse_examples(content):
    """严格解析 LLM 例句：恰好 2 条、必填、限长、英文去重。"""
    data = json.loads(content)
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = data.get("examples")
        if not isinstance(items, list):
            for key in ("items", "data", "result"):
                if isinstance(data.get(key), list):
                    items = data[key]
                    break
            else:
                items = None
    else:
        items = None
    if not isinstance(items, list):
        raise ValueError("生成内容不是例句数组")
    result, seen = [], set()
    for item in items:
        if not isinstance(item, dict):
            continue
        en = str(item.get("en", "") or "").strip()
        zh = str(item.get("zh", "") or "").strip()
        if not en or not zh:
            raise ValueError("例句或翻译为空")
        if len(en) > 300 or len(zh) > 300:
            raise ValueError("例句或翻译超长")
        key = "".join(en.casefold().split())
        if key in seen:
            raise ValueError("英文例句重复")
        seen.add(key)
        result.append({"en": en, "zh": zh})
    if len(result) != 2:
        raise ValueError("必须恰好生成 2 条例句")
    return result


def generate_examples(db, user_id, word, regenerate=False):
    """生成或复用例句；返回 (examples, cached, message)。"""
    word = normalize_word(word)
    entry = lookup(word)
    item = get(db, user_id, word)
    if entry is None and item is None:
        raise HTTPException(404, "本地词库没有该词" if wordlist_available() else "本地词库暂不可用，请检查词库文件")
    if not regenerate:
        cached = resolve_examples(db, user_id, word)
        if cached:
            return cached, True, None
    try:
        payload = dict(word=word, pos=(entry or {}).get("pos", ""),
                       translation=(entry or {}).get("translation", []),
                       definition=(entry or {}).get("definition", []))
        content = get_llm().chat([
            {"role": "system", "content": prompts.WORD_EXAMPLES},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ], json_mode=True, max_tokens=1000)
        examples = _parse_examples(content)
    except (LLMNotConfigured, LLMError, ValueError, TypeError):
        return [], False, "例句暂不可用，请稍后重试"
    save_examples(db, user_id, word, examples)
    return examples, False, None


def review(db, user_id, word, result, *, commit=True):
    if result not in {"known", "fuzzy", "forgot"}:
        raise HTTPException(422, "复习结果必须为 known、fuzzy 或 forgot")
    item = get(db, user_id, word)
    if item is None:
        if lookup(word) is None:
            raise HTTPException(404, "生词本中没有该词")
        item = UserWord(user_id=user_id, word=word.strip().lower(), due_at=now(),
                        **phonetics_for(word.strip().lower()))
        _copy_cached_examples(db, user_id, word.strip().lower(), item)
        db.add(item)
        # 初始化模型默认值，新增词条与首次复习一并提交。
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            item = get(db, user_id, word)
            if item is None:
                raise
    state = SimpleNamespace(**{field: getattr(item, field) for field in
                               ("interval_days", "ease", "correct_count", "wrong_count")})
    if result == "known":
        state.interval_days = max(1, round(state.interval_days * state.ease))
        state.ease = min(2.8, state.ease + 0.1)
        state.correct_count += 1
    elif result == "fuzzy":
        state.interval_days = max(1, round(state.interval_days * state.ease * 0.6))
    else:
        state.interval_days = 0
        state.ease = max(1.3, state.ease - 0.2)
        state.wrong_count += 1
    atomic_update(db, item, {
        "interval_days": state.interval_days, "ease": state.ease,
        "status": "mastered" if state.interval_days > 60 else "learning",
        "mastery": max(0, min(100, 50 + 10 * state.correct_count - 15 * state.wrong_count)),
        "due_at": now() + timedelta(days=state.interval_days),
    }, {"review_count": 1, "correct_count": int(result == "known"),
        "wrong_count": int(result == "forgot")})
    history = WordReview(user_id=user_id, word=item.word, result=result, interval_days=item.interval_days)
    db.add(history)
    db.flush()
    if commit:
        db.commit()
    return dict(next_due_at=item.due_at, interval_days=item.interval_days, ease=item.ease,
                status=item.status, mastery=item.mastery,
                attempt_ref={"kind": "word_review", "id": history.id, "question_key": item.word})


def due_condition(timestamp):
    return (UserWord.due_at <= timestamp) & (UserWord.status != "mastered")


def today(db, user_id, new_limit=10, review_limit=20):
    owned = set(db.scalars(select(UserWord.word).where(UserWord.user_id == user_id)))
    due = db.scalars(select(UserWord).where(UserWord.user_id == user_id, due_condition(now()))
                     .order_by(UserWord.due_at, UserWord.word).limit(review_limit)).all()
    result = [dict(word=detail_out(db, user_id, w.word), user_word=user_out(w), mode="review") for w in due]
    entries = sorted((e for w, e in load_words().items() if w not in owned), key=frequency)[:new_limit]
    return result + [dict(word=detail_out(db, user_id, e["word"]), user_word=None, mode="new") for e in entries]


def stats(db, user_id):
    timestamp = now()
    items = db.scalars(select(UserWord).where(UserWord.user_id == user_id)).all()
    words = load_words().values()
    return dict(total=len(items), due_today=sum(i.due_at <= timestamp and i.status != "mastered" for i in items),
                new_today=sum(i.created_at.date() == timestamp.date() for i in items),
                mastered=sum(i.status == "mastered" for i in items),
                cet4_total=sum("cet4" in e["levels"] for e in words),
                cet6_total=sum("cet6" in e["levels"] for e in words))


def cram_items(db, user_id, limit):
    timestamp = now()
    words = db.scalars(select(UserWord).where(UserWord.user_id == user_id,
                       or_(UserWord.due_at <= timestamp, UserWord.wrong_count > 0)).order_by(UserWord.word)).all()
    items = []
    for word in words:
        priority = 0.6 * (100 - word.mastery) + 0.4 * min(word.wrong_count, 5) / 5 * 100
        reason = f"{word.word} 已错 {word.wrong_count} 次"
        if word.due_at <= timestamp:
            reason += " · 已到期"
        items.append(dict(type="word", word=user_out(word), priority=round(priority, 1),
                          mastery=word.mastery, reason=reason + "，建议复习"))
    return sorted(items, key=lambda i: i["priority"], reverse=True)[:limit]

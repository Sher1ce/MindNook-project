"""Offline ECDICT lookup and deterministic word spaced repetition."""
import json
from datetime import timedelta
from difflib import get_close_matches
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import select, or_
from sqlalchemy.exc import IntegrityError

from .. import config
from ..models import UserWord, WordReview, now
from ..schemas import UserWordOut
from .concurrency import atomic_update

WORDLIST_PATH = config.ROOT_DIR / "backend" / "data" / "cet_words.json"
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


def entry_out(word, in_wordbook=False):
    return {**(lookup(word) or dict(word=word, phonetic="", pos="", translation=[], definition=[], levels=[])),
            "in_wordbook": in_wordbook}


def user_out(item):
    entry = entry_out(item.word, True)
    return UserWordOut(**{k: getattr(item, k) for k in (
        "word", "status", "interval_days", "ease", "due_at", "review_count",
        "correct_count", "wrong_count", "mastery")}, phonetic=entry["phonetic"],
        translation=entry["translation"], added_at=item.created_at)


def add(db, user_id, word):
    word = word.strip().lower()
    item = get(db, user_id, word)
    if item is None:
        item = UserWord(user_id=user_id, word=word, due_at=now())
        db.add(item)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            item = get(db, user_id, word)
            if item is None:
                raise
    return item


def review(db, user_id, word, result):
    if result not in {"known", "fuzzy", "forgot"}:
        raise HTTPException(422, "复习结果必须为 known、fuzzy 或 forgot")
    item = get(db, user_id, word)
    if item is None:
        if lookup(word) is None:
            raise HTTPException(404, "生词本中没有该词")
        item = UserWord(user_id=user_id, word=word.strip().lower(), due_at=now())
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
    db.add(WordReview(user_id=user_id, word=item.word, result=result, interval_days=item.interval_days))
    db.commit()
    return dict(next_due_at=item.due_at, interval_days=item.interval_days, ease=item.ease,
                status=item.status, mastery=item.mastery)


def due_condition(timestamp):
    return (UserWord.due_at <= timestamp) & (UserWord.status != "mastered")


def today(db, user_id, new_limit=10, review_limit=20):
    owned = set(db.scalars(select(UserWord.word).where(UserWord.user_id == user_id)))
    due = db.scalars(select(UserWord).where(UserWord.user_id == user_id, due_condition(now()))
                     .order_by(UserWord.due_at, UserWord.word).limit(review_limit)).all()
    result = [dict(word=entry_out(w.word, True), user_word=user_out(w), mode="review") for w in due]
    entries = sorted((e for w, e in load_words().items() if w not in owned), key=frequency)[:new_limit]
    return result + [dict(word=entry_out(e["word"]), user_word=None, mode="new") for e in entries]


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

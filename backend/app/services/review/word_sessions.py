"""复域：服务端判分、作答证据与组结算，所有修改由同一事务提交。"""
import random
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import select

from ...models import (KnowledgePoint, UserWord, WordLearningSession, WordStageQuiz,
                      WordTaskCompletion, WordGoal, now)
from . import word_plan as plans, wordbook
from ..knowledge.knowledge_evidence import add_evidence, recompute_understanding


def make_questions(words):
    entries = wordbook.load_words()
    pool = sorted({"; ".join(e["translation"]) for e in entries.values() if e.get("translation")})
    result = []
    rng = random.SystemRandom()
    for word in words:
        entry = entries.get(word)
        if not entry or not entry.get("translation"):
            raise HTTPException(503, "词库暂不可用，无法创建可靠选择题")
        answer = "; ".join(entry["translation"])
        distractors = [t for t in pool if t != answer]
        if len(distractors) < 3:
            raise HTTPException(503, "词库释义不足，无法创建四选一题目")
        options = rng.sample(distractors, 3) + [answer]
        rng.shuffle(options)
        result.append(dict(word_id=word, stem=word,
            options=[dict(key=k, text=v) for k, v in zip("ABCD", options)],
            correct_option="ABCD"[options.index(answer)]))
    return result


def session_out(db, row):
    questions = [{k: v for k, v in q.items() if k != "correct_option"} for q in row.questions]
    return dict(id=row.id, goal_id=row.goal_id, group_index=row.group_index, date=row.date,
                kind=row.kind, stage=row.stage,
                words=plans.words_out(db, row.user_id, row.words) if row.stage == "flashcard" else [],
                questions=questions, answers=row.answers, summary=row.summary,
                locks_qa=False, locks_visualization=False)


def start(db, user_id, goal_id, group_index):
    goal = plans.owned(db, WordGoal, goal_id, user_id)
    day = plans.today()
    row = db.scalar(select(WordLearningSession).where(WordLearningSession.user_id == user_id,
                    WordLearningSession.goal_id == goal.id, WordLearningSession.date == day,
                    WordLearningSession.group_index == group_index))
    if row is not None:
        return session_out(db, row)
    if not plans.quota(goal, day):
        raise HTTPException(422, "今日不安排该目标的单词任务")
    words = plans.day_words(db, user_id, goal, day)
    group = words[group_index * plans.GROUP_SIZE:(group_index + 1) * plans.GROUP_SIZE]
    if not group:
        raise HTTPException(422, "分组超出今日计划或词库已学完")
    row = WordLearningSession(user_id=user_id, goal_id=goal.id, date=day,
                              group_index=group_index, words=group)
    db.add(row)
    db.flush()
    return session_out(db, row)


def self_check(db, user_id, identity, ratings):
    row = plans.owned(db, WordLearningSession, identity, user_id)
    if set(ratings) != set(row.words):
        raise HTTPException(422, "必须对本组每个单词且仅对本组单词自评")
    if row.stage != "flashcard":
        if ratings != row.self_checks:
            raise HTTPException(409, "自评已提交，不能改变待测子集")
        return session_out(db, row)
    known = [w for w in row.words if ratings[w] == "known"]
    # Random sampling is persisted; retries never draw a new subset.
    sampled = set(random.SystemRandom().sample(known, min(2, len(known))))
    tested = [w for w in row.words if ratings[w] != "known" or w in sampled]
    row.questions = make_questions(tested)
    row.self_checks = ratings
    row.stage = "choice"
    db.flush()
    return session_out(db, row)


def word_point(db, user_id, word):
    # Stable key avoids duplicate word points across goals, weeks and processes.
    identity = str(uuid5(NAMESPACE_URL, f"study-agent:word:{len(user_id)}:{user_id}:{word}"))
    point = db.get(KnowledgePoint, identity)
    if point is None:
        point = KnowledgePoint(id=identity, user_id=user_id, name=word,
                               summary="单词词义选择题", detail="word:" + word)
        db.add(point)
        db.flush()
    if point.user_id != user_id:
        raise HTTPException(409, "单词知识点归属冲突")
    return point


def answer(db, user_id, identity, word_id, option):
    row = plans.owned(db, WordLearningSession, identity, user_id)
    previous = row.answers.get(word_id)
    if previous:
        if previous["option"] != option:
            raise HTTPException(409, "本题已提交其他选项")
        return previous
    if row.stage != "choice":
        raise HTTPException(409, "请先完成闪卡自检或会话已结束")
    question = next((q for q in row.questions if q["word_id"] == word_id), None)
    if question is None:
        raise HTTPException(422, "该词不在本次选择题子集中")
    correct = option == question["correct_option"]
    item = wordbook.get(db, user_id, word_id)
    if item is None:
        entry = wordbook.lookup(word_id) or {}
        # Local snapshot only: do not call LLM inside the transaction.
        item = UserWord(user_id=user_id, word=word_id, due_at=now(),
                        phonetic_uk=entry.get("phonetic_uk", ""), phonetic_us=entry.get("phonetic_us", ""))
        db.add(item)
        db.flush()
    review = wordbook.review(db, user_id, word_id, "known" if correct else "forgot", commit=False)
    point = word_point(db, user_id, word_id)
    evidence = add_evidence(db, point, source="lesson", dedupe_key=f"word-session:{row.id}:{word_id}",
        correct=correct, independent=True, used_hint=False, used_answer=False,
        detail=dict(kind="word", word=word_id, session_id=row.id, goal_id=row.goal_id,
                    origin_table="word_learning_sessions", origin_id=row.id,
                    question_summary=word_id, options=question["options"], option=option,
                    correct_option=question["correct_option"], attempt_ref=review["attempt_ref"]))
    recompute_understanding(db, point, backfill=False)
    result = dict(word_id=word_id, option=option, correct=correct,
                  correct_option=question["correct_option"], evidence_id=evidence.id,
                  next_due_at=review["next_due_at"].isoformat())
    row.answers = {**row.answers, word_id: result}
    db.flush()
    return result


def finish(db, user_id, identity):
    row = plans.owned(db, WordLearningSession, identity, user_id)
    if row.stage == "finished":
        return row.summary
    if row.stage != "choice" or not row.questions or len(row.answers) != len(row.questions):
        raise HTTPException(409, "请先完成本组全部选择题")
    wrong = [w for w, answer in row.answers.items() if not answer["correct"]]
    summary = dict(session_id=row.id, words_done=len(row.words), tested=len(row.questions),
                   correct_count=len(row.answers) - len(wrong), wrong_words=wrong,
                   accuracy=(len(row.answers) - len(wrong)) / len(row.answers))
    row.summary = summary
    row.stage = "finished"
    if row.kind == "group":
        completion = db.scalar(select(WordTaskCompletion).where(WordTaskCompletion.user_id == user_id,
                               WordTaskCompletion.goal_id == row.goal_id, WordTaskCompletion.date == row.date))
        if completion is None:
            completion = WordTaskCompletion(user_id=user_id, goal_id=row.goal_id, date=row.date,
                                            words_done=0, groups_done=0)
            db.add(completion)
        completion.words_done += len(row.words)
        completion.groups_done += 1
    else:
        stage = db.scalar(select(WordStageQuiz).where(WordStageQuiz.user_id == user_id,
                                                     WordStageQuiz.quiz_id == row.id))
        if stage:
            stage.status = "completed"
    db.flush()
    return summary

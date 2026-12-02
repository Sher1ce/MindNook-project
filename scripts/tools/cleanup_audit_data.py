#!/usr/bin/env python
"""清理 AI-learner 可用性审计遗留测试数据的辅助工具。

默认（不带参数或 --dry-run）只列出「疑似测试数据」候选，不删除任何内容：
  - 近 --lookback-hours 小时内加入、且单词在既定审计测试列表中的生词；
  - 近 --lookback-hours 小时内创建、题目数 <= 5 或标题为「学习自测/手动录入」的自测；
  - 近 --lookback-hours 小时内创建、同一 AI 题目下提交次数 <= 2 的写作提交。

确认后按分类显式删除（--execute 前会调用 backup_restore.py 自动备份）：
  python scripts/tools/cleanup_audit_data.py --words abbreviation,ambition --execute
  python scripts/tools/cleanup_audit_data.py --quiz-id e5fc0b7f-... --execute
  python scripts/tools/cleanup_audit_data.py --writing-submission-id 08624030-... --execute

说明:
  - 读取使用只读连接；删除在一个事务内完成，失败整批回滚。
  - 删除生词时一并删除同用户同单词的 word_reviews 记录。
  - 删除自测会按外键级联删除题目、作答记录与错题本条目。
  - 写作提交关联的 writing_tasks（AI 题目）不会自动删除，避免误删用户题目。
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import backup_restore  # noqa: E402  (同目录脚本)

ROOT = SCRIPT_DIR.parents[1]
DEFAULT_DATA_DIR = ROOT / "data"

# 依据 docs/audit/S0-usability.md 记录的可用性审计遗留生词。
AUDIT_TEST_WORDS = ("abbreviation", "ambition")
AUDIT_QUIZ_TITLES = ("学习自测", "手动录入")


# --------------------------------------------------------------------------- #
# 只读候选扫描
# --------------------------------------------------------------------------- #
def _parse_db_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _fmt_local(value: str | None) -> str:
    parsed = _parse_db_time(value)
    if parsed is None:
        return str(value or "-")
    return parsed.astimezone().strftime("%Y-%m-%d %H:%M")


def _word_candidates(connection: sqlite3.Connection, cutoff_text: str) -> list[dict]:
    rows = connection.execute(
        "SELECT id, user_id, word, status, review_count, created_at "
        "FROM user_words WHERE created_at >= ? ORDER BY created_at",
        (cutoff_text,),
    ).fetchall()
    test_words = {word.lower() for word in AUDIT_TEST_WORDS}
    candidates = []
    for row in rows:
        if row["word"].strip().lower() not in test_words:
            continue
        reviews = connection.execute(
            "SELECT count(*) FROM word_reviews WHERE lower(word) = ? AND user_id = ?",
            (row["word"].strip().lower(), row["user_id"]),
        ).fetchone()[0]
        candidates.append(
            {
                "id": row["id"],
                "user_id": row["user_id"],
                "word": row["word"],
                "status": row["status"],
                "review_count": row["review_count"],
                "created_at": row["created_at"],
                "word_review_records": reviews,
            }
        )
    return candidates


def _quiz_candidates(connection: sqlite3.Connection, cutoff_text: str) -> list[dict]:
    rows = connection.execute(
        "SELECT q.id, q.title, q.created_at, "
        "  (SELECT count(*) FROM questions qu WHERE qu.quiz_id = q.id) AS question_count, "
        "  (SELECT count(*) FROM quiz_attempts a WHERE a.quiz_id = q.id) AS attempt_count "
        "FROM quizzes q WHERE q.created_at >= ? ORDER BY q.created_at",
        (cutoff_text,),
    ).fetchall()
    candidates = []
    for row in rows:
        if row["question_count"] <= 5 or row["title"] in AUDIT_QUIZ_TITLES:
            candidates.append(
                {
                    "id": row["id"],
                    "title": row["title"],
                    "created_at": row["created_at"],
                    "question_count": row["question_count"],
                    "attempt_count": row["attempt_count"],
                }
            )
    return candidates


def _writing_candidates(connection: sqlite3.Connection, cutoff_text: str) -> list[dict]:
    rows = connection.execute(
        "SELECT s.id, s.task_id, s.type, s.level, s.word_count, s.score, s.created_at, "
        "  (SELECT count(*) FROM writing_submissions s2 WHERE s2.task_id = s.task_id) AS task_submission_count, "
        "  (SELECT t.created_at FROM writing_tasks t WHERE t.id = s.task_id) AS task_created_at, "
        "  (SELECT substr(t.prompt, 1, 60) FROM writing_tasks t WHERE t.id = s.task_id) AS task_prompt "
        "FROM writing_submissions s WHERE s.created_at >= ? ORDER BY s.created_at",
        (cutoff_text,),
    ).fetchall()
    candidates = []
    for row in rows:
        if (row["task_submission_count"] or 0) > 2:
            continue
        candidates.append(
            {
                "id": row["id"],
                "task_id": row["task_id"],
                "type": row["type"],
                "level": row["level"],
                "word_count": row["word_count"],
                "score": row["score"],
                "created_at": row["created_at"],
                "task_submission_count": row["task_submission_count"],
                "task_created_at": row["task_created_at"],
                "task_prompt": row["task_prompt"],
            }
        )
    return candidates


def collect_candidates(db_path: Path, lookback_hours: float = 24) -> dict:
    if not db_path.is_file():
        raise FileNotFoundError(f"数据库不存在：{db_path}")
    now = datetime.now(timezone.utc)
    cutoff = now.replace(tzinfo=None) - timedelta(hours=lookback_hours)
    cutoff_text = cutoff.isoformat(sep=" ", timespec="microseconds")
    connection = backup_restore.open_db_readonly(db_path)
    connection.row_factory = sqlite3.Row
    try:
        words = _word_candidates(connection, cutoff_text)
        quizzes = _quiz_candidates(connection, cutoff_text)
        writing = _writing_candidates(connection, cutoff_text)
    finally:
        connection.close()
    counts = {"words": len(words), "quizzes": len(quizzes), "writing_submissions": len(writing)}
    return {
        "mode": "dry-run",
        "lookback_hours": lookback_hours,
        "cutoff_utc": cutoff_text,
        "candidates": {"words": words, "quizzes": quizzes, "writing_submissions": writing},
        "counts": counts,
        "total": sum(counts.values()),
    }


# --------------------------------------------------------------------------- #
# 显式选择目标（删除计划）
# --------------------------------------------------------------------------- #
def _split_values(values: list[str] | None) -> list[str]:
    result: list[str] = []
    for value in values or []:
        for part in str(value).split(","):
            part = part.strip()
            if part and part not in result:
                result.append(part)
    return result


def build_plan(db_path: Path, words: list[str], quiz_ids: list[str], submission_ids: list[str]) -> dict:
    connection = backup_restore.open_db_readonly(db_path)
    connection.row_factory = sqlite3.Row
    plan: dict = {"words": [], "quizzes": [], "writing_submissions": []}
    missing = {"words": [], "quizzes": [], "writing_submissions": []}
    try:
        for word in words:
            rows = connection.execute(
                "SELECT id, user_id, word, status, review_count, created_at FROM user_words "
                "WHERE lower(word) = ? ORDER BY created_at",
                (word.lower(),),
            ).fetchall()
            if not rows:
                missing["words"].append(word)
            for row in rows:
                if any(item["id"] == row["id"] for item in plan["words"]):
                    continue
                reviews = connection.execute(
                    "SELECT count(*) FROM word_reviews WHERE lower(word) = ? AND user_id = ?",
                    (row["word"].strip().lower(), row["user_id"]),
                ).fetchone()[0]
                plan["words"].append(
                    {
                        "id": row["id"],
                        "user_id": row["user_id"],
                        "word": row["word"],
                        "created_at": row["created_at"],
                        "word_review_records": reviews,
                    }
                )
        for quiz_id in quiz_ids:
            row = connection.execute(
                "SELECT q.id, q.title, q.created_at, "
                "  (SELECT count(*) FROM questions qu WHERE qu.quiz_id = q.id) AS question_count, "
                "  (SELECT count(*) FROM quiz_attempts a WHERE a.quiz_id = q.id) AS attempt_count "
                "FROM quizzes q WHERE q.id = ?",
                (quiz_id,),
            ).fetchone()
            if row is None:
                missing["quizzes"].append(quiz_id)
                continue
            plan["quizzes"].append(dict(row))
        for submission_id in submission_ids:
            row = connection.execute(
                "SELECT s.id, s.task_id, s.type, s.level, s.word_count, s.score, s.created_at, "
                "  (SELECT count(*) FROM writing_submissions s2 WHERE s2.task_id = s.task_id) AS task_submission_count "
                "FROM writing_submissions s WHERE s.id = ?",
                (submission_id,),
            ).fetchone()
            if row is None:
                missing["writing_submissions"].append(submission_id)
                continue
            plan["writing_submissions"].append(dict(row))
    finally:
        connection.close()
    plan["missing"] = missing
    plan["total"] = sum(len(plan[key]) for key in ("words", "quizzes", "writing_submissions"))
    return plan


# --------------------------------------------------------------------------- #
# 输出
# --------------------------------------------------------------------------- #
def _print_candidate_list(result: dict) -> None:
    candidates = result["candidates"]
    counts = result["counts"]
    print(
        f"疑似测试数据候选（近 {result['lookback_hours']:g} 小时；"
        f"本地时间；仅列出，未删除）："
    )
    print(f"\n生词（{counts['words']}）：")
    for item in candidates["words"]:
        print(
            f"  - {item['word']}  id={item['id']}  加入={_fmt_local(item['created_at'])}  "
            f"复习 {item['review_count']} 次  复习记录 {item['word_review_records']} 条"
        )
    if not candidates["words"]:
        print("  （无）")
    print(f"\n自测（{counts['quizzes']}）：")
    for item in candidates["quizzes"]:
        print(
            f"  - {item['title']}  id={item['id']}  {item['question_count']} 题 / "
            f"{item['attempt_count']} 次作答  创建={_fmt_local(item['created_at'])}"
        )
    if not candidates["quizzes"]:
        print("  （无）")
    print(f"\n写作提交（{counts['writing_submissions']}）：")
    for item in candidates["writing_submissions"]:
        print(
            f"  - {item['type']}/{item['level']}  {item['word_count']} 词 {item['score']} 分  "
            f"id={item['id']}  题目={item['task_id']}（该题共 {item['task_submission_count']} 次提交）  "
            f"提交={_fmt_local(item['created_at'])}"
        )
    if not candidates["writing_submissions"]:
        print("  （无）")

    print(f"\n合计：{result['total']} 项（生词 {counts['words']}、自测 {counts['quizzes']}、"
          f"写作 {counts['writing_submissions']}）。默认不删除。")
    if result["total"]:
        print("确认后按分类执行（--execute 前会自动备份）：")
        if candidates["words"]:
            print(
                "  python scripts/tools/cleanup_audit_data.py --words "
                + ",".join(item["word"] for item in candidates["words"])
                + " --execute"
            )
        if candidates["quizzes"]:
            print(
                "  python scripts/tools/cleanup_audit_data.py --quiz-id "
                + ",".join(item["id"] for item in candidates["quizzes"])
                + " --execute"
            )
        if candidates["writing_submissions"]:
            print(
                "  python scripts/tools/cleanup_audit_data.py --writing-submission-id "
                + ",".join(item["id"] for item in candidates["writing_submissions"])
                + " --execute"
            )


def _plan_line(kind: str, item: dict) -> str:
    if kind == "words":
        return (
            f"  - {item['word']}  id={item['id']}  用户={item['user_id']}  "
            f"加入={_fmt_local(item['created_at'])}  复习记录 {item['word_review_records']} 条"
        )
    if kind == "quizzes":
        return (
            f"  - {item['title']}  id={item['id']}  {item['question_count']} 题 / "
            f"{item['attempt_count']} 次作答  创建={_fmt_local(item['created_at'])}"
        )
    return (
        f"  - {item['type']}/{item['level']}  {item['word_count']} 词 {item['score']} 分  "
        f"id={item['id']}  题目={item['task_id']}（共 {item['task_submission_count']} 次提交）  "
        f"提交={_fmt_local(item['created_at'])}"
    )


def _print_plan(plan: dict, title: str) -> None:
    print(f"{title}（共 {plan['total']} 项）：")
    for key, label in (("words", "生词"), ("quizzes", "自测"), ("writing_submissions", "写作提交")):
        print(f"{label}（{len(plan[key])}）：")
        for item in plan[key]:
            print(_plan_line(key, item))
        if not plan[key]:
            print("  （无）")


def _raise_missing(plan: dict) -> None:
    missing = plan["missing"]
    labels = {"words": "生词", "quizzes": "自测", "writing_submissions": "写作提交"}
    details = [f"{labels[key]}：{', '.join(values)}" for key, values in missing.items() if values]
    if details:
        raise LookupError("以下目标不存在，未做任何删除（" + "；".join(details) + "）")


# --------------------------------------------------------------------------- #
# 删除
# --------------------------------------------------------------------------- #
def execute_plan(db_path: Path, plan: dict) -> dict:
    connection = sqlite3.connect(db_path, timeout=20)
    deleted = {"words": [], "quizzes": [], "writing_submissions": [], "word_reviews": 0}
    try:
        connection.execute("PRAGMA busy_timeout=20000")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("BEGIN IMMEDIATE")
        for item in plan["words"]:
            cursor = connection.execute(
                "DELETE FROM word_reviews WHERE lower(word) = ? AND user_id = ?",
                (item["word"].strip().lower(), item["user_id"]),
            )
            deleted["word_reviews"] += cursor.rowcount
            cursor = connection.execute("DELETE FROM user_words WHERE id = ?", (item["id"],))
            if cursor.rowcount != 1:
                raise RuntimeError(f"删除生词失败：{item['word']} ({item['id']})")
            deleted["words"].append(item)
        for item in plan["quizzes"]:
            cursor = connection.execute("DELETE FROM quizzes WHERE id = ?", (item["id"],))
            if cursor.rowcount != 1:
                raise RuntimeError(f"删除自测失败：{item['id']}")
            deleted["quizzes"].append(item)
        for item in plan["writing_submissions"]:
            cursor = connection.execute("DELETE FROM writing_submissions WHERE id = ?", (item["id"],))
            if cursor.rowcount != 1:
                raise RuntimeError(f"删除写作提交失败：{item['id']}")
            deleted["writing_submissions"].append(item)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    return deleted


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--words", action="append", metavar="W1,W2", help="按生词删除，逗号分隔，可重复")
    parser.add_argument("--quiz-id", action="append", metavar="ID", help="按自测 ID 删除，逗号分隔，可重复")
    parser.add_argument(
        "--writing-submission-id",
        action="append",
        metavar="ID",
        help="按写作提交 ID 删除，逗号分隔，可重复",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="只列出待删除/候选清单（默认）")
    mode.add_argument("--execute", action="store_true", help="执行删除；执行前自动调用 backup_restore.py 备份")
    parser.add_argument("--lookback-hours", type=float, default=24, help="候选时间窗口，默认 24 小时")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="数据目录，默认 data/")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出")
    args = parser.parse_args(argv)
    if args.lookback_hours <= 0:
        parser.error("--lookback-hours 必须大于 0")

    data_dir = Path(args.data_dir)
    db_path = data_dir / "study.db"
    words = _split_values(args.words)
    quiz_ids = _split_values(args.quiz_id)
    submission_ids = _split_values(args.writing_submission_id)
    has_selectors = bool(words or quiz_ids or submission_ids)

    try:
        if not has_selectors:
            result = collect_candidates(db_path, args.lookback_hours)
            if args.execute:
                if args.json:
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                else:
                    _print_candidate_list(result)
                print(
                    "未指定删除分类：--execute 未执行任何删除。"
                    "请加 --words / --quiz-id / --writing-submission-id 后重试。",
                    file=sys.stderr,
                )
                return 2
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                _print_candidate_list(result)
            return 0

        plan = build_plan(db_path, words, quiz_ids, submission_ids)
        _raise_missing(plan)
        if not args.execute:
            if args.json:
                print(json.dumps({"mode": "dry-run", **plan}, ensure_ascii=False, indent=2))
            else:
                _print_plan(plan, "待删除清单（dry-run，未执行）")
                print("提示：加 --execute 才会删除；执行前会自动备份当前数据。")
            return 0

        # execute：先自动备份，再在单事务内删除。
        backup = backup_restore.create_backup(data_dir, reason="pre-cleanup")
        try:
            deleted = execute_plan(db_path, plan)
        except Exception as exc:
            raise RuntimeError(
                f"删除失败，事务已回滚；清理前备份：{backup['path']}；原因：{exc}"
            ) from exc
        summary = {
            "mode": "execute",
            "backup": backup,
            "deleted": deleted,
            "total": plan["total"],
            "word_reviews_deleted": deleted["word_reviews"],
        }
        if args.json:
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        else:
            print(
                f"已自动备份：{backup_restore.display_path(Path(backup['path']))}"
                f"（{backup_restore.human_size(backup['size'])}，{backup['file_count']} 个文件）"
            )
            _print_plan(
                {
                    "words": deleted["words"],
                    "quizzes": deleted["quizzes"],
                    "writing_submissions": deleted["writing_submissions"],
                    "total": plan["total"],
                },
                "已删除清单",
            )
            if deleted["word_reviews"]:
                print(f"同时删除 word_reviews 记录：{deleted['word_reviews']} 条")
            if deleted["writing_submissions"]:
                print("提示：写作提交关联的 writing_tasks（AI 题目）未删除。")
        return 0
    except LookupError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - CLI 统一转成中文错误
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

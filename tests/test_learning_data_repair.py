"""shared domain: repair safety and 知/复 evidence-integrity regression tests."""
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from app.models import (Chapter, Chunk, Course, CourseLesson, Document, KnowledgeEvidence,
                        KnowledgePoint, KnowledgePointQuestion, LectureBlock, Question,
                        Quiz, QuizAttempt, ReviewItem, Subject, now)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "tools"))
from repair_learning_data import FALLBACK_REASON, plan  # noqa: E402
from learning_repair_store import (apply, backup_database, connect, fingerprint,  # noqa: E402
                                    rollback, validate_paths)


@pytest.fixture
def repair_database(db_session):
    db_session.add(Subject(id="repair-subject", name="Repair course"))
    db_session.flush()
    db_session.add(Chapter(id="repair-chapter", subject_id="repair-subject", name="第一讲基础"))
    db_session.flush()
    db_session.add(Document(id="repair-document", subject_id="repair-subject", chapter_id="repair-chapter",
                            title="source", source_type="text", status="ready"))
    db_session.add(Quiz(id="repair-quiz", title="quiz", document_ids=["repair-document"]))
    db_session.flush()
    db_session.add(Chunk(id="repair-chunk", document_id="repair-document", ordinal=0,
                         text="source material", locator="1"))
    db_session.add(Question(id="repair-question", quiz_id="repair-quiz", ordinal=0, type="true_false",
                            stem="完全没有可匹配名称的题目", answer="true", source_document_id="repair-document"))
    db_session.add(KnowledgePoint(id="repair-uncalibrated", subject_id="repair-subject",
                                 name="旧点", calibrated=False, legacy_understanding_status="熟练掌握"))
    db_session.flush()
    db_session.add(ReviewItem(id="repair-review", question_id="repair-question", due_at=now() - timedelta(days=1)))
    db_session.commit()
    return Path(db_session.bind.url.database)


def db_fingerprint(path):
    with connect(path, readonly=True) as connection:
        return fingerprint(connection)


def disk_hashes(path):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (path, Path(str(path) + "-wal")) if p.exists()}


def test_dry_run_preserves_database_and_wal_and_emits_traceable_plan(repair_database):
    before = disk_hashes(repair_database)
    audit = plan(repair_database)
    assert disk_hashes(repair_database) == before
    assert audit["status"] == "dry_run"
    assert len(audit["mappings"]) == 1
    assert audit["mappings"][0]["method"] == "chapter_fallback"
    assert audit["mappings"][0]["chapter_id"] == "repair-chapter"
    assert audit["mappings"][0]["question_stem"]
    assert audit["mappings"][0]["candidates"]
    assert audit["plan"]["tasks"]
    assert all(t["reason"] and t["source"]["chunk_id"] and t["minutes"] > 0 for t in audit["plan"]["tasks"])
    old = next(row for row in audit["recalibration"] if row["point_id"] == "repair-uncalibrated")
    assert old["after"] == {"status": "没接触过", "calibrated": False}
    assert not old["evidence"] and old["reason"] and len(old["checked_tables"]) == 5


def test_apply_is_idempotent_backup_and_rollback_exact(repair_database, tmp_path):
    audit = plan(repair_database)
    original = db_fingerprint(repair_database)
    journal, backup = tmp_path / "audit.json", tmp_path / "backup.db"
    assert apply(repair_database, audit, journal, backup)["status"] == "applied"
    assert db_fingerprint(backup) == original
    second = plan(repair_database)
    assert second["changes"] == []
    assert apply(repair_database, second, journal, backup)["status"] == "noop"
    assert rollback(repair_database, journal)["status"] == "rolled_back"
    assert db_fingerprint(repair_database) == original
    assert rollback(repair_database, journal)["status"] == "already_restored"


def test_rollback_refuses_later_data_even_outside_repair_tables(repair_database, tmp_path):
    journal, backup = tmp_path / "audit.json", tmp_path / "backup.db"
    apply(repair_database, plan(repair_database), journal, backup)
    with connect(repair_database) as connection:
        connection.execute("UPDATE subjects SET name='later edit' WHERE id='repair-subject'")
        connection.commit()
    newer = db_fingerprint(repair_database)
    with pytest.raises(ValueError, match="protect subsequent"):
        rollback(repair_database, journal)
    assert db_fingerprint(repair_database) == newer


def test_apply_refuses_stale_plan(repair_database, tmp_path):
    audit = plan(repair_database)
    with connect(repair_database) as connection:
        connection.execute("UPDATE subjects SET name='later edit' WHERE id='repair-subject'")
        connection.commit()
    with pytest.raises(ValueError, match="changed since planning"):
        apply(repair_database, audit, tmp_path / "audit.json", tmp_path / "backup.db")
    assert not (tmp_path / "backup.db").exists()


def test_real_quiz_evidence_keeps_hint_answer_and_unknown_independence(repair_database, db_session):
    db_session.add(KnowledgePointQuestion(knowledge_point_id="repair-uncalibrated", question_id="repair-question"))
    for identifier, flags in [("independent", {"independent": True}), ("hint", {"used_hint": True}),
                              ("revealed", {"used_answer": True}), ("unknown", {})]:
        db_session.add(QuizAttempt(id=identifier, quiz_id="repair-quiz", score=1,
            answers={"repair-question": "true"}, results=[{"question_id": "repair-question", "correct": True, **flags}]))
    db_session.commit()
    audit = plan(repair_database)
    rows = next(row for row in audit["recalibration"] if row["point_id"] == "repair-uncalibrated")
    evidence = {row["origin_id"]: row for row in rows["evidence"]}
    assert set(evidence) == {"independent", "hint", "revealed", "unknown"}
    assert evidence["independent"]["independent"] is True
    assert evidence["hint"]["used_hint"] and evidence["hint"]["independent"] is False
    assert evidence["revealed"]["used_answer"] and evidence["revealed"]["independent"] is False
    assert evidence["unknown"]["independent"] is None
    assert rows["after"] == {"status": "能独立做", "calibrated": False}
    assert all(row["dedupe_key"].startswith("quiz:") for row in evidence.values())


def test_fallback_mapping_never_certifies_quiz_success(repair_database, db_session):
    db_session.add(QuizAttempt(id="unmapped-success", quiz_id="repair-quiz", score=1,
        answers={"repair-question": "true"}, results=[{"question_id": "repair-question", "correct": True,
                                                     "independent": True}]))
    db_session.commit()
    audit = plan(repair_database)
    fallback = next(row for row in audit["recalibration"] if row["point_id"] != "repair-uncalibrated")
    assert fallback["after"]["status"] != "能独立做"
    assert fallback["after"]["calibrated"] is False
    assert fallback["reason"] == FALLBACK_REASON
    assert all(row["independent"] is not True for row in fallback["evidence"])


def test_existing_chapter_evidence_is_preserved_when_adding_uncertain_question(repair_database, db_session):
    point = KnowledgePoint(id="existing-chapter", subject_id="repair-subject", name="第一讲基础")
    db_session.add(point)
    db_session.flush()
    db_session.add(KnowledgeEvidence(id="real-certified", knowledge_point_id=point.id,
        source="quiz", correct=True, independent=True, dedupe_key="real-old-answer", detail={"original": True}))
    db_session.commit()
    audit = plan(repair_database)
    assert not any(row["table"] == "knowledge_evidence" and row["id"] == "real-certified" for row in audit["changes"])


def test_repeated_repair_keeps_later_answers_to_uncertain_mapping_uncertified(repair_database, db_session, tmp_path):
    apply(repair_database, plan(repair_database), tmp_path / "audit.json", tmp_path / "backup.db")
    db_session.add(QuizAttempt(id="later-answer", quiz_id="repair-quiz", score=1,
        answers={"repair-question": "true"}, results=[{"question_id": "repair-question", "correct": True,
                                                     "independent": True}]))
    db_session.commit()
    audit = plan(repair_database)
    fallback = next(row for row in audit["recalibration"] if row["reason"] == FALLBACK_REASON)
    answer = next(row for row in fallback["evidence"] if row["origin_id"] == "later-answer")
    assert answer["independent"] is None
    assert fallback["after"] == {"status": "能跟做", "calibrated": False}


def test_fallback_without_old_marker_recovers_uncertain_link_and_preserves_certified_evidence(repair_database, db_session):
    point = KnowledgePoint(id="old-fallback", subject_id="repair-subject", name="第一讲基础",
                           calibrated=False, status_reason=FALLBACK_REASON)
    db_session.add(point)
    db_session.flush()
    db_session.add(KnowledgePointQuestion(knowledge_point_id=point.id, question_id="repair-question"))
    db_session.add(KnowledgeEvidence(id="real-certified", knowledge_point_id=point.id,
        question_id="repair-question", source="quiz", correct=True, independent=True,
        dedupe_key="real-old-answer", detail={"original": True}))
    db_session.add(QuizAttempt(id="new-replay", quiz_id="repair-quiz", score=1,
        answers={"repair-question": "true"}, results=[{"question_id": "repair-question", "correct": True,
                                                     "independent": True}]))
    db_session.commit()
    audit = plan(repair_database)
    fallback = next(row for row in audit["recalibration"] if row["point_id"] == point.id)
    replayed = next(row for row in fallback["evidence"] if row["origin_id"] == "new-replay")
    assert replayed["independent"] is None
    assert not any(row["table"] == "knowledge_evidence" and row["id"] == "real-certified"
                   for row in audit["changes"])


def test_current_block_uses_same_subject_concept_and_only_lesson_mapping(repair_database, db_session):
    db_session.add(KnowledgePoint(id="place-value", subject_id="repair-subject", name="位权概念"))
    db_session.add(Course(id="repair-course", subject_id="repair-subject", title="course", source_document_ids=["repair-document"]))
    db_session.flush()
    db_session.add(CourseLesson(id="repair-lesson", course_id="repair-course", title="lesson"))
    db_session.flush()
    db_session.add(LectureBlock(id="repair-block", course_id="repair-course", lesson_id="repair-lesson",
        order_index=0, title="位权", content_md="位置权重", source_doc_ids=["repair-document"],
        questions=[{"id": "block-q", "stem": "位权是多少", "difficulty": "easy"}]))
    db_session.commit()
    audit = plan(repair_database)
    mapping = next(m for m in audit["mappings"] if m["origin_table"] == "lecture_blocks")
    assert mapping["point_id"] == "place-value" and mapping["uncertain"] is False
    assert not any(row["table"] == "lecture_blocks" for row in audit["changes"])
    assert any(row["table"] == "lesson_points" for row in audit["changes"])


@pytest.mark.parametrize("alias", [False, True])
def test_cli_rejects_output_database_collision_from_other_cwd(repair_database, tmp_path, alias):
    output = repair_database
    if alias:
        output = tmp_path / "alias.db"
        output.hardlink_to(repair_database)
    before = db_fingerprint(repair_database)
    script = Path(__file__).resolve().parents[1] / "scripts" / "tools" / "repair_learning_data.py"
    completed = subprocess.run([sys.executable, str(script), "--db", str(repair_database), "--output", str(output)],
                               cwd=tmp_path, capture_output=True, text=True)
    assert completed.returncode != 0 and "Paths must be distinct" in completed.stderr
    assert db_fingerprint(repair_database) == before


def test_audit_is_json_serializable(repair_database):
    assert json.loads(json.dumps(plan(repair_database), ensure_ascii=False))["status"] == "dry_run"


def test_backup_database_snapshots_source_and_refuses_overwrite(repair_database, tmp_path):
    destination = tmp_path / "backups" / "snapshot.db"
    assert backup_database(repair_database, destination) == destination
    assert db_fingerprint(destination) == db_fingerprint(repair_database)
    with pytest.raises(ValueError, match="already exists"):
        backup_database(repair_database, destination)


def test_cli_apply_defaults_pre_execution_backup_to_backup_dir(repair_database, tmp_path):
    journal, backup_dir = tmp_path / "audit.json", tmp_path / "backups"
    script = Path(__file__).resolve().parents[1] / "scripts" / "tools" / "repair_learning_data.py"
    command = [sys.executable, str(script), "--db", str(repair_database), "--apply",
               "--journal", str(journal), "--backup-dir", str(backup_dir)]
    original = db_fingerprint(repair_database)
    first = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True)
    assert first.returncode == 0, first.stderr
    assert json.loads(first.stdout.splitlines()[-1])["status"] == "applied"
    first_backups = sorted(backup_dir.glob("learning-repair-*.db"))
    assert len(first_backups) == 1
    assert db_fingerprint(first_backups[0]) == original
    repaired = db_fingerprint(repair_database)
    assert repaired != original
    second = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True)
    assert second.returncode == 0, second.stderr
    payload = json.loads(second.stdout.splitlines()[-1])
    assert payload["status"] == "noop"
    assert Path(payload["backup"]).exists()
    second_backups = sorted(backup_dir.glob("learning-repair-*.db"))
    assert len(second_backups) == 2
    assert db_fingerprint(Path(payload["backup"])) == repaired


@pytest.mark.parametrize("collision", ["temporary", "wal", "shm", "journal", "backup_wal", "artifact_alias"])
def test_derived_artifact_paths_cannot_overwrite_sqlite_files(tmp_path, collision):
    database = tmp_path / "source.db"
    options = {"output": tmp_path / "safe.json", "journal": tmp_path / "audit.json", "backup": tmp_path / "backup.db"}
    if collision == "temporary":
        database = tmp_path / "source.db.tmp"
        options["output"] = tmp_path / "source.db"
    elif collision in {"wal", "shm", "journal"}:
        options["output"] = Path(str(database) + "-" + collision)
    elif collision == "backup_wal":
        options["backup"] = Path(str(database) + "-wal")
    else:
        options["journal"] = options["output"]
    with pytest.raises(ValueError, match="Paths must be distinct"):
        validate_paths(database, **options)

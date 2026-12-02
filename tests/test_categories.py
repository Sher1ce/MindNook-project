"""资域：分类树、隔离、迁移与保守反向操作的离线回归。"""
import copy
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select, text

from app import db
from app.models.category_models import Category, CategoryMigration
from app.config import get_settings
from app.models import Chapter, Course, Document, Subject

BASE = "/api/categories"


def category(client, name="根", parent_id=None, **values):
    response = client.post(BASE, json={"name": name, "parent_id": parent_id, **values})
    assert response.status_code == 200, response.text
    return response.json()


def subject(client, name="数学"):
    response = client.post("/api/subjects", json={"name": name})
    assert response.status_code == 200, response.text
    return response.json()


def proposal(subject_id=None):
    return {"version": 1, "nodes": [
        {"key": "a", "name": "理科"}, {"key": "b", "name": "数学", "parent_key": "a"},
    ], "assignments": ([{"subject_id": subject_id, "category_key": "b"}] if subject_id else [])}


def apply(client, value):
    return client.post(BASE + "/migration/apply", json={"proposal": value})


def counts():
    with db.SessionLocal() as session:
        return tuple(session.scalar(select(func.count()).select_from(model))
                     for model in (Category, CategoryMigration))


def test_crud_assignment_and_legacy_ids(client):
    root = category(client, note="note", sort=3)
    child = category(client, "子", root["id"])
    target = subject(client)
    response = client.post(BASE + "/assign", json={"subject_id": target["id"], "category_id": child["id"]})
    assert response.status_code == 200
    assert client.get("/api/subjects").json()[0]["category_id"] == child["id"]
    patched = client.patch(BASE + f'/{child["id"]}', json={"name": "改名", "note": "说明", "sort": -5})
    assert patched.json()["name"] == "改名"
    assert patched.json()["updated_at"] > child["updated_at"]
    moved = client.post(BASE + f'/{child["id"]}/move', json={"parent_id": None})
    assert moved.json()["parent_id"] is None
    assert client.delete(BASE + f'/{child["id"]}').status_code == 409
    assert client.post(BASE + "/assign", json={"subject_id": target["id"], "category_id": None}).status_code == 200
    assert client.delete(BASE + f'/{child["id"]}').status_code == 200
    assert client.get("/api/subjects").json()[0]["id"] == target["id"]


def test_tree_counts_depth_paging_and_lazy_loading(client):
    root = category(client, "a", sort=0)
    child = category(client, "b", root["id"])
    category(client, "c", child["id"])
    second = category(client, "d", sort=1)
    target = subject(client)
    client.post(BASE + "/assign", json={"subject_id": target["id"], "category_id": child["id"]})
    with db.SessionLocal() as session:
        session.add_all([Document(subject_id=target["id"], title="资料", source_type="text"),
                         Course(subject_id=target["id"], title="课程"),
                         Document(user_id="other", subject_id=target["id"], title="私密", source_type="text")])
        session.commit()
    page = client.get(BASE + "/tree", params={"depth": 1, "limit": 1, "include_counts": True}).json()
    node = page["items"][0]
    assert page["total"] == 2 and page["has_more"] and page["next_offset"] == 1
    assert node["children"] == [] and node["children_truncated"]
    assert (node["subject_count"], node["doc_count"], node["course_count"]) == (1, 1, 1)
    assert node["direct_subject_count"] == 0
    assert client.get(BASE + "/tree?offset=1&limit=1").json()["items"][0]["id"] == second["id"]
    lazy = client.get(BASE + "/tree", params={"parent_id": root["id"], "depth": 2}).json()
    assert lazy["items"][0]["id"] == child["id"]
    assert len(lazy["items"][0]["children"]) == 1
    bounded = client.get(BASE + "/tree?depth=12&max_nodes=2").json()
    assert bounded["node_count"] == 2 and bounded["truncated"]


@pytest.mark.parametrize("payload", [{"name": " "}, {"name": ""}, {"name": "x", "user_id": "other"}])
def test_invalid_create(client, payload):
    assert client.post(BASE, json=payload).status_code == 422


@pytest.mark.parametrize("field", ["name", "sort"])
def test_patch_null_rejected(client, field):
    root = category(client)
    assert client.patch(BASE + f'/{root["id"]}', json={field: None}).status_code == 422


def test_sibling_casefold_conflicts_and_distinct_parents(client):
    first = category(client, "Alpha")
    assert client.post(BASE, json={"name": " alpha "}).status_code == 409
    category(client, "Straße", first["id"])
    assert client.post(BASE, json={"name": "STRASSE", "parent_id": first["id"]}).status_code == 409
    second = category(client, "Beta")
    leaf = category(client, "Straße", second["id"])
    assert client.post(BASE + f'/{leaf["id"]}/move', json={"parent_id": first["id"]}).status_code == 409
    assert client.patch(BASE + f'/{second["id"]}', json={"name": "ALPHA"}).status_code == 409


def test_cycle_and_subtree_height_configurable(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "category_max_depth", 3)
    a = category(client, "a")
    b = category(client, "b", a["id"])
    c = category(client, "c", b["id"])
    for destination in (a["id"], b["id"], c["id"]):
        assert client.post(BASE + f'/{a["id"]}/move', json={"parent_id": destination}).status_code == 409
    assert client.post(BASE, json={"name": "too deep", "parent_id": c["id"]}).status_code == 409
    other = category(client, "other")
    assert client.post(BASE + f'/{a["id"]}/move', json={"parent_id": other["id"]}).status_code == 409
    assert client.get(BASE + "/tree?depth=4").status_code == 422
    monkeypatch.setattr(get_settings(), "category_max_depth", 4)
    assert client.post(BASE + f'/{a["id"]}/move', json={"parent_id": other["id"]}).status_code == 200


def test_force_promotes_children_subjects_and_preserves_chapters(client):
    root = category(client, "root")
    removed = category(client, "removed", root["id"])
    child = category(client, "child", removed["id"])
    target = subject(client)
    with db.SessionLocal() as session:
        chapter = Chapter(name="章", subject_id=target["id"])
        session.add(chapter)
        session.commit()
        chapter_id = chapter.id
    client.post(BASE + "/assign", json={"subject_id": target["id"], "category_id": removed["id"]})
    assert client.delete(BASE + f'/{removed["id"]}').status_code == 409
    result = client.delete(BASE + f'/{removed["id"]}?force=true')
    assert result.status_code == 200
    assert result.json()["promoted_subjects"] == result.json()["promoted_categories"] == 1
    with db.SessionLocal() as session:
        assert session.get(Category, child["id"]).parent_id == root["id"]
        assert session.get(Subject, target["id"]).category_id == root["id"]
        assert session.get(Chapter, chapter_id).subject_id == target["id"]


def test_force_root_detaches_subject_and_conflict_is_atomic(client):
    root = category(client, "root")
    child = category(client, "same", root["id"])
    existing = category(client, "same")
    target = subject(client)
    client.post(BASE + "/assign", json={"subject_id": target["id"], "category_id": root["id"]})
    assert client.delete(BASE + f'/{root["id"]}?force=true').status_code == 409
    with db.SessionLocal() as session:
        assert session.get(Category, child["id"]).parent_id == root["id"]
        assert session.get(Subject, target["id"]).category_id == root["id"]
    assert client.delete(BASE + f'/{existing["id"]}').status_code == 200
    assert client.delete(BASE + f'/{root["id"]}?force=true').status_code == 200
    assert client.get("/api/subjects").json()[0]["category_id"] is None


@pytest.mark.parametrize("operation", ["patch", "move", "delete", "tree", "create_parent", "assign_category", "assign_subject"])
def test_cross_user_resources_are_404(client, operation):
    local = category(client)
    target = subject(client)
    with db.SessionLocal() as session:
        foreign = Category(user_id="other", name="secret")
        foreign_subject = Subject(user_id="other", name="secret")
        session.add_all([foreign, foreign_subject])
        session.commit()
        fid, sid = foreign.id, foreign_subject.id
    requests = {
        "patch": lambda: client.patch(BASE + f"/{fid}", json={"name": "attack"}),
        "move": lambda: client.post(BASE + f'/{local["id"]}/move', json={"parent_id": fid}),
        "delete": lambda: client.delete(BASE + f"/{fid}?force=true"),
        "tree": lambda: client.get(BASE + "/tree", params={"parent_id": fid}),
        "create_parent": lambda: client.post(BASE, json={"name": "attack", "parent_id": fid}),
        "assign_category": lambda: client.post(BASE + "/assign", json={"subject_id": target["id"], "category_id": fid}),
        "assign_subject": lambda: client.post(BASE + "/assign", json={"subject_id": sid, "category_id": local["id"]}),
    }
    assert requests[operation]().status_code == 404
    tree = client.get(BASE + "/tree").json()
    assert "secret" not in str(tree)


def test_preview_is_readonly_deterministic_and_scoped(client):
    target = subject(client)
    with db.SessionLocal() as session:
        session.add_all([Course(title="微积分", subject_id=target["id"]),
                         Document(title="导数", subject_id=target["id"], source_type="text"),
                         Subject(user_id="other", name="私密学科"),
                         Course(user_id="other", title="私密课程", subject_id=target["id"])])
        session.commit()
    before = counts()
    preview = client.post(BASE + "/migration/preview")
    assert preview.status_code == 200
    repeated = client.post(BASE + "/migration/preview").json()
    assert preview.json()["proposal"]["nodes"] == repeated["proposal"]["nodes"]
    assert preview.json()["proposal"]["revision"] != repeated["proposal"]["revision"]
    assert counts() == before
    assert "私密" not in str(preview.json())
    assert len(preview.json()["proposal"]["nodes"]) == 2
    assert all(0 <= node["confidence"] <= 1 for node in preview.json()["proposal"]["nodes"])
    assert apply(client, preview.json()["proposal"]).status_code == 200


def test_apply_idempotent_and_rollback_restores_only_category(client):
    target = subject(client)
    with db.SessionLocal() as session:
        chapter = Chapter(subject_id=target["id"], name="章")
        session.add(chapter)
        session.commit()
        chapter_id = chapter.id
    value = proposal(target["id"])
    first = apply(client, value)
    assert first.status_code == 200, first.text
    repeated = apply(client, copy.deepcopy(value))
    assert repeated.json()["migration_id"] == first.json()["migration_id"]
    assert repeated.json()["idempotent"] and counts() == (2, 1)
    # Legacy business edits survive rollback because no old fields are overwritten.
    assert client.patch("/api/subjects/" + target["id"], json={"name": "新数学"}).status_code == 200
    reverted = client.post(BASE + "/migration/rollback")
    assert reverted.status_code == 200, reverted.text
    assert counts() == (0, 1)
    with db.SessionLocal() as session:
        saved = session.get(Subject, target["id"])
        assert saved.category_id is None and saved.name == "新数学"
        assert session.get(Chapter, chapter_id).subject_id == target["id"]
    again = client.post(BASE + "/migration/rollback", json={"migration_id": first.json()["migration_id"]})
    assert again.json()["idempotent"]
    assert apply(client, value).status_code == 409


@pytest.mark.parametrize("mutation", ["rename", "move", "new_child", "new_subject", "reassign", "delete"])
def test_rollback_refuses_later_edits_atomically(client, mutation):
    target = subject(client)
    applied = apply(client, proposal(target["id"])).json()
    root, child = applied["category_ids"]["a"], applied["category_ids"]["b"]
    if mutation == "rename":
        client.patch(BASE + f"/{child}", json={"note": "后续备注"})
    elif mutation == "move":
        client.post(BASE + f"/{child}/move", json={"parent_id": None})
    elif mutation == "new_child":
        category(client, "后加", child)
    elif mutation == "new_subject":
        other = subject(client, "后加学科")
        client.post(BASE + "/assign", json={"subject_id": other["id"], "category_id": root})
    elif mutation == "reassign":
        client.post(BASE + "/assign", json={"subject_id": target["id"], "category_id": None})
    elif mutation == "delete":
        client.delete(BASE + f"/{child}?force=true")
    before = counts()
    response = client.post(BASE + "/migration/rollback", json={"migration_id": applied["migration_id"]})
    assert response.status_code == 409, response.text
    assert counts() == before
    with db.SessionLocal() as session:
        assert session.get(CategoryMigration, applied["migration_id"]).status == "applied"


@pytest.mark.parametrize("malice", ["foreign_subject", "foreign_expected", "extra_owner", "foreign_parent"])
def test_malicious_proposals_cannot_cross_user(client, malice):
    target = subject(client)
    with db.SessionLocal() as session:
        foreign = Subject(user_id="other", name="私密")
        foreign_category = Category(user_id="other", name="私密")
        session.add_all([foreign, foreign_category])
        session.commit()
        sid, cid = foreign.id, foreign_category.id
    value = proposal(target["id"])
    expected_status = 404
    if malice == "foreign_subject":
        value["assignments"][0]["subject_id"] = sid
    elif malice == "foreign_expected":
        value["assignments"][0]["expected_category_id"] = cid
    elif malice == "extra_owner":
        value["nodes"][0]["user_id"] = "other"
        expected_status = 422
    else:
        value["nodes"][0]["parent_key"] = cid
        expected_status = 422
    before = counts()
    assert apply(client, value).status_code == expected_status
    assert counts() == before


@pytest.mark.parametrize("problem", ["cycle", "missing_parent", "duplicate_key", "duplicate_name", "duplicate_subject", "stale", "deep"])
def test_invalid_migration_is_atomic(client, problem, monkeypatch):
    target = subject(client)
    value = proposal(target["id"])
    if problem == "cycle":
        value["nodes"][0]["parent_key"] = "b"
    elif problem == "missing_parent":
        value["nodes"][1]["parent_key"] = "missing"
    elif problem == "duplicate_key":
        value["nodes"][1]["key"] = "a"
    elif problem == "duplicate_name":
        value["nodes"][1].update(parent_key=None, name="理科")
    elif problem == "duplicate_subject":
        value["assignments"] *= 2
    elif problem == "stale":
        root = category(client)
        client.post(BASE + "/assign", json={"subject_id": target["id"], "category_id": root["id"]})
    elif problem == "deep":
        monkeypatch.setattr(get_settings(), "category_max_depth", 1)
    before = counts()
    assert apply(client, value).status_code in {409, 422}
    assert counts() == before


def test_injected_mid_apply_failure_rolls_back(client, monkeypatch):
    from app.services.materials import category_migration
    target = subject(client)
    original = category_migration.category_snapshot

    def fail(row):
        original(row)
        raise RuntimeError("simulated snapshot failure after inserts and assignment")

    monkeypatch.setattr(category_migration, "category_snapshot", fail)
    with pytest.raises(RuntimeError, match="simulated snapshot failure"):
        apply(client, proposal(target["id"]))
    assert counts() == (0, 0)
    with db.SessionLocal() as session:
        assert session.get(Subject, target["id"]).category_id is None


def test_foreign_migration_is_404_and_rollback_scoped(client, monkeypatch):
    migration_id = apply(client, proposal()).json()["migration_id"]
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.post(BASE + "/migration/rollback", json={"migration_id": migration_id}).status_code == 404
    assert client.post(BASE + "/migration/rollback").status_code == 404
    assert client.get(BASE + "/tree").json()["items"] == []


def test_concurrent_moves_do_not_create_cycle(client):
    a, b = category(client, "a"), category(client, "b")
    def move(pair):
        source, destination = pair
        return client.post(BASE + f'/{source["id"]}/move', json={"parent_id": destination["id"]}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(move, [(a, b), (b, a)]))
    assert statuses == [200, 409]
    assert client.get(BASE + "/tree").status_code == 200


def test_concurrent_root_creation_and_apply_are_idempotent(client):
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: client.post(BASE, json={"name": "same"}).status_code, range(2)))
    assert sorted(statuses) == [200, 409]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: apply(client, proposal()).json(), range(2)))
    assert len({item["migration_id"] for item in responses}) == 1
    assert sorted(item["idempotent"] for item in responses) == [False, True]


def test_init_db_migrates_old_subject_schema_idempotently(client):
    # Preserve a real legacy FK chain while simulating the pre-S2 subjects schema.
    old = subject(client, "旧学科")
    with db.SessionLocal() as session:
        chapter = Chapter(id="legacy-chapter", subject_id=old["id"], name="旧章节")
        session.add(chapter)
        session.flush()
        session.add_all([Document(id="legacy-doc", subject_id=old["id"], chapter_id=chapter.id,
                                  title="旧资料", source_type="text"),
                         Course(id="legacy-course", subject_id=old["id"], title="旧课程")])
        session.commit()
    with db.engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.exec_driver_sql("DROP TABLE subjects")
        connection.exec_driver_sql("CREATE TABLE subjects (id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(100), "
                                   "created_at DATETIME, name VARCHAR(100), description TEXT, color VARCHAR(20), icon VARCHAR(8))")
        connection.execute(text("INSERT INTO subjects VALUES (:id, 'local', '2026-01-01', '旧学科', NULL, '#fff', 'x')"), {"id": old["id"]})
        connection.commit()
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
    db.init_db()
    db.init_db()
    with db.SessionLocal() as session:
        assert session.get(Subject, old["id"]).category_id is None
        assert session.get(Subject, old["id"]).name == "旧学科"
        assert session.get(Chapter, "legacy-chapter").subject_id == old["id"]
        assert session.get(Document, "legacy-doc").chapter_id == "legacy-chapter"
        assert session.get(Course, "legacy-course").subject_id == old["id"]
        assert session.execute(text("PRAGMA foreign_key_check")).all() == []
        assert session.scalar(text("PRAGMA integrity_check")) == "ok"
        foreign_keys = session.execute(text("PRAGMA foreign_key_list(subjects)")).all()
        assert any(row[2] == "categories" and row[3] == "category_id" for row in foreign_keys)


def test_limits_and_batch_assignment_are_atomic(client, monkeypatch):
    root = category(client)
    first, second = subject(client, "a"), subject(client, "b")
    response = client.post(BASE + "/assign", json={"subject_ids": [first["id"], "missing"], "category_id": root["id"]})
    assert response.status_code == 404
    assert all(item["category_id"] is None for item in client.get("/api/subjects").json())
    assert client.post(BASE + "/assign", json={"subject_ids": [first["id"], second["id"]], "category_id": root["id"]}).status_code == 200
    assert client.post(BASE + "/assign", json={}).status_code == 422
    monkeypatch.setattr(get_settings(), "category_max_total", 1)
    assert client.post(BASE, json={"name": "overflow"}).status_code == 413
    monkeypatch.setattr(get_settings(), "category_max_nodes", 1)
    assert client.get(BASE + "/tree?max_nodes=2").status_code == 422


def test_note_null_and_subject_filter_paging(client):
    root = category(client, note="待清空")
    assert client.patch(BASE + f'/{root["id"]}', json={"note": None}).json()["note"] is None
    first, second, third = subject(client, "a"), subject(client, "b"), subject(client, "c")
    for item in (first, second):
        client.post(BASE + "/assign", json={"subject_id": item["id"], "category_id": root["id"]})
    filtered = client.get("/api/subjects", params={"category_id": root["id"], "offset": 1, "limit": 1}).json()
    assert len(filtered) == 1 and filtered[0]["id"] == second["id"]
    assert client.get("/api/subjects?uncategorized=true").json()[0]["id"] == third["id"]
    assert client.get("/api/subjects?category_id=missing").status_code == 404
    assert client.get("/api/subjects", params={"category_id": root["id"], "uncategorized": True}).status_code == 422


def test_fresh_preview_after_rollback_can_apply(client):
    subject(client)
    first = client.post(BASE + "/migration/preview").json()["proposal"]
    result = apply(client, first)
    assert result.status_code == 200
    assert client.post(BASE + "/migration/rollback").status_code == 200
    assert apply(client, first).status_code == 409
    fresh = client.post(BASE + "/migration/preview").json()["proposal"]
    assert fresh["revision"] != first["revision"]
    reapplied = apply(client, fresh)
    assert reapplied.status_code == 200
    assert apply(client, fresh).json()["idempotent"]
    assert counts() == (1, 2)


def test_preview_respects_remaining_capacity_and_evidence_limits(client, monkeypatch):
    root = category(client)
    target = subject(client)
    with db.SessionLocal() as session:
        session.add_all([Document(title=f"资料{i}", subject_id=target["id"], source_type="text") for i in range(15)])
        session.add_all([Course(title=f"课程{i}", subject_id=target["id"]) for i in range(15)])
        session.commit()
    monkeypatch.setattr(get_settings(), "category_max_total", 2)
    response = client.post(BASE + "/migration/preview").json()
    assert len(response["proposal"]["nodes"]) == 1
    evidence = response["proposal"]["nodes"][0]["evidence"]
    assert len([item for item in evidence if item["kind"] == "document"]) == 10
    assert next(item["count"] for item in evidence if item["kind"] == "document_count") == 15
    assert apply(client, response["proposal"]).status_code == 200
    assert client.post(BASE + "/migration/preview").json()["proposal"]["nodes"] == []
    assert client.get(BASE + "/tree?max_nodes=1").json()["node_count"] == 1
    assert root["id"]


def test_tree_returns_counts_without_subject_arrays(client):
    root = category(client)
    with db.SessionLocal() as session:
        session.add_all([Subject(name=f"学科{i}", category_id=root["id"]) for i in range(100)])
        session.commit()
    response = client.get(BASE + "/tree?depth=1&max_nodes=1&include_counts=true").json()
    assert response["node_count"] == 1 and response["items"][0]["subject_count"] == 100
    assert "subjects" not in response["items"][0] and "unassigned_subjects" not in response


def test_s2_column_migration_failure_prevents_startup(client, monkeypatch):
    from sqlalchemy.exc import OperationalError
    original = db.engine.dialect.do_execute

    def fail(cursor, statement, parameters, context=None):
        if "CREATE INDEX IF NOT EXISTS ix_subjects_category_id" in statement:
            raise OperationalError(statement, parameters, RuntimeError("index denied"))
        return original(cursor, statement, parameters, context)

    monkeypatch.setattr(db.engine.dialect, "do_execute", fail)
    with pytest.raises(OperationalError, match="index denied"):
        db.init_db()


def test_standalone_mistake_cli_registers_categories_metadata():
    environment = {**os.environ, "PYTHONPATH": os.path.abspath("backend")}
    code = ("from app.services.review import mistake_migration; from sqlalchemy import create_engine; "
            "mistake_migration.Base.metadata.create_all(create_engine('sqlite://'))")
    completed = subprocess.run([sys.executable, "-c", code], env=environment, capture_output=True, text=True, timeout=20)
    assert completed.returncode == 0, completed.stderr

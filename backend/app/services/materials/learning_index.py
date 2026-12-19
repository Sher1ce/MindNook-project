"""Transactional SQLite projections. Only public learning text is indexed."""

import re
from sqlalchemy import text


def install(conn):
    from ...models.domain_chat import create_learning_fts

    had_fts = conn.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE name='learning_fts'"
    ).first()
    create_learning_fts(None, conn)
    if not had_fts:
        conn.exec_driver_sql(
            "INSERT INTO learning_fts(rowid,title,body) SELECT rowid,title,body FROM learning_search_items"
        )
    sources = [
        (
            "ai_notes",
            "note",
            "subject_id",
            "title",
            "coalesce(json_extract(content_json,'$.summary'),'') || ' ' || "
            "coalesce(json_extract(content_json,'$.points'),'')",
            "status='confirmed'",
        ),
        (
            "mistake_states",
            "wrong",
            "subject_id",
            "'错题复盘'",
            "coalesce(cause,'') || ' ' || coalesce(fix,'')",
            "status!='pending'",
        ),
        (
            "course_lessons",
            "lesson",
            "(SELECT subject_id FROM courses WHERE courses.id=s.course_id "
            "AND courses.user_id=s.user_id)",
            "title",
            "content_md",
            "gen_status='ready'",
        ),
    ]
    note = next(item for item in sources if item[0] == "ai_notes")
    sources = [*sources, ("ai_notes", "ai_draft", *note[2:5], "status='draft' AND json_extract(scope_json,'$.origin')='ai_draft'")]
    for table, kind, subject, title, body, valid in sources:
        project = f"""
            INSERT INTO learning_search_items(id,user_id,source_type,source_id,subject_id,title,body,content_hash)
            SELECT '{kind}:'||s.id,s.user_id,'{kind}',s.id,{subject},{title},{body},learning_hash({body})
            FROM {table} s WHERE ({valid}) AND trim({body})!='' """
        upsert = """ ON CONFLICT(id) DO UPDATE SET title=excluded.title,body=excluded.body,
            user_id=excluded.user_id,subject_id=excluded.subject_id,content_hash=excluded.content_hash
            WHERE content_hash!=excluded.content_hash OR title!=excluded.title
            OR subject_id IS NOT excluded.subject_id OR user_id!=excluded.user_id"""
        name = f"learning_{kind}"
        if not conn.exec_driver_sql(
            "SELECT 1 FROM sqlite_master WHERE type='trigger' AND name=?",
            (name + "_insert",),
        ).first():
            conn.exec_driver_sql(project + upsert)
        for op in ("insert", "update", "delete"):
            sql = ""
            if op != "insert":
                sql = f"DELETE FROM learning_search_items WHERE id='{kind}:'||old.id"
                if op == "update":
                    sql += f" AND NOT EXISTS(SELECT 1 FROM {table} s WHERE s.id=old.id AND ({valid}) AND trim({body})!='')"
                sql += ";"
            if op != "delete":
                sql += project + " AND s.id=new.id " + upsert + ";"
            conn.exec_driver_sql(
                f"CREATE TRIGGER IF NOT EXISTS {name}_{op} AFTER {op} ON {table} BEGIN {sql} END"
            )


def search(db, uid, query, subjects=None, *, include_drafts=False, notes_only=False):
    terms = re.findall(r"[a-zA-Z0-9_]{2,}|[\u3400-\u9fff]{2,}", query[:180])
    tokens = [
        t
        for word in terms
        for t in (
            [word]
            if word.isascii() or len(word) <= 3
            else [word[i : i + 3] for i in range(len(word) - 2)]
        )
    ][:32]
    if not tokens or db.get_bind().dialect.name != "sqlite":
        return []
    args = {"uid": uid}
    scope = ""
    if subjects:
        args.update({f"s{i}": v for i, v in enumerate(subjects)})
        scope = (
            " AND i.subject_id IN ("
            + ",".join(f":s{i}" for i in range(len(subjects)))
            + ")"
        )
    if notes_only:
        scope += " AND i.source_type IN ('note','ai_draft')"
    if not include_drafts:
        scope += " AND i.source_type!='ai_draft'"
    base = "SELECT i.* FROM learning_search_items i "
    if any(len(t) >= 3 for t in tokens):
        args["q"] = " OR ".join(f'"{t}"' for t in tokens if len(t) >= 3)
        sql = (
            base
            + "JOIN learning_fts f ON f.rowid=i.rowid WHERE learning_fts MATCH :q AND i.user_id=:uid"
            + scope
            + " ORDER BY rank,i.id"
        )
    else:
        args["q"] = tokens[0]
        sql = (
            base
            + "WHERE i.user_id=:uid AND instr(i.title||i.body,:q)>0"
            + scope
            + " ORDER BY i.id"
        )
    # Keep independent ownership/lifecycle for equal sources but return one copy per hash.
    rows = db.execute(text(sql + " LIMIT 36"), args).mappings()
    unique = {}
    for row in rows:
        unique.setdefault(row.content_hash, row)
        if len(unique) == 6:
            break
    return list(unique.values())

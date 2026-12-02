"""Opt-in real-data acceptance: python tests/t38_reparse_acceptance.py --apply.

Uses the current API in process, without starting/stopping any listening server.
Writes a SQLite backup and reviewable before/after evidence. Never run by pytest.
"""

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
SUBJECT = '0a43099a-0799-4883-bc5d-d59c3d9bbeb7'
QUERY = '第一章 1.3 节第 1 题的答案是什么？请给出出处。'


def metrics(chunks):
    text = '\n'.join(c['text'] for c in chunks)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return dict(chunks=len(chunks), radical_count=text.count('√'), nonempty_lines=len(lines),
                short_line_ratio=sum(len(line) <= 2 for line in lines)/max(1, len(lines)),
                pua_placeholders=text.count('⟦PUA:'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', required=True)
    parser.add_argument('--chat', action='store_true')
    args = parser.parse_args()
    from app.config import get_settings
    from sqlalchemy.engine import make_url
    database = Path(make_url(get_settings().resolved_database_url()).database)
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    artifacts = ROOT / 'tests' / 'artifacts' / 't38'
    artifacts.mkdir(parents=True, exist_ok=True)
    backup_path = database.parent / 'backups' / f't38-before-{stamp}.sqlite3'
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database) as source, sqlite3.connect(backup_path) as backup:
        source.backup(backup)
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        documents = [dict(d) for d in connection.execute('SELECT id,title,source_type FROM documents WHERE subject_id=? ORDER BY created_at', (SUBJECT,))]
        before = {d['id']: [dict(c) for c in connection.execute('SELECT id,text,heading,locator FROM chunks WHERE document_id=? ORDER BY ordinal', (d['id'],))] for d in documents}
    assert len(documents) == 8, f'Expected audit set of 8, got {len(documents)}'
    (artifacts / f'before-{stamp}.json').write_text(json.dumps(before, ensure_ascii=False, indent=2), encoding='utf-8')
    from app import db
    from app.main import app
    from app.models import Chunk
    from app.services.materials.retrieval import retrieve
    from app.services.teaching.answer_key import find_answer_key
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    db.init_db()
    report = dict(timestamp=stamp, backup=str(backup_path), server='in-process current API; port 8000 untouched', documents=[])
    with db.SessionLocal() as session:
        baseline = retrieve(session, QUERY, [d['id'] for d in documents], k=5)
        report['retrieval_before'] = [dict(document_id=h.chunk.document_id, title=h.document_title, section_id=h.chunk.section_id, locator=h.chunk.locator) for h in baseline]
    # No lifespan context: do not run unrelated archive recovery jobs.
    client = TestClient(app)
    for d in documents:
        response = client.post(f"/api/documents/{d['id']}/reparse")
        response.raise_for_status()
        with db.SessionLocal() as session:
            chunks = session.scalars(select(Chunk).where(Chunk.document_id == d['id']).order_by(Chunk.ordinal)).all()
            after = [dict(id=c.id, text=c.text, section_id=c.section_id, source=c.source, heading=c.heading, locator=c.locator) for c in chunks]
        item = dict(**d, before=metrics(before[d['id']]), after=metrics(after), warnings=response.json()['warnings'],
                    ocr_chunks=sum(c['source'] == 'ocr_fallback' for c in after), sections=sorted({c['section_id'] for c in after if c['section_id']}))
        report['documents'].append(item)
        (artifacts / f"after-{d['id']}.json").write_text(json.dumps(after, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(item, ensure_ascii=False), flush=True)
        (artifacts / 'acceptance.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    with db.SessionLocal() as session:
        identifiers = [d['id'] for d in documents]
        hits = retrieve(session, QUERY, identifiers, k=5)
        report['retrieval_after'] = [dict(document_id=h.chunk.document_id, title=h.document_title, section_id=h.chunk.section_id, locator=h.chunk.locator, text=h.chunk.text[:200]) for h in hits]
        report['answer_1_3'] = find_answer_key(session, QUERY, identifiers)
        report['answer_1_5'] = find_answer_key(session, '第一章 1.5 节第1题的答案是什么？', identifiers)
        report['checks'] = dict(all_short_line_ratios_below_15_percent=all(d['after']['short_line_ratio'] < .15 for d in report['documents']),
                                first_hit_is_section_1_3=bool(hits and hits[0].chunk.section_id == '1.3'),
                                answer_1_5_fraction_restored='（2）(2)/(3)' in (report['answer_1_5'] or {}).get('quote', ''),
                                roots_observable=all(d['after']['radical_count'] > 0 or d['warnings'] for d in report['documents'] if d['source_type'] == 'pdf' and '验收' not in d['title']))
    if args.chat:
        conversation = client.post('/api/chat/sessions', json={'title': 'T38 real section acceptance', 'document_ids': identifiers}).json()
        answer = client.post(f"/api/chat/sessions/{conversation['id']}/messages", json={'content': QUERY, 'mode': 'material'})
        report['material_chat'] = dict(session_id=conversation['id'], status=answer.status_code, response=answer.json())
    (artifacts / 'acceptance.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key: report[key] for key in ('checks', 'answer_1_3', 'answer_1_5')}, ensure_ascii=False), flush=True)
    assert all(report['checks'].values()), report['checks']


if __name__ == '__main__':
    main()

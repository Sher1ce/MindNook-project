"""Apply POST /reparse to the 8 audit documents through the running API and diff metrics.

Reads the pre-T38 before snapshot produced by tests/t38_reparse_acceptance.py.
"""
import json
import re
import sqlite3
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = 'http://127.0.0.1:8000/api'
SUBJECT = '0a43099a-0799-4883-bc5d-d59c3d9bbeb7'
ART = ROOT / 'tests' / 'artifacts' / 't38'
DB = ROOT / 'data' / 'study.db'


def call(path, method='GET', body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method,
                                     headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=900) as response:
        return json.loads(response.read())


def metrics(chunks):
    text = '\n'.join(c['text'] for c in chunks)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return dict(chunks=len(chunks), radical_count=text.count('√'), nonempty_lines=len(lines),
                short_line_ratio=round(sum(len(line) <= 2 for line in lines) / max(1, len(lines)), 4),
                pua_placeholders=text.count('⟦PUA:'))

def main():
    documents = call(f'/documents?subject_id={SUBJECT}')
    assert len(documents) == 8, len(documents)
    before = json.loads(sorted(ART.glob('before-*.json'))[-1].read_text(encoding='utf-8'))
    report = dict(before_snapshot=str(sorted(ART.glob('before-*.json'))[-1]), documents=[])
    for document in documents:
        started = time.time()
        result = call(f"/documents/{document['id']}/reparse", 'POST')
        elapsed = round(time.time() - started, 1)
        with sqlite3.connect(f'file:{DB}?mode=ro', uri=True) as connection:
            connection.row_factory = sqlite3.Row
            rows = [dict(r) for r in connection.execute(
                'SELECT id,text,heading,locator,section_id,source FROM chunks WHERE document_id=? ORDER BY ordinal',
                (document['id'],))]
        item = dict(id=document['id'], title=document['title'], source_type=document['source_type'],
                    elapsed_s=elapsed, status=result['status'], warning_count=len(result['warnings']),
                    before=metrics(before[document['id']]), after=metrics(rows),
                    sections=sorted({r['section_id'] for r in rows if r['section_id']}),
                    ocr_chunks=sum(r['source'] == 'ocr_fallback' for r in rows),
                    warnings=result['warnings'])
        report['documents'].append(item)
        print(json.dumps({k: item[k] for k in ('title', 'elapsed_s', 'status', 'warning_count',
                                               'before', 'after', 'sections', 'ocr_chunks')},
                         ensure_ascii=False), flush=True)
        (ART / f"fixed-after-{document['id']}.json").write_text(
            json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
        (ART / 'after-fix.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    total_before = dict(radicals=sum(d['before']['radical_count'] for d in report['documents']),
                        short_lines=sum(d['before']['short_line_ratio'] * d['before']['nonempty_lines']
                                        for d in report['documents']))
    total_after = dict(radicals=sum(d['after']['radical_count'] for d in report['documents']),
                       short_lines=sum(d['after']['short_line_ratio'] * d['after']['nonempty_lines']
                                       for d in report['documents']))
    report['totals'] = dict(before=total_before, after=total_after)
    (ART / 'after-fix.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report['totals'], ensure_ascii=False), flush=True)
    print('DONE', flush=True)


if __name__ == '__main__':
    main()

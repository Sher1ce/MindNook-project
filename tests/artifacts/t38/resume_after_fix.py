"""Resume the interrupted T38 reparse for the three documents not yet refreshed."""
import json
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = 'http://127.0.0.1:8000/api'
ART = ROOT / 'tests' / 'artifacts' / 't38'
DB = ROOT / 'data' / 'study.db'
REMAINING = ['9ba0cfd5-7a50-4291-85ef-e1a43123313e',   # 第一章练习册（20 页，OCR 最久）
             '3d0e3133-feaf-4d15-8eea-359cc00530c5',   # 导数与微分验收样例
             '4f0b625d-0122-4d91-bd62-cc07b2e8600e']   # 学科归档（不走 OCR）


def call(path, method='GET'):
    request = urllib.request.Request(BASE + path, data=b'' if method == 'POST' else None,
                                     method=method, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=900) as response:
        return json.loads(response.read())


def metrics(chunks):
    text = '\n'.join(c['text'] for c in chunks)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return dict(chunks=len(chunks), radical_count=text.count('√'), nonempty_lines=len(lines),
                short_line_ratio=round(sum(len(line) <= 2 for line in lines) / max(1, len(lines)), 4),
                pua_placeholders=text.count('⟦PUA:'))


def main():
    before = json.loads(sorted(ART.glob('before-*.json'))[-1].read_text(encoding='utf-8'))
    report = json.loads((ART / 'after-fix.json').read_text(encoding='utf-8'))
    known = {item['id'] for item in report['documents']}
    documents = call('/documents?subject_id=0a43099a-0799-4883-bc5d-d59c3d9bbeb7')
    assert len(documents) == 8, len(documents)
    for document in documents:
        if document['id'] not in REMAINING or document['id'] in known:
            continue
        last_error = None
        for attempt in range(1, 6):
            try:
                print(f"reparse {document['title']} attempt {attempt}", flush=True)
                started = time.time()
                result = call(f"/documents/{document['id']}/reparse", 'POST')
                break
            except (urllib.error.URLError, ConnectionError, TimeoutError) as exc:
                last_error = exc
                print(f"  retry after {exc}", flush=True)
                time.sleep(5)
        else:
            raise last_error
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

    order = {value: index for index, value in enumerate(before)}
    report['documents'].sort(key=lambda item: order[item['id']])
    report['totals'] = dict(
        before=dict(radicals=sum(d['before']['radical_count'] for d in report['documents']),
                    short_lines=sum(d['before']['short_line_ratio'] * d['before']['nonempty_lines']
                                    for d in report['documents'])),
        after=dict(radicals=sum(d['after']['radical_count'] for d in report['documents']),
                   short_lines=sum(d['after']['short_line_ratio'] * d['after']['nonempty_lines']
                                   for d in report['documents'])))
    (ART / 'after-fix.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report['totals'], ensure_ascii=False), flush=True)
    print('DONE', flush=True)


if __name__ == '__main__':
    main()

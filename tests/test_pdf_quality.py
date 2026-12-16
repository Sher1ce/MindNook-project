from types import SimpleNamespace

import pytest
from PIL import Image
from sqlalchemy import select, text

from app import db
from app.config import get_settings
from app.models import Chunk, Document
from app.services.materials import documents, pdf_quality
from app.services.teaching.answer_key import find_answer_key
from app.services.materials.chunking import chunk_pages
from app.services.materials.parsing import ParsedPage, ParseError, decode_symbol_pua
from app.services.materials.pdf_layout import rebuild_lines
from app.services.materials.retrieval import retrieve
from app.services.platform.sections import normalize_section


def glyph(value, x, y=10, height=10, width=5):
    return dict(text=value, x0=x, x1=x+width, top=y, bottom=y+height)


def test_geometry_recovers_scrambled_runs_and_words():
    lines = rebuild_lines([glyph('c', 10), glyph('a', 0), glyph('b', 5), glyph('下一行', 0, 35)])
    assert [line['text'] for line in lines] == ['abc', '下一行']
    assert lines[0]['bbox'] == [0, 10, 15, 20]
    assert lines[0]['columns'] == [[0, 15]]


def test_vertical_fragments_merge_but_distant_columns_do_not():
    lines = rebuild_lines([glyph('ab', 0), glyph('cd', 1, 22), glyph('z', 90, 50)], rules=[])
    assert lines[0]['text'] == 'ab cd'
    assert 'vertical_merged' in lines[0]['flags'] and lines[1]['text'] == 'z'


@pytest.mark.parametrize('offset,expected', [(5, 'x^{2}'), (17, 'x_{2}')])
def test_scripts_keep_offset_and_value(offset, expected):
    lines = rebuild_lines([glyph('x', 0), glyph('2', 5, offset, 6)], rules=[])
    assert lines[0]['text'] == expected


def test_limit_condition_is_grouped_after_operator():
    chars = [glyph('l', 0), glyph('i', 5), glyph('m', 10),
             glyph('x', 0, 19, 6), glyph('→', 5, 19, 6), glyph('0', 10, 19, 6)]
    assert rebuild_lines(chars, rules=[])[0]['text'] == 'lim_{x→0}'


def test_centered_stack_preserves_both_values():
    lines = rebuild_lines([glyph('2', 0), glyph('3', 0, 25)])
    assert lines[0]['text'] == '(2)/(3)' and 'stacked' in lines[0]['flags']


def test_drawn_fraction_bar_inserts_value_in_question_baseline():
    chars = [glyph('（2）', 0, 17, width=15), glyph('2', 20, 10), glyph('3', 20, 28), glyph('，', 30, 17)]
    lines = rebuild_lines(chars, [dict(x0=19, x1=26, top=25, bottom=25)])
    assert len(lines) == 1 and lines[0]['text'] == '（2） (2)/(3)，'
    assert 'stacked' in lines[0]['flags']


def test_regular_prose_is_not_inferred_as_fraction():
    assert [line['text'] for line in rebuild_lines([glyph('第一行正文', 0), glyph('第二行正文', 0, 30)])] == ['第一行正文', '第二行正文']


@pytest.mark.parametrize('code', [0xF0F6, 0xE001, 0xF0001, 0x100001])
def test_unknown_symbols_are_never_silently_deleted(code):
    assert decode_symbol_pua(chr(code)) == f'⟦PUA:{code:04X}⟧'
    quality = pdf_quality.inspect_page([glyph(chr(code), 0)], rebuild_lines([glyph(chr(code), 0)]))
    assert quality['pua_count'] == 1 and quality['warnings']


def test_known_math_pua_is_not_reported_as_unknown():
    chars = [glyph('\uf0d6', 0)]
    quality = pdf_quality.inspect_page(chars, rebuild_lines(chars))
    assert not quality['pua_count'] and not quality['missing_symbols']


@pytest.mark.parametrize('word,symbol', [('平方根', '√'), ('积分', '∫'), ('求和', '∑'), ('连乘', '∏')])
def test_semantic_missing_symbol_detection(word, symbol):
    assert symbol in pdf_quality.inspect_page([], [dict(text=word)])['missing_symbols']
    assert symbol not in pdf_quality.inspect_page([], [dict(text=word+symbol)])['missing_symbols']


def test_vector_only_radical_risk_is_visible():
    quality = pdf_quality.inspect_page([], [dict(text='lim x=0; '*8)])
    assert '√' in quality['missing_symbols']
    assert quality['speculative_radical_only'] is True
    assert not quality['warnings']


def test_fragment_ratio_gate():
    small = pdf_quality.inspect_page([], [dict(text='a'), dict(text='b'), dict(text='正常正文')])
    assert small['single_char_line_ratio'] == 2/3
    assert not small['warnings']

    broken = pdf_quality.inspect_page(
        [],
        [dict(text='a') for _ in range(9)] + [dict(text='abc') for _ in range(3)],
    )
    assert broken['single_char_line_ratio'] == 9/12
    assert any('占比' in w for w in broken['warnings'])


def test_ocr_bbox_replaces_only_overlapping_region():
    lines = rebuild_lines([glyph('x', 0), glyph('另一题', 100)])
    items = [dict(text='√x', box=[[0, 20], [10, 20], [10, 40], [0, 40]])]
    merged, count = pdf_quality.merge_ocr_lines(lines, items, .5, .5)
    assert count == 1 and '√x' in merged[0]['text'] and '另一题' in merged[0]['text']
    assert lines[0]['text'] == 'x 另一题'  # input is never mutated


def test_ocr_numerator_recovery_keeps_denominator():
    lines = rebuild_lines([glyph('x', 10), glyph('3', 10, 28)], [dict(x0=9, x1=16, top=25, bottom=25)])
    items = [dict(text='√x', box=[[9, 9], [16, 9], [16, 21], [9, 21]])]
    merged, count = pdf_quality.merge_ocr_lines(lines, items)
    assert count == 1 and merged[0]['text'] == '(√x)/(3)'


def test_ocr_does_not_add_unmatched_noise():
    lines = rebuild_lines([glyph('正文', 0)])
    merged, count = pdf_quality.merge_ocr_lines(lines, [dict(text='=', box=[[0, 90], [5, 90], [5, 99], [0, 99]])])
    assert merged == lines and count == 0


def test_tall_ocr_box_does_not_overwrite_a_neighbouring_line():
    # RapidOCR merged two text lines into one box with text "√x"; applying it by
    # vertical overlap used to replace the "1" in "x−1处" with "√x".
    lines = rebuild_lines([glyph('函数在点x−1处没有定义', 0, width=200),
                           glyph('（2）证：f(x)=(sinx)/(√x)', 0, 30, width=200)])
    items = [dict(text='√x', box=[[80, 5], [100, 5], [100, 45], [80, 45]])]
    merged, count = pdf_quality.merge_ocr_lines(lines, items)
    assert count == 0 and [line['text'] for line in merged] == [line['text'] for line in lines]
    assert 'x−√x' not in merged[0]['text']


def test_ocr_renders_at_200_dpi_and_records_provenance(monkeypatch):
    calls = []
    page = SimpleNamespace(width=100, height=100, to_image=lambda **kw: calls.append(kw) or SimpleNamespace(original=Image.new('RGB', (200, 200))))
    monkeypatch.setattr(pdf_quality.ocr, 'extract_items', lambda path: [dict(text='√x', box=[[0, 20], [10, 20], [10, 40], [0, 40]])])
    lines = rebuild_lines([glyph('x', 0)])
    merged, warnings, source = pdf_quality.recover_page(page, lines, dict(missing_symbols=['√'], pua_count=0, warnings=['risk']))
    assert calls == [dict(resolution=200)] and source == 'ocr_fallback'
    assert '√x' in merged[0]['text'] and warnings[0] == 'risk'


@pytest.mark.parametrize('disabled', [True, False])
def test_ocr_disabled_or_failure_remains_observable(monkeypatch, disabled):
    monkeypatch.setattr(get_settings(), 'pdf_ocr_fallback', not disabled)
    page = SimpleNamespace(to_image=lambda **kw: (_ for _ in ()).throw(RuntimeError('no renderer')))
    lines = rebuild_lines([glyph('x', 0)])
    result, warnings, source = pdf_quality.recover_page(page, lines, dict(missing_symbols=['√'], pua_count=0, warnings=[]))
    assert result == lines and source == 'pdf_layout' and any('OCR' in w for w in warnings)


@pytest.mark.parametrize('label', ['习题1.3', '§1.3', '1.3节', '第一章 1.3', '１.３', '第一章 1.3 节第1题的答案是什么？'])
def test_section_normalization(label):
    assert normalize_section(label) == '1.3'


@pytest.mark.parametrize('label', ['x=1.3', '计算 1.3+2.4', '12.3.4', '1.30.2'])
def test_decimals_in_equations_are_not_sections(label):
    assert normalize_section(label) is None


@pytest.mark.parametrize('heading', ['习题1.3', '§1.3', '1.3节', '第一章 1.3'])
def test_required_heading_forms_open_a_section(heading):
    chunks = chunk_pages([ParsedPage(f'习题1.2\n旧题\n{heading}\n1.新题', 'p.1')])
    assert [chunk.section_id for chunk in chunks] == ['1.2', '1.3']
    assert chunks[1].text.startswith(heading)


def test_total_exercise_heading_closes_the_previous_section():
    chunks = chunk_pages([ParsedPage('习题1.3\n1.题\n总习题一\n1.总题', 'p.1')])
    assert [chunk.section_id for chunk in chunks] == ['1.3', None]
    assert chunks[1].heading == '总习题一'


def test_section_chunks_do_not_cross_boundaries_and_inherit_across_pages():
    chunks = chunk_pages([ParsedPage('习题1.3\n1.证明内容', 'p.1'), ParsedPage('续页证明\n习题1.5\n1.（2）(2)/(3)', 'p.2', ['warning'], 'ocr_fallback')])
    assert [c.section_id for c in chunks] == ['1.3', '1.3', '1.5']
    assert [c.locator for c in chunks] == ['p.1#1', 'p.2#2', 'p.2#3']
    assert '1.5' not in chunks[0].text and chunks[1].text == '续页证明'
    assert chunks[1].source == chunks[2].source == 'ocr_fallback'


def test_reparse_success_exposes_quality_and_section(client, document, monkeypatch, db_session):
    from app.models.curation_models import active_chunk

    monkeypatch.setattr(documents, 'parse_file', lambda *a: [ParsedPage('习题1.3\n1.原文√x', 'p.1', ['解析质量警告：待核对'], 'ocr_fallback')])
    response = client.post(f"/api/documents/{document['id']}/reparse")
    assert response.status_code == 200, response.text
    assert response.json()['warnings'] == ['解析质量警告：待核对']
    chunk = db_session.scalar(select(Chunk).where(Chunk.document_id == document['id'], active_chunk()))
    assert chunk.section_id == '1.3' and chunk.source == 'ocr_fallback'
    assert client.get('/api/documents').json()[0]['warnings'] == response.json()['warnings']


@pytest.mark.parametrize('failure', ['parse', 'insert'])
def test_reparse_rolls_back_old_chunks_fts_and_warnings(client, document, db_session, monkeypatch, failure):
    previous = list(db_session.execute(select(Chunk.id, Chunk.text).where(Chunk.document_id == document['id'])))
    previous_fts = list(db_session.execute(text('SELECT * FROM chunk_fts')))
    doc = db_session.get(Document, document['id'])
    doc.warnings = ['旧警告']
    db_session.commit()
    if failure == 'parse':
        monkeypatch.setattr(documents, 'parse_file', lambda *a: (_ for _ in ()).throw(ParseError('损坏')))
    else:
        from app.services.materials import curation_changes

        # Unchanged input repairs FTS in place and skips replacement.
        monkeypatch.setattr(documents, 'parse_file', lambda *a: [ParsedPage('更新后的文档正文', 'p.1')])
        original = curation_changes._fts
        def fail_after_insert(session, chunk):
            original(session, chunk)
            raise RuntimeError('insert failure')
        monkeypatch.setattr(curation_changes, '_fts', fail_after_insert)
    response = client.post(f"/api/documents/{document['id']}/reparse")
    assert response.status_code == 422 and '原有片段已保留' in response.text
    db_session.expire_all()
    assert list(db_session.execute(select(Chunk.id, Chunk.text).where(Chunk.document_id == document['id']))) == previous
    assert list(db_session.execute(text('SELECT * FROM chunk_fts'))) == previous_fts
    assert db_session.get(Document, document['id']).warnings == ['旧警告']
    assert db_session.get(Document, document['id']).status == 'ready'


def test_reparse_ownership_and_busy_state(client, document, db_session, monkeypatch):
    doc = db_session.get(Document, document['id'])
    doc.status = 'processing'
    db_session.commit()
    assert client.post(f"/api/documents/{doc.id}/reparse").status_code == 409
    monkeypatch.setattr(get_settings(), 'default_user_id', 'other')
    assert client.post(f"/api/documents/{doc.id}/reparse").status_code == 404


def test_section_route_hits_pure_answers_before_archive(client, db_session):
    original = client.post('/api/documents/text', json={'title': '习题答案', 'text': '习题1.3\n1.取δ=min(1,2ε)\n2.下一题\n习题1.5\n1.（2）(2)/(3)'}).json()
    client.post('/api/documents/text', json={'title': '归档摘要', 'text': '第一章 1.3 节第1题的答案是什么？'*20})
    query = '第一章 1.3 节第1题的答案是什么？'
    assert all(h.chunk.document_id != original['id'] for h in retrieve(db_session, query, k=3))
    hits = retrieve(db_session, query, k=3, include_answer_keys=True)
    assert hits[0].chunk.document_id == original['id'] and hits[0].chunk.section_id == '1.3'
    filtered = retrieve(db_session, '答案', section_filter='1.5', include_answer_keys=True)
    assert filtered and all(h.chunk.section_id == '1.5' for h in filtered)
    result = find_answer_key(db_session, query, [original['id']])
    assert result and '取δ=min' in result['quote'] and '下一题' not in result['quote']


def test_subsection_locator_routes_to_section_and_question(client, db_session):
    original = client.post('/api/documents/text', json={
        'title': '习题答案', 'text': '习题1.5\n1.（1）2a，（2）(2)/(3)，（3）−2',
    }).json()
    query = '第一章 1.5 节第1题第(2)小题的答案是多少？'
    result = find_answer_key(db_session, query, [original['id']])
    assert result and '(2)/(3)' in result['quote'] and result['similarity'] == 1.0
    assert find_answer_key(db_session, '第一章 1.5 节第1题第(2)小题怎么证明？', [original['id']]) is None


def test_new_columns_migration_is_repeatable(client):
    with db.engine.begin() as connection:
        connection.execute(text('DROP INDEX ix_chunks_section_id'))
        connection.execute(text('ALTER TABLE chunks DROP COLUMN section_id'))
        connection.execute(text('ALTER TABLE chunks DROP COLUMN source'))
        connection.execute(text('ALTER TABLE documents DROP COLUMN warnings'))
    db.init_db()
    db.init_db()
    with db.engine.connect() as connection:
        assert {'source', 'section_id'} <= {r[1] for r in connection.execute(text('PRAGMA table_info(chunks)'))}
        assert 'warnings' in {r[1] for r in connection.execute(text('PRAGMA table_info(documents)'))}


def test_parse_pdf_skips_speculative_radical_ocr_for_long_textbooks(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from app.services.materials import parsing, pdf_layout

    pdf_file = tmp_path / 'calculus.pdf'
    pdf_file.write_bytes(b'%PDF-1.4\n%fake\n')
    fake_pages = [SimpleNamespace(chars=[glyph('l', 0)], edges=[]) for _ in range(18)]
    ocr_calls = []

    @contextmanager
    def fake_open(_path):
        yield SimpleNamespace(pages=fake_pages)

    monkeypatch.setattr(parsing.PDFPage, 'get_pages', lambda _s: iter(range(18)))
    monkeypatch.setattr(parsing.pdfplumber, 'open', fake_open)
    monkeypatch.setattr(pdf_layout, 'rebuild_lines', lambda chars, edges: [dict(
        text='lim x=0; ' * 8, top=0, bottom=10, bbox=[0, 0, 100, 10], columns=[[0, 100]], flags=[],
    )])
    monkeypatch.setattr(pdf_quality, 'recover_page', lambda *a, **kw: ocr_calls.append(1) or ([], [], 'ocr_fallback'))
    pages = parsing.parse_pdf(pdf_file)
    assert len(pages) == 18
    assert ocr_calls == []
    assert all(p.source == 'pdf_layout' for p in pages)


def test_background_upload_returns_processing_then_indexes_to_ready(client):
    import time

    resp = client.post(
        '/api/documents/upload',
        data={'tags': '高数', 'background': 'true'},
        files={'file': ('chapter1.md', '# 第一章\n函数的极限与连续性基础讲义。\n'.encode('utf-8') * 8, 'text/markdown')},
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload['status'] == 'processing'
    doc_id = payload['id']
    final = payload
    for _ in range(60):
        res = client.get(f'/api/documents/{doc_id}')
        assert res.status_code == 200
        final = res.json()
        if final['status'] != 'processing':
            break
        time.sleep(0.05)
    assert final['status'] == 'ready'
    assert final['chunk_count'] >= 1

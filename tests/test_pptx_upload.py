from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from sqlalchemy import select

from app.models import Chunk, Document
from app.services.materials import parsing

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
BODY = "弹性材料中的应力与应变满足线性关系。"
NOTES = "讲解时用拉伸试验说明应力应变曲线。"


def _paragraph(text):
    return f"<a:p><a:r><a:t>{text}</a:t></a:r></a:p>"


def _shape(text, shape_id=2, placeholder=""):
    ph = f'<p:ph type="{placeholder}"/>' if placeholder else ""
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="Text {shape_id}"/>'
        f"<p:cNvSpPr/><p:nvPr>{ph}</p:nvPr></p:nvSpPr><p:spPr/>"
        f"<p:txBody><a:bodyPr/><a:lstStyle/>{_paragraph(text)}</p:txBody></p:sp>"
    )


def _page(kind, shapes):
    return (
        f'<p:{kind} xmlns:p="{P}" xmlns:a="{A}"><p:cSld><p:spTree>'
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        f"<p:grpSpPr/>{shapes}</p:spTree></p:cSld></p:{kind}>"
    )


def _rels(*parts):
    links = "".join(
        f'<Relationship Id="rId{index}" Type="{R}/{kind}" Target="{target}"/>'
        for index, (kind, target) in enumerate(parts, 1)
    )
    return f'<Relationships xmlns="{REL_NS}">{links}</Relationships>'


def _pptx_bytes():
    cells = "".join(
        f"<a:tc><a:txBody><a:bodyPr/>{_paragraph(value)}</a:txBody><a:tcPr/></a:tc>"
        for value in ("载荷", "位移")
    )
    table = (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="3" name="Table"/>'
        '<p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
        '<p:xfrm><a:off x="0" y="0"/><a:ext cx="1000" cy="1000"/></p:xfrm>'
        f'<a:graphic><a:graphicData uri="{A}/table"><a:tbl><a:tblPr/>'
        '<a:tblGrid><a:gridCol w="500"/><a:gridCol w="500"/></a:tblGrid>'
        f'<a:tr h="1000">{cells}</a:tr></a:tbl></a:graphicData></a:graphic></p:graphicFrame>'
    )
    parts = {
        "ppt/presentation.xml": (
            f'<p:presentation xmlns:p="{P}" xmlns:r="{R}"><p:sldIdLst>'
            '<p:sldId id="256" r:id="rId1"/><p:sldId id="257" r:id="rId2"/>'
            '</p:sldIdLst><p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
        ),
        "ppt/slides/slide10.xml": _page("sld", _shape("第十页介绍疲劳实验和材料失效。")),
        "ppt/slides/slide2.xml": _page("sld", _shape(BODY) + table),
        "ppt/notesSlides/notesSlide9.xml": _page(
            "notes", _shape(NOTES, placeholder="body") + _shape("页码占位符", 3, "sldNum"),
        ),
    }
    types = {
        "ppt/presentation.xml": "presentation.main",
        "ppt/slides/slide10.xml": "slide",
        "ppt/slides/slide2.xml": "slide",
        "ppt/notesSlides/notesSlide9.xml": "notesSlide",
    }
    overrides = "".join(
        f'<Override PartName="/{name}" ContentType="application/vnd.openxmlformats-officedocument.'
        f'presentationml.{kind}+xml"/>' for name, kind in types.items()
    )
    parts.update({
        "[Content_Types].xml": (
            f'<Types xmlns="{CT_NS}"><Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            f'<Default Extension="xml" ContentType="application/xml"/>{overrides}</Types>'
        ),
        "_rels/.rels": _rels(("officeDocument", "ppt/presentation.xml")),
        "ppt/_rels/presentation.xml.rels": _rels(
            ("slide", "slides/slide2.xml"), ("slide", "slides/slide10.xml"),
        ),
        "ppt/slides/_rels/slide2.xml.rels": _rels(("notesSlide", "../notesSlides/notesSlide9.xml")),
        "ppt/notesSlides/_rels/notesSlide9.xml.rels": _rels(("slide", "../slides/slide2.xml")),
    })
    content = BytesIO()
    with ZipFile(content, "w", ZIP_DEFLATED) as archive:
        for name, xml in parts.items():
            archive.writestr(name, xml)
    return content.getvalue()


def test_parse_pptx_pages(tmp_path):
    path = tmp_path / "lecture.pptx"
    path.write_bytes(_pptx_bytes())
    first, second = parsing.parse_file(path, "pptx")
    assert [first.locator, second.locator] == ["第2页", "第10页"]
    assert first.text == f"{BODY}\n载荷 | 位移\n\n备注\n{NOTES}"
    assert second.text == "第十页介绍疲劳实验和材料失效。"


def test_upload_pptx_indexes_content(client, db_session):
    response = client.post("/api/documents/upload", files={"file": ("lecture.pptx", _pptx_bytes())})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["source_type"] == "pptx" and result["status"] == "ready"
    assert db_session.get(Document, result["id"]).filename == "lecture.pptx"
    chunks = db_session.scalars(select(Chunk).where(Chunk.document_id == result["id"])).all()
    indexed = "\n".join(chunk.text for chunk in chunks)
    assert all(text in indexed for text in (BODY, "载荷", "位移", NOTES))
    assert client.post(f"/api/documents/{result['id']}/reindex").json()["status"] == "ready"


@pytest.mark.parametrize(("filename", "content", "message"), [
    ("broken.pptx", b"bad zip", "PPTX 文件损坏"),
    ("legacy.PPT", b"\xd0\xcf\x11\xe0", "另存为 .pptx 或 .pdf"),
])
def test_invalid_upload_does_not_create_document(client, db_session, filename, content, message):
    response = client.post("/api/documents/upload", files={"file": (filename, content)})
    assert response.status_code == 400
    assert message in response.json()["detail"]
    assert db_session.scalars(select(Document)).all() == []


@pytest.mark.parametrize(("setting", "message"), [
    ("_PPTX_MAX_ENTRIES", "条目数超过处理上限"),
    ("_PPTX_MAX_EXPANDED", "解压大小"),
    ("_PPTX_MAX_MEMBER", "解压大小"),
    ("_PPTX_MAX_XML", "单页 XML 超过处理上限"),
])
def test_parse_pptx_limits(monkeypatch, setting, message):
    monkeypatch.setattr(parsing, setting, 1)
    with pytest.raises(parsing.ParseError, match=message):
        parsing.parse_pptx(BytesIO(_pptx_bytes()))

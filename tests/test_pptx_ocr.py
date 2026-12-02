from io import BytesIO
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from PIL import Image

from app.services.materials import ocr, parsing
from test_pptx_upload import BODY, NOTES, R, REL_NS, _page, _pptx_bytes, _shape


def _png():
    image = BytesIO()
    Image.new("RGB", (16, 8), "white").save(image, "PNG")
    return image.getvalue()


def _deck(targets, *, slide_text="", keep_text=False, images=None):
    with ZipFile(BytesIO(_pptx_bytes())) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
        b"</Types>", b'<Default Extension="png" ContentType="image/png"/></Types>',
    )
    for number, slide_targets in ((2, targets), (10, [] if keep_text else targets)):
        slide = f"ppt/slides/slide{number}.xml"
        rels = f"ppt/slides/_rels/slide{number}.xml.rels"
        if keep_text and number == 10:
            continue
        if keep_text:
            body = parts[slide].decode()
            relationships = parts[rels].decode()
        else:
            body = _page("sld", _shape(slide_text) if slide_text else "")
            relationships = f'<Relationships xmlns="{REL_NS}"></Relationships>'
            if number == 2:
                parts.pop("ppt/notesSlides/notesSlide9.xml")
                parts.pop("ppt/notesSlides/_rels/notesSlide9.xml.rels")
                content_types = parts["[Content_Types].xml"]
                start = content_types.index(b'<Override PartName="/ppt/notesSlides/')
                end = content_types.index(b"/>", start) + 2
                parts["[Content_Types].xml"] = content_types[:start] + content_types[end:]
        for index, target in enumerate(slide_targets, 4):
            picture = (
                f'<p:pic xmlns:r="{R}"><p:nvPicPr><p:cNvPr id="{index}" name="Screenshot"/>'
                '<p:cNvPicPr/><p:nvPr/></p:nvPicPr><p:blipFill>'
                f'<a:blip r:embed="rId{index}"/><a:stretch><a:fillRect/></a:stretch>'
                '</p:blipFill><p:spPr/></p:pic>'
            )
            body = body.replace("</p:spTree>", picture + "</p:spTree>")
            link = f'<Relationship Id="rId{index}" Type="{R}/image" Target="{target}"/>'
            relationships = relationships.replace("</Relationships>", link + "</Relationships>")
        parts[slide] = body
        parts[rels] = relationships
    parts.update({"ppt/media/image1.png": _png()} if images is None else images)
    content = BytesIO()
    with ZipFile(content, "w", ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    content.seek(0)
    return content


@pytest.fixture
def ocr_calls(monkeypatch):
    calls = []

    def extract(path):
        calls.append((path, path.read_bytes()))
        return [{"text": "截图中的课件正文"}]

    monkeypatch.setattr(ocr, "extract_items", extract)
    return calls


def test_slide_with_text_table_and_notes_skips_ocr(ocr_calls):
    pages = parsing.parse_pptx(_deck(["../media/image1.png"], keep_text=True))

    assert pages[0].text == f"{BODY}\n载荷 | 位移\n\n备注\n{NOTES}"
    assert ocr_calls == []


@pytest.mark.parametrize("target", ["../media/image1.png", "/ppt/media/image1.png"])
@pytest.mark.parametrize("slide_text", ["", "导言"])
def test_image_ocr_is_merged_into_the_slide(target, slide_text, ocr_calls):
    pages = parsing.parse_pptx(_deck([target, target], slide_text=slide_text))

    expected = "\n".join(filter(None, [slide_text, "截图中的课件正文"]))
    assert pages == [parsing.ParsedPage(expected, f"第{n}页", source="pptx") for n in (2, 10)]
    assert len(ocr_calls) == 2
    assert all(data == _png() and path.suffix == ".png" and not path.exists() for path, data in ocr_calls)


def test_traversing_missing_and_oversized_images_are_skipped(monkeypatch, ocr_calls):
    data = _png()
    bad_targets = [
        "../media/sub/../image1.png", "../../ppt/media/image1.png",
        "/ppt/media/../media/image1.png", "../media/%2e%2e/image1.png",
        "../media/missing.png", "../media/large.png", "../media/not-an-image.png",
    ]
    monkeypatch.setattr(ocr, "MAX_IMAGE_BYTES", len(data))
    pages = parsing.parse_pptx(_deck(bad_targets, slide_text="导言", images={
        "ppt/media/image1.png": data,
        "ppt/media/large.png": data + b"extra bytes",
        "ppt/media/not-an-image.png": b"corrupt",
    }))

    assert [page.text for page in pages] == ["导言", "导言"]
    assert ocr_calls == []


@pytest.mark.parametrize("budget", ["images", "time"])
def test_ocr_budget_is_shared_across_slides(budget, monkeypatch, ocr_calls):
    if budget == "images":
        monkeypatch.setattr(parsing, "MAX_PDF_OCR_PAGES", 1)
    else:
        monkeypatch.setattr(parsing, "time", SimpleNamespace(
            monotonic=lambda: parsing.MAX_PDF_OCR_SECONDS if ocr_calls else 0,
        ))
    pages = parsing.parse_pptx(_deck(["../media/image1.png"], slide_text="导言"))

    assert [page.text for page in pages] == ["导言\n截图中的课件正文", "导言"]
    assert len(ocr_calls) == 1


def test_ocr_exception_skips_only_the_failed_image(monkeypatch):
    calls = []

    def extract(path):
        calls.append(path)
        if len(calls) == 1:
            raise ocr.OcrError("recognition failed")
        return [{"text": "截图中的课件正文"}]

    monkeypatch.setattr(ocr, "extract_items", extract)
    pages = parsing.parse_pptx(_deck(["../media/image1.png"]))

    assert pages == [parsing.ParsedPage("截图中的课件正文", "第10页", source="pptx")]
    assert len(calls) == 2


@pytest.mark.parametrize("targets", [[], ["../media/image1.png"]])
def test_no_text_or_ocr_result_raises_parse_error(targets, monkeypatch):
    monkeypatch.setattr(ocr, "extract_items", lambda path: [])

    with pytest.raises(parsing.ParseError, match="^PPTX 未提取到可用的幻灯片文字，请检查文件$"):
        parsing.parse_pptx(_deck(targets))

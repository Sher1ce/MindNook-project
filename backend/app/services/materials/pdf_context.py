"""Owned original files and normalized PDF highlights."""

from .documents import raw_path


def original(document):
    path = raw_path(document)
    if path and path.suffix.lower() == ".pdf":
        return path
    return None


def coordinates(document, rows, page, quote):
    path = original(document)
    result = dict(
        has_pdf=bool(path),
        pdf_url=f"/api/documents/{document.id}/file" if path else None,
        bboxes=[],
    )
    if not path or not page:
        return result
    boxes = result["bboxes"]
    for row in rows:
        for box in row or []:
            if not isinstance(box, dict) or box.get("page") != page:
                continue
            coords = [box.get(k) for k in ("x0", "y0", "x1", "y1")]
            if (
                all(isinstance(x, (int, float)) and 0 <= x <= 1 for x in coords)
                and coords[0] < coords[2]
                and coords[1] < coords[3]
            ):
                boxes.append(
                    dict(
                        page=page,
                        x0=coords[0],
                        y0=coords[1],
                        x1=coords[2],
                        y1=coords[3],
                    )
                )
    if boxes or not quote:
        return result
    try:
        import pymupdf as fitz

        with fitz.open(path) as pdf:
            if page > len(pdf):
                return result
            sheet = pdf[page - 1]
            size = sheet.rect
            for rect in sheet.search_for(quote)[:64]:
                rect = (rect * sheet.rotation_matrix) & size
                if not rect.is_empty:
                    boxes.append(
                        dict(
                            page=page,
                            x0=rect.x0 / size.width,
                            y0=rect.y0 / size.height,
                            x1=rect.x1 / size.width,
                            y1=rect.y1 / size.height,
                        )
                    )
    except (ImportError, ValueError, RuntimeError, OSError, IndexError):
        pass
    return result

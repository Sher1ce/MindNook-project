"""Bound multipart bodies before Starlette creates upload spool files."""
from tempfile import SpooledTemporaryFile

from starlette.responses import JSONResponse

from .services.platform import limits

_STANDARD_UPLOADS = {"/api/documents/upload", "/api/ocr/preview"}
_LARGE_UPLOADS = {"/api/documents/inspect-upload", "/api/documents/upload-split"}


class UploadBudgetMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or scope["method"] != "POST"
                or scope["path"] not in _STANDARD_UPLOADS | _LARGE_UPLOADS):
            await self.app(scope, receive, send)
            return
        file_budget = limits.MAX_SPLIT_UPLOAD_BYTES if scope["path"] in _LARGE_UPLOADS else limits.MAX_DOCUMENT_BYTES
        budget = file_budget + 64 * 1024
        headers = dict(scope.get("headers", []))
        declared = headers.get(b"content-length", b"")
        if declared.isdigit() and int(declared) > budget:
            await JSONResponse({"detail": "上传请求超过大小上限"}, status_code=413)(scope, receive, send)
            return
        # Buffer on disk with bounded memory so rejection cannot leave partially parsed uploads.
        with SpooledTemporaryFile(max_size=1024 * 1024) as body:
            size = 0
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                block = message.get("body", b"")
                size += len(block)
                if size > budget:
                    await JSONResponse({"detail": "上传请求超过大小上限"}, status_code=413)(scope, receive, send)
                    return
                body.write(block)
                if not message.get("more_body", False):
                    break
            body.seek(0)
            remaining = size
            delivered = False

            async def replay():
                nonlocal remaining, delivered
                if delivered:
                    return await receive()
                block = body.read(64 * 1024)
                remaining -= len(block)
                delivered = remaining == 0
                return {"type": "http.request", "body": block, "more_body": remaining > 0}

            await self.app(scope, replay, send)

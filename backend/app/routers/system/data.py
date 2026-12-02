"""用户数据导出 / 导入 / 本地备份接口。"""

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from ...services.materials import data_portability as service
from ...services.platform.auth_context import require_admin

router = APIRouter(prefix="/data", tags=["数据管理"], dependencies=[Depends(require_admin)])


def _raise(exc: service.DataPortabilityError):
    raise HTTPException(exc.status_code, str(exc)) from exc


@router.get("/export/info")
def export_info():
    try:
        return service.export_info()
    except service.DataPortabilityError as exc:
        _raise(exc)


@router.post("/export")
def export_data():
    try:
        summary = service.create_export_package()
    except service.DataPortabilityError as exc:
        _raise(exc)
    return FileResponse(
        summary["path"],
        media_type="application/zip",
        filename=summary["name"],
        headers={
            "X-Export-Name": summary["name"],
            "X-Export-Counts": str(summary["counts"]),
        },
    )


@router.post("/import")
def import_data(
    request: Request,
    file: UploadFile = File(...),
    confirm: bool = Form(False),
):
    query_confirm = request.query_params.get("confirm", "").lower()
    effective = confirm or query_confirm in {"1", "true", "yes", "on"}
    try:
        return service.import_upload(file.file, file.filename or "package.zip", confirm=effective)
    except service.DataPortabilityError as exc:
        _raise(exc)


@router.get("/backups")
def list_backups():
    try:
        return service.list_backups()
    except service.DataPortabilityError as exc:
        _raise(exc)


@router.post("/backups/{name}/restore")
def restore_backup(name: str, confirm: bool = False):
    try:
        return service.restore_backup(name, confirm=confirm)
    except service.DataPortabilityError as exc:
        _raise(exc)

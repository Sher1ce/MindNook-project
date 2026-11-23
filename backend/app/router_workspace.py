"""学习工作区的 API。"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute

from .services import workspace


class WorkspaceRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request):
            try:
                return await handler(request)
            except workspace.WorkspaceError as exc:
                raise HTTPException(exc.status_code, str(exc)) from exc
            except RequestValidationError as exc:
                raise HTTPException(400, "工作区请求参数无效") from exc

        return handle


router = APIRouter(prefix="/workspace", tags=["工作区"], route_class=WorkspaceRoute)


@router.get("/files")
def list_files(args: Annotated[workspace.ListFilesArgs, Query()]):
    return {"files": workspace.list_files(args.subdir)}


@router.get("/file")
def read_file(args: Annotated[workspace.FilePathArgs, Query()]):
    return {"path": args.path, "content": workspace.read_file(args.path)}


@router.put("/file")
def write_file(body: workspace.WriteFileArgs):
    workspace.write_file(body.path, body.content)
    return {"path": body.path, "ok": True}


@router.delete("/file")
def delete_file(args: Annotated[workspace.FilePathArgs, Query()]):
    workspace.delete_file(args.path)
    return {"path": args.path, "ok": True}

from fastapi import APIRouter, Path, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException

from ..errors import ApiError
from ..photo3d import service
from ..photo3d.analyze import CustomFurnitureItem, GenerateRequest, Photo3DPrepResponse
from .models import JobResponse
from .routes import Project, UploadParser, _upload_stream

router = APIRouter(prefix="/api", tags=["photo3d"])
root = "/projects/{project_id}"
custom = root + "/custom-furniture"


@router.get("/photo3d/config")
def config(request: Request):
    mode = service.provider(request.app.state.settings)
    return {"enabled": mode != "disabled", "provider": mode}


@router.post(root + "/photo3d/prepare")
async def prepare(request: Request, project: Project) -> Photo3DPrepResponse:
    state = request.app.state
    pid = project["id"]
    service.enabled(state.settings)
    state.limits.upload(request, pid)
    await run_in_threadpool(state.limits.ai, request, pid, request.headers.get("x-account-token"))
    try:
        form = await UploadParser(
            request.headers, _upload_stream(request, state.settings), max_files=1, max_fields=0
        ).parse()
    except (MultiPartException, ValueError) as e:
        raise ApiError(400, "INVALID_UPLOAD", "請上傳一張家具照片。") from e
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise ApiError(400, "INVALID_UPLOAD", "請上傳一張家具照片。")
        return await service.prepare_photo(state, pid, await file.read(), file.filename or "")
    finally:
        await form.close()


def binary(data, mime):
    return Response(data, media_type=mime, headers={"Cache-Control": "private, no-store"})


@router.get(root + "/photo3d/preps/{prep_id}/image")
def preview(request: Request, project: Project, prep_id: str = Path(pattern="^prep_[a-f0-9]{24}$")):
    return binary(service.prep_image(request.app.state, project["id"], prep_id), "image/png")


@router.post(root + "/photo3d/generate", status_code=202, response_model_exclude_none=True)
async def generate(request: Request, project: Project, body: GenerateRequest) -> JobResponse:
    return await service.start_generate_job(request, project, body)


@router.get(custom)
def items(request: Request, project: Project) -> list[CustomFurnitureItem]:
    return [service.item(r) for r in request.app.state.db.list_custom_furniture(project["id"])]


def lookup(state, project, item_id):
    row = state.db.get_custom_furniture(project["id"], item_id)
    if not row:
        raise ApiError(404, "ITEM_MISSING", "找不到這件家具。")
    return row


@router.delete(custom + "/{item_id}", status_code=204)
def delete(request: Request, project: Project, item_id: str):
    state = request.app.state
    row = lookup(state, project, item_id)
    state.db.delete_custom_furniture(project["id"], item_id)
    for key in ("glb_key", "thumb_key"):
        state.storage.delete(project["id"], row[key])
    return Response(status_code=204)


@router.get(custom + "/{item_id}/model.glb")
def model(request: Request, project: Project, item_id: str):
    state = request.app.state
    row = lookup(state, project, item_id)
    return binary(state.storage.get(project["id"], row["glb_key"]), "model/gltf-binary")


@router.get(custom + "/{item_id}/thumbnail.png")
def thumbnail(request: Request, project: Project, item_id: str):
    state = request.app.state
    row = lookup(state, project, item_id)
    return binary(state.storage.get(project["id"], row["thumb_key"]), "image/png")

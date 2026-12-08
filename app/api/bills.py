"""POST /api/v1/bills/upload: accept or refuse a bill file.

F1 only checks size and type. The bytes live in memory during the request and
are never saved or logged.
"""
from fastapi import APIRouter, Request, UploadFile

from app.core.limits import UPLOAD_PATH
from app.models.api import ErrorBody, UploadAccepted
from app.services import upload

router = APIRouter()

# Listed so that /docs shows which errors a caller can get.
ERROR_RESPONSES = {code: {"model": ErrorBody} for code in (400, 411, 413, 415, 422, 500)}


@router.post(UPLOAD_PATH, response_model=UploadAccepted, responses=ERROR_RESPONSES)
async def upload_bill(request: Request, file: UploadFile) -> UploadAccepted:
    try:
        data = await file.read()
        size_bytes = len(data)
        # request.state is read by the logging middleware. Set the size before
        # the checks, so that refused files also show their size in the log.
        request.state.size_bytes = size_bytes

        # Second guard: the middleware only saw the size the caller *declared*
        # for the whole request; this is the real size of the file.
        upload.check_size(size_bytes, request.app.state.settings.MAX_UPLOAD_BYTES)

        file_type = upload.require_supported_type(data)
        request.state.file_type = file_type
        return UploadAccepted(accepted=True, file_type=file_type, size_bytes=size_bytes)
    finally:
        # Frees the upload's memory, also when a check above raised an error.
        await file.close()

"""GET /health: "is the app running, and which version?"

Hosting services and we ourselves use it to check a deployment quickly.
"""
from fastapi import APIRouter, Request

from app.models.api import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def read_health(request: Request) -> HealthResponse:
    return HealthResponse(status="ok", version=request.app.state.settings.APP_VERSION)

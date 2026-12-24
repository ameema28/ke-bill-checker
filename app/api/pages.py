"""GET /: the HTML page a person uses.

Kept apart from the API routes: this returns a page, they return JSON.
"""
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.limits import megabytes

router = APIRouter()

# Built from this file's location, so it works whichever folder the server
# is started from.
TEMPLATES_FOLDER = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=TEMPLATES_FOLDER)


@router.get("/", response_class=HTMLResponse)
def show_home_page(request: Request):
    # The page shows the limit from the same setting the server enforces.
    max_upload_mb = megabytes(request.app.state.settings.MAX_UPLOAD_BYTES)
    return templates.TemplateResponse(
        request, "index.html", {"max_upload_mb": max_upload_mb}
    )

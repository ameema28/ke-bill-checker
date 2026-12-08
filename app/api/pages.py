"""GET /: the HTML page a person uses.

Kept apart from the API routes: this returns a page, they return JSON.
"""
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

router = APIRouter()

# Built from this file's location, so it works whichever folder the server
# is started from.
TEMPLATES_FOLDER = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=TEMPLATES_FOLDER)


@router.get("/", response_class=HTMLResponse)
def show_home_page(request: Request):
    return templates.TemplateResponse(request, "index.html")

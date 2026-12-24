# KE Bill Checker

**Unofficial — not affiliated with K-Electric.** Information only, not financial or legal advice.

- Live app: https://ke-bill-checker.vercel.app (free hosting: the first visit after a quiet spell can be slow)
- CI status: [![CI](https://github.com/ameema28/ke-bill-checker/actions/workflows/ci.yml/badge.svg)](https://github.com/ameema28/ke-bill-checker/actions/workflows/ci.yml)

Deployed on Vercel; Docker is for local runs and CI.

## The problem

A Karachi residential electricity bill has slab rates, fixed charges, adjustments, surcharges and taxes.
Most people cannot tell whether the arithmetic adds up or whether the official rate was used.

## Planned flow

Upload a bill → AI reads the numbers → you correct them → plain Python checks them → plain-language report
("OK / Worth checking / Can't check") → optional complaint draft for flagged items only.

| Feature | What it adds | Status |
|---|---|---|
| F1 | Web app, health check, upload checks, Docker, CI, deployment | deployed (24 Dec 2026) |
| F2 | AI reads the numbers (Gemini, with Claude as fallback), cost log and daily cap | planned (database scaffolding ready) |
| F3 | Correction form, arithmetic checks, polite refusals | planned |
| F4 | Official rate checks, expected vs charged, report | planned |
| F5 | Complaint draft | planned |

## What works today

- A page to upload a JPEG, PNG or PDF of up to 4 MB. It answers whether the file was accepted. Nothing is
  read from the bill yet.
- `GET /health` returns the status and version. It does not depend on the database.
- `POST /api/v1/bills/upload` checks size and type. The type is decided by the file's first bytes, not by
  its name. Errors always have the shape `{"error": {"code": "...", "message": "..."}}`:

| HTTP code | When |
|---|---|
| 400 | the file is empty |
| 411 | the request does not state its size |
| 413 | the file is larger than 4 MB |
| 415 | not a JPEG, PNG or PDF |
| 422 | no file was sent |
| 500 | a bug on our side (no internal details are shown) |

## Privacy and data policy

No AI service is called in this version.

**Your bill stays private.**
- Before uploading, cover your name, address, account number and CNIC (if shown).
- Test version: your file is only checked for type and size. It is not sent to any AI service.
- Your file is not saved. It stays in memory and is dropped after the check.
- Our log keeps only technical details (request id, file size, file type, status, time taken), never your
  file's name or contents.
- Please don't upload anyone else's bill without their permission.

The hosting platform (Vercel) keeps its own request logs, such as IP address, page and time. We cannot
switch those off.

## Tech stack

| Tool | Why |
|---|---|
| Python 3.12 | readable, and the language of the checks and tests; the version Vercel runs |
| FastAPI + Pydantic | small web framework with strict validation of data |
| Jinja2 | simple HTML pages without a separate frontend |
| Uvicorn | the server that runs the app locally and in Docker |
| pytest | automated tests |
| Pillow | draws the synthetic test bills |
| Vercel (Hobby) | free hosting; the app runs as a Python Function |
| Neon Postgres | free database for the request log (from F2); connection code ready, no tables yet |
| SQLAlchemy + Alembic | talk to the database and change its tables step by step |
| Docker | the same environment for local runs and the CI smoke test |
| GitHub Actions | runs the tests and a container check on every push |

## Run it locally (Windows PowerShell)

Needs Python 3.12.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
uvicorn app.main:app --port 7860
```

Then open http://localhost:7860. This version needs no API key, no database and no `.env` file.

`requirements.txt` lists what the running app needs (Vercel and Docker install it);
`requirements-dev.txt` adds the test, tool and migration packages.

## Run it with Docker

```powershell
docker build -t ke-bill-checker .
docker run --rm -p 7860:7860 ke-bill-checker
```

## Run the tests

```powershell
python -m pytest -v
```

The tests make no network calls and need no database.

## Project structure

```
app/            the application
  api/          routes: pages, health, upload
  core/         settings, errors, upload size limit, request log, database connection
  models/       reply shapes (api.py) and database tables (db.py, empty for now)
  services/     upload rules (plain functions)
  templates/    the HTML page
  schemas.py    the bill fields F2 will extract (no personal fields)
migrations/     database changes (Alembic), run by hand, never by the app
tests/          unit and integration tests
tools/          synthetic bill image generator and golden set fix scripts
eval/           golden set and its SHA-256
tariffs/        rate sources (rate files arrive with F4)
docs/           requirements, decisions, bill layout, legal text, deployment
vercel.json     Vercel region and files left out of the deployed function
```

## Evaluation

Golden set v1 has 30 synthetic cases (15 dev / 15 held-out). It was written before any measurement and is
frozen by SHA-256: a test fails if the file changes. Corrections made before the freeze are recorded in
[docs/DECISIONS.md](docs/DECISIONS.md) (ADR-005).

**No results yet: extraction is not built.**

To draw the synthetic bill images (git ignores them):

```powershell
python tools/make_bill_images.py --split all --out eval/images
```

## Known limitations

- No extraction and no bill checks yet.
- Only JPEG, PNG and PDF, up to 4 MB.
- Files over 4.5 MB are refused by Vercel itself, before our app sees them. That reply is not in our JSON
  error shape; the page still shows a clear "too large" message.
- The first request after a quiet period is slower (cold start).
- Vercel keeps its own platform request logs.
- Only residential bills without time-of-use meters are planned.

## More

- Decisions and their reasons: [docs/DECISIONS.md](docs/DECISIONS.md)
- Requirements: [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md)
- Deployment: [docs/DEPLOY.md](docs/DEPLOY.md)

Built with AI coding assistance (Claude Code); every change reviewed and tested by me.

## Disclaimer

Unofficial — not affiliated with K-Electric. Information only, not financial or legal advice. For an
official answer, contact K-Electric (118) or NEPRA.

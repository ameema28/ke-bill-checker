---
title: KE Bill Checker
emoji: ⚡
colorFrom: yellow
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
short_description: Unofficial K-Electric bill checker (test version)
---

# KE Bill Checker

**Unofficial — not affiliated with K-Electric.** Information only, not financial or legal advice.

- Live app: LIVE_LINK_HERE
- CI status: CI_BADGE_HERE

## The problem

A Karachi residential electricity bill has slab rates, fixed charges, adjustments, surcharges and taxes.
Most people cannot tell whether the arithmetic adds up or whether the official rate was used.

## Planned flow

Upload a bill → AI reads the numbers → you correct them → plain Python checks them → plain-language report
("OK / Worth checking / Can't check") → optional complaint draft for flagged items only.

| Feature | What it adds | Status |
|---|---|---|
| F1 | Web app, health check, upload checks, Docker, CI, deployment | built; deployment in progress |
| F2 | AI reads the numbers (Gemini, with Claude as fallback), cost log and daily cap | planned |
| F3 | Correction form, arithmetic checks, polite refusals | planned |
| F4 | Official rate checks, expected vs charged, report | planned |
| F5 | Complaint draft | planned |

## What works today

- A page to upload a JPEG, PNG or PDF of up to 5 MB. It answers whether the file was accepted. Nothing is
  read from the bill yet.
- `GET /health` returns the status and version.
- `POST /api/v1/bills/upload` checks size and type. The type is decided by the file's first bytes, not by
  its name. Errors always have the shape `{"error": {"code": "...", "message": "..."}}`:

| HTTP code | When |
|---|---|
| 400 | the file is empty |
| 411 | the request does not state its size |
| 413 | the file is larger than 5 MB |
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

## Tech stack

| Tool | Why |
|---|---|
| Python 3.11 | readable, and the language of the checks and tests |
| FastAPI + Pydantic | small web framework with strict validation of data |
| Jinja2 | simple HTML pages without a separate frontend |
| Uvicorn | the server that runs the app |
| pytest | automated tests |
| Pillow | draws the synthetic test bills |
| Docker | the same environment on my PC, in CI and on the host |
| GitHub Actions | runs the tests and a container check on every push |
| Hugging Face Docker Space | free hosting for the container |

## Run it locally (Windows PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
uvicorn app.main:app --port 7860
```

Then open http://localhost:7860. This version needs no API key and no `.env` file.

## Run it with Docker

```powershell
docker build -t ke-bill-checker .
docker run --rm -p 7860:7860 ke-bill-checker
```

## Run the tests

```powershell
python -m pytest -v
```

The tests make no network calls.

## Project structure

```
app/            the application
  api/          routes: pages, health, upload
  core/         settings, errors, upload size limit, request log
  services/     upload rules (plain functions)
  templates/    the HTML page
  schemas.py    the bill fields F2 will extract (no personal fields)
tests/          unit and integration tests
tools/          synthetic bill image generator and golden set fix scripts
eval/           golden set and its SHA-256
tariffs/        rate sources (rate files arrive with F4)
docs/           requirements, decisions, bill layout, legal text, deployment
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
- Only JPEG, PNG and PDF, up to 5 MB.
- The free Space sleeps when idle, so the first request after a pause is slow.
- Hugging Face may apply its own upload limit and keeps its own platform logs.
- Only residential bills without time-of-use meters are planned.

## More

- Decisions and their reasons: [docs/DECISIONS.md](docs/DECISIONS.md)
- Requirements: [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md)
- Deployment: [docs/DEPLOY.md](docs/DEPLOY.md)

Built with AI coding assistance (Claude Code); every change reviewed and tested by me.

## Disclaimer

Unofficial — not affiliated with K-Electric. Information only, not financial or legal advice. For an
official answer, contact K-Electric (118) or NEPRA.

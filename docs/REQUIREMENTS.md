# REQUIREMENTS.md — KE Bill Checker

User stories + acceptance criteria (AC). Each feature's AC are final when that feature starts; later ones are drafts.
Format: "As a <who>, I want <what>, so that <why>." AC = testable Given/When/Then lines; each becomes at least one test.

## F1 Skeleton, health check, upload, deploy — FINAL — deployed 24 Dec 2026 (AC3, 5, 9, 11, 12, 15 updated for Vercel, ADR-017)
**US-1.1** As a Karachi KE customer, I want to upload a photo or PDF of my bill and get an immediate, clear answer on whether the file was accepted, so I know I can continue or what to fix.
**US-1.2** As the developer, I want a health endpoint and a public deployed version from day one, so there is always a working app to show.
**US-1.3** As an examiner or recruiter, I want a public GitHub repo with a clear README, passing CI and no private notes or secrets in its history, so I can trust and run the project.
**US-1.4** As a user of the test version, I want the page to say only what is true today.

| # | Acceptance criterion | Test type |
|---|---|---|
| 1 | GET `/health` returns 200 `{"status":"ok","version":"<x>"}` | integration |
| 2 | GET `/` returns 200 HTML with an upload form, the privacy note, the disclaimer and "Unofficial — not affiliated with K-Electric" | integration |
| 3 | POST `/api/v1/bills/upload` with a valid JPEG, PNG or PDF ≤ 4 MB returns 200 `{"accepted":true,"file_type":"jpeg|png|pdf","size_bytes":n}` | unit + integration |
| 4 | Empty file → 400, JSON error body `{"error":{"code":"empty_file","message":...}}` | unit + integration |
| 5 | File > 4 MB → 413 `file_too_large`; a request whose Content-Length is over the limit gets 413 before the body is parsed; no Content-Length → 411 `length_required`; the gate (4 MB + 64 KB) stays below Vercel's 4.5 MB body limit | unit + integration |
| 6 | Wrong type (e.g. .txt, .gif, or a .txt renamed to .jpg) → 415 `unsupported_type`; type is decided by file signature, not name or Content-Type | unit + integration |
| 7 | No file field → 422 (FastAPI validation), same JSON error shape | integration |
| 8 | Any unexpected error → 500 with a generic message; no stack trace or file content in the response | integration |
| 9 | Accepted uploads stay in memory (spool limit raised above 4 MB) and are never saved or logged; logs show only request id, size, type, status, latency | code review + test |
| 10 | `docker build` + `docker run -p 7860:7860` serves `/health` locally; the container runs as uid 1000 | manual + CI |
| 11 | Vercel production deployment is live and `/health` works on the public link (version 0.3.0); `/` loads; no secrets in git | manual. **Done 24 Dec 2026** at https://ke-bill-checker.vercel.app (results: docs/DEPLOY.md) |
| 12 | GitHub Actions runs on push and pull_request: job "tests" (pytest, Python 3.12) and job "docker" (build, run, curl `/health` = 200); both green on main | CI |
| 13 | Private notes live in git-ignored `notes/` and appear in no commit of any branch; a verified backup bundle exists outside the repo | manual |
| 14 | The page shows "not affiliated with K-Electric" exactly once and "not financial or legal advice"; the privacy bullets describe only the test version; no report-footer disclaimer | integration |
| 15 | README: honest status, live link and CI badge, privacy, run steps, limitations, no invented numbers | review |

## F2 Extraction — DRAFT
**US-2.1** As a customer, I want the app to read the numbers from my bill so I don't type them.
AC drafts: returns `ExtractionResult` validated by Pydantic; Gemini timeout → retry once → Claude fallback → clear 503 if both fail; every call writes one request_log row (provider, latency, tokens, cost, outcome; no bill data); daily cost cap → 429 with a friendly message; first dev-set extraction numbers recorded (exact counts).

## F3 Correction form + arithmetic checks — DRAFT
**US-3.1** As a customer, I want to fix any misread number before checking, so wrong reading doesn't cause a false alarm.
AC drafts: every extracted field editable; A1–A5 each return ok / warn / cant_check with a one-line reason; refusals for ToU, multi-month, non-KE, not a bill; golden dev set A-checks match expected (from corrected fields).

## F4 Rate checks + report — DRAFT
**US-4.1** As a customer, I want to know if I was charged the official rate, in rupees, with the source.
AC drafts: R1/R2 use the tariff version for the bill month; report shows expected vs charged (Rs), source title + link + "rules as of <date>"; bill months without rules → "Can't check"; privacy note + disclaimer on the report; rate limit per IP.

## F5 Complaint draft — DRAFT
**US-5.1** As a customer with a flagged bill, I want a ready complaint text listing only the flagged items.
AC drafts: complaint_set_v1 written and frozen before building; the LLM gets only flagged findings + figures; personal details are placeholders; no flags → no complaint; never invents an issue; includes KE 118 / NEPRA channels (hard-coded); user copies it, app never sends it.

# KE Bill Checker - project guide for Claude

## What this is
Unofficial tool. NOT affiliated with K-Electric. Bootcamp capstone, focus: **Development**
(integration, reliability, cost) — changed from QA on 8 Dec 2026 (docs/DECISIONS.md ADR-006).
Flow: photo/PDF of a KE residential bill -> LLM extracts NON-personal fields (strict
Pydantic schema, app/schemas.py) -> user corrects -> plain-Python checks -> report
"OK / Worth checking / Can't check" -> optional complaint draft.
Information only, never advice.

Read before any task: docs/REQUIREMENTS.md (user stories + acceptance criteria),
docs/DECISIONS.md (ADR log), docs/BILL_LAYOUT.md (fields and checks), notes/LEARNING_NOTES.md.
notes/ holds private notes; it is git-ignored and never committed.

## Stack
Python 3.12, FastAPI + Pydantic v2, Jinja2 HTML pages, pytest. Hosting: Vercel Hobby (Python
Function, region sin1) + Neon Postgres (Singapore), ADR-017. SQLAlchemy + Alembic scaffolded
(lazy NullPool engine, migrations run by hand from the laptop; first table in M2). Docker
(port 7860) only for local runs and CI. requirements.txt = runtime, requirements-dev.txt = tests/tools.
Upload limit 4 MB (below Vercel's 4.5 MB body limit). LLM: Gemini primary, Claude fallback,
both behind one `extract_bill()` function (F2); cost logged per call; daily cap.

## Features (trainer-approved)
- Arithmetic checks A1-A5 and SRO rate checks R1-R2 (details: docs/BILL_LAYOUT.md).
- Expected vs charged: recompute fixed + variable with official rates; FCA/UQA/PHL taken
  from the bill; taxes re-estimated with the bill's own tax ratio, labelled "estimate".
- U1 usage check: current units vs 6-month average from the 13-month chart
  (user-confirmed). Big jump -> "please verify meter reading", never "proof of error".
- Complaint draft: the LLM writes ONLY from flagged findings and their figures. No flags
  -> no complaint. Personal details are placeholders.
- Tariff: versioned file in tariffs/, chosen by bill month, each version with source +
  "rules as of" date (tariffs/SOURCES.md). Never auto-scrape SRO PDFs into live rates.
  Later: a watcher that marks rates "may be outdated".
- Polite refusals: ToU, multi-month, non-KE bill, not a bill.

## Hard rules
- Never add Co-Authored-By or any AI attribution lines to commit messages.
- eval/golden_set_v1.json and eval/FROZEN.sha256 are FROZEN. Never edit them. Changes go in a new versioned file.
- app/schemas.py changes only when I ask.
- Personal fields (name, address, CNIC, account/consumer/meter no., etc.) are never
  extracted, stored, logged or returned. Never log uploaded file names or bytes.
- Uploaded bills are never saved (ADR-013: Content-Length gate + in-memory spool).
- No secrets in code, logs or chat. Keys live only in .env (git-ignored) or Vercel environment variables.
- Never read, print or ask for .env contents or API keys.
- Real bills live outside the repo and are never committed.
- Rates come only from the official SRO table, never from bill text or memory.
- No network calls in tests (mock the LLM). Free tiers only.
- Errors return JSON {"error": {"code", "message"}} with the right status code; no tracebacks to users.

## How to work with me (build mode)
- Always show a plan and wait for my approval.
- Work on a feature branch (feat/<name>); small commits with clear messages (feat:, fix:, test:, docs:, chore:).
- One small feature per task.
- Claude Code writes all code (build mode, decided 8 Dec 2026). After every task, add an entry
  to notes/VIVA_NOTES.md: what was built, why, key functions in plain words (one input/output
  example each), decisions taken, and 5 likely examiner questions with 2-line answers.
- After each task: PR-style summary (what, why, how tested, risks), explain every changed
  file in plain language, add new concepts to notes/LEARNING_NOTES.md, show the pytest output.
- Final viva with an external examiner: plain names, why-comments, commit bodies, and viva
  questions at the end of every task.

## Current status (25 Dec 2026)
F1 and M1 are merged and live on Vercel (https://ke-bill-checker.vercel.app, version 0.3.0; live
checks in docs/DEPLOY.md section 5, three still unmeasured).
M2 (F2 extraction, ADR-018) is built on feat/m2-extraction, not yet merged or live:
- Slice A done and reviewed: Gemini/Claude adapters, extraction chain, prices, LogStore contract
  with InMemoryLogStore, PDF page check, tools/try_extract.py.
- Slice B done and reviewed: request_log table (migration 0002), PostgresLogStore (advisory lock,
  reserve/finish), Postgres tests in tests/postgres (marker "postgres"; they skip on Amy's PC,
  where Windows Application Control blocks the psycopg DLL, and must pass in CI against a
  postgres:18 service, the same major version as Neon's 18.7).
- Slice C built (25 Dec 2026), awaiting review: POST /api/v1/bills/extract (size gate on both
  bill paths, PDF page count in a worker thread, providers and log store as FastAPI
  dependencies), page with the F2 privacy text and read-only result tables, Vercel maxDuration 90,
  version 0.4.0, docs.
- Going live next (docs/DEPLOY.md 4a): CI green, Neon migration 0002, Vercel variables
  (Production only), merge, live checks 10-16. Trainer agreed to the Claude key on 24 Dec 2026
  (ADR-009). Still open: is the Gemini key paid or free tier (privacy, ADR-018)?
  No accuracy figure until the M5 evaluation.
Alembic from the laptop runs in a Linux container (docs/DEPLOY.md section 6), which avoids the
blocked psycopg DLL.
Private notes (plans, viva and learning notes) are in notes/, which is git-ignored; history
was rewritten to remove them before the first push (ADR-015).
Golden set v1 is committed and frozen (fixes recorded in ADR-005).
Update this section when that changes.

## Feature order (replaces M1-M4; details in notes/FINAL_PLAN.md)
F1 skeleton + /health + upload validation + Docker + Vercel (M1) · F2 extraction (Gemini + Claude
fallback, request_log, cost cap) · F3 correction form + A1-A5 + refusals · F4 R1-R2 + expected
vs charged + report · F5 complaint draft. Then held-out eval, README, demo.
Stretch, one at a time: 30-day check, U1, protected check, tariff watcher, masking, Vercel, Playwright.

## Handy
Run tests (Windows, venv at .venv): python -m pytest -v
Docs: docs/BILL_LAYOUT.md (source of truth for fields and checks), docs/DECISIONS.md
(all decisions), notes/DECISIONS_CHAT2.md (history).

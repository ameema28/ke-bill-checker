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
Python 3.11, FastAPI + Pydantic v2, Jinja2 HTML pages, pytest, SQLAlchemy + Alembic (from F2),
Docker on one Hugging Face Docker Space (port 7860). LLM: Gemini primary, Claude fallback,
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
- No secrets in code, logs or chat. Keys live only in .env (git-ignored) or HF Space secrets.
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

## Current status (8 Dec 2026)
Scaffold + synthetic image generator done; my 3 TODOs in tools/make_bill_images.py done.
F1 part 1 (task 02a: app + upload) is on feat/f1-skeleton-upload, not merged; 78 tests pass.
Not yet checked on a running server. Task 02b = Docker, HF Space, CI.
Build mode since 8 Dec 2026; study notes for the viva are in notes/VIVA_NOTES.md.
Step 2 docs added (DECISIONS, REQUIREMENTS, SOURCES, LEGAL_TEXT; FINAL_PLAN and
PROJECT_BRIEF are now in notes/).
Golden set v1 fixed pre-measurement by tools/fix_golden_v1.py (new hash in eval/FROZEN.sha256).
Golden set, FROZEN.sha256, .gitattributes and tests/test_golden_frozen.py stay uncommitted
until I check the LPS formula on a real bill.
Update this section when that changes.

## Feature order (replaces M1-M4; details in notes/FINAL_PLAN.md)
F1 skeleton + /health + upload validation + Docker + HF Space · F2 extraction (Gemini + Claude
fallback, request_log, cost cap) · F3 correction form + A1-A5 + refusals · F4 R1-R2 + expected
vs charged + report · F5 complaint draft. Then held-out eval, README, demo.
Stretch, one at a time: 30-day check, U1, protected check, tariff watcher, masking, Vercel, Playwright.

## Handy
Run tests (Windows, venv at .venv): python -m pytest -v
Docs: docs/BILL_LAYOUT.md (source of truth for fields and checks), docs/DECISIONS.md
(all decisions), notes/DECISIONS_CHAT2.md (history).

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
- Message to K-Electric (F5, ADR-023): a FIXED TEMPLATE filled by plain Python, no AI call,
  ONLY from flagged checks and their figures. No flags -> no message. Personal details are
  placeholders. The user types them in the browser and they never reach our server. Plus one
  general message for problems the checks can't see.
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

## Current status (28 Dec 2026)
F1 to F6, the evaluation and the new look are merged and live on Vercel (https://ke-bill-checker.vercel.app,
version 0.9.0, PR #9). M2 is done: POST /api/v1/bills/extract (Gemini, Claude fallback), request_log
on Neon (migration 0002) with the daily cap and per-minute limit, page with the F2 privacy text and
read-only tables. Live checks 10-16 passed (docs/DEPLOY.md section 5; dev-01 read 99 of 99 scored
fields, one read, not an accuracy figure); 7-9 from M1 are still unmeasured. Postgres tests in
tests/postgres skip on Amy's PC (Windows Application Control blocks the psycopg DLL) and run in CI
against postgres:18. Still open: is the Gemini key paid or free tier (privacy, ADR-018)?
No accuracy claim: results are always "x of n", with their limits (docs/EVALUATION.md).
M3 (F3 correction form + checks A1-A5, M1, M2 + refusals, ADR-019) went live as 0.5.0: POST
/api/v1/bills/check, pure checks in app/services/checks.py, editable form and report on the page.
Live checks 17, 18, 19, 21 passed; 20 (phone) done in part with 0.6.0.
M4 (F4: R1-R2, tariff file tariffs/ke_residential.yaml, expected vs charged, ADR-020) is merged and
live as 0.6.0: live checks 22-27 passed, the Vercel firewall rule is on (26 Dec 2026).
M5 (the evaluation, E1 + ADR-021, docs/EVALUATION.md) is merged (PR #4). Synthetic images only, 26 Dec 2026:
dev (not blind, commit 2602c56) 1251 of 1251 fields, 8 of 8 errors caught, 0 of 91 false alarms; held-out
(read once at tag eval-v1 = 8d66ede) 1261 of 1261 fields, 8 of 8 errors caught, 0 of 91 false alarms.
The held-out set is never run again. Claude never runs `run_eval.py read` and never opens a real "ho-" case.
Prompt, model, extraction chain, checks and tariff are frozen since eval-v1. Ask Amy before changing any of them.
F6 (the page in 4 steps, ADR-022) is merged (PR #6) and live as 0.7.0: only the page and APP_VERSION changed, no
frozen file. Page tests in tests/integration/test_page_f6.py; a script drove headless Chrome at 375 and 1280 px with the
fake AI. Live checks 28-32 passed on 26 Dec 2026 (docs/DEPLOY.md), 28 on one Android phone; no iPhone tested. The page
sends photos as a new JPEG, which is not part of the dev and held-out results.
2 real bills read by hand so far (docs/EVALUATION.md section 4): bill 1 on the old page, bill 2 on the new page, where
2 empty LPS boxes were filled in by hand.
F5 (the message to K-Electric, ADR-023) is merged (PR #8) and live as 0.8.0 (27 Dec 2026): POST /api/v1/bills/complaint, app/services/complaint.py (fixed template, no AI), two message blocks and "Where to
send it" in step 4. No frozen file changed. Tests: test_complaint.py (with the grounding test), test_api_complaint.py,
test_page_f5.py; a script drove headless Chrome at 375 and 1280 px. Live checks 33-39 passed on
28 Dec 2026 on 0.9.0 (docs/DEPLOY.md), 38 on one Android phone.
The new look (design B, top bar, ADR-024) is merged (PR #9) and live as 0.9.0 (28 Dec 2026): only index.html (CSS,
header, bar, wrapper elements, two sentences, new example drawing) and APP_VERSION changed. The page's script is
unchanged; test_page_look.py compares its SHA-256, so a change of the script on purpose needs the new value there.
Scripts drove headless Chrome at 8 sizes. Live checks 40-45 passed on 28 Dec 2026, 43 on one Android phone;
46 (iPhone) was not run, no iPhone tested.
README.md is now the short version, with 5 pictures in docs/images/. docs/HOW_IT_WORKS.md holds the technical details:
new technical text goes there. tests/unit/test_readme.py checks the links, the privacy heading and placeholders.
Next, in this order (changed 28 Dec 2026): the video link in the README, more real bills (3 and 4 have no result yet),
then submission.
Alembic from the laptop runs in a Linux container (docs/DEPLOY.md section 6), which avoids the
blocked psycopg DLL.
Private notes (plans, viva and learning notes) are in notes/, which is git-ignored; history
was rewritten to remove them before the first push (ADR-015).
Golden set v1 is committed and frozen (fixes recorded in ADR-005).
Update this section when that changes.

## Feature order (replaces M1-M4; details in notes/FINAL_PLAN.md; order changed 26 Dec 2026, this list wins)
F1 skeleton + /health + upload validation + Docker + Vercel (M1) · F2 extraction (Gemini + Claude
fallback, request_log, cost cap) · F3 correction form + A1-A5 + refusals · F4 R1-R2 + expected
vs charged + report · E1 held-out eval (done) · F6 the page in 4 steps, with covering in the browser ·
F5 complaint draft · new look (style only) · final test with more real bills. Then README, screenshots,
Playwright tests, demo.
Stretch, one at a time: 30-day check, U1, protected check, tariff watcher.

## Handy
Run tests (Windows, venv at .venv): python -m pytest -v
Docs: docs/BILL_LAYOUT.md (source of truth for fields and checks), docs/DECISIONS.md
(all decisions), notes/DECISIONS_CHAT2.md (history).

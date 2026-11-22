# KE Bill Checker - project guide for Claude

## What this is
Unofficial tool. NOT affiliated with K-Electric. Bootcamp capstone, focus: QA.
Flow: photo of a KE residential bill -> Gemini extracts NON-personal fields (strict
Pydantic schema, app/schemas.py) -> user corrects -> plain-Python checks -> report
"OK / Worth checking / Can't check" -> optional complaint draft.
Information only, never advice.

## Features (trainer-approved)
- Arithmetic checks A1-A5 and SRO rate checks R1-R2 (details: docs/BILL_LAYOUT.md).
- Expected vs charged: recompute fixed + variable with official rates; FCA/UQA/PHL taken
  from the bill; taxes re-estimated with the bill's own tax ratio, labelled "estimate".
- U1 usage check: current units vs 6-month average from the 13-month chart
  (user-confirmed). Big jump -> "please verify meter reading", never "proof of error".
- Complaint draft: the LLM writes ONLY from flagged findings and their figures. No flags
  -> no complaint. Personal details are placeholders.
- Tariff: versioned file in tariffs/, chosen by bill month. Never auto-scrape SRO PDFs
  into live rates. Later: a watcher that marks rates "may be outdated".
- Polite refusals: ToU, multi-month, non-KE bill, not a bill.

## Hard rules
- eval/golden_set_v1.json is FROZEN. Never edit it. Changes go in a new versioned file.
- app/schemas.py changes only when I ask.
- Personal fields (name, address, CNIC, account/consumer/meter no., etc.) are never
  extracted, stored, logged or returned.
- No secrets in code, logs or chat. The key lives only in .env (git-ignored) or the
  HF Spaces secret.
- Never read, print or ask for .env contents or API keys.
- Real bills live outside the repo and are never committed.
- Rates come only from the official SRO table, never from bill text or memory.

## How to work with me (learning mode)
- Always show a plan and wait for my approval.
- One small feature per task.
- Write helpers, plumbing, API, UI and tests yourself. Leave ONLY the check logic
  (A1-A5, R1-R2, U1, expected-vs-charged calculation) as TODOs for me: signature +
  docstring + examples + failing tests. Never implement those.
- After each task: explain every changed file in plain language, add new concepts to
  LEARNING_NOTES.md, show the pytest output.
- Small commits, clear messages.

## Current status
Scaffold + synthetic image generator done. My 3 helper functions in
tools/make_bill_images.py are written, but load_cases still fails its tests (6 failing
as of the last run: it uses json without importing it). Golden set, FROZEN.sha256 and
.gitattributes stay uncommitted until I check the LPS formula on a real bill.
Update this section when that changes.

## Milestones
- M1: FastAPI MVP (extraction + correction + arithmetic), deployed with rate limits.
- M2: rate checks, expected vs charged, complaint draft, frontend.
- M3: stretch, one at a time: U1, protected check, tariff watcher, masking, Playwright.
- M4: held-out eval, README, demo.

## Handy
Run tests (Windows, venv at .venv): python -m pytest -v
Docs: docs/BILL_LAYOUT.md (source of truth for fields and checks),
docs/DECISIONS_CHAT2.md (tariff and golden-set decisions).

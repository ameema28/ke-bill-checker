# DECISIONS.md — KE Bill Checker (ADR log)

One entry per decision. Never delete an entry: if a decision changes, add a new one and mark the old one "Superseded by ADR-xxx".
Format: Context (why we had to decide) · Options · Decision · Consequences.

---

## ADR-001 Project: KE Bill Checker — 22 Nov 2026 — Accepted
- **Context:** capstone must be a real, finished, deployed AI app; must not repeat InsightForge, Hoku Health, RRVDXB, Celine, bootcamp-buddy, Spotter routing.
- **Decision:** KE bill photo/PDF → extracted fields → user correction → Python checks → plain-language report → complaint draft for flagged items. Name "KE Bill Checker", always shown with "Unofficial — not affiliated with K-Electric".
- **Consequences:** positioning is "built and tested for K-Electric bills"; we cite SahiBill and PowerSense AI and never claim "first/only".

## ADR-002 LLM reads, Python checks — 21 Nov 2026 — Accepted
- **Context:** checks must be repeatable and testable.
- **Decision:** the LLM only extracts fields into a strict Pydantic schema. Every check (A1–A5, R1–R2, M1–M2, refusals) is plain Python.
- **Consequences:** checks are unit-testable without an API key; LLM errors are limited to extraction and are fixed by the user correction step.

## ADR-003 Privacy — 21 Nov 2026 — Accepted
- **Decision:** personal fields (name, address, CNIC, account/contract/consumer/meter no., etc.) are never extracted, stored, logged or returned. `extra="forbid"` on every schema model. Uploads live in memory only and are never written to disk or DB. Site shows a privacy note and a "black out these boxes" guide. In-browser masking = stretch.
- **Consequences:** no bill data in request_log; real redacted bills are never committed to git.

## ADR-004 Official tariff source + "rules as of" — 21 Nov 2026, updated 8 Dec 2026 — Accepted
- **Decision:** rates come only from S.R.O. 279(I)/2026 Annex-C (K-Electric). Every tariff version stores `source_url`, `source_title`, `rules_as_of`, `effective_from/to`. Report footer: "Rate rules as of <date>, source: <title>". Until Amy reads the SRO's w.e.f. date, rate checks run only for bills from Mar-26; earlier → "Can't check".
- **Consequences:** bills outside a known tariff version get "Can't check: rate rules for this month not loaded". News reports say the CY2026 tariff applies until end-December 2026, so a new version is likely for Jan-27 bills (open risk).

## ADR-005 Golden set v1 — 21 Nov 2026, fixed 8 Dec 2026 — Accepted
- **Decision:** 30 synthetic cases (15 dev / 15 held-out), written before any measurement. 8 Dec pre-measurement fix (allowed because nothing was measured): sources, rules_as_of, changelog, realistic ToU rows for dev-12/ho-12, applied by `tools/fix_golden_v1.py`, new SHA-256 in `eval/FROZEN.sha256`. Commit after the LPS check.
- **8 Dec 2026, fix 2 (LPS base):** 3 real Oct-26 bills showed LPS 5% = 5% of "Electricity Charges" (before taxes), not of the after-tax total. Fixed by `tools/fix_golden_v1_lps.py` before any measurement; dev-08/ho-08 keep their injected errors. Final v1 SHA-256: `2054c5c31ac5a70c5df8450500eee2d2a74d5a860f67b69d886eb0e4fcb7030f`.
- **Rule from now on:** never edit v1 after commit; changes go to v2 with a changelog; v1 results stay reported. Held-out is run once per version, labelled.

## ADR-006 Focus: Development — 8 Dec 2026 — Accepted (supersedes QA focus in PROPOSAL)
- **Context:** trainer allows Development (integration, reliability, cost) or QA.
- **Decision:** Development. Golden set + results are still required, but the headline is reliability: fallback provider, timeouts/retries, error mapping, cost per call, daily cap.

## ADR-007 Backend: FastAPI, not Django — 8 Dec 2026 — Accepted
- **Options:** Django + DRF (admin, ORM, auth built in) vs FastAPI (small, async, Pydantic native).
- **Decision:** FastAPI. Why: the skills I need (REST, status codes, validation, DB, async, logging, errors) are framework-free; Django's built-ins (admin, user models) go unused because bills are never stored.

## ADR-008 Hosting: one Hugging Face Docker Space — 8 Dec 2026 — Accepted (supersedes Gradio/Streamlit recommendation in the 22 Nov final plan (private notes, not in the repo))
- **Decision:** FastAPI + simple HTML pages (Jinja2) in one Docker Space, free CPU, port 7860. API keys only in Space secrets. Vercel frontend (Stitch design) = later layer calling the same API; keys never in the frontend.
- **Consequences:** Space sleeps when idle (slow first request); disk is not persistent.

## ADR-009 LLM providers — 8 Dec 2026 — Accepted (supersedes Groq fallback in Chat 2)
- **Decision:** Gemini (trainer's key) primary, Claude (trainer's key, $50 cap, course/final project only) fallback, both behind one `extract_bill()` function. Log provider, latency, tokens and cost per call; daily cap; demo password/rate limit. One comparison run on the dev set (accuracy, latency, cost).
- **Open:** trainer's OK for the Claude key on a public link with a daily cap.

## ADR-010 Small database — 8 Dec 2026 — Accepted (engine confirmed in F2)
- **Decision:** two tables only: `request_log` (time, provider, latency, tokens, cost, outcome — no bill data) and `tariff_versions` (indexed by effective date). SQLAlchemy + Alembic. Tariffs load from YAML at start-up because HF disk resets. Likely engine: SQLite (free, no server); revisit if logs must survive restarts.

## ADR-011 Money as floats with ±Rs 1 tolerance — 21 Nov 2026 — Accepted
- **Why:** bills print 2 decimals, Gemini returns floats; tolerance absorbs KE's own rounding. Decimal = later if a check ever fails on rounding alone.

## ADR-012 F1 app structure — 8 Dec 2026 — Accepted — Option B, layered (chosen 8 Dec 2026)
- **Option A, flat:** everything in `app/main.py`. Fast to write; gets messy by F3.
- **Option B, layered (recommended):** `app/main.py` (create_app), `app/api/` (routes), `app/services/` (pure logic, e.g. upload validation), `app/core/config.py` (settings), `app/templates/`. Pure functions are unit-testable; routes stay thin.
- **Decision:** Option B, layered.

## ADR-013 Upload validation — 8 Dec 2026 — Accepted (with F1; corrected same day)
- Implemented in F1 (app/core/limits.py, app/main.py)
- **Context (verified in Starlette 1.x source + a test):** Starlette reads the WHOLE multipart body before the endpoint runs, and spools any file part over 1 MB (`MultiPartParser.spool_max_size`) to a temporary file on disk. So a size check inside the endpoint is too late, and "never touches disk" is false by default.
- **Decision:**
  1. Middleware checks `Content-Length` BEFORE parsing: missing → 411, larger than 5 MB + 64 KB (multipart overhead) → 413. Nothing is read.
  2. `create_app` sets `MultiPartParser.spool_max_size` to `MAX_UPLOAD_BYTES` + 64 KB, so every accepted file stays in RAM. (Updated 8 Dec: it was a fixed 6 MB, which would have let bills reach disk if `MAX_UPLOAD_BYTES` were raised above that.)
  3. Endpoint re-checks the real file size (empty → 400, > 5 MB → 413) and the type by magic bytes (JPEG, PNG, PDF; else 415).
  4. Bytes are never logged or saved; the upload is closed after the response.
- **Known gaps:** HEIC refused in F1; the spool setting is a global class attribute (documented in code); Hugging Face's proxy may enforce its own limits.

## ADR-014 Build mode — 8 Dec 2026 — Accepted
- **Context:** limited time before the deadline; the final viva needs me to understand every part.
- **Decision:** Claude Code writes all code. I review every plan and result. Every task adds an entry to the viva notes (private, `notes/`). No AI attribution lines in commits, but the README states that development is AI-assisted.
- **Consequences:** faster delivery; I must set aside study time to explain the code myself.

## ADR-015 Private notes and history rewrite before the first push — 8 Dec 2026 — Accepted
- **Context:** the repo becomes public, and old commits contained study notes, plans and exam dates. `.gitignore` only affects future commits.
- **Options:** (a) keep the notes in the repo; (b) add them to `.gitignore` only, which leaves them in history; (c) move them to an ignored `notes/` folder and remove them from history with `git filter-repo`.
- **Decision:** (c), done before anything was pushed. The same rewrite replaced my personal email with my GitHub noreply address.
- **Consequences:** all commit hashes changed; commits that only touched notes disappeared. A backup bundle outside the repo is kept until the first push works.

## ADR-016 Container and CI — 8 Dec 2026 — Accepted
- **Decision:** base image `python:3.11-slim`; run as uid 1000 (what Hugging Face uses); copy and install `requirements.txt` before the code so the layer is reused; allowlist `.dockerignore`; uvicorn access log off (it prints visitor IPs). CI on GitHub Actions: pytest, plus a Docker smoke test (build, run, `/health`, user id).
- **Consequences:** one requirements file for now, so test packages are also in the image. This is a known, small cost; split the file later.

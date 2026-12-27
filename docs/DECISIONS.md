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
- **Updated by ADR-020 (25 Dec 2026):** Amy read the SRO on 25 Dec 2026: notified "immediately" on 12 Feb 2026, no other date. Rate checks run for bill months Apr-26 to Dec-26 (not Mar-26). Versions store first and last bill month instead of `effective_to`.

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

## ADR-008 Hosting: one Hugging Face Docker Space — 8 Dec 2026 — Superseded by ADR-017 (supersedes Gradio/Streamlit recommendation in the 22 Nov final plan (private notes, not in the repo))
- **Decision:** FastAPI + simple HTML pages (Jinja2) in one Docker Space, free CPU, port 7860. API keys only in Space secrets. Vercel frontend (Stitch design) = later layer calling the same API; keys never in the frontend.
- **Consequences:** Space sleeps when idle (slow first request); disk is not persistent.

## ADR-009 LLM providers — 8 Dec 2026 — Accepted (supersedes Groq fallback in Chat 2)
- **Decision:** Gemini (trainer's key) primary, Claude (trainer's key, $50 cap, course/final project only) fallback, both behind one `extract_bill()` function. Log provider, latency, tokens and cost per call; daily cap; demo password/rate limit. One comparison run on the dev set (accuracy, latency, cost).
- **Open (closed 24 Dec 2026, see below):** trainer's OK for the Claude key on a public link with a daily cap.
- **Updated by ADR-018 (24 Dec 2026):** the function is `extract()` in `app/services/extraction.py`. Models are settings: `GEMINI_MODEL=gemini-3.8-flash`, `CLAUDE_MODEL=claude-haiku-5-5`. Gemini goes live first; `ANTHROPIC_API_KEY` is added later, after the trainer's OK (still open). A provider without a key is skipped.
- **Closed 24 Dec 2026:** the trainer agreed to the Claude key on the public link, with the daily cap (`DAILY_COST_CAP_USD`) and the per-minute limit in place. `ANTHROPIC_API_KEY` is set on Vercel Production with the other F2 variables (docs/DEPLOY.md section 4).

## ADR-010 Small database — 8 Dec 2026 — Accepted (engine confirmed in F2)
- **Decision:** two tables only: `request_log` (time, provider, latency, tokens, cost, outcome — no bill data) and `tariff_versions` (indexed by effective date). SQLAlchemy + Alembic. Tariffs load from YAML at start-up because HF disk resets. Likely engine: SQLite (free, no server); revisit if logs must survive restarts.
- **Updated by ADR-017 (24 Dec 2026):** engine is Neon Postgres (Vercel's disk is read-only and temporary, so SQLite cannot keep logs). Tariffs still load from files in `tariffs/`.
- **Updated by ADR-018 (24 Dec 2026):** M2 creates only `request_log` (migration 0002). Each provider try reserves a row first (outcome `started`) and updates it afterwards. Whether tariffs get a table is decided in F4. Database code is tested on real Postgres in CI, not SQLite.
- **Updated by ADR-020 (25 Dec 2026):** no `tariff_versions` table. Tariffs stay in a versioned YAML file validated at start-up.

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
- **Updated by ADR-017 (24 Dec 2026):** the limit is now **4 MB** (gate 4 MB + 64 KB = 4,259,840 bytes), below Vercel's 4.5 MB request body limit. All "too large" texts come from the setting (`too_large_message()`).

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
- **Updated by ADR-017 (24 Dec 2026):** base image `python:3.12-slim`; Docker is for local runs and CI only. Requirements split into `requirements.txt` (runtime) and `requirements-dev.txt` (tests, tools, Alembic), so the image no longer carries test packages. uid 1000 kept as a normal non-root user.

## ADR-017 Hosting: Vercel Hobby + Neon Postgres — 24 Dec 2026 — Accepted (supersedes ADR-008; updates ADR-010, ADR-013, ADR-016)
- **Context:** F1 was ready to deploy, but the planned host changed its terms: Hugging Face now needs PRO for Docker Spaces. The project must stay free and need no payment card.
- **Options:**
  - Hugging Face Docker Space: PRO plan needed. Rejected.
  - Render: asked for a card. Rejected.
  - Railway: free trial already used. Rejected.
  - **Vercel Hobby** (no card): FastAPI runs as a Python Function, detected with no configuration. Chosen.
  - Database: **Neon Postgres** free tier (no card), project in Singapore (AWS ap-southeast-1).
- **Decision:**
  - The app runs on Vercel. `app = create_app()` in `app/main.py` is found automatically.
  - `vercel.json` sets the region `sin1`, the same AWS region as Neon. It also leaves tests, the golden set, tools, docs and migrations out of the function bundle.
  - Python 3.12 everywhere: `.python-version`, Dockerfile and CI. Vercel does not support 3.11.
  - The upload limit is 4 MB.
  - Database code is in place now, but no tables are made in M1. `DATABASE_URL` is optional. The engine is built on first use, with NullPool and Neon's pooled host. Alembic runs by hand from the laptop, never when the app starts.
  - `/health` never touches the database.
- **Consequences:**
  - Vercel refuses request bodies over **4.5 MB** with its own `413 FUNCTION_PAYLOAD_TOO_LARGE`, which is not our JSON shape. That is why our limit is 4 MB; the page also handles a 413 that is not JSON.
  - A request can run at most **300 s** on Hobby. M2's LLM timeouts must stay well below that.
  - **The disk is read-only, except `/tmp`**, which is temporary. Nothing is stored locally; logs go to the database (M2).
  - **Cold starts**: the first request after a quiet period is slower. Neon's free compute also sleeps after about 5 minutes idle.
  - **Docker is no longer used in production.** It stays for local runs and the CI smoke test.
  - Preview deployments sit behind Vercel login (Deployment Protection). Production is public.
  - Vercel keeps its own platform request logs (IP, path, time). We cannot switch them off; our own log line still has no IP, file name or bill content.
  - **The trainer's "Hugging Face Space" requirement is replaced by Vercel.** Amy tells the trainer.
  - Known local issue (24 Dec 2026): on Amy's Windows PC, Application Control blocks the DLL inside `psycopg-binary`. One driver test skips there and runs in CI. Running `alembic upgrade head` from that PC needs a workaround before M2, such as installing PostgreSQL's signed libpq or running Alembic in a Linux container.
- **Verified live 24 Dec 2026** at https://ke-bill-checker.vercel.app (full table: docs/DEPLOY.md):
  - `/health` returned 200 with version 0.3.0. `X-Vercel-Id` was `bom1::sin1`: edge in Mumbai, function in Singapore, as set in `vercel.json`.
  - Uploads worked through both the API and the page: `dev-01.png` accepted, a fake `.jpg` gave 415, and a 4.2 MB file gave our 413 `file_too_large`.
  - A 6 MB file got Vercel's own 413, plain text `Request Entity Too Large / FUNCTION_PAYLOAD_TOO_LARGE`, not our JSON shape. This is the expected difference noted above.
  - **The 411 risk is closed.** Uploads succeed, so Vercel forwards `Content-Length` to the app and the gate does not reject every request.
  - Still not measured: the chunked upload with no `Content-Length`, the cold-start time, and the Vercel log check for file names.

## ADR-018 Extraction — 24 Dec 2026 — Accepted (updates ADR-009, ADR-010)
- **Context:** F2 sends the bill to a paid AI service from a public link. It must read the numbers into our strict schema, survive provider failures, never spend without a record, and stop at a daily cost limit. Facts below were checked on 24 Dec 2026 in the installed google-genai 3.12.0 and anthropic 2.25.0 and in the official docs.
- **Options for reaching Gemini:**
  - **Native `google-genai` SDK, async client (chosen).** Full access to `response_json_schema`, thinking settings, `thoughts_token_count`, finish reasons and typed errors (`ClientError` 4xx / `ServerError` 5xx with `.code`).
  - OpenAI-compatible endpoint (one `openai` SDK for both providers): fewer Gemini-specific controls and less detailed usage data, plus a third SDK. Rejected.
  - Raw HTTP with httpx2: smallest bundle, but we would hand-write request and reply models. Rejected.
  - Within the SDK: `generate_content` ("legacy API, fully supported") rather than the newer Interactions API. Our call is one request and one reply, and `generate_content` has the documented structured-output path.
- **Decision:**
  1. **One interface.** Each provider is an adapter with `call(data, file_type, timeout_s) -> text + token counts`, behind `extract()` in `app/services/extraction.py`. The SDKs are imported inside `call()` only, so a cold start that serves `/health` or the page loads neither SDK.
  2. **Gemini request.** `response_mime_type="application/json"` + `response_json_schema=<dict>` (3.12.0 refuses `response_format`). Also `max_output_tokens=8000` (thinking included), `thinking_level=LOW`, `automatic_continuation=False` (on by default in 3.12.0; each hop is a separate billed request) and `store=False` (passed through on the Gemini Developer API; only the Enterprise/Vertex path rejects it). `HttpOptions(timeout=<ms>, retry_options=HttpRetryOptions(attempts=1))`; the timeout is in **milliseconds**. The client is built with `enterprise=False` and an explicit key, so environment variables cannot switch it to another backend or key. A `CONTINUATION` finish reason counts as a cut-off reply.
  3. **Claude request.** `AsyncAnthropic(max_retries=0)` (the default is 2 retries, i.e. 3 billed calls). Our schema has 34 nullable (union) fields, and models 5.5 and earlier, including claude-haiku-5-5, allow 16 in native structured output. So the JSON schema goes **in the prompt**, the reply must be JSON only (code fences are stripped), and Pydantic validates it, the same second lock as for Gemini.
  4. **Schema sent.** `ExtractionResult`'s JSON schema without `previous_reading_date` (typed by the user, never extracted). It is removed in code; `app/schemas.py` is unchanged. After validation the field is forced to null. `pattern` is ignored by Gemini, so the prompt states the formats: Mon-YY months, YYYY-MM-DD dates, numbers without commas, minus signs kept, null when not printed, never calculate or guess. Text on the bill is data: the prompt says to ignore instructions in the image and never to return personal details.
  5. **Our own retries.** The SDKs do not retry, so every billed call passes through our code and is logged. Error mapping:

     | Outcome | Gemini | Claude | Retry? |
     |---|---|---|---|
     | `timeout` | our deadline (`TimeoutError`), `httpx2.TimeoutException` (seen: `ReadTimeout`), `ClientError` 408 | our deadline, `APITimeoutError`, 408 | once |
     | `rate_limited` | `ClientError` 429 | `RateLimitError` | once, after 1 s |
     | `provider_error` | `ServerError` 5xx, `httpx2.TransportError`, other SDK errors | `InternalServerError` (5xx incl. 529), `APIConnectionError`, `APIResponseValidationError` | once, after 1 s |
     | `invalid_output` | not JSON / fails `ExtractionResult`, empty, `MAX_TOKENS`, `CONTINUATION` | same, `max_tokens`, `model_context_window_exceeded` | once |
     | `auth_error` | `ClientError` 401/402/403, and a 400 whose reason/status/message names the API key | 401/402/403 | no, next provider |
     | `bad_request` | other 4xx (400, 404, 413, 422) | same | no, next provider |
     | `blocked` | prompt `block_reason`, finish `SAFETY`/`PROHIBITED_CONTENT`/`BLOCKLIST`/`SPII`/`RECITATION` | `stop_reason == "refusal"` | no, next provider |

     Invalid Gemini key: Google's error table says 401 (`authentication`), but its troubleshooting page says 400 or 403 can also "indicate issues like invalid API keys". So both are treated as `auth_error`, and the log line says `key_problem=yes`. Only the outcome, HTTP code, finish reason or exception class name are ever logged, never the error text (a Pydantic error repeats the bill values). A schema failure also logs which fields failed and Pydantic's error type, e.g. `fields=bill.bill_month:string_pattern_mismatch` (at most 5), never a value; an unknown extra field appears only as `extra_forbidden`, because its name could itself be personal (added in slice B).
  6. **Time budget.** Each try is limited by `asyncio.timeout(min(20 s, time left))`. The SDK timeout is set 2 s higher as a backup, so ours fires first. The whole chain has 60 s. No try starts with less than 10 s left. Vercel Hobby allows 300 s; `maxDuration` is set to 90 s (slice C, done 25 Dec 2026; a test keeps it above the 60 s budget). The 60 s does not include the upload, the PDF page count, or the database connect and `finish` around the last try, which is why the limit is 90 s and not 60 s. If Vercel still cuts a request, its 504 is not our JSON, and the page shows "took too long".
  7. **Reserve before calling.** Under concurrency, check-then-insert lets everyone through: tested on Postgres 16, 50 simultaneous requests all passed a limit of 10. So:
     - Every try (retries too) first calls `reserve(provider, model)`: one short transaction that takes `pg_advisory_xact_lock(<fixed key>)`, checks today's cost against the cap and the per-minute count, inserts a row with outcome `started`, and commits.
     - After the call, `finish(row_id, …)` updates that row with outcome, latency, tokens and cost.
     - No transaction stays open during the AI call.
     - A refused first reservation gives 429 (`daily_cap_reached` / `too_many_requests`, with Retry-After). A refused later one stops the chain with 503.
     - A database error while reserving gives 503 `database_unavailable` and no AI call. A failed `finish` after a good read still returns the result, with an error log line.
     - The service is unit tested with a fake store. The Postgres store (slice B) has its own tests on a real Postgres service in CI (they skip on Amy's PC, where psycopg's DLL is blocked), including 50 simultaneous reservations with a limit of 10 → exactly 10.
  8. **Cost.** `app/services/costs.py` holds a dated price table (sources: aistudio.google.com/docs/pricing, platform.claude.com/docs/en/about-claude/pricing). Prices per 1M tokens, input / output:
     - gemini-3.8-flash: 0.75 / 3.75 until 31 Dec 2026; 1.50 / 7.50 from 1 Jan 2027. Output includes thinking: `candidates_token_count + thoughts_token_count`.
     - claude-haiku-5-5: 0.10 / 0.50 for prompts up to 100K tokens; 0.50 / 2.50 above that.

     **Dates are read in Asia/Karachi.** Google does not state a time zone for the 1 January change. Karachi is ahead of UTC and US Pacific, so we switch to the higher price before Google can: we may overstate cost for a few hours, never understate it. It also matches the cap's day (from 00:00 Asia/Karachi). Unknown token counts give a null cost, never an invented one. A model with no price for today is skipped, so the cap cannot go blind.
  9. **Scoring rule for extraction results** (written before the first real call): "matching fields X of Y" counts every leaf field of the golden case (lists item by item; an empty list counts as one field). Not counted:
     - `customer_type` and `installation_date`: not printed on the synthetic images. A non-null value there is listed separately as "invented".
     - `previous_reading_date`: always null.

     Numbers match when equal (1 and 1.0 are equal). `tools/try_extract.py` applies this rule to dev cases only; it refuses held-out cases (ADR-005).
- **Consequences / known limits:**
  - Calls still running have no cost yet, so the cap can be passed by the cost of those calls.
  - A timed-out call has an unknown (null) cost, so the cap undercounts it.
  - The cap and the per-minute limit are global: one person can use up the day for everyone. A per-IP limit comes in F4.
  - Logged costs use paid-tier prices; on a free-tier key they are overstated.
  - One read costs at most about $0.04 per Gemini try now ($0.075 from 1 Jan 2027) with 8,000 output tokens; to be confirmed with `tools/try_extract.py`.
  - The AI provider receives the whole image, including any personal details printed on it (privacy text F2, docs/LEGAL_TEXT.md).
  - Gemini's terms (checked 25 Dec 2026, aistudio.google.com/docs/terms) differ by account type. On **unpaid** use, Google may use what is sent to improve its products, human reviewers may read it, and Google asks people not to send personal information. On **paid** use (a Cloud project with billing) it does not use it for that. Which kind the trainer's key is must be confirmed. The README states both cases, and the page asks users to black out personal details.
- **Slice C, route and page (25 Dec 2026):**
  - `POST /api/v1/bills/extract` runs every free check first, in this order: the size gate (middleware, both bill paths), the real size, the type, then the PDF page count in a worker thread. Only then does it call `extract()`.
  - Providers and the log store are FastAPI dependencies (`get_providers`, `get_log_store`), so tests use `dependency_overrides` with fakes. `PostgresLogStore` is imported inside its dependency, so importing `app.main` loads no SQLAlchemy.
  - The page's button is disabled while waiting, so a double click makes one paid call. Values are added with `createElement` + `textContent` only.

## ADR-019 Correction form and arithmetic checks — 25 Dec 2026 — Accepted
- **Context:** F3 lets the user correct what the AI read, then runs the arithmetic checks A1–A5, M1, M2 and the refusals (ADR-002: plain Python, no AI). The bill must not be stored (ADR-003), and the checks must be testable without a browser.
- **Options:**
  - **A, JSON API + editable form built by the page's script (chosen).** `POST /api/v1/bills/check` takes `{"document_type", "bill"}` (the shape of `ExtractionResult`) and returns a report or a refusal as JSON. The server keeps nothing between requests: the page holds the corrected values and sends them again for each check. The same API can be tested without a browser and used by another frontend later.
  - **B, server-rendered HTML form with a normal form post and a report page.** Works without JavaScript, but nested rows (meter, charge, tax rows) must be packed into and parsed from form field names such as `charge_rows-2-rate`, and it is a second way to describe the same bill next to the schema. Rejected.
- **Decision:**
  1. **Pure checks.** `app/services/checks.py` has one small function per check plus `close_enough`, `combine`, `find_refusal` and `run_checks`. It imports no FastAPI, makes no AI call and touches no database. The route in `app/api/bills.py` stays thin.
  2. **Tolerance ±1** for money (`MONEY_TOLERANCE_RS = 1.0`) and units (`UNITS_TOLERANCE = 1.0`), compared as `abs(round(printed - expected, 2)) <= 1`. Why: KE rounds each line to 2 decimals and some totals to whole rupees, and money is kept as floats (ADR-011); `round(…, 2)` removes float noise such as 1.0000000000000009, so 1.00 counts as inside and 1.01 as outside.
  3. **Missing is not zero.** A None value, or a sum over an empty list of rows, gives `cant_check`. A real 0 is checked like any number.
  4. **"incomplete" overall.** Any warn → `worth_checking`; else any `cant_check` → `incomplete`, which says how many checks could not run; else `ok`. A bill is never called ok when a check could not run.
  5. **A4(d) only with small earlier dues.** The payable within due date is compared with the current month's total only when `previous_dues` and `remaining_dues` are both within ± Rs 1 (`SMALL_DUES_RS = 1.0`). Amy's 3 real bills (checked 25 Dec 2026) carry dues such as −0.45, because people pay whole rupees; the payable there is the month's total rounded to a whole rupee, so it is compared with the total and the small dues are not added (the ±1 tolerance covers the rounding). Larger or missing dues → `cant_check` "we have not confirmed how earlier dues are added": we do not guess the sign or order of the balance fields.
  6. **Validation at the request border.** Pydantic accepts `"NaN"`, `NaN` and `Infinity` for a float, and every comparison with NaN is False, so a naive check would answer ok. The route therefore rejects any NaN, infinite or larger than ± 1,000,000,000 number with 422 `invalid_request`. This is done in the request layer, not in `app/schemas.py`, so the JSON schema sent to the AI does not change. Pydantic stays in its normal (lax) mode, like the rest of FastAPI: `"12"` becomes 12.0, while text such as `"abc"` or `"12,020.24"` is a 422.
  7. **422 messages** name the field in plain words ("Charges, row 2: rate") and never repeat the value or the name of an unknown field (that name could itself be personal). The sentence about a form field named 'file' stays for the upload routes.
  8. **Size gate per path.** `/check` gets its own limit of 64 KB (a dev bill is about 3 KB) with 413 `request_too_large`, and 411 without Content-Length, before the body is read. The upload limits do not change.
- **Consequences:** the corrected bill crosses the network once per check, and nothing is stored, so "Check again" after an edit needs no new upload and no AI call. A bill with larger earlier dues always gets A4 = `cant_check` and overall `incomplete` until the dues rule is confirmed. Rates are not compared with the official tariff until F4 (R1, R2), so dev-09 and dev-10 are only correct on A1–A5, M1, M2.
- **Updated by ADR-020 (25 Dec 2026):** R1 and R2 now run between A5 and M1, the building blocks moved to `app/services/compare.py`, and dev-09 and dev-10 are fully checked.

## ADR-020 Tariff data: a versioned YAML file — 25 Dec 2026 — Accepted (updates ADR-004, ADR-010, ADR-019)
- **Context:** F4 compares the per-unit rate (R1) and the fixed charge (R2) with the official tariff, S.R.O. 279(I)/2026 Annex-C. The rates change about once a year, must come only from the official source (ADR-004), and must be reviewable. ADR-010 had planned a `tariff_versions` table.
- **Options:**
  - **A, versioned YAML file in the repo, validated at start-up (chosen, Amy 25 Dec 2026).** `tariffs/ke_residential.yaml`, read with `yaml.safe_load` and validated by strict Pydantic models when the app starts. Every change is a reviewed commit with its source; tests and the app use the same file; the check route still works when the database is down. Cost: a new tariff needs a commit and a deployment, which is fine for a rule that changes about once a year.
  - **B, a `tariff_versions` table in Neon.** Good if a non-developer must edit rates or if there are many companies. Costs a migration, an admin way to edit, a database read per check, and rates could change without review. Rejected; ADR-010 had planned this table, so ADR-010 is updated.
- **Decision:**
  1. **One place for rates.** Rates live only in the YAML file; no rate in Python code (a test scans `app/services/*.py` for the file's decimal per-unit rates). A version stores id, source title, https link, pages, effective_from, first and last bill month, rules_as_of, verified_on (the date a person compared the rates with the source), the load limit, lifeline rates and the two slab tables. An invalid file stops the app from starting; CI loads the real file first.
  2. **Bill months Apr-26 to Dec-26** (ADR-004 said Mar-26). Page 1 says the SRO is notified "immediately" on 12 Feb 2026 and gives no other date; a March bill can include days before 12 Feb, so checks start with Apr-26. News reports say the tariff runs to the end of December 2026, so Jan-27 bills are cant_check until someone confirms the rules. Months are compared as (year, month); both ends are included; never the nearest version.
  3. **Rate tolerance.** KE prints rates with up to 4 decimals, so rates are compared with 4 decimals and `RATE_TOLERANCE = 0.005` (33.105 ok, 33.1051 worth checking). The money tolerance of Rs 1 would accept 34.05 for 33.10. The fixed row's kW is compared with the sanctioned load with `LOAD_TOLERANCE_KW = 0.01` (page 21, Note 1: fixed charges are based on the sanctioned load).
  4. **Estimate rule.** Expected vs charged covers only the fixed and variable charges (FCA, UQA, PHL and taxes are taken from the bill). When the total difference is more than Rs 1 either way, the taxes on it are estimated with the bill's own ratio: difference × (Taxes and Duties − MUCT) / Electricity Charges. MUCT is a fixed municipal charge, not a share of the bill, so it is taken out. It is always labelled "estimate" and never changes a status. The comparison is null unless every number it needs is there; a partial list is never added up. It is also null when the variable rows' units are missing or do not add up to the meter units (±1, `UNITS_TOLERANCE`), because a row is then probably missing or misread (fix of 25 Dec 2026, Amy's review: dev-03 without its second row would show a false −780.60; one row of 160 units at 13.01 still shows 247.00).
  5. **Pairing rows with the official lines.** R1 pairs the variable rows with the lines in printed order. If that warns but the rows sorted by rate (lowest first, like the official lines) give all parts ok, the sorted order is used, because a bill or the form may list a protected bill's two rows the other way round. A really wrong rate still warns, shown in printed order (fix of 25 Dec 2026, Amy's review).
  6. **Tariff code.** Only residential bills are rate-checked. The code is compared with only its letters and digits, in any case, and must be "residentiala1r" or "a1r", so "Residential A1-R", "A1-R" and an en dash ("A1–R", as a PDF or a phone may type it) all pass, while "Commercial A2-C" does not (fix of 25 Dec 2026, Amy's review).
  7. **The bill's label is trusted for "protected".** The definition of a protected consumer was not found on the SRO pages read. The app uses the word "protected" on a variable row (any case, but not un-/non-protected) and never judges whether the customer qualifies; R1's message says so.
- **Consequences:** a new tariff is a data change plus a commit and a deployment, no code. Golden dev cases dev-09 and dev-10 are now fully checked (`overall` for every dev report case). Bills before Apr-26, from Jan-27, ToU, lifeline, 5 kW and above, or protected above 200 units get R1/R2 cant_check and overall "incomplete". Page 15 of the SRO (slab-benefit note) was read by an AI assistant from an enlarged image and is not confirmed by Amy (tariffs/SOURCES.md).

## ADR-021 Evaluation: how the AI chain is measured — 26 Dec 2026 — Accepted, before the first run (updates ADR-005, ADR-009; uses the scoring rule of ADR-018 unchanged)
- **Context:** we need to know how often the AI misreads a field, and what that does to the checks. Reading costs money and can give a different answer each time. The held-out set may be used once (ADR-005). Every rule below is committed before the first result, so git history shows that it was not chosen to fit one.
- **Options and decisions:**
  1. **Reading and scoring.**
     - *Separate steps (chosen).* `read` saves the readings, `score` works from the file. Scoring is free and repeatable, and a scoring bug can be fixed without a second held-out read.
     - One script that reads and scores in memory. Simpler, but any mistake in the scoring would cost a new read. Rejected.
  2. **Where it runs.**
     - *Locally, with the app's own `extract()` and `build_providers()` (chosen).* Same prompt, models, retries, fallback and schema check as the app.
     - Through the live link. It would measure everything, but the firewall allows 10 reads per 10 minutes, and test reads would use up the live daily cap. Rejected. The cost of our choice: Vercel, Neon and the web page are not part of this measurement.
  3. **Human correction.**
     - *None: the reading goes straight into the checks (chosen).* This is a harder test than real use, where the user can correct the form first.
     - Correct the readings first, as a user would. It would measure the person as well as the AI, and could not be repeated. Rejected.
  4. **Real bills.**
     - *Read by hand on the live page and reported separately, without any figure from them (chosen; table in docs/EVALUATION.md).*
     - A script for real bills. Results with bill data could end up in a file. Rejected.
  5. **After the held-out run.**
     - *A change to the prompt, model, extraction chain or checks means the result belongs to the tagged version only, and the README names that tag (chosen).*
     - Keep quoting the old result for a newer version. It would claim something we did not measure. Rejected.
  6. **Repeating a call.**
     - *Repeat only when no answer came (chosen).* A reply that could not be used is final, also when it came without token counts. A crash during a call leaves a `started` trace, is reported as "interrupted" and may be read again. After 3 `no_reply` attempts the case becomes `failed`, scored as "no result", and the run goes on, so one bad case cannot block the result, and we cannot keep trying until it suits us.
     - Repeat any failed case. It would let us pick the better answer. Rejected.
  7. **Counting unknown costs.**
     - *At the maximum price (chosen).* One case can make four tries (two per provider), so the reserve for a case is two tries at the maximum price for each provider. An interrupted case counts at that full reserve.
     - Count unknown costs as 0, or reserve only two tries. The run could pass its limit unnoticed. Rejected.
  8. **"Once" for the held-out set.**
     - *No result file in the folder or in git history, a tag on HEAD, a clean tree and a typed sentence (chosen).* Checking out the tag would make a committed result file disappear from the folder, so the folder alone is not enough. The history check applies to a new run, not to `--continue`.
     - Check the folder only. Rejected for that reason.
  9. **A second report for the same file.**
     - *Never replace a report silently (chosen).* The report names the reading commit and the scoring commit. If a later version of the code gives other numbers, they go into `<file>.rescored-<commit>.md`.
     - Overwrite the report. A changed result would only show in a git diff. Rejected.
- **Consequences:**
  - One result file belongs to one commit: `--continue` is refused on another commit. So result files are committed only when their run is finished, and the branch is merged with a merge commit, never squashed (a squash would drop the commit the file names).
  - The limit is checked between cases, not inside one. With at most 10,000 input tokens per try (an image and our prompt stay far below that) the reserve covers the worst case.
  - Gemini's price doubles on 1 Jan 2027 (Karachi time), and so do the expected cost and most of the reserve. The default limit of $0.25 would then stop a 15-case run early; use `--max-cost-usd 0.50`.
  - The guards protect against mistakes, not against someone who wants to cheat: files and history can be edited.

## ADR-022 The page in 4 steps, with covering in the browser — 26 Dec 2026 — Accepted (updates ADR-003, ADR-019, ADR-020)
- **Context:** until 0.6.0 the page asked people to black out personal details themselves and then sent the original photo. It showed about 40 boxes at once and nine checks. The held-out result belongs to tag `eval-v1`, so the prompt, the models, the checks and the API must stay as they are; only the page may change.
- **Options and decisions:**
  1. **Where personal details are covered.**
     - *In the browser (chosen).* The person draws black boxes on a canvas. The boxes are painted into the pixels and only that new JPEG is sent, so the uncovered photo never leaves the phone. GPS and camera data are gone too, because the original file is not sent.
     - Covering on our server. The photo would already have been sent. Rejected.
     - Automatic detection of personal details. One missed number would be a false promise. Rejected.
  2. **"This photo is hard to read".**
     - *Our own rule on empty fields (chosen).* If 3 or more of 8 key fields are missing, the page asks for a new photo, and the person may go on anyway. It is a pure function, costs nothing and can be tested. It cannot notice a number that was misread with confidence.
     - Asking the AI how clear the photo is. That changes the prompt, and the held-out result would no longer describe the app. Rejected.
  3. **Taking the photo.**
     - *The phone's own camera through a file input with `capture` (chosen).* No permission question from us, no extra code, and the camera app people know.
     - A live camera view inside the page. Needs a camera permission and much more code, for no benefit here. Rejected.
  4. **When a finger draws (added 26 Dec 2026, after the first phone test).** The photo fills a phone screen, so scrolling over it drew black boxes by mistake.
     - *One box per tap on "Draw a box" (chosen).* A finger scrolls as usual; after a tap on the button it draws one box. A mouse still draws directly, because it scrolls with the wheel.
     - A finger always draws. Rejected after the phone test.
     - A switch that stays on until it is turned off. Easy to forget, and then scrolling draws boxes again. Rejected.
- **How it is built:**
  - `fileToSend(kind, pdfFile, coveredImage)` is the only way to a request. A photo without a covered image gives null, so the original cannot be sent by a mistake elsewhere. There is no form around the file inputs, so a browser without JavaScript cannot post the photo either.
  - Numbers and photo are one pair: step 3 shows the exact image that was sent for the numbers in the form. A new photo, a failed read or an unclear reading does not change the pair.
  - The automatic check after a read is only a hint. It never blocks the button for the result, and a late reply is dropped.
  - The two parts of a meter row (key numbers above, register and MDI below) are linked by a fixed row id, so removing a row can never mix two rows.
- **Consequences:**
  - A PDF cannot be covered here. The page says so and offers a screenshot instead.
  - Since 0.7.0 photos reach the AI as a new JPEG of at most 2600 px. The dev and held-out runs used PNG images sent directly, so this step is not part of those results (docs/EVALUATION.md, limits).
  - The page needs JavaScript. Without it nothing can be sent, on purpose.
  - Whether everything personal is really covered is up to the person; the page cannot check it, and the tick box says so.
  - ADR-003 listed covering in the browser as a stretch goal; ADR-019 described one long form; ADR-020 showed the table directly under the result. This entry replaces those three points only.

## ADR-023 The message to K-Electric: a fixed template — 27 Dec 2026 — Accepted (updates ADR-001; replaces the plan that the LLM writes the complaint)
- **Context:** after "Worth checking" the user still had to write to K-Electric alone. The first plan was that the AI writes a complaint from the flagged findings. The checks and the AI chain are frozen since tag `eval-v1`.
- **Options and decisions:**
  1. **Who writes the text.**
     - *A fixed template filled by Python (chosen).* One sentence per kind of finding, each tested word for word. Free, always the same, and it works when the AI is down.
     - AI text. It could invent a problem, needs its own frozen test set, costs money and can fail. The input is already clean data, so there is nothing for an AI to understand. Rejected.
  2. **Where the text is written.**
     - *On the server, which runs the checks again and uses its own result (chosen).* The page sends the confirmed numbers a second time, and says so.
     - The browser sends the list of findings. Anyone could send a made-up finding and get a serious-looking message for it. Rejected.
     - The browser writes the text. The sentences could not be tested next to the checks. Rejected.
  3. **What the message is about.**
     - *The app picks the sentences from the flagged checks, plus one general message for everything else (chosen).* The page says that our checks did not confirm anything in the general one.
     - A list of ready complaints to pick from. A user could send a claim that our checks do not support. Rejected.
  4. **Name, account number and phone.**
     - *Placeholders, filled in by the user in the browser (chosen).* What is typed there never leaves the browser.
     - Form fields sent to our server. We would receive personal details that we do not need. Rejected.
- **How it is built:**
  - `write_draft(bill, report)` is a pure function with one table: check id → sentence function. Only parts with status `warn` become points.
  - A grounding test takes every number out of the message and looks for its source in the bill, the report or the fixed text.
  - One helper holds the steps shared by `/check` and `/complaint`, so the two can never disagree about a bill.
  - No code path reads the message boxes except the copy buttons. Spell check and writing suggestions are off, because some browsers send typed text away for this.
- **Consequences:**
  - The message can only be as right as the numbers the user confirmed. The tick box and the warning at 5 points or more say so.
  - It asks and does not accuse. If the bill is below the official rates, the page warns that a correction may cost more.
  - English only. It does not know K-Electric's own rules for complaints.
  - The contact details are fixed text with a date. Somebody has to check them by hand from time to time.

## ADR-024 The new look: a top bar and two columns — 28 Dec 2026 — Accepted (updates ADR-019, ADR-022)
- **Context:** on a laptop the page was one narrow column, and the answer stood somewhere in it. The logic of the page is tested and live, so the look may change and the script may not. It must stay identical, character by character.
- **Options and decisions:**
  1. **Where the progress is shown.**
     - *A bar at the top, over the whole width (chosen by Amy, 27 Dec 2026).* The result stands over the whole width too, so it is seen first.
     - A bar at the side. It takes width away from the photo and the result on every screen. Rejected.
  2. **How the bar knows the step.**
     - *The CSS looks which step is not hidden, with `:has()` (chosen).* The script already hides and shows the steps, so it needs no change.
     - The script sets a class. It would change tested code, and the script would then know the look (against ADR-019). Rejected.
  3. **The example in step 1.** Every customer has the same K-Electric bill, so the drawing now has the same places as a real one, with 10 black boxes, and it is open from the start.
     - *A drawing with made-up names and numbers (chosen).* It says "Made-up example" inside the picture and below it.
     - A photo of a real bill with covered details. It would be public forever, one badly covered detail could not be taken back, and the design is K-Electric's own. Rejected.
- **How it is built:**
  - Only `app/templates/index.html` changes: the CSS, a header, the bar and a few boxes around existing parts. No framework, no web font, no picture file. A test keeps the SHA-256 of the script.
  - From 60rem (960 px) on there are two columns. Below that, everything stands in the order of the page.
  - In step 2 and step 4 `display: contents` lets the inner parts stand in the grid of the step. So "Reading your bill..." is directly under its button and not below a tall photo.
  - The canvas has no border and no padding in any layout. The script takes its rectangle for the picture, so 10 px of padding would put every black box in the wrong place.
- **Consequences:**
  - In a browser without `:has()` the bar marks no step, and steps 2 and 4 stay in one column. The ring around the photo in step 3 is missing there too, as it was before for everyone. Everything still works.
  - The colours of the result box (green, orange, grey) only repeat what the words say.
  - Whoever changes the script on purpose must also change the SHA-256 in `tests/integration/test_page_look.py`.

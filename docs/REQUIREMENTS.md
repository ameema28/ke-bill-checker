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
| 14 | The page shows "not affiliated with K-Electric" exactly once and "not financial or legal advice"; the privacy bullets describe only the test version; no report-footer disclaimer. **Since F2 (25 Dec 2026) the privacy bullets are the F2 text instead (F2 AC13)**; the rest still holds | integration |
| 15 | README: honest status, live link and CI badge, privacy, run steps, limitations, no invented numbers | review |

## F2 Extraction — FINAL (24 Dec 2026; decisions in ADR-018) — built 25 Dec 2026 (slices A–C); live 25 Dec 2026 as 0.4.0 (results: docs/DEPLOY.md section 5)
Route and page: `app/api/bills.py`, `app/templates/index.html`. Integration tests: `tests/integration/test_api_extract.py`, `tests/integration/test_page_f2.py`.
**US-2.1** As a KE customer, I want the app to read the numbers from my bill, so I don't have to type them.
**US-2.2** As the owner of a paid AI key on a public link, I want every call logged with its cost and a daily limit, so nobody can drain the key.

| # | Acceptance criterion | Test type |
|---|---|---|
| 1 | POST `/api/v1/bills/extract` with a valid JPEG, PNG or PDF returns 200 `{"document_type", "bill", "read_by"}`. `bill` passes the BillRecord schema and `previous_reading_date` is always null | unit + integration |
| 2 | All F1 upload rules also hold on this path (411, 413 before the body is read, 415, 400, 422, in-memory only, nothing saved) | integration |
| 3 | A PDF with more than 3 pages → 422 `too_many_pages`. A PDF whose pages cannot be counted (broken, or a password is needed to open it) → 422 `unreadable_pdf`. A PDF with only an owner password (it opens without one) is accepted. All before any AI call | unit + integration |
| 4 | Another company's bill or not a bill: 200 with that `document_type` and `bill` = null, and the page says so | unit + integration |
| 5 | Timeout, 429, 5xx, or a reply that fails our schema (also an empty or cut-off reply): one retry on the same provider, then the next provider. 400/401/403/404: no retry, next provider at once, logged as an error without the key (a 400 that names the API key is logged as a key problem). A safety block or refusal: no retry, next provider | unit |
| 6 | All providers fail, or no key is set: 503 `extraction_unavailable`. A provider without a key is skipped, so the app works with Gemini only. A provider whose model has no price for today is skipped too (the cap cannot count it) | unit |
| 7 | One try lasts at most 20 s and the whole request at most 60 s (settings). No try starts with less than 10 s left. Vercel's `maxDuration` (90 s) stays above the 60 s budget | unit (fake clock) + config test |
| 8 | Before every provider try (retries too) the app **reserves** one request_log row with outcome `started`, in one short transaction under a Postgres advisory lock that also checks the cap and the per-minute limit. After the try, the row is updated with outcome, latency_ms, input_tokens, output_tokens, cost_usd. No transaction stays open during the AI call. Columns: created_at (UTC, timezone-aware, indexed), provider, model, outcome, latency_ms (null while started), input_tokens, output_tokens, cost_usd. Never bill data, file name or IP | unit (fake store) + Postgres |
| 9 | cost_usd uses a price table with start and end dates; Gemini thinking tokens are counted as output. If token counts are unknown (timeout), cost is null, never invented | unit |
| 10 | If today's cost (from 00:00 Asia/Karachi) has reached `DAILY_COST_CAP_USD` (default 0.50), the reservation is refused: on the first try 429 `daily_cap_reached` with Retry-After and no AI call; on a later try (retry or fallback) the chain stops with 503 `extraction_unavailable` | unit + Postgres |
| 11 | If `MAX_CALLS_PER_MINUTE` (default 10, all users together) reservations already exist in the last 60 s, the reservation is refused the same way (429 `too_many_requests` with Retry-After on the first try). 50 simultaneous reservations with a limit of 10 → exactly 10 succeed | unit + Postgres |
| 12 | If the database is not configured or cannot be reached when reserving: 503 `database_unavailable` and no AI call (we cannot check the cap). If only the update AFTER a successful read fails, the user still gets the result and we log an error line without bill data | unit + integration |
| 13 | (Since 0.5.0 the read-only tables are replaced by the F3 correction form, F3 AC 12–13; the rest still holds.) The page shows the F2 privacy text from docs/LEGAL_TEXT.md, a waiting message, the values in a read-only table, and friendly 429/503 messages. All values are shown with textContent, never innerHTML. Also: the button "Read my bill" is disabled while waiting (a double click makes one call); a null value shows "Not found on the bill", except a blank MDI, Units or Rate cell, which shows "–" (the notice explains the dash); amounts, subtotals and totals show with commas and exactly 2 decimals (12,020.24), a missing amount never becomes 0.00, and rates, units, readings and kW are shown as printed (fix of 25 Dec 2026); "Read by AI. Please compare these numbers with your bill." and the AI's name appear above the result; Vercel's non-JSON 413 and 504 get clear messages; the page works on a phone | integration + manual (DEPLOY checks 13, 14) |
| 14 | Text printed on the bill is treated as data: the prompt says to ignore any instructions in the image and never to return personal details | unit |
| 15 | On the live link, dev-01.png is read; the exact number of matching fields is recorded. Scoring rule (fixed before the first real call): every leaf field of the golden case counts, except `customer_type` and `installation_date`, which are not printed on the synthetic images; a non-null value in those two is listed separately as "invented". `previous_reading_date` is never scored (typed by the user) | manual + `tools/try_extract.py` |
| 16 | All tests pass in CI, with no real AI call and no secret | CI |

## F3 Correction form + arithmetic checks — FINAL (25 Dec 2026; decisions in ADR-019) — built 25 Dec 2026 (version 0.5.0); merged (PR #2) and live 25 Dec 2026; live checks 17, 18, 19, 21 passed, 20 postponed (docs/DEPLOY.md section 5)
Route: `app/api/bills.py`; checks: `app/services/checks.py` (pure functions); page: `app/templates/index.html`. Slice 1 = API and checks, slice 2 = the page. Tests: `tests/unit/test_checks*.py`, `tests/unit/test_request_border.py`, `tests/integration/test_api_check.py`, `tests/integration/test_page_f3.py`.
**US-3.1** As a KE customer, I want to fix any misread number before checking, so a reading mistake doesn't cause a false alarm.
**US-3.2** As a KE customer, I want to see which sums on my bill agree, which are worth checking and which can't be checked, so I know where to look.

| # | Acceptance criterion | Test type |
|---|---|---|
| 1 | POST `/api/v1/bills/check` takes JSON `{"document_type", "bill"}` (same shape as ExtractionResult) and returns 200 with status `report` or `refused`. No AI, no database | integration |
| 2 | Refusals run before any check, in this order: `not_a_bill`, `not_ke` (document_type `other_bill`), `tou`, `multi_month` (no_of_months > 1). Reply: `{"status":"refused","reason","message"}`. No checks are returned. `ke_bill` with bill null → 422 | unit + integration |
| 3 | A report has `overall` and `checks` for A1, A2, A3, A4, A5, M1, M2, in that order. Each check: id, title, status (`ok` \| `warn` \| `cant_check`), one plain sentence, and a list of parts. Each part: label, status, printed, expected, difference (numbers may be null) | unit + integration |
| 4 | One rule combines parts: any warn → warn; else any cant_check → cant_check; else ok. No parts → cant_check | unit |
| 5 | Overall: any warn → `worth_checking`; else any cant_check → `incomplete`; else `ok`. `incomplete` says how many checks could not run. Never call a bill ok if a check could not run | unit |
| 6 | Comparison: `abs(round(printed - expected, 2)) <= 1` is ok. Constants: `MONEY_TOLERANCE_RS = 1.0`, `UNITS_TOLERANCE = 1.0`. Edge tests: 0.99, 1.00, 1.01, both directions | unit |
| 7 | A missing number (None) → cant_check. It is never treated as 0, and a real 0 is never treated as missing. A sum over an empty list (no meter rows, no charge rows, no tax rows) is missing too, never 0 | unit |
| 8 | **A1:** each meter row, units = current − previous. Current below previous → warn, with the hint that the meter may have been replaced or a reading misread. **A2:** each charge row (not tax rows), units × rate = amount. The part label is the row label; when the label is blank or used by another charge row, the row number is added, e.g. "Uniform Quarterly Adjustment (row 4)". **A3:** sum of UQA row units = sum of meter units. No UQA row, or no meter row → cant_check. **A4** parts: (a) charge row amounts add up to Electricity Charges; (b) tax row amounts add up to Taxes and Duties; (c) Electricity Charges + Taxes and Duties = total for the current month; (d) payable within due date = that total, ONLY if previous_dues and remaining_dues are both within ± Rs 1 (`SMALL_DUES_RS = 1.0`; real bills carry dues such as −0.45 because people pay whole rupees). The payable is the total rounded to a whole rupee, so it is compared with the total and the small dues are not added. If either due is larger or missing, (d) is cant_check: "we have not confirmed how earlier dues are added". Do not guess the sign or order of the balance fields. **A5** parts: surcharge 5% and 10% = 5% / 10% of Electricity Charges; payable with each = payable within due date + that surcharge. **M1:** bill_charge_mode, trimmed and in capitals, is NORM → ok; another value → warn "not marked as a normal reading"; None or blank (spaces only) → cant_check. **M2:** 1 → ok; None → cant_check; below 1 → warn (more than 1 was already refused) | unit |
| 9 | The server validates again: unknown field, wrong type, or a number that is NaN, infinite or beyond ± 1,000,000,000 → 422 `invalid_request`. The message names the field in plain words (e.g. "Charges, row 2: rate") but never repeats the value, and never repeats an unknown field's name. For the bill month and a usage-history month it adds "Please write it like Sep-26." The 422 sentence about a form field named 'file' stays for the upload routes only. (Pydantic accepts "NaN" for a float, and every comparison with NaN is False, so a naive check would answer ok.) | integration |
| 10 | A check request over 64 KB → 413, without Content-Length → 411, before the body is read (the size gate has a limit per path; upload limits unchanged). The 413 sentence does not talk about a file | unit + integration |
| 11 | For all dev golden cases: refusals match status and reason; for reports A1–A5, M1 and M2 match the expected values. Where expected has `flagged_row_contains` and the warning is one of these checks, a part with status warn has that text in its label. `overall` is not compared for dev-09 and dev-10: they need R1/R2 (M4). These tests use the golden bill values, not images, so they say nothing about AI reading | unit |
| 12 | After a read, the page shows an editable form instead of the read-only tables: every extracted field can be edited; charge and tax rows can be added and removed, with a "type" select for kind; usage history sits in a closed `<details>`. previous_reading_date is not shown and is sent as null | integration + manual |
| 13 | Number boxes accept commas and spaces ("12,020.24") and send a number; an empty box sends null. Text that is not a number shows a message next to that box, puts the focus there, and sends nothing. Rates show at least 2 decimals and keep up to 4 (33.10, 0.5194); amounts show 2 decimals, no commas inside boxes | integration + manual |
| 14 | "Check my bill" shows the report under the form, warnings first, using words as well as colour: OK / Worth checking / Can't check. Editing any value afterwards hides the old report and says "You changed a number. Check again." Checking again needs no new upload and no AI call. A second click while waiting sends nothing | integration + manual |
| 15 | Wording: "Worth checking" always says the number may have been misread and to compare it with the bill first. Never "error by K-Electric", "overcharged" or "proof". The page says rates are not compared with the official tariff yet. A line above the form says: "Your corrections are sent to our server for the checks and are not saved." (in docs/LEGAL_TEXT.md first) | unit + integration |
| 16 | textContent / value only, never innerHTML. Labels are linked to inputs. Usable at 375 px without sideways page scroll | integration + manual |
| 17 | No bill value, label or field content appears in our logs (the log test covers `/check`) | integration |

## F4 Rate checks + report — DRAFT
**US-4.1** As a customer, I want to know if I was charged the official rate, in rupees, with the source.
AC drafts: R1/R2 use the tariff version for the bill month; report shows expected vs charged (Rs), source title + link + "rules as of <date>"; bill months without rules → "Can't check"; privacy note + disclaimer on the report; rate limit per IP.

## F5 Complaint draft — DRAFT
**US-5.1** As a customer with a flagged bill, I want a ready complaint text listing only the flagged items.
AC drafts: complaint_set_v1 written and frozen before building; the LLM gets only flagged findings + figures; personal details are placeholders; no flags → no complaint; never invents an issue; includes KE 118 / NEPRA channels (hard-coded); user copies it, app never sends it.

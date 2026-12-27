# KE Bill Checker

**Unofficial — not affiliated with K-Electric.** Information only, not financial or legal advice.

- Live app: https://ke-bill-checker.vercel.app (free hosting: the first visit after a quiet spell can be slow)
- CI status: [![CI](https://github.com/ameema28/ke-bill-checker/actions/workflows/ci.yml/badge.svg)](https://github.com/ameema28/ke-bill-checker/actions/workflows/ci.yml)

Deployed on Vercel; Docker is for local runs and CI.

## The problem

A Karachi residential electricity bill has slab rates, fixed charges, adjustments, surcharges and taxes.
Most people cannot tell whether the arithmetic adds up or whether the official rate was used.

## Planned flow

Photo or PDF of a bill → you cover your personal details → AI reads the numbers → you correct them → plain Python checks them → plain-language report
("OK / Worth checking / Can't check") → a ready message to K-Electric about the flagged items only, which you send yourself.

| Feature | What it adds | Status |
|---|---|---|
| F1 | Web app, health check, upload checks, Docker, CI, deployment | deployed (24 Dec 2026) |
| F2 | AI reads the numbers (Gemini, with Claude as fallback), cost log and daily cap | live (25 Dec 2026, version 0.4.0) |
| F3 | Correction form, arithmetic checks, polite refusals | live (25 Dec 2026, version 0.5.0) |
| F4 | Official rate checks, expected vs charged, report | live (26 Dec 2026, version 0.6.0) |
| F6 | The page in 4 steps, personal details covered in the browser | live (26 Dec 2026, version 0.7.0) |
| F5 | A ready message to K-Electric about the flagged items, and a general one | live (27 Dec 2026, version 0.8.0) |
| New look | A bar with the 4 steps, two columns on a laptop, the result first in a coloured box (style only) | built (28 Dec 2026, version 0.9.0), not live yet |

## What works today

The page has 4 steps, one on the screen at a time. **Back** never loses the numbers you corrected:

1. **Add your bill.** "Take a photo" opens the phone's own camera; "Choose a file" takes a JPEG, PNG or PDF.
   There are three tips for a good photo and a made-up example.
2. **Cover your personal details.** You draw black boxes on the photo. On a phone, tap **Draw a box** and drag
   over one detail; one tap allows one box, and otherwise your finger just scrolls. With a mouse, drag directly; the
   keyboard works too.
   The boxes are painted into a **new picture, and only that picture is sent**: the original photo never leaves
   your device, and its GPS and camera data are not sent either. Nothing is sent before you tick the box "I
   covered my personal details, or I agree that what is visible is sent to the AI service." A PDF can't be
   covered here; the page says so and suggests a screenshot instead.
3. **Compare a few numbers.** The page shows the picture that was sent next to five key numbers: bill month,
   previous and current reading, units, and the amount payable within the due date. All other numbers are in a
   closed block that you can open and correct; they are used in the checks too, open or closed. If something does not fit
   together, a line says so and "Show me" opens the right place. If too many key numbers are missing, the page
   asks for a better photo.
4. **Your result.** One sentence first ("We found nothing to question.", "1 thing to look at." or "We could not
   check everything."), then what you were charged, what the official rates give and the difference, then the
   checks that are "Worth checking". Anything that could not be checked is named, never hidden. "See all 9 checks"
   opens the details.

   **Ask K-Electric about it** (since 0.8.0): if something is "Worth checking", the app writes a polite message that
   lists only those points, with the numbers you confirmed. You add your name and account number in your browser, copy
   the message and send it yourself. **My problem is something else** holds a general message to fill in, for problems
   the checks can't see. **Where to send it** lists the contact details.

More about how it works:

- An AI service reads the billing figures. A box the AI could not fill stays empty, never 0. Amounts show 2
  decimals (12020.24, no commas inside a box); rates show at least 2 and up to 4 decimals (33.10, 0.5194), so
  no printed digit is lost; units and readings show as read. You may type commas and spaces ("12,020.24"); text
  that is not a number gets a message next to its box and nothing is sent.
- **Yes, show my result** sends the corrected figures to our server, which runs the arithmetic checks A1–A5,
  M1 and M2 in plain Python (no AI call, nothing saved). "Worth checking" always says that a number may have
  been misread and asks you to compare it with your bill first. After a correction you can check again without
  a new upload.
- **Official rate checks (F4):** R1 compares each per-unit rate (and its units) and R2 the fixed charge per
  kW (and its kW) with the official K-Electric tariff, S.R.O. 279(I)/2026 Annex-C, for bill months Apr-26
  to Dec-26. With the result the page shows the charged total, the total at official rates and the
  difference in rupees; the closed block has a table **Charged / Official / Difference** for the fixed charges,
  the variable charges and their total. When the difference is more than Rs 1,
  an **estimate** of the taxes on it is shown, worked out with the share of taxes on your bill. The source
  is a link to the official PDF, with "Rules as of" the date we last compared our copy with it. A
  "Worth checking" here says the number is different from the official table we loaded and may have
  been misread. The rates live in one file, `tariffs/ke_residential.yaml`, checked when the app starts
  (sources: `tariffs/SOURCES.md`); a new tariff is a new entry in that file, not new code.
- Time-of-use bills and bills for more than one month still get the form, so a misread value can be
  fixed; the check then explains politely that they aren't supported yet. Another company's bill, or a
  file that is not a bill, is refused straight after the read.
- `POST /api/v1/bills/extract` reads a bill for programs. It replies
  `{"document_type": "ke_bill" | "other_bill" | "not_a_bill", "bill": {...} or null, "read_by": "gemini" | "claude"}`.
  `bill` is null for another company's bill or a file that is not a bill.
- `POST /api/v1/bills/check` takes `{"document_type", "bill"}` (the same shape) as JSON and replies
  `{"status": "report", "overall": "ok" | "worth_checking" | "incomplete", "summary", "checks": [...],
  "tariff": {...} or null, "comparison": {...} or null}` or
  `{"status": "refused", "reason": "not_a_bill" | "not_ke" | "tou" | "multi_month", "message"}`. Each check
  has an id, title, status, sentence and parts (label, status, printed, expected, difference). A missing
  number is never treated as 0, and a bill is never called "ok" if a check could not run. The checks come
  in the order A1–A5, R1, R2, M1, M2. `tariff` names the official version used (id, source_title,
  source_url, rules_as_of, category); `comparison` holds fixed, variable and total, each with charged,
  expected and difference (charged − expected), plus `tax_estimate`. Both are null when the rates could
  not be compared; `comparison` is also null when a number or a row it needs is missing.
- **The message is a fixed template, not AI text.** `POST /api/v1/bills/complaint` takes the same body as `/check`,
  runs the checks again and writes one sentence for each flagged point. It replies
  `{"status": "draft", "subject", "body", "points", "may_go_up"}`, `{"status": "nothing_flagged", "message"}` or the
  same refusal as `/check`. A caller cannot send a finding: an extra field gets 422. `may_go_up` is true when the
  official rates give more than the bill, so a correction could cost more; the page says so.
- Every request to the AI is logged (time, service, model, outcome, time taken, tokens, cost) and counted
  against a daily cost cap and a per-minute limit (see below).
- `POST /api/v1/bills/upload` (from F1) still checks size and type only, with no AI call.
- `GET /health` returns the status and version. It does not depend on the database.

The file type is decided by the file's first bytes, not by its name. Errors always have the shape
`{"error": {"code": "...", "message": "..."}}`:

| HTTP code | When |
|---|---|
| 400 | the file is empty |
| 411 | the request does not state its size |
| 413 | the file is larger than 4 MB; or a check or complaint request is larger than 64 KB |
| 415 | not a JPEG, PNG or PDF |
| 422 | no file was sent; or a PDF with more than 3 pages, or one that cannot be opened (no AI call is made); or a check or complaint request with a wrong, unknown or unusable value (NaN, infinite, beyond ±1,000,000,000). The message names the field ("Charges, row 2: rate") but never repeats what was sent |
| 429 | today's cost cap is reached, or too many reads in the last minute (with a `Retry-After` header) |
| 503 | no AI service could read the bill, or the usage log (database) cannot be reached, so the cap cannot be checked and no AI call is made |
| 500 | a bug on our side (no internal details are shown) |

## Privacy and data policy

This is the text the page shows (from [docs/LEGAL_TEXT.md](docs/LEGAL_TEXT.md)):

**What happens to your bill**

- To read your bill, we send the whole image or PDF to an AI service: Google Gemini, or Anthropic Claude if
  Gemini is down. That includes anything printed on it, such as your name and account number. That
  service's own data policy applies (link in the README).
- So please black out your name, address, account number and CNIC (if shown) before uploading.
- We never extract, store or log personal details. We only read the billing figures (units, charges,
  taxes, dates).
- We do not save your bill photo or PDF. It stays in memory and is dropped as soon as it has been read.
- We keep a small technical log (time, which AI service, how long it took, cost, success/failure). It never
  contains numbers or text from your bill.
- Please don't upload anyone else's bill without their permission.

Since 0.7.0 the page also says, above its buttons: "Cover your personal details first. Only the covered picture is
sent to the AI service. We never save your bill." So for a photo, "the whole image" above means the covered picture.
A PDF is sent whole, as it is.

With the numbers the page also says:

- Your corrections are sent to our server for the checks and are not saved.
- We compare the per-unit rate and the fixed charge with the official tariff. Other charges and taxes are only checked as sums.

Since 0.8.0, with the message to K-Electric:

- To write the message, the numbers you confirmed are sent to our server again. They are not saved.
- Fill in the words in [brackets]. What you type here stays in your browser and is not sent to us.
- This draft lists only the items our checks flagged. Review it before sending. The app never sends anything for you.

**The AI services' data policies** (what they do with the file we send):

- **Google Gemini:** [Gemini API Additional Terms of Service](https://aistudio.google.com/docs/terms),
  section "How Google Uses Your Data". The rules differ by account type. On **unpaid** (free-tier) use,
  Google may use what is sent to improve its products, and human reviewers may read it. Google asks people
  not to send personal information there. On **paid** use (a Cloud project with billing), Google does not
  use it to improve its products and keeps it only for a limited time to detect abuse.
- **Anthropic Claude:** [Commercial Terms](https://www.anthropic.com/legal/commercial-terms) ("Anthropic may
  not train models on Customer Content") and
  [how long API data is kept](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data)
  (normally deleted within 30 days).

Summaries checked on 25 Dec 2026. The linked pages are what counts. This is the main reason the page asks
you to cover your personal details before anything is sent.

Also:

- Our own request log line has the request id, path, status, time taken, file size and file type. It never
  has the file name, the file or the figures.
- The hosting platform (Vercel) keeps its own request logs, such as IP address, page and time. We cannot
  switch those off.

## Daily cost cap

The app reads bills with paid AI keys from a public link, so spending is limited before every call:

- **Daily cap:** once today's logged cost reaches `DAILY_COST_CAP_USD` (default $0.50, the day starts at
  00:00 Pakistan time), new reads get 429 `daily_cap_reached` until midnight.
- **Per minute:** at most `MAX_CALLS_PER_MINUTE` (default 10) AI calls start in any 60 seconds, for all users
  together. More get 429 `too_many_requests`.
- **Per connection (Vercel firewall, since 26 Dec 2026):** at most 10 reads from one IP address in 10 minutes. Vercel
  answers the 11th with its own 429 (not our JSON) before our code runs; the page says "Too many bills from
  this connection in a short time. Please wait 10 minutes and try again." Steps: `docs/DEPLOY.md` section 5.
- Each call first **reserves** a row in the request log, in one short locked database transaction that
  also checks both limits. So many people at once cannot all slip past the limit. If the database cannot
  be reached, no AI call is made (503).
- One read gets at most two tries per AI service and 60 seconds in total.

Why it works this way: [docs/DECISIONS.md](docs/DECISIONS.md), ADR-018.

## Tech stack

| Tool | Why |
|---|---|
| Python 3.12 | readable, and the language of the checks and tests; the version Vercel runs |
| FastAPI + Pydantic | small web framework with strict validation of data |
| Jinja2 | simple HTML pages without a separate frontend |
| Uvicorn | the server that runs the app locally and in Docker |
| pytest | automated tests |
| google-genai, anthropic | official SDKs for Gemini (reads the bill) and Claude (fallback); loaded only when a bill is read |
| pypdf | counts a PDF's pages before any AI call |
| Pillow | draws the synthetic test bills |
| Vercel (Hobby) | free hosting; the app runs as a Python Function |
| Neon Postgres | free database for the request log, which also enforces the cost cap |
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

Then open http://localhost:7860. The page and `/health` work with no key and no database. **Read my bill**
then answers 503 "database_unavailable", because without the request log the cost cap cannot be checked.
To really read a bill you need an AI key and a Postgres database with the `request_log` table, so
the easiest way is Docker (below).

`requirements.txt` lists what the running app needs (Vercel and Docker install it);
`requirements-dev.txt` adds the test, tool and migration packages.

## Run it with Docker

```powershell
docker build -t ke-bill-checker .
docker run --rm -p 7860:7860 --env-file .env ke-bill-checker
```

`--env-file .env` passes your own settings (`DATABASE_URL`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`) into the
container. Leave it out to run without them. Write the values without quotes, because Docker keeps quotes
as part of the value. With real keys and the Neon database, every local read is a real, paid call that
counts against the same daily cap as the live app. Details: [docs/DEPLOY.md](docs/DEPLOY.md) section 1.

## Run the tests

```powershell
python -m pytest -v
```

The tests make no network calls and no real AI call: the AI services are replaced by scripted fakes. The
tests in `tests/postgres` need a local throwaway Postgres (`TEST_DATABASE_URL`). Without one they skip;
in CI they run against a `postgres:18` service, the same major version as Neon. The page's own
helper functions are run with Node (`tests/integration/test_page_f3.py`, `f4`, `f5` and `f6`); without Node they skip on a PC,
and in CI (`NODE_TESTS_REQUIRED=1`) a missing Node is a failure.

## Project structure

```
app/            the application
  api/          routes: pages, health, upload, extract, check, complaint
  core/         settings, errors, request size limits, route paths, request log line, database connection
  models/       request and reply shapes (api.py) and database tables (db.py: request_log)
  services/     upload rules, extraction chain, AI adapters, prices, request log and limits, checks,
                tariff file (tariff.py), rate checks (rates.py), message to K-Electric (complaint.py)
  templates/    the HTML page (4 steps: add, cover, compare, result)
  schemas.py    the bill fields the AI extracts (no personal fields)
migrations/     database changes (Alembic), run by hand, never by the app
tests/          unit, integration and Postgres tests
tools/          synthetic bill images, golden set fix scripts, try_extract (one real read, by hand),
                run_eval (the evaluation: read, score) and eval_score (its scoring functions)
eval/           golden set and its SHA-256; results/ holds the evaluation runs (synthetic bills only)
tariffs/        the official tariff (ke_residential.yaml) and where every rate comes from (SOURCES.md)
docs/           requirements, decisions, evaluation, bill layout, legal text, deployment
vercel.json     Vercel region and files left out of the deployed function
```

## Evaluation

Golden set v1 has 30 synthetic cases (15 dev / 15 held-out). It was written before any measurement and is
frozen by SHA-256: a test fails if the file changes. Corrections made before the freeze are recorded in
[docs/DECISIONS.md](docs/DECISIONS.md) (ADR-005).

Results of 26 Dec 2026 on **synthetic images only**. The readings went into the checks without any correction:

| | Dev (used for tuning, not blind) | Held-out (read once, at tag `eval-v1`) |
|---|---|---|
| Fields matching | 1251 of 1251 | 1261 of 1261 |
| Planted errors caught | 8 of 8 | 8 of 8 |
| False alarms | 0 of 91 | 0 of 91 |
| Overall result right | 11 of 11 | 11 of 11 |
| Unsupported bills refused correctly | 4 of 4 | 4 of 4 |

The held-out result belongs to the version tagged `eval-v1`. Both sets are clean images with the same drawn
layout, so this does not say how well the app reads real bills, photos or other layouts. The method was written
down before the first run; method, full results, limits and an honesty note:
[docs/EVALUATION.md](docs/EVALUATION.md). Treat every number the app shows as "to be compared with your bill".

`tools/run_eval.py read` reads the golden bills through the app's own AI chain (real, paid calls, with a cost
limit) and saves every reading. `tools/run_eval.py score <file>` scores a saved file, free and as often as you
like: fields and checks separately, always as "x of n". The held-out set was read once and is not read again.

To draw the synthetic bill images (git ignores them):

```powershell
python tools/make_bill_images.py --split all --out eval/images
```

## Known limitations

- The AI can misread a number. It was measured only on 30 clean synthetic images with one drawn layout, not
  on phone photos or other layouts (see Evaluation). The form lets you correct it; the checks only see the
  numbers in the form.
- On a small bill a misread digit can change an amount by less than Rs 1, so the checks can still say OK.
- Gemini read every bill in the evaluation, so how well the Claude fallback reads is not measured.
- Only the per-unit rate and the fixed charge are compared with the official tariff (S.R.O. 279(I)/2026,
  bill months Apr-26 to Dec-26). FCA, adjustments, PHL and taxes are only checked as sums. Bills outside
  those months, lifeline, time-of-use, 5 kW and above, and protected bills above 200 units get "Can't
  check" for the rates. A Jan-27 bill stays "Can't check" until a new official tariff is added.
- "Protected" is taken from the bill's own label; we do not check whether you qualify.
- The golden test cases were written from the same official table, so they test our logic, not the table.
  The table was compared with the PDF by hand (`tariffs/SOURCES.md`).
- The amount payable is compared with the month's total only when the earlier dues are within ±Rs 1
  (small dues like −0.45 are common because people pay whole rupees). With larger dues that part says
  "Can't check", because we have not confirmed how earlier dues are added, and the result is "incomplete".
- The checks allow a difference of up to Rs 1 (or 1 unit), because KE rounds lines and some totals.
- The page cannot tell whether you covered everything. What is still visible in the photo goes to the AI service.
- A PDF can't be covered on the page. The whole file goes to the AI service, with everything printed on it. A
  screenshot of the bill can be covered.
- "This photo is hard to read" only counts key numbers that are **missing**. It cannot notice a number that was
  misread with confidence, so please compare the numbers with your bill.
- Since 0.7.0 the page sends photos as a new JPEG. The dev and held-out runs used PNG images sent directly, so
  this step is not part of those results.
- The page needs JavaScript. Without it nothing can be sent, on purpose.
- The page was tested on one Android phone (version 0.7.0) and in Chrome on a PC, not on an iPhone. The new look
  (0.9.0) was only tested in Chrome on a PC so far. In an old browser the bar at the top may mark no step.
- On a touch-only device there is no way to draw a box with a screen reader.
- The message to K-Electric repeats the numbers you confirmed. If one of them is wrong, the message is wrong too, so
  the page asks you to compare first and warns you at 5 points or more: one misread number can set off several points.
- The message is in English only. It does not know K-Electric's own rules for complaints, such as forms.
  The page repeats one time limit from the back of the bill (line 5): 14 days for corrections. It does not count the days.
- The contact details are fixed text, checked on 27 Dec 2026. They can go out of date.
- The cost cap and the per-minute limit are shared by everyone. A Vercel firewall rule (at most 10 reads per
  connection in 10 minutes, `docs/DEPLOY.md` section 5) slows one person down, but someone who keeps reading
  bills for hours can still use up the day. Its 429 is Vercel's, not our JSON; the page explains it.
- The cap counts costs after each call. Calls still running are not counted yet, and a call that timed out
  has no known cost, so the real spend can go slightly over the cap.
- Logged costs use paid-tier prices. On a free-tier key they overstate the real cost.
- A read can take up to about a minute. If Vercel stops a request (504), the page shows "took too long".
- Only JPEG, PNG and PDF (at most 3 pages), up to 4 MB.
- Files over 4.5 MB are refused by Vercel itself, before our app sees them. That reply is not in our JSON
  error shape; the page still shows a clear "too large" message.
- The first request after a quiet period is slower (cold start), and so is the first read after Neon's
  database has gone to sleep.
- Vercel keeps its own platform request logs.
- Only residential bills without time-of-use meters are planned.

## Future work

- Suggest black boxes automatically on the user's own device (OCR in the browser); the user checks and corrects them.
  Not built, because one missed detail would be a false promise and it needs testing on many real bills.

## More

- Decisions and their reasons: [docs/DECISIONS.md](docs/DECISIONS.md)
- Requirements: [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md)
- Deployment: [docs/DEPLOY.md](docs/DEPLOY.md)

Built with AI coding assistance (Claude Code); every change reviewed and tested by me.

## Disclaimer

Unofficial — not affiliated with K-Electric. Information only, not financial or legal advice. For an
official answer, contact K-Electric (118) or NEPRA.

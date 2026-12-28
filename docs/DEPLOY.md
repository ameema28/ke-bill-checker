# Deploying KE Bill Checker

The app runs on **Vercel** (Hobby plan, free, no card) as a Python Function. The code is on GitHub; Vercel
builds every push. The database is **Neon Postgres** (from M2). Docker is only for local runs and CI.
Why: [DECISIONS.md](DECISIONS.md), ADR-017.

Replace `<GITHUB_USER>` and `<URL>` with your own values.

## 1. Run with Docker on your own PC (optional)

Start Docker Desktop first, then run these in PowerShell from the repository folder.

**Without settings** (page and `/health` only; **Read my bill** answers 503 `database_unavailable`):

```powershell
docker build -t ke-bill-checker .
docker run --rm -p 7860:7860 ke-bill-checker
```

**With your settings** (really reads a bill):

```powershell
docker build -t ke-bill-checker .
docker run --rm -p 7860:7860 --env-file .env ke-bill-checker
```

Open http://localhost:7860 (or http://localhost:7860/health). Stop the container with Ctrl+C.

- `--env-file .env` makes Docker read your local `.env` (git-ignored) and pass each line to the app as an
  environment variable. The app itself never reads `.env`. The values never appear in the command or the
  image: `.dockerignore` keeps `.env` out of the build.
- The app needs `DATABASE_URL` (Neon's **pooled** string, or a local Postgres where migration 0002 has run)
  and at least one of `GEMINI_API_KEY` and `ANTHROPIC_API_KEY`.
- Write the values **without quotes**: `--env-file` keeps quotes as part of the value.
- Inside the Linux container psycopg loads normally, so this works on a PC where Windows blocks its DLL.
- **Each local read is a real, paid AI call.** With Neon's `DATABASE_URL`, it is logged in the same
  `request_log` table and counts against the same daily cap as the live app.

## 2. Push to GitHub

Create an empty repository on GitHub (no README, licence or .gitignore), then:

```powershell
git remote add origin https://github.com/<GITHUB_USER>/ke-bill-checker.git
git push -u origin main
```

Name the branch in every push. Never use `git push --all`, `--mirror` or `--force`.
Wait for both CI jobs ("tests" and "docker") to be green.

## 3. Create the Vercel project (once)

1. Sign in at vercel.com with GitHub (Hobby plan).
2. **Add New → Project**, then **Import** the `ke-bill-checker` repository.
3. **Framework Preset:** FastAPI (detected automatically). **Root Directory:** `./`.
   Leave the build, output and install commands empty. Vercel reads `.python-version` (3.12), installs
   `requirements.txt` and finds `app` in `app/main.py`.
4. **Environment Variables:** none. M1 needs none.
5. Click **Deploy**.

After the first deploy:

- **Settings → Git:** the production branch is `main`.
- **Settings → Functions:** the region shows **Singapore (sin1)**, which comes from `vercel.json`.
- **Deployment Protection:** on Hobby, preview deployments (other branches) sit behind Vercel login.
  The production deployment (`main`) is public. Run the checks in section 5 on the production URL.

## 4. Environment variables and secrets

- **M1:** none.
- **M2:** add these by hand under **Settings → Environment Variables**. For each one, tick **Production
  only** and untick Preview and Development:

  | Name | Value | Sensitive |
  |---|---|---|
  | `DATABASE_URL` | the **pooled** connection string of the Neon project (Singapore); its host contains `-pooler` | yes |
  | `GEMINI_API_KEY` | the Gemini key | yes |
  | `ANTHROPIC_API_KEY` | the Claude key (the trainer agreed on 24 Dec 2026, ADR-009) | yes |

  Why Production only: every branch push makes a preview deployment. With the keys there, a preview could
  spend real money, and it could write test traffic into the live request log. Without them, a preview
  answers 503 on **Read my bill**, which is what we want.
- Leave the other settings at their defaults (`DAILY_COST_CAP_USD=0.50`, `MAX_CALLS_PER_MINUTE=10`,
  models, timeouts). They are in `app/core/config.py`; set a variable only to change one.
- A new or changed variable only takes effect after the next deployment (**Deployments → … → Redeploy**,
  or the next push to `main`).
- Never put a value in git, `vercel.json`, the Dockerfile or the CI file. `.env.example` lists the names
  with placeholders only. The one exception is the CI test database's password (`ci-throwaway-password`):
  that Postgres exists only inside one CI job, on localhost, and holds no real data.
- `DATABASE_URL_UNPOOLED` (Neon's direct host) is only for migrations from your laptop (section 6). It is
  not set on Vercel.

### 4a. Going-live order for F2 (do it in this order)

1. **CI green** on `feat/m2-extraction` (both jobs; the Postgres tests run there on `postgres:18`).
2. **Migrate Neon first** (section 6: dry run 6a, then 6b; `alembic current` → `0002 (head)`). If the
   route went live before the table existed, every read would fail safely with 503
   `database_unavailable`, but nothing would work.
3. **Set the three variables** above (Production only). The current production version ignores them, so
   this is safe before the merge.
4. **Merge to `main`** (pull request). Vercel deploys it, with the new variables and `maxDuration` 90 s from
   `vercel.json`.
5. **Run the live checks** in section 5 (checks 1–2 and 10–16), and write the results into the table there.
6. If something is wrong: **Instant Rollback** (section 9). The table and the variables can stay; the old
   version does not use them.

## 5. Check the live link

Make the test files in a folder outside the repository. Use synthetic bills only, never a real one.

| # | Check | Expected |
|---|---|---|
| 1 | `curl.exe -i https://<URL>/health` | 200 `{"status":"ok","version":"0.9.0"}` (0.3.0 before F2, 0.4.0 before F3, 0.5.0 before F4, 0.6.0 before F6, 0.7.0 before F5, 0.8.0 before the new look); the `x-vercel-id` header mentions `sin1` |
| 2 | Open `https://<URL>/` in a browser | banner, privacy note (the F2 text from `docs/LEGAL_TEXT.md` since 0.4.0), "up to 4 MB" |
| 3 | `curl.exe -F "file=@dev-01.jpg" https://<URL>/api/v1/bills/upload` (from `tools/make_bill_images.py`) | 200, `"accepted":true` |
| 4 | A `.txt` file renamed to `.jpg` | 415 `unsupported_type` |
| 5 | `fsutil file createnew big42.jpg 4404019`, then upload it (4.2 MB) | 413 `file_too_large` in **our** JSON shape |
| 6 | `fsutil file createnew big6.jpg 6291456`, then upload it (6 MB) | 413 from **Vercel** (`FUNCTION_PAYLOAD_TOO_LARGE`), not our JSON shape. Write the exact reply below. |
| 7 | `curl.exe -H "Transfer-Encoding: chunked" -F "file=@dev-01.jpg" https://<URL>/api/v1/bills/upload` | Probably cannot reach our 411: Vercel's proxy likely receives the whole body and adds a Content-Length, so expect 200. The 411 is covered by tests. Write the result below. |
| 8 | Wait more than 15 minutes, then `curl.exe -o NUL -s -w "%{time_total}" https://<URL>/health` | note the cold-start time |
| 9 | Vercel → Project → **Logs** | our lines contain only `request_id`, method, path, status, `latency_ms`, `size_bytes`, `file_type`; searching for the uploaded file name finds nothing |

**Extraction checks (from 0.4.0).** Each read in checks 10, 13 and 14 is a real, paid call. Run them once,
not in a loop. To see the request log, use Neon's **SQL Editor** (in the browser):
`SELECT id, created_at, provider, model, outcome, latency_ms, input_tokens, output_tokens, cost_usd FROM request_log ORDER BY id DESC LIMIT 10;`

| # | Check | Expected |
|---|---|---|
| 10 | `curl.exe -F "file=@dev-01.png" https://<URL>/api/v1/bills/extract` | 200 with `"document_type":"ke_bill"`, a `bill` object and `"read_by":"gemini"`; one new `request_log` row with outcome `ok`, tokens and a cost |
| 11 | Make a blank 4-page PDF (venv active): `python -c "from pypdf import PdfWriter; w = PdfWriter(); [w.add_blank_page(width=200, height=200) for _ in range(4)]; w.write('four.pdf')"`, then `curl.exe -F "file=@four.pdf" https://<URL>/api/v1/bills/extract` | 422 `too_many_pages`; **no** new `request_log` row |
| 12 | A `.txt` file renamed to `.jpg`, sent to `/extract` | 415 `unsupported_type`; no new row |
| 13 | On the page, choose `dev-01.png` and double-click **Read my bill** | the button greys out with "Reading your bill... this can take up to a minute."; the tables appear with "Read by AI. Please compare these numbers with your bill." and "Read by: Google Gemini"; **exactly one** new row |
| 14 | Same on a phone (mobile data or Wi-Fi) | page readable without zooming; tables scroll sideways inside their box |
| 15 | Vercel → **Logs** after check 10 | an `extraction_call provider=gemini ... outcome=ok` line with tokens and cost; no file name, no figure from the bill (search for `Sep-26` and `12020.24`: nothing), no key |
| 16 | Note the time check 10 took (`curl.exe -o NUL -s -w "%{time_total}" -F "file=@dev-01.png" https://<URL>/api/v1/bills/extract`) | well under 90 s (`maxDuration`); write it below |

The exact number of matching fields for dev-01 (F2 AC15) is recorded with `tools/try_extract.py`, run by
hand; it is not part of these checks.

### Live check results (24 Dec 2026)

Live URL: https://ke-bill-checker.vercel.app. Numbers refer to the table above.

| # | Check | Result |
|---|---|---|
| 1 | `/health` | 200 `{"status":"ok","version":"0.3.0"}`; `X-Vercel-Id: bom1::sin1` |
| 2 | Page `/` in a browser | renders with the banner, the privacy note and "up to 4 MB"; uploading `dev-01.png` in the browser showed "File accepted: PNG, about 186 KB" |
| 3 | Upload `dev-01.png` through the API | 200, accepted |
| 4 | Fake `.jpg` (text inside) | 415 `unsupported_type` |
| 5 | 4.2 MB file | 413 `file_too_large`, **our** JSON shape |
| 6 | 6 MB file | 413 from **Vercel**, plain text (see below) |
| 7 | Chunked upload, no Content-Length | not yet measured |
| 8 | Cold-start time | not yet measured |
| 9 | Vercel logs contain no file name or bill content | not yet measured |

What the results show:

- **`X-Vercel-Id: bom1::sin1`**: the first part is the edge location that received the request (Mumbai); the
  second is the region where the function ran (Singapore, from `vercel.json`).
- **Uploads work**, so Vercel forwards the `Content-Length` header to the app. The feared 411 on every upload
  (ADR-017, risks) did not happen.

**Known difference: Vercel's own 413.** A body above Vercel's 4.5 MB limit is refused by Vercel before our
code runs. The reply is plain text, not our JSON error shape:

```
Request Entity Too Large
FUNCTION_PAYLOAD_TOO_LARGE
```

Files between 4 MB and 4.5 MB reach our gate and get our JSON 413 (check 5). The page copes with both
(`app/templates/index.html` shows "The file is too large" when a 413 reply is not JSON).

### Extraction check results (0.4.0, 25 Dec 2026)

Run on the live link after the going-live steps in section 4a.

| # | Check | Result |
|---|---|---|
| 10 | Read `dev-01.png` through the API | 200, `ke_bill`, read by gemini. 99 of 99 scored fields match (7 are blank on the bill), nothing invented. One read of a clean synthetic image, not blind; not an accuracy figure |
| 11 | 4-page PDF | 422 `too_many_pages`, no new row |
| 12 | Fake `.jpg` | 415 `unsupported_type`, no new row |
| 13 | Double click on the page | tables shown, one new row |
| 14 | Phone | readable; the Meter table scrolls sideways inside its box |
| 15 | Vercel logs | `extraction_call ... outcome=ok` lines; searches for `Sep-26`, `12020.24` and `dev-01` found nothing. Each line appears twice (fixed in the next commit); request_log has one row per call |
| 16 | Time for one read | 10.6 s in total |

All live checks together made 3 reads, $0.013679 in total (from `request_log`).

**Correction form and checks (from 0.5.0).** F3 needs no new variable and no migration: merge to `main`,
wait for the deployment, then run these once. Checks 17 and 19 each make **one** paid read; checking
itself is free (no AI call, no `request_log` row).

| # | Check | Expected |
|---|---|---|
| 17 | On the page, read `dev-01.png`, then press **Check my bill** without changing anything | the form appears; the report says "Result: OK", every check "OK", no "Worth checking" |
| 18 | Change the current meter reading by +10. Then press **Check my bill** again | the old report disappears with "You changed a number. Check again."; the new report shows A1 "Worth checking" first; the request log has **no** new row (the count from check 17 is unchanged) |
| 19 | Read `dev-07.png` and press **Check my bill** | A4 "Worth checking" first: "Charge rows add up to Electricity Charges" differs by 250.00 |
| 20 | Checks 17–18 on a phone (about 375 px wide) | no sideways page scroll; the boxes are readable and tappable; after **Check my bill** the screen moves to the report heading |
| 21 | Vercel → **Logs** after checks 17–19 | each `extraction_call ...` line and each `request_id=...` line appears **once** (it appeared twice in 0.4.0, check 15). The tests cannot prove this, because the second handler was Vercel's own. `/api/v1/bills/check` lines show only path, status and time; search for `9975.09` and `Variable Upto` finds nothing |

### Correction form check results (0.5.0)

Run on the live link on 25 Dec 2026, after the merge of PR #2.

| # | Check | Result |
|---|---|---|
| 17 | dev-01, no changes | Passed. "Result: OK", all 7 checks agree |
| 18 | Changed reading, check again | Passed. The current reading was typed as 428901 (a typo for 42901): A1 "Worth checking" first, our sum 386,260, bill 250; the other 6 checks OK; no new AI call |
| 19 | dev-07 | Passed. A4 first, the charge rows differ by 250.00; the other 6 checks OK |
| 20 | Phone | Done on the phone with 0.6.0 (check 26): dev-01, all checks agree. Editing a value and checking again on the phone was not reported |
| 21 | Each log line once | Passed. Each `extraction_call` line appears once |

The first 5 live reads on 25 Dec 2026 cost $0.022503 in total (from `request_log`); check 17 was a 6th
read, not included in that sum.

Before the merge, the page was run by hand in headless Chrome at 375 px against the app on this PC with the
fake AI from the tests (not the live link). All steps above behaved as expected, plus: editing during a slow
check drops the old reply, Enter in a box runs the check and removes no row, and "12a", "1e5" and "NaN" are
refused by the box.

**Official rate checks (from 0.6.0).** F4 needs no new variable and no migration: the tariff file
`tariffs/ke_residential.yaml` is part of the deployment (`vercel.json` does not exclude `tariffs/`). If the file
were broken, the app would not start, so a working `/health` already shows the file was read. Checks 22, 24
and 25 each make **one** paid read; checking itself is free.

| # | Check | Expected |
|---|---|---|
| 22 | On the page, read `dev-01.png`, then press **Check my bill** without changing anything | "Result: OK", "All 9 checks agree.", every check OK; the table shows difference 0.00 for fixed, variable and total; no estimate line; "Source:" is a link that opens the SRO PDF on nepra.org.pk in a new tab; "Rules as of 25 Dec 2026" is shown (this also proves the tariff file is on Vercel) |
| 23 | In the same form, set the bill month to `Jan-27` and press **Check my bill** | R1 and R2 "Can't check: Rate rules for this bill month are not loaded."; "Result: Can't check everything"; no table and no source; the request log has **no** new row |
| 24 | Read `dev-09.png` and press **Check my bill** | R1 "Worth checking" first: rate on the bill 36.46, official 33.10; table total difference 840.00; "Estimate: the taxes on this difference come to about Rs 163.80 …" |
| 25 | Read `dev-03.png` (protected, 160 units) and press **Check my bill** | R1 OK with two lines (100 at 10.54 and 60 at 13.01); R1's sentence ends "We do not check whether you qualify." |
| 26 | Checks 22 and 24 on a phone (about 375 px wide) | no sideways page scroll; the table fits or scrolls inside its own box; the source link wraps |
| 27 | Vercel → **Logs** after checks 22–25 | search for `33.1` and `Variable Upto`: nothing found |

### Official rate check results (0.6.0)

Run on the live link after the merge of PR #3; reported by Amy on 26 Dec 2026.

| # | Check | Result |
|---|---|---|
| 22 | dev-01, no changes | Passed. All 9 checks agree |
| 23 | Bill month Jan-27 | Passed. The rates can't be checked |
| 24 | dev-09 | Passed. R1 first, 36.46 against 33.10; charged 9,465.00, official 8,625.00, difference 840.00; estimate 163.80 |
| 25 | dev-03, protected | Passed |
| 26 | Phone | Passed. dev-01: all checks agree; dev-09: same numbers as check 24, the table fits the screen |
| 27 | Logs hold no rate or label | Passed. Nothing found in the logs |

Before the merge, the page was run by hand in headless Chrome at 375 px against the app on this PC, started
with no AI key and no database (so no read could reach an AI service). A read was simulated by giving the
page's own `showReading()` the dev bill; **Check my bill** then called the local `/check`. Results:
dev-01 "Result: OK", "All 9 checks agree.", table differences 0.00, source link https with
`rel="noopener noreferrer"`, "Rules as of 25 Dec 2026"; Jan-27 in the same form gave "You changed a number.
Check again.", then R1 and R2 "Can't check" and "Result: Can't check everything" with no table; dev-09 R1
first (36.46 against 33.10), total difference 840.00, estimate 163.80; dev-03 R1 OK with two lines; dev-03
without its second variable row showed "We could not work out the difference in rupees because a number or
a row is missing."; dev-03 with its rows swapped gave R1 OK; uploading a fake `.jpg` after a check gave our
415 sentence plus "The form below is still your previous bill." with the form and its values still shown.
The page width stayed 375 px in every step; the table fits without scrolling.

**The page in 4 steps (from 0.7.0).** F6 needs no new variable and no migration; only the page changed. From this
version on, the buttons in checks 10 to 27 have moved: **Read my bill** is in step 2, after the tick, and **Check my
bill** is now **Yes, show my result** in step 3. Checks 28, 29, 30 and 31 each make at least **one** paid read.

| # | Check | Expected |
|---|---|---|
| 28 | On a real phone, open the live link, tap **Take a photo** and photograph a printed or on-screen synthetic bill (`dev-01.png`). Scroll up and down over the photo. Tap **Draw a box** and cover something with a finger, twice. Zoom in with two fingers. Tick the box, tap **Read my bill** | the phone's own camera opens; the photo is upright in step 2; scrolling makes no box; each tap on **Draw a box** allows exactly one box; two fingers zoom the page; the first tap on the tick box counts; step 3 opens with the numbers; no sideways scroll. Note how many seconds pass between **Read my bill** and step 3 |
| 29 | On a PC, choose `dev-01.png` and draw two boxes. First press **Read my bill** without the tick. Then open the browser's developer tools, tab **Network**, tick the box and press it again. Open the picture that was sent | without the tick: a message and no request; with it: exactly one request to `/extract`, file name `bill.jpg`, and the picture has the black boxes in it; step 3 shows the same covered picture |
| 30 | Choose a PDF of a synthetic bill, tick and read | step 2 says that a PDF can't be covered and that the whole file is sent; the file name in the request is `bill.pdf`; step 3 says "Compare with your PDF." |
| 31 | Take a very blurred or half-covered photo of a synthetic bill and read it | "This photo is hard to read. …" with **Take a new photo** and **Continue anyway**. If the AI still finds more than 5 of the 8 key numbers, step 3 opens instead; cover more of the bill and repeat |
| 32 | From check 29 press **Yes, show my result**. Then **Fix a number**, open "All other numbers", change Taxes and Duties, and press it again | first "We found nothing to question." with difference 0.00; then "… to look at." with the open "Worth checking" checks; "See all 9 checks" opens the table; the source link, "Rules as of 25 Dec 2026" and the notes are visible; the request log has **no** new row |

### Page check results (0.7.0)

Run by Amy on the live link on 26 Dec 2026, after the merge of PR #6.

| # | Check | Result |
|---|---|---|
| 28 | Phone camera | Passed on a real Android phone. The camera opened; scrolling made no box; **Draw a box** made one box; the result was right. Under 15 seconds (an estimate, not measured). Two-finger zoom and the first tap on the tick box were not reported |
| 29 | Covered photo | Passed. Without the tick there was a message; step 3 showed the covered picture |
| 30 | PDF | Passed |
| 31 | Unclear photo | Passed, with most numbers covered |
| 32 | Result | Passed. After Taxes and Duties was changed, A4 said "Worth checking" |

**A misread that the checks did not show.** In one read of `dev-01` (a synthetic bill) the tax rows added up to 2,045.12
instead of 2,045.15, so one tax amount was probably misread by Rs 0.03. The checks allow a difference of Rs 1, so they
did not show it. Two later reads were right. The cause is unknown.

Before the merge, the page was run by a script in headless Chrome, 375 px wide with touch and 1280 px wide with a mouse,
against the app on this PC with the fake AI from the tests (no key, no database, not the live link): 75 of 75 checks
passed at each width on 26 Dec 2026. That is not a real phone and not the live link.

A first phone test on the preview (26 Dec 2026) showed that scrolling over the photo drew black boxes by mistake. Since then
a finger draws only after a tap on **Draw a box**, one box per tap. In headless Chrome with touch at 375 px: 10 swipes over the
photo made 0 boxes and moved the page each time; 10 boxes, each followed by a swipe, made exactly 10 boxes; two fingers
zoomed with the button off and on. The new version was then tested on a real Android phone (check 28).

Two things seen there, to watch in check 28. (1) A tap soon after drawing a box was sometimes ignored. Cause: Chrome took
a quick drag on the photo for a swipe and swallowed the next tap. Fix: while **Draw a box** is on, the page tells Chrome that one finger
on the photo draws (`touchmove` with `preventDefault()`, one finger only, so two fingers still zoom). Tap 200 ms after a quick drag,
in headless Chrome with touch: 15 of 15 lost without the fix, 0 of 15 with it. (2) Chrome
sometimes took up to 6.8 seconds to make the JPEG, although the work itself needs less than 0.1 seconds. An empty page showed a
similar wait of about 1 second. Meanwhile the page says "Reading your bill...".

### Message to K-Electric (from 0.8.0)

F5 needs no new variable, no migration and no key. It adds one route, `POST /api/v1/bills/complaint`, which makes no AI
call and writes no row to the request log. Checks 34, 35 and 37 can use the same read, so all of them together need about
three paid reads. Use synthetic bills only, and a made-up name and account number.

F5 was merged with PR #8 and went live as 0.8.0. Amy ran checks 33 to 39 on 0.9.0, together with the new look, so check 33
expects 0.9.0. Live link, synthetic bills only; a laptop with Chrome, unless the row names a phone.

| # | Check | Expected | Result |
|---|---|---|---|
| 33 | `/health` | version `0.9.0` (see below) | passed (28 Dec 2026) |
| 34 | Read `dev-09.png`, press **Yes, show my result**, then **Write my message** without the tick, then with it | without the tick: a message and no request; with it: one point about Rs 36.46 and Rs 33.10, "Rs 840.00 less", month October 2026 | passed (28 Dec 2026) |
| 35 | Browser developer tools, tab **Network**, open. Type a made-up name and account number into both messages, copy both and paste them into a text editor | the pasted text equals the box; "Copied. Don't forget the words in [brackets]." while words are left, then "Copied."; no request holds the typed name or number | passed (28 Dec 2026) |
| 36 | Read `dev-01.png` and show the result | "We found nothing to question."; no "Ask K-Electric about it"; "My problem is something else" is there, and opening it shows "Where to send it" and sends no request | passed (28 Dec 2026) |
| 37 | From check 35 press **Fix a number**, change the bill month, show the result again. Then **Check another bill** and read `dev-01.png` | after the change: the first message is gone, your own text in the second is still there; after **Check another bill**: the second message has its first text again | passed (28 Dec 2026) |
| 38 | On a real phone: checks 34 and 35, then paste the message into an e-mail or WhatsApp to yourself | the message box is easy to read; copying works; line breaks are kept; no sideways scroll | passed (28 Dec 2026), on one Android phone |
| 39 | Compare every line of "Where to send it" with K-Electric's Contact Us page and the back page of a bill | all details are the same | passed (28 Dec 2026) |

Before the merge, the page was run by a script in headless Chrome, 375 px wide with touch and 1280 px wide with a mouse,
against the app on this PC with the fake AI (no key, no database, not the live link): 56 of 56 checks passed at each width
on 27 Dec 2026. A typed name, account number and phone number were in none of the recorded requests, and the clipboard was the
same as the box. That is not a real phone and not the live link.

### The new look (from 0.9.0)

Only the page and the version change: no new variable, no migration, no key, no new route. Use synthetic bills only. Checks 41,
42 and 44 can use the same reads as checks 34 to 38.

The new look was merged with PR #9. Amy ran these checks on the live link; a laptop with Chrome, unless the row names a phone.

| # | Check | Expected | Result |
|---|---|---|---|
| 40 | `/health`, then open the page | version `0.9.0`; the coloured bar with the 4 steps is at the top | passed (28 Dec 2026) |
| 41 | Laptop, window as large as the screen: go through all 4 steps with `dev-09.png`, then **Back** and **Fix a number** | two columns; in step 2 the photo on the left and the buttons on the right; the bar marks the right step each time, with a tick on the steps before it; no sideways scroll | passed (28 Dec 2026) |
| 42 | Laptop, step 2: scroll a little, draw a box over one detail, read the bill | step 3 shows the black box exactly where it was drawn | passed (28 Dec 2026) |
| 43 | Real phone: all 4 steps with **Take a photo** | one column; the example in step 1 is easy to understand; the hint "To take a photo, open this page on your phone" is not there; drawing and scrolling work as before | passed (28 Dec 2026), on one Android phone. The photo was taken of `dev-09` on a laptop screen; the message was the same as on the laptop |
| 44 | The two colours: the results of `dev-01.png` and `dev-09.png` | `dev-01`: green, "We found nothing to question."; `dev-09`: orange, "1 thing to look at." | passed (28 Dec 2026) |
| 45 | A PDF of a synthetic bill | step 2 in one column with the note that a PDF can't be covered; step 3: "Compare with your PDF." | passed (28 Dec 2026) |
| 46 | If there is an iPhone: checks 41 (one column) and 42 in Safari | the bar marks the step; the black box is in the right place | not run (no iPhone tested) |

Before the merge, on 28 Dec 2026, scripts ran the page in headless Chrome against the app on this PC with the fake AI (no key, no
database, not the live link):

- Layout: 28 screens at 8 sizes from 320 to 1920 px, 2,300 of 2,300 checks (sideways scroll, overlaps, the marked step, 44 px,
  contrast, length of the lines).
- Black boxes: 6 drawings with mouse and finger, tall and wide photos, page scrolled. In the picture that arrived at the server
  the black was at most 1 pixel away from the drawn place.
- F6 flows: 59 of 59 at 375 px with touch, 61 of 61 at 1366 px with a mouse. F5 flows: 56 of 56 at 375 and at 1280 px.
- A browser without `:has()` was only imitated, by breaking these rules in a copy of the page.

One correction to earlier tests: the scripts used to compare the width of the page with `innerWidth`. On an emulated phone that
grows with the content, so the check could not fail. It now compares with the real width of the screen, and a page broken
on purpose (a box 400 px wide) is found.

That is not a real phone, not an iPhone and not the live link.

### Vercel firewall rule: at most 10 reads per connection in 10 minutes — done by Amy: 26 Dec 2026

The daily cap and the per-minute limit count all users together. This rule stops one connection from using
up the day. It runs in Vercel before our code, so a refused request costs nothing and reaches no AI service.
The dashboard's names may differ slightly from the ones below.

1. Vercel → the project → **Firewall** → **Configure** (or **Rules**) → **New Rule** (custom rule).
2. Name: `extract rate limit per IP`.
3. **If:** Request Path **equals** `/api/v1/bills/extract`.
4. **Then:** **Rate Limit**, algorithm **Fixed Window**, window **10 minutes** (600 s), **10 requests**,
   key **IP address**.
5. When the limit is exceeded: action **Too Many Requests (429)**.
6. Save, then **Publish** (or **Review changes → Publish**) so the rule is live on Production.
7. Test without paying for reads: send 11 fake files (a `.txt` renamed to `.jpg`, refused with 415 before any
   AI call) to `/api/v1/bills/extract` from one connection within 10 minutes. Requests 1–10 get our 415; the
   11th gets Vercel's 429, which is not our JSON. On the page, a read refused this way shows "Too many bills
   from this connection in a short time. Please wait 10 minutes and try again."

**Result (26 Dec 2026):** 11 fake files from one connection got 415 ten times, then 429. No AI call was made.

## 6. Database migrations (from M2)

Migrations run **from your laptop**, never when the app starts. On Vercel they would run again on every
cold start, several at the same time.

| Revision | What it does |
|---|---|
| `0001` | Empty baseline. Only creates Alembic's own `alembic_version` table. |
| `0002` | Creates `request_log` (one row per AI try) and its index `ix_request_log_created_at`. |

**Why through Docker.** On a Windows PC with Application Control, the DLL inside `psycopg-binary` is blocked,
so Alembic cannot connect from Windows itself. Inside a Linux container (`python:3.12-slim`, the same Python as
Vercel) psycopg loads normally. The repository is mounted **read-only** (`:ro`), so the container cannot change
your files, and `--rm` deletes the container afterwards.

**Where the password comes from.** `migrations/env.py` reads `DATABASE_URL_UNPOOLED` from the `.env` file in
the mounted folder. The password is therefore never typed in the command and never lands in your shell
history. (`.dockerignore` keeps `.env` out of *built images*; a bind mount like this one shows the folder as it
is, but only to this short-lived local container.)

Run these in PowerShell from the repository folder, with Docker Desktop running. The first run downloads the
packages (a few minutes on a slow connection; `PIP_DEFAULT_TIMEOUT=120` stops pip from giving up early).

### 6a. Dry run: print the SQL, touch no database

Needs no `.env`, no connection string and no password: offline mode only needs the SQL dialect.

```powershell
docker run --rm -v "${PWD}:/repo:ro" -w /repo -e PYTHONDONTWRITEBYTECODE=1 -e PIP_ROOT_USER_ACTION=ignore -e PIP_DISABLE_PIP_VERSION_CHECK=1 -e PIP_DEFAULT_TIMEOUT=120 python:3.12-slim sh -c "pip install -q -r requirements-dev.txt && alembic upgrade head --sql"
```

Check the output: `CREATE TABLE request_log (...)`, `CREATE INDEX ix_request_log_created_at`, and
`UPDATE alembic_version SET version_num='0002'`.

### 6b. Apply the migrations to Neon

1. In your local `.env` (git-ignored), set `DATABASE_URL_UNPOOLED` to Neon's **direct** connection string
   (host without `-pooler`). If it is missing, Alembic falls back to `DATABASE_URL`.
2. Run:

```powershell
docker run --rm -v "${PWD}:/repo:ro" -w /repo -e PYTHONDONTWRITEBYTECODE=1 -e PIP_ROOT_USER_ACTION=ignore -e PIP_DISABLE_PIP_VERSION_CHECK=1 -e PIP_DEFAULT_TIMEOUT=120 python:3.12-slim sh -c "pip install -q -r requirements-dev.txt && alembic upgrade head && alembic current"
```

`alembic current` should print `0002 (head)`.

Never run `alembic downgrade` on Neon unless you mean it: downgrading below `0002` deletes the request log
and with it today's spending record. Downgrades are tested on the throwaway CI database instead.

## 7. Logs

**Vercel → Project → Logs** shows the function output, including our one line per request. Vercel also keeps
its own request details (such as IP address). That is the platform, not our app, and we cannot switch it
off; it is mentioned in the README.

## 8. Cold start and limits

- The first request after a quiet period is slower. Open the app a minute before a demo.
- Neon's free database also goes to sleep after about 5 minutes idle. That is why `/health` never touches
  the database.
- Request bodies above 4.5 MB are refused by Vercel. Our own limit is 4 MB.
- A request may run for at most 300 seconds on Hobby. `vercel.json` lowers this to **90 s** (`maxDuration`)
  for our function. The AI chain stops itself after 60 s, and the rest covers the upload, the PDF page
  count and the database steps (a test keeps `maxDuration` above the 60 s budget). If Vercel still stops
  a request, it answers with its own 504, which is not our JSON; the page shows "took too long".
- The disk is read-only except `/tmp`, which is temporary. The app writes nothing to disk.

## 9. Rollback

- Fastest: **Vercel → Deployments**, open an earlier working production deployment, then
  **Instant Rollback** (or **Promote to Production**).
- In git, undo the change with a new commit and push it. Vercel then deploys the result:

```powershell
git revert <commit>             # for a merge commit: git revert -m 1 <commit>
git push origin main
```

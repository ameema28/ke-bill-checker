# KE Bill Checker

**Upload a photo of your K-Electric bill. The app checks the maths and the official rates, and tells you in plain words if something is worth asking about.**

Unofficial — not affiliated with K-Electric. Information only, not financial or legal advice.

- **Live app:** https://ke-bill-checker.vercel.app (the first visit after a quiet time can be slow)
- **Video (3-5 minutes):** https://youtu.be/x0ix8rTCEag
- **Tests:** [![CI](https://github.com/ameema28/ke-bill-checker/actions/workflows/ci.yml/badge.svg)](https://github.com/ameema28/ke-bill-checker/actions/workflows/ci.yml)

## The problem, and who it helps

A home electricity bill in Karachi has slab rates, fixed charges, adjustments, surcharges and taxes. It is hard
to see if the total is right, or what to ask if something looks wrong.

This app is for **people in Karachi with a normal home meter** (residential, not time-of-use). It answers one question:
*is there something on this bill that I should ask K-Electric about?*

## Screenshots

All pictures show a made-up bill.

| 1. Add your bill | 2. Cover your personal details |
|---|---|
| ![Step 1: choose a photo of the bill](docs/images/1-add.png) | ![Step 2: black boxes over personal details](docs/images/2-cover.png) |

| 3. Confirm a few numbers | 4. Your result |
|---|---|
| ![Step 3: the covered photo next to five key numbers](docs/images/3-compare.png) | ![Step 4: one thing to look at](docs/images/4-result.png) |

**The message to K-Electric**

![A ready message that lists only the flagged point](docs/images/5-message.png)

## How it works

```mermaid
flowchart LR
    A[Photo of the bill] --> B[You cover personal details<br/>in your browser]
    B --> C[AI reads the numbers]
    C --> D[You compare and correct]
    D --> E[Python runs 9 checks]
    E --> F[Result in plain words]
    F --> G[Message to K-Electric,<br/>you send it yourself]
```

**The AI only reads. Python does the checking.** A photo is messy, so AI is good at reading it. Maths must be exact, so
the checks and the message are plain Python, with no AI.

- A box the AI leaves empty stays empty. The app never fills it in and never counts it as 0. The AI can still misread a number, so you compare first.
- The rates come from the official tariff, S.R.O. 279(I)/2026 ([sources](tariffs/SOURCES.md)). The result shows "Rules as of" a date.
- If the AI service is slow or fails, the app tries once more and then stops with a clear message.
- A daily limit of $0.50 stops the AI cost from growing. One bill cost about $0.004 in my tests (December 2026 prices).

All details (API, error codes, cost limit, project structure): [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

## Tech stack

| Part | Tool |
|---|---|
| AI (LLM) | Gemini 3.8 Flash reads the bill. Claude Haiku 5.5 is built in as the fallback, but not switched on in the live app |
| Backend | Python 3.12, FastAPI, Pydantic |
| Page | HTML with Jinja2, CSS and plain JavaScript |
| Database | Neon Postgres with SQLAlchemy and Alembic. It stores a technical log only, no bill data |
| Hosting | Vercel (free plan) |
| Tests | pytest, GitHub Actions, Docker |

## Run it locally

You need Python 3.12. In Windows PowerShell:

```powershell
git clone https://github.com/ameema28/ke-bill-checker.git
cd ke-bill-checker
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
uvicorn app.main:app --port 7860
```

Open http://localhost:7860. The page works without any key. Run the tests with `python -m pytest`.

**To really read a bill** you need an AI key and a Postgres database:

1. Copy `.env.example` to `.env` and fill in `GEMINI_API_KEY` and the two database addresses. Never commit `.env`.
2. Create the database table: [docs/DEPLOY.md](docs/DEPLOY.md), section 6.
3. Start the app with Docker, which passes `.env` to it:

```powershell
docker build -t ke-bill-checker .
docker run --rm -p 7860:7860 --env-file .env ke-bill-checker
```

## Evaluation

I made 30 test bills with made-up numbers and wrote down the right answer for each one **before** measuring. 15 were for
development, and 15 were held out and read only once, at a fixed version (git tag `eval-v1`). Nobody corrected the AI's reading in these tests.

### The 15 development bills

| Bill | What is wrong in it | Expected result | Real result | Pass? |
|---|---|---|---|---|
| dev-01 | nothing (250 units, unprotected) | nothing to question | nothing to question | pass |
| dev-02 | nothing (80 units, protected) | nothing to question | nothing to question | pass |
| dev-03 | nothing (160 units, protected, two rate lines) | nothing to question | nothing to question | pass |
| dev-04 | units are 10 more than the two meter readings give | worth checking: units | worth checking: units | pass |
| dev-05 | one charge is Rs 500 more than units × rate | worth checking: that charge | worth checking: that charge | pass |
| dev-06 | the adjustment lines cover 15 units less than were used | worth checking: adjustment units | worth checking: adjustment units | pass |
| dev-07 | the subtotal is Rs 250 more than its lines | worth checking: subtotal | worth checking: subtotal | pass |
| dev-08 | the 10% late payment surcharge is Rs 100 too high | worth checking: surcharge | worth checking: surcharge | pass |
| dev-09 | wrong unit rate: Rs 36.46, official Rs 33.10 | worth checking: unit rate | worth checking: unit rate | pass |
| dev-10 | wrong fixed charge: Rs 400 per kW, official Rs 350 | worth checking: fixed charge | worth checking: fixed charge | pass |
| dev-11 | the bill is based on an average, not a normal reading | worth checking: reading type | worth checking: reading type | pass |
| dev-12 | time-of-use meter (not supported) | politely refused | politely refused | pass |
| dev-13 | a shop receipt, not a bill | politely refused | politely refused | pass |
| dev-14 | another company's bill | politely refused | politely refused | pass |
| dev-15 | a bill for 2 months (not supported) | politely refused | politely refused | pass |

I used these bills while building, so this result is not blind. The held-out result is the fairer one.

### Both sets

| | Development | Held-out (read once) |
|---|---|---|
| Numbers and texts read correctly | 1251 of 1251 | 1261 of 1261 |
| Planted errors caught | 8 of 8 | 8 of 8 |
| False alarms | 0 of 91 | 0 of 91 |
| Unsupported bills refused | 4 of 4 | 4 of 4 |
| Typical and longest time per bill | 8.3 s and 15.6 s | 9.5 s and 14.6 s |

**What this does not show:** the test images are clean and share one layout, so this does not show how well the app
reads every real photo.

### Real bills

A few real bills, tested by hand on the live app. This is not an accuracy figure. No amounts or names are recorded.

| Bill | Type | Filled in or corrected by hand | Result |
|---|---|---|---|
| 1 | protected | nothing | nothing to question |
| 2 | unprotected, 201-300 units | 2 empty boxes (the two amounts with late payment surcharge) | nothing to question |

Not every number on these bills was compared with the paper. What was compared is in [docs/EVALUATION.md](docs/EVALUATION.md).

On bill 2 the AI left two boxes empty. The app did not fill them in, it asked me to do it.

Method, full results and an honesty note: [docs/EVALUATION.md](docs/EVALUATION.md).

## Known limitations, and why

| Limit | Why |
|---|---|
| The AI can misread a number, so the app asks you to compare the key numbers first | photos can be blurry or folded, and I tested only a few real bills |
| We compare the per-unit rate and the fixed charge with the official tariff. Other charges and taxes are only checked as sums. | the other charges have their own notices, which I have not loaded |
| Rates are checked only for bills from Apr-26 to Dec-26 | that is the tariff I loaded; a new one is added as data, not as code |
| No time-of-use bills, no bills for more than one month; some other cases show "Can't check" | they need other rules, and "Can't check" is better than a wrong answer |
| With unpaid older dues, the amount payable shows "Can't check" | I have not confirmed how K-Electric adds older dues |
| Very small mistakes (up to Rs 1) are not reported | K-Electric rounds its lines, so small differences are normal |
| "Protected" is taken from the bill | the app cannot check if you qualify |
| A PDF can't be covered; it is sent whole | covering works on pictures only; a screenshot of the bill can be covered |
| The app cannot tell if you covered everything | whatever is still visible is sent to the AI service |
| Only one AI service is active now | I have no working key for the second one yet, so its reading is not measured |
| The message is in English only | each language needs its own checked text |
| Not tested on an iPhone | tested on one Android phone and in Chrome on a PC |

The full list is in [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

## Privacy and data policy

- You cover your name, address and account number **in your own browser**. For a photo, only the covered picture is sent.
- The picture goes to an AI service (Google Gemini, or Anthropic Claude as the fallback). Anything you did not cover is visible to it.
- The numbers you confirm are sent to our server for the checks. They are not saved.
- We never save your bill or its numbers. We keep a small technical log: time, AI service, duration, cost, success or failure.
- Vercel, the hosting service, keeps its own request logs (such as IP address, page and time). I can't switch those off.
- What you type into the message stays in your browser. The app never sends anything for you.
- Please don't upload someone else's bill without their permission.

**The AI services' own rules** (summaries checked on 25 Dec 2026; the linked pages are what counts):

- **Google Gemini:** [Additional Terms of Service](https://aistudio.google.com/docs/terms), "How Google Uses Your Data". On
  unpaid use, Google may use what is sent to improve its products, and people may read it. On paid use it does not, and
  keeps it only for a limited time to detect abuse.
- I have not confirmed yet which of the two applies to this app's key, so cover everything personal.
- **Anthropic Claude:** [Commercial Terms](https://www.anthropic.com/legal/commercial-terms) (no training on customer content) and
  [how long data is kept](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data) (normally deleted within 30 days).

The exact text on the page and more details: [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

## Future work

- Suggest the black boxes automatically, on the user's own device.
- Add the next official tariff, and test more real bills.

## About

Capstone project by Ameema Rashid, AI Engineering Bootcamp (CodeGirls x Consulnet), December 2026.
Built with AI coding assistance (Claude Code). I made the product decisions, checked the rates against the official PDF and
tested the live app. The reasons for each choice are in [docs/DECISIONS.md](docs/DECISIONS.md).

## Disclaimer

Unofficial — not affiliated with K-Electric. Information only, not financial or legal advice. For an
official answer, contact K-Electric (118) or NEPRA.

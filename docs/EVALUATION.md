# Evaluation

How well does the app read a bill, and what do its reading mistakes do to the checks?

The method below was committed **before the first run**, so the rules could not be chosen to fit a result.
Requirements: [REQUIREMENTS.md](REQUIREMENTS.md), section E1. Reasons: [DECISIONS.md](DECISIONS.md), ADR-021.

## 1. Method

**The sets.** Golden set v1 has 30 synthetic bills: 15 dev and 15 held-out. It is frozen by SHA-256
(`eval/FROZEN.sha256`). Dev cases may be used to improve the app. Held-out cases are read once.

**One run.** `tools/run_eval.py read` draws each bill as a fresh image and sends it through the app's own
reading chain (same prompt, models, retries, fallback and schema check). Every reading is saved in a file.
`tools/run_eval.py score` then compares the file with the golden set, without any AI call. It runs on a PC, so
Vercel, the database and the web page are not part of this measurement.

**Field score (the rule of ADR-018).** Every field of the golden case counts, list items one by one; an empty
list counts as one field. Numbers match when they are equal. Two fields are not printed on the images
(customer type, installation date) and do not count; a value there is listed as "invented". The previous
reading date is typed by the user and never counts. Lists are compared by position, so one missed row can count
as many wrong fields. A bill with no result counts all its fields as not matching.

**Check score.** The reading goes into the checks as it is. In the real app the user can correct it first, so
this is a harder test than real use. The nine checks A1–A5, R1, R2, M1 and M2 are scored.

| Term | Meaning |
|---|---|
| Error caught | the bill has a planted error in this check, and the app says "Worth checking" |
| Missed error | the bill has a planted error, and the app says "OK", says "Can't check", or has no result (counted separately) |
| False alarm | the check should be OK, and the app says "Worth checking" |
| Not checked | the check should be OK, and the app says "Can't check" or has no result |
| Right row named | the warning names the row that holds the planted error |
| Overall right | the result for the whole bill is the expected one |
| Refusal right | a bill we do not support is refused, for the right reason |

"No result" means the AI gave no usable reading, or the app refused a bill it should have checked. If a bill
is expected to give "Can't check", that is counted on its own line.

**Repeating.** A call that gave an answer is never repeated, even if the answer was unusable. A call that gave
no answer (no internet, a busy service, a timeout) may be repeated. After 3 attempts without a reply on the same
bill, that bill counts as failed. Every attempt is reported.

**Held-out: once only.** The held-out set is read once, at the git tag `eval-v1`, from a clean working tree. A
second run is refused. If the prompt, the model, the reading chain or the checks change afterwards, the
result belongs to the tagged version only.

**Numbers** are written as "x of n".

### How to run it

```powershell
.venv\Scripts\Activate.ps1
python tools/run_eval.py read --split dev --out eval/results/dev-run1.json
python tools/run_eval.py score eval/results/dev-run1.json
```

- `read` makes real, paid AI calls with the keys in `.env`. It shows the expected cost and the limit
  (`--max-cost-usd`, default 0.25) and asks before it starts. `score` is free.
- If a run stops early, repeat the same `read` command with `--continue`.
- **Commit a result file only when its run is finished.** `--continue` works only on the commit that started
  the run, and a new commit would end that.
- **Merge the branch with a merge commit, never squash.** Each result file names the commit that read the
  bills; a squash merge would leave that commit out of the history of `main`.
- From 1 January 2027 Gemini costs twice as much. A full run then needs `--max-cost-usd 0.50`.

## 2. Dev results (used for tuning, not blind)

dev-01, 03, 07, 09, 13 and 14 were read with real AI before this run.

Files: `eval/results/dev-run1.json` (every reading) and `eval/results/dev-run1.md` (the full report).

| Measure | Run 1 |
|---|---|
| Date, commit, prompt version | 26 Dec 2026, 2602c56 (clean tree), extract-v1 |
| Fields matching | 1251 of 1251 |
| Printed fields matching | 1159 of 1159 |
| Errors caught | 8 of 8 |
| Missed errors (OK / Can't check / no result) | 0 / 0 / 0 of 8 |
| False alarms | 0 of 91 |
| Not checked (Can't check / no result) | 0 / 0 of 91 |
| Right row named | 3 of 3 |
| Overall result right | 11 of 11 |
| Refusals right | 4 of 4 |
| Bills read by Gemini / Claude / no result | 15 / 0 / 0 |
| Median and maximum time per call | 8.3 s and 15.6 s |
| Known cost, tries with unknown cost | $0.061813, 0 |

15 calls, no retry, no invented value. Claude was not needed, so this run says nothing about how well the
fallback reads.

## 3. Held-out results (read once at tag eval-v1)

Files: `eval/results/heldout-v1.json` (every reading) and `eval/results/heldout-v1.md` (the full report).

| Measure | Result |
|---|---|
| Date, commit, prompt version | 26 Dec 2026, 8d66ede = tag eval-v1 (clean tree), extract-v1 |
| Fields matching | 1261 of 1261 |
| Printed fields matching | 1169 of 1169 |
| Errors caught | 8 of 8 |
| Missed errors (OK / Can't check / no result) | 0 / 0 / 0 of 8 |
| False alarms | 0 of 91 |
| Not checked (Can't check / no result) | 0 / 0 of 91 |
| Right row named | 3 of 3 |
| Overall result right | 11 of 11 |
| Refusals right | 4 of 4 |
| Bills read by Gemini / Claude / no result | 15 / 0 / 0 |
| Median and maximum time per call | 9.5 s and 14.6 s |
| Known cost, tries with unknown cost | $0.062340, 0 |

15 calls, no retry, no invented value, no interrupted attempt. Claude was not needed in this run either, so the
fallback's reading is not measured.

## 4. Real bills (2 real bills, not an accuracy figure)

Read on the live page by Amy. This table never holds a rupee amount, reading, name or number from a bill.
Bill 1 was read on the old page (0.6.0). Bill 2 is the only real bill read on the new page so far (0.7.0).

| Bill no. | Month | Type (protected / unprotected / time-of-use) | Photo or PDF | Boxes I had to correct (count and field names) | Result after correction | Note |
|---|---|---|---|---|---|---|
| 1 | Sep-26 | protected | phone photo with personal details covered | none | OK | Only the numbers shown in the report were compared with the photo, by an AI assistant from the picture. Usage history, dates and balances were not compared. Probably one of the bills the layout notes were written from. |
| 2 | Sep-26 | unprotected, 201-300 units | phone photo, covered on the page | 2 empty boxes filled in by hand: Amount Payable with 5% LPS, Amount Payable with 10% LPS | nothing to question | Amy compared only the 5 key numbers with the bill. An AI assistant added up the amounts from the covered picture. Tested after the held-out run. The time was not measured. |

More real bills will be tested on the new page and added here.

## 5. Limits

- 30 synthetic images with one layout and one font, drawn by our own script. Real bills look different.
- No phone photos, no large earlier dues, no rounded payable amounts, no FCA units from an older month.
- Few planted errors, so each one weighs heavily in the counts.
- The golden set and the app use the same tariff table, so a mistake in that table would not show here.
- The AI can answer differently each time. One run is one sample.
- A planted error can count as caught when a misread caused the warning, so the field differences must be read too.
- The slowest dev read took 15.6 s; one try stops at 20 s.
- Both sets use the same drawn layout, so the held-out result says little about other layouts or photos.
- On a small bill a misread digit can change an amount by less than Rs 1, so the checks can still say OK.
- A misread like this was seen after 0.7.0 went live (26 Dec 2026): in one read of dev-01 the tax rows added up to
  2,045.12 instead of 2,045.15, so one tax amount was probably misread by Rs 0.03. The Rs 1 tolerance hid it. Two
  later reads were right. The cause is unknown. These reads are not part of the dev or held-out results.
- 0 mistakes in a small set does not mean 0 risk.
- Since 0.7.0 the page sends photos as a new JPEG. The dev and held-out runs used PNG images sent directly, so
  this step is not part of those results.
- Real bills word the two lines for the amount payable with LPS differently (`from <date> - <date> with 5% LPS`,
  `after <date> with 10% LPS`) than our test images. This may be why these two boxes were empty for real bill 2, but
  that is not proven. The prompt stays frozen.

## 6. Honesty note

During planning, an AI assistant saw parts of ho-08 and ho-09 in a search result, and the golden file's own
changelog mentions ho-08 and ho-12. Nothing was designed from them.

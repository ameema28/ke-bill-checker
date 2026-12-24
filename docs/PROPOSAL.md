> **Historical record — submitted to the trainer on 21 Nov 2026. Superseded on 8 Dec 2026.**
> Do not edit below this note. Current decisions: docs/DECISIONS.md (focus → Development, ADR-006; FastAPI instead of Next.js, ADR-007; hosting now FastAPI on Vercel + Neon Postgres, ADR-017, which replaced the Hugging Face plan of ADR-008; Gemini primary + Claude fallback, ADR-009). Current plan: FINAL_PLAN.md (private notes, not in the repo).

# Capstone Proposal: KE Bill Checker

**Title:** KE Bill Checker: check your K-Electric bill's arithmetic and tariff rates from a photo

**Domain:** Utilities / consumer information (Karachi electricity bills)

**Focus:** QA (test strategy, evaluation, failure analysis)

**Problem (who has it, why it matters):**
K-Electric residential customers in Karachi get a dense monthly bill with fixed charges, slab rates, FCA, quarterly adjustments, surcharges and taxes. Most people can't tell if the units, rates or totals are right, so they either pay without checking or wait in complaint queues. Since February 2026 the tariff also includes a per-kW fixed charge and separate protected/unprotected slabs (S.R.O. 279(I)/2026), which makes bills harder to read. Related tools exist (e.g. myenergyhub.pk, checkbills.pk, SahiBill, PowerSense AI), but they mostly estimate a bill from units you type in. This app reads the bill you actually received and checks it line by line.

**Users:** K-Electric residential (A1-R, non-ToU) customers who want to understand or question a bill.

**Data (public / fictional):**
- Public: official tariff from S.R.O. 279(I)/2026 (Annex-C, K-Electric), stored as a versioned table with its effective date.
- Fictional: 30 synthetic KE-style test bills (15 dev + 15 held-out), generated from a frozen JSON golden set and watermarked "SYNTHETIC TEST BILL".
- Question for you: may I add 5-10 real bills from consenting family members as a separate held-out test set? They'd be redacted before photographing, never committed to GitHub, and deleted after evaluation. If not, I'll use synthetic data only.

**Tech stack:** Python, FastAPI, Pydantic, Gemini API (vision + structured output), pytest + GitHub Actions, Docker on Hugging Face Spaces; simple web frontend (Next.js on Vercel). Gemini key: the key you provided (pending your OK for public deployment); fallback is a free-tier provider behind one switchable function.

**How the LLM is used:** Only for reading the photo. Gemini extracts the bill's non-personal fields into a strict JSON schema (Pydantic). The user then reviews and corrects the fields. All checks are plain Python, not the LLM, so the results are repeatable and testable.

**3 main features:**
1. **Photo to fields:** upload a bill photo, get the key fields (units, readings, each charge row, totals) to review and correct. Personal fields (name, address, account no., CNIC) are never extracted or stored.
2. **Arithmetic checks:** units = current - previous reading; each row units x rate = amount; subtotals, total and late-payment surcharge add up.
3. **Tariff rate check:** variable rate and fixed charge per kW compared with the official S.R.O. slab for the bill's units and month. Result for each check: OK / Worth checking / Can't check. Information only, not advice.

Unsupported cases get a polite refusal: time-of-use meters, multi-month bills, non-KE bills, non-bill images.

**How I will test it (3 example test questions):**
1. A bill with 250 units charged at Rs 36.46/unit → expected: "Worth checking: rate doesn't match the S.R.O. 201-300 slab (Rs 33.10)".
2. A bill where printed units ≠ current - previous reading → expected: "Worth checking: units don't match readings".
3. A time-of-use bill (Off-Peak/Peak rows) → expected: polite refusal "Time-of-use bills aren't supported yet".

Evaluation: the golden set is written and frozen before any measurement. I'll report extraction accuracy per field and check accuracy separately for dev and held-out sets, plus known limitations.

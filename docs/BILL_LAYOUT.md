# BILL_LAYOUT.md — K-Electric residential bill spec (SOURCE OF TRUTH for extraction)

Source: 3 real KE bills (Bill Month Sep-26, new layout) + back page, viewed 21 Nov 2026. Personal values deliberately NOT recorded. Updated 8 Dec 2026: input formats, refusal list synced, tariff sources. Updated 25 Dec 2026 from 3 real bills: ToU labels, FCA units, small dues (A4).

## Hard rules
- Only fields listed under "EXTRACT" are extracted. Nothing else.
- PERSONAL fields are NEVER extracted, stored, logged or sent back to the frontend: name, address, CNIC, Account No., Contract No., Invoice No., Dispatch ID, Consumer No., Meter No., Security Deposit, QR codes/barcodes, payment stamps.
- Tariff numbers below are HINTS, not facts. Rates are coded ONLY from the official source listed in tariffs/SOURCES.md, with "rules as of" and effective dates.

## Input
- Accepted: JPEG, PNG (phone photo or screenshot) and PDF (KE e-bill), max 4 MB (below Vercel's 4.5 MB body limit, ADR-017), checked by file signature.
- Not accepted (F1): HEIC, GIF, WebP, Word files → "Please upload a JPEG/PNG photo or the PDF bill".
- PDF: first page = bill front; back page optional. Multi-bill PDFs not supported.
- Files are processed in memory and never stored.

## Bill types and refusals (same list as golden set + REQUIREMENTS)
| Case | Detected by | App answer |
|---|---|---|
| Residential A1-R, non-ToU, unprotected (one "Energy" meter row) | meter_rows | IN SCOPE |
| Residential A1-R, non-ToU, protected (a variable label contains the word "protected", any case, not un-/non-protected; ADR-020) | charge row label | IN SCOPE |
| ToU meter ("Energy - Off Peak" / "Energy - Peak") | `is_tou` | Refusal `tou`: "Time-of-use bills aren't supported yet" |
| No. of Month(s) > 1 | `no_of_months` | Refusal `multi_month`: "Multi-month bills aren't supported yet" |
| Another company's bill | `document_type = other_bill` | Refusal `not_ke` |
| Not a bill | `document_type = not_a_bill` | Refusal `not_a_bill` |
| Bill month outside loaded tariff versions | tariff lookup | Report runs; R1/R2 = "Can't check: rate rules for this month not loaded" |

## EXTRACT (front page)
Header / customer box (non-personal only):
- bill_month (e.g. Sep-26), issue_date, due_date
- sanctioned_load_kw, connected_load_kw, tariff_code (e.g. "Residential A1-R"), customer_type (REGULAR/STAR) [optional]

Electricity You Have Used (one row per meter register):
- register_name ("Energy" | "Energy - Off Peak" | "Energy - Peak"), previous_reading, current_reading, units_kwh, mdi_kw (optional)

13 Month Usage History (bar chart, units printed on bars):
- list of {month, units}, oldest → current. OCR risk: small text → user must confirm the 6 months used for the protected check.

Bill Calculation header:
- reading_date (current only), no_of_months, bill_charge_mode (seen: "NORM"), installation_date (optional)

Bill Calculation rows (each: label, units, rate, amount; units/rate may be blank):
- Fixed Charges (units = kW, rate = Rs/kW)
- Variable charge line(s) — label carries slab, e.g. "Variable Upto 300 Units", "Variable Upto 100 Units (Protected)"; ToU bills have the lines "Variable Off Peak" / "Variable Peak" (confirmed on real bills, 25 Dec 2026)
- Uniform Quarterly Adjustment (1 or 2 lines; fractional units; rate may be negative)
- FCA (with month label, e.g. "FCA Jul-26"). Its units belong to the FCA month, not this month (confirmed 25 Dec 2026), so they need not equal this month's units
- Balances: real bills carry small dues such as −0.45, because people pay whole rupees; the payable within due date is then the current month's total rounded to a whole rupee (3 real bills, 25 Dec 2026)
- Additional Surcharge (PHL)
- subtotal: Electricity Charges
- taxes: Electricity Duty, Sales Tax u/s 3(1), MUCT (KMC) (any may be absent)
- subtotal: Taxes and Duties
- total: Electricity Charges for current month
- Opening Balance, Payments/Adjustment, Previous Dues, Remaining Dues, Current Bill Amount
- Amount Payable within Due Date, Late Payment Surcharge (5%), Late Payment Surcharge (10%), Amount Payable with 5% LPS, Amount Payable with 10% LPS

Optional (not used by checks in MVP): Billing & Payment History, Message Board text.

## EXTRACT (back page, optional)
- meter photo timestamp(s) — cross-check for reading_date
- complaint channels are static info → hard-coded in the page (F5), not extracted:

| Channel | Details | Source |
|---|---|---|
| K-Electric email | customer.care@ke.com.pk | Contact Us page |
| K-Electric phone | 118 or (021) 99000 | Contact Us page |
| K-Electric WhatsApp | 0348-0000118 | Contact Us page |
| Customer Care Centre | printed at the top of the back page; the app only says where to look | back page |
| NEPRA Regional Office | Office 706, 7th floor, Balad Trade Centre, Bahadurabad, Karachi; app NEPRA Asaan Approach | back page |
| Wafaqi Mohtasib (federal ombudsman) | www.mohtasib.gov.pk, 021-99202107 | back page |
| Limit for corrections | 14 days; the app only repeats that the bill names it | back page, line 5, read by Amy |

Sources: K-Electric's Contact Us page, https://ke.com.pk/?p=6503 (opened 27 Dec 2026), and the back page of a KE bill issued in Sep-26. Exact page text: docs/LEGAL_TEXT.md.

## KEY FACT: billing days are NOT printed
Only the current reading_date is shown. Previous reading date only from last month's bill or user-typed date. Otherwise the >30-day check (stretch) = "Can't check".

## Checks and the fields they need
| # | Check | Fields | Result if data missing |
|---|---|---|---|
| A1 | units = current − previous reading | readings, units | Can't check |
| A2 | each row units × rate = amount (±Rs 1) | calc rows | Can't check per row |
| A3 | UQA units sum = total units | UQA rows, units | Can't check |
| A4 | rows sum to Electricity Charges; taxes sum to Taxes and Duties; total; payable = total (±Rs 1), only when previous and remaining dues are both within ±Rs 1 (ADR-019) | calc rows, subtotals, dues | Can't check (also for larger dues) |
| A5 | LPS 5%/10% = 5%/10% of "Electricity Charges" (subtotal before taxes), ±Rs 1; payable with LPS = payable within due date + LPS (confirmed on 3 real Oct-26 bills, 8 Dec 2026) | payable, LPS lines | Can't check |
| R1 | each variable row's rate (4 decimals, ±0.005) and units match the official lines for category + units + bill month, paired in order; protected = benefit of one previous slab (ADR-020) | meter units, variable rows, label, bill_month, tariff code, sanctioned load | Can't check "Rate rules for this bill month are not loaded." (also: not residential, ≥ 5 kW, no units, lifeline, protected above 200) |
| R2 | fixed Rs/kW matches the slab (±0.005); fixed kW = sanctioned load (±0.01) | sanctioned load, exactly one fixed row | Can't check |
| P1 | protected status vs last 6 months (user-confirmed) | history, label | stretch; needs official wording first |
| M1 | bill_charge_mode == "NORM" else Worth checking "not a normal reading" | mode | Can't check |
| M2 | no_of_months == 1 else refusal `multi_month` | months | Can't check |
| B1 | billing days (>30 Worth checking + pro-rata view) | reading_date + previous reading date | stretch |

A = arithmetic (always). R = rate correctness (only with an official source, see tariffs/SOURCES.md; footer shows "rules as of").

## Tariff HINTS seen on Sep-26 bills (NOT facts)
Protected 1-100 ~Rs 10.54/unit, fixed ~Rs 200/kW; Unprotected 201-300 ~Rs 33.10/unit, fixed ~Rs 350/kW; ToU off-peak/peak ~34.53/46.85; PHL differs protected vs unprotected.

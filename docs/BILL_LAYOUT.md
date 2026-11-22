# BILL_LAYOUT.md — K-Electric residential bill spec (SOURCE OF TRUTH for extraction)

Source: 3 real KE bills (Bill Month Sep-26, new layout) + back page, viewed 21 Nov 2026. Personal values deliberately NOT recorded.

## Hard rules
- Only fields listed under "EXTRACT" are extracted. Nothing else.
- PERSONAL fields are NEVER extracted, stored, logged or sent back to the frontend: name, address, CNIC, Account No., Contract No., Invoice No., Dispatch ID, Consumer No., Meter No., Security Deposit, QR codes/barcodes, payment stamps.
- Tariff numbers below are HINTS, not facts. Rates are coded ONLY from the official SRO with an "effective from" date.

## Bill types
1. Residential A1-R, non-ToU, unprotected (one "Energy" meter row) -> IN SCOPE
2. Residential A1-R, non-ToU, protected (rate line label contains "(Protected)") -> IN SCOPE
3. ToU meter (rows "Energy - Off Peak" / "Energy - Peak") -> polite refusal: "Time-of-use bills aren't supported yet"
4. No. of Month(s) > 1 -> polite refusal: "Multi-month bills aren't supported yet"

## EXTRACT (front page)
Header / customer box (non-personal only):
- bill_month (e.g. Sep-26), issue_date, due_date
- sanctioned_load_kw, connected_load_kw, tariff_code (e.g. "Residential A1-R"), customer_type (REGULAR/STAR) [optional]

Electricity You Have Used (one row per meter register):
- register_name ("Energy" | "Energy - Off Peak" | "Energy - Peak"), previous_reading, current_reading, units_kwh, mdi_kw (optional)

13 Month Usage History (bar chart, units printed on bars):
- list of {month, units}, oldest -> current. OCR risk: small text -> user must confirm the 6 months used for protected check.

Bill Calculation header:
- reading_date (current only), no_of_months, bill_charge_mode (seen: "NORM"), installation_date (optional)

Bill Calculation rows (each: label, units, rate, amount; units/rate may be blank):
- Fixed Charges (units = kW, rate = Rs/kW)
- Variable charge line(s) — label carries slab, e.g. "Variable Upto 300 Units", "Variable Upto 100 Units (Protected)"
- Uniform Quarterly Adjustment (1 or 2 lines; fractional units; rate may be negative)
- FCA (with month label, e.g. "FCA Jul-26")
- Additional Surcharge (PHL)
- subtotal: Electricity Charges
- taxes: Electricity Duty, Sales Tax u/s 3(1), MUCT (KMC) (any may be absent)
- subtotal: Taxes and Duties
- total: Electricity Charges for current month
- Opening Balance, Payments/Adjustment, Previous Dues, Remaining Dues, Current Bill Amount
- Amount Payable within Due Date, Late Payment Surcharge (5%), Late Payment Surcharge (10%), Amount Payable with 5% LPS, Amount Payable with 10% LPS

Optional (not used by checks in MVP): Billing & Payment History (3 months: MM/YY, billed, pay date, payment), Message Board text.

## EXTRACT (back page, optional)
- meter photo timestamp(s) (date + time) — cross-check for reading_date
- complaint channels are static info (KE 118, WhatsApp, NEPRA, Wafaqi Mohtasib) -> hard-code in app, don't extract

## KEY FACT: billing days are NOT printed
Only current reading_date is shown. Previous reading date only from last month's bill (upload) or user-typed date. Otherwise the >30-day check = ❓ "can't check".

## Checks and the fields they need
| # | Check | Fields | Result if data missing |
|---|---|---|---|
| A1 | units = current - previous reading | readings, units | ❓ |
| A2 | each row units x rate = amount (±Rs 1) | calc rows | ❓ per row |
| A3 | UQA units sum = total units | UQA rows, units | ❓ |
| A4 | rows sum to Electricity Charges; taxes sum to Taxes and Duties; total; payable | calc rows, subtotals | ❓ |
| A5 | LPS 5%/10% arithmetic | payable, LPS lines | ❓ |
| R1 | variable rate matches official SRO for category + units | units, rate, label, bill_month | ❓ "rate not verified" if no SRO for that date |
| R2 | fixed charge Rs/kW matches SRO slab | sanctioned load, fixed row | ❓ "rate not verified" |
| P1 | protected status vs last 6 months (user-confirmed) | history, label | stretch; definition from official source first |
| M1 | bill_charge_mode == "NORM" else ⚠️ "not a normal reading" | mode | ❓ |
| M2 | no_of_months == 1, else polite refusal (multi-month not supported) | months | ❓ |
| B1 | billing period days (>30 ⚠️ + pro-rata view) | reading_date + previous reading date | stretch; ❓ without previous date |

A = arithmetic (always checked). R = rate correctness (only with official source).

## Tariff HINTS seen on Sep-26 bills (NOT facts)
Protected 1-100 ~Rs 10.54/unit, fixed ~Rs 200/kW; Unprotected 201-300 ~Rs 33.10/unit, fixed ~Rs 350/kW; ToU off-peak/peak ~34.53/46.85; PHL differs protected vs unprotected.

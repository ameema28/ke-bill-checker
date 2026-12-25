# tariffs/SOURCES.md — where every rate comes from

Rule: a rate is only used for a rate check if it is listed here with a source and a "rules as of" date. Everything else on the bill is arithmetic-checked only.
The rates themselves live in one place only: `tariffs/ke_residential.yaml` (ADR-020).

| Version id | What it covers | Official source | Link | Bill months | Rules as of | Verified against PDF by Amy |
|---|---|---|---|---|---|---|
| SRO-279-2026-AnnexC | KE residential A-1, non-ToU, < 5 kW: protected + unprotected variable Rs/kWh and fixed Rs/kW/month | S.R.O. 279(I)/2026 dated 12-02-2026, Annex-C "GoP Applicable Schedule of Tariff for K-Electric Consumers" (Ministry of Energy, Power Division) | https://nepra.org.pk/tariff/Tariff/Notifications/2026/02%20Feb/S.R.O.%20279(1)2026%20dated%2012-02-2026.pdf | Apr-26 to Dec-26 | 2026-12-25 | Yes, 25 Dec 2026: pages 1, 20 and 21 (page 15: see below) |
| (supporting) | Same table, NEPRA decision text | NEPRA decision TRF-100, rationalization of tariff of XWDISCOs and K-Electric, 11-02-2026 | https://www.nepra.org.pk/tariff/Tariff/Ex-WAPDA%20DISCOS/2026/TRF-100%20XWDISCOS%20AND%20KE%20RATIONALIZATION%20OF%20TARIFF%2011-02-2026%202935-57.pdf | — | 2026-11-21 | Not yet (not used by the app) |

Page numbers are the PDF viewer's numbers (1–54), not the handwritten ones (x/51).

## SRO check, 25 Dec 2026
Amy compared every rate and fixed charge in `ke_residential.yaml` with the official PDF (page 20), plus the date (page 1) and Note 1 (page 21). All match.
Page 15 (the slab-benefit note) is a blurry scan: it was read by an AI assistant from an enlarged image, not confirmed by Amy.

## What the SRO says
- **Page 1 (notification):** the Federal Government "is pleased to notify immediately" NEPRA's decision of 11 Feb 2026; dated Islamabad, 12 Feb 2026; it modifies S.R.O. 41(I) to 52(I)/2026. No other start date is given.
- **Page 15 (Annex A-1 notes; read by an AI assistant, not confirmed by Amy):** only protected residential consumers get the benefit of one previous slab; lifeline consumers get none; the slab rates are under "sanctioned load less than 5 kW", and 5 kW and above is time-of-use; no minimum charge where fixed charges apply.
- **Page 20:** the rates and fixed charges in `ke_residential.yaml`.
- **Page 21, Note 1:** fixed charges for non-ToU domestic consumers are based on the sanctioned load.
- The definition of "protected" was not found on these pages. The app uses the bill's own label ("Protected") and never judges whether the customer qualifies.

## Why Apr-26 to Dec-26
- **First bill month Apr-26:** the SRO applies "immediately" from 12 Feb 2026. A March bill can include days before 12 Feb, so checks start with the April bill. Earlier bills → "Can't check".
- **Last bill month Dec-26:** news reports (Feb 2026) say the CY2026 tariff applies until the end of December 2026. Watch NEPRA notifications in January 2027; Jan-27 bills get "Can't check" until a new version is added here.

## Not rate-checked (arithmetic only)
FCA, Uniform Quarterly Adjustment, PHL surcharge, Electricity Duty, Sales Tax, MUCT, LPS. (Possible later check: UQA Sep–Nov 2026 = Rs 0.5194/kWh per S.R.O. 1501(I)/2026 — add a row here first.) Lifeline rates are only used to recognise a lifeline bill, never to check it.

## How to update
New SRO → add a NEW version to `ke_residential.yaml` (never edit one in use) with its own `first_bill_month`, `last_bill_month`, source and `verified_on` → add a row above → the app refuses to start if two versions cover the same month, so close the old version's `last_bill_month` in the same commit (that is the only change allowed to an old version) → add golden v2 cases if expected answers change. No Python code changes.
